"""Propuestas pendientes de decisión humana (D-033; las de la IA por MCP: D-021, D-043).

Crear una propuesta solo escribe una fila en `proposals`. Lo que propone no se aplica hasta que
el usuario la acepta, y entonces queda con autor `user`.
"""

from __future__ import annotations

import json
from typing import Any

from nassort.db import Database
from nassort.db.journal import now_iso
from nassort.services import Author
from nassort.services.errors import ConflictError, InvalidInputError, NotFoundError
from nassort.services.groups import GroupsService
from nassort.services.identify import IdentifyService

KINDS = ("identification", "mapping", "group_edit")
STATUSES = ("pending", "accepted", "rejected")
GROUP_EDIT_FIELDS = ("label", "variant_label", "status", "merge_into", "split_files")
MAX_REASON = 2000


class ProposalsService:
    def __init__(self, db: Database, identify: IdentifyService, groups: GroupsService) -> None:
        self.db = db
        self.identify = identify
        self.groups = groups

    # ------------------------------------------------------------------ crear (IA)

    def _group_ids_exist(self, ids: list[int]) -> list[int]:
        marks = ",".join("?" * len(ids))
        found = self.db.library.readers.read(
            lambda c: [r[0] for r in c.execute(f"SELECT id FROM groups WHERE id IN ({marks})", ids)]
        )
        missing = sorted(set(ids) - set(found))
        if missing:
            raise NotFoundError(f"Grupos no encontrados: {missing}")
        return sorted(found)

    def create(
        self, kind: str, payload: dict[str, Any], *, author: Author = Author.AI
    ) -> dict[str, Any]:
        """Valida y guarda una propuesta. No cambia nada más."""
        if author not in (Author.AI, Author.AUTO):
            raise InvalidInputError("Las propuestas las crea una IA o una regla")
        reason = str(payload.get("reason") or "").strip()[:MAX_REASON]
        if kind == "identification":
            ids = self._group_ids_exist([int(g) for g in payload.get("group_ids") or []] or [-1])
            provider = payload.get("provider")
            if provider not in ("tmdb", "tvdb"):
                raise InvalidInputError("provider debe ser tmdb o tvdb")
            pid = str(payload.get("provider_id") or "").strip()
            if not pid:
                raise InvalidInputError("Falta provider_id")
            media_type = payload.get("media_type") or "series"
            if media_type not in ("series", "movie"):
                raise InvalidInputError("media_type debe ser series o movie")
            g = self.groups.get(ids[0])
            clean = {
                "group_ids": ids, "label": g["label"], "media_type": media_type,
                "year": g.get("year"), "ordering": payload.get("ordering") or None,
                "candidates": [{"provider": provider, "provider_id": pid, "media_type": media_type,
                                "title": payload.get("title") or "", "year": payload.get("year"),
                                "score": None}],
                "reason": reason,
            }  # fmt: skip
            target = f"group:{ids[0]}"
        elif kind == "mapping":
            fid = int(payload.get("file_id") or 0)
            season, episode = payload.get("season"), payload.get("episode")
            end = payload.get("episode_end")
            if not isinstance(season, int) or not isinstance(episode, int) or season < 0:
                raise InvalidInputError("season y episode deben ser enteros ≥ 0")
            if end is not None and (not isinstance(end, int) or end < episode):
                raise InvalidInputError("episode_end no válido")
            row = self.db.library.readers.read(
                lambda c: c.execute(
                    "SELECT gf.group_id, f.relpath FROM group_files gf JOIN files f"
                    " ON f.id = gf.file_id WHERE gf.file_id = ?",
                    (fid,),
                ).fetchone()
            )
            if row is None:
                raise NotFoundError(f"El fichero {fid} no está en ningún grupo")
            clean = {"file_id": fid, "group_id": row["group_id"], "relpath": row["relpath"],
                     "season": season, "episode": episode, "episode_end": end,
                     "reason": reason}  # fmt: skip
            target = f"file:{fid}"
        elif kind == "group_edit":
            gid = int(payload.get("group_id") or 0)
            self._group_ids_exist([gid])
            changes = {k: payload[k] for k in GROUP_EDIT_FIELDS if payload.get(k) is not None}
            if not changes:
                raise InvalidInputError(f"Indica algún cambio: {', '.join(GROUP_EDIT_FIELDS)}")
            if "merge_into" in changes:
                self._group_ids_exist([int(changes["merge_into"])])
            clean = {"group_id": gid, "changes": changes, "reason": reason}
            target = f"group:{gid}"
        else:
            raise InvalidInputError(f"Tipo de propuesta no válido: {kind}")
        body = json.dumps(clean, ensure_ascii=False)
        ts = now_iso()
        pid_ = self.db.library.writer.run(
            lambda c: int(
                c.execute(
                    "INSERT INTO proposals(kind, target, payload_json, author, created_at)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (kind, target, body, author.value, ts),
                ).lastrowid
            )
        )
        return self.get(pid_)

    def list(
        self,
        *,
        status: str | None = "pending",
        kind: str | None = None,
        after_id: int = 0,
        limit: int = 100,
    ) -> dict[str, Any]:
        if status and status not in STATUSES:
            raise InvalidInputError(f"Estado no válido: {status}")
        where, args = ["id > ?"], [after_id]
        if status:
            where.append("status = ?")
            args.append(status)
        if kind:
            where.append("kind = ?")
            args.append(kind)
        rows = self.db.library.readers.read(
            lambda c: [
                dict(r)
                for r in c.execute(
                    f"SELECT * FROM proposals WHERE {' AND '.join(where)} ORDER BY id LIMIT ?",
                    [*args, limit + 1],
                )
            ]
        )
        more = len(rows) > limit
        rows = rows[:limit]
        for r in rows:
            r["payload"] = json.loads(r.pop("payload_json"))
        return {"items": rows, "next_after": rows[-1]["id"] if more and rows else None}

    def get(self, proposal_id: int) -> dict[str, Any]:
        row = self.db.library.readers.read(
            lambda c: c.execute("SELECT * FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
        )
        if row is None:
            raise NotFoundError(f"Propuesta {proposal_id} no encontrada")
        out = dict(row)
        out["payload"] = json.loads(out.pop("payload_json"))
        return out

    def _decide(self, proposal_id: int, status: str, by: Author) -> None:
        if by not in (Author.USER, Author.AI):
            raise InvalidInputError("Una propuesta la decide el usuario o su agente")
        ts = now_iso()
        changed = self.db.library.writer.run(
            lambda c: (
                c.execute(
                    "UPDATE proposals SET status = ?, decided_at = ?, decided_by = ?"
                    " WHERE id = ? AND status = 'pending'",
                    (status, ts, by.value, proposal_id),
                ).rowcount
            )
        )
        if not changed:
            raise ConflictError("La propuesta ya estaba decidida")

    def accept(
        self,
        proposal_id: int,
        choice: int = 0,
        ordering: str | None = None,
        *,
        by: Author = Author.USER,
    ) -> dict[str, Any]:
        """Aceptar es una decisión: el cambio queda con el autor de quien acepta (`user` desde la
        interfaz, `ai` si lo hace un agente por MCP, D-046), no con el de quien propuso."""
        p = self.get(proposal_id)
        if p["status"] != "pending":
            raise ConflictError("La propuesta ya estaba decidida")
        # Primero el cambio y luego la marca: si el cambio falla, la propuesta sigue pendiente.
        if p["kind"] == "mapping":
            x = p["payload"]
            result = self.identify.set_mapping(
                x["file_id"], x["season"], x["episode"], x.get("episode_end"), by
            )
            self._decide(proposal_id, "accepted", by)
            return {"proposal": self.get(proposal_id), "mapping": result}
        if p["kind"] == "group_edit":
            x = p["payload"]
            group = self.groups.update(x["group_id"], x["changes"], by)
            self._decide(proposal_id, "accepted", by)
            return {"proposal": self.get(proposal_id), "group": group}
        if p["kind"] != "identification":
            raise InvalidInputError(f"Tipo de propuesta no admitido: {p['kind']}")
        ordering = ordering or p["payload"].get("ordering")
        cands = p["payload"].get("candidates") or []
        if not 0 <= choice < len(cands):
            raise InvalidInputError("Candidato no válido")
        c = cands[choice]
        group_ids = [int(g) for g in p["payload"].get("group_ids") or []]
        existing = self.db.library.readers.read(
            lambda conn: [
                r[0]
                for r in conn.execute(
                    f"SELECT id FROM groups WHERE id IN ({','.join('?' * len(group_ids))})",
                    group_ids,
                )
            ]
        )
        if not existing:
            raise ConflictError("Los grupos de la propuesta ya no existen")
        self._decide(proposal_id, "accepted", by)
        result = self.identify.set_manual(
            existing[0],
            provider=c["provider"],
            provider_id=c["provider_id"],
            ordering=ordering,
            media_type=c.get("media_type"),
            apply_to_siblings=True,
            author=by,
        )
        marks = ",".join("?" * len(existing))
        self.db.library.writer.run(
            lambda conn: conn.execute(
                f"UPDATE groups SET status = 'new' WHERE status = 'review' AND id IN ({marks})",
                existing,
            )
        )
        return {"proposal": self.get(proposal_id), **result}

    def reject(self, proposal_id: int, *, by: Author = Author.USER) -> dict[str, Any]:
        self._decide(proposal_id, "rejected", by)
        return self.get(proposal_id)
