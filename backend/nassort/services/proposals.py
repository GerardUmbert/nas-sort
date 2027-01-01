"""Propuestas pendientes de decisión humana (D-033; las de la IA llegan en la fase 7)."""

from __future__ import annotations

import json
from typing import Any

from nassort.db import Database
from nassort.db.journal import now_iso
from nassort.services import Author
from nassort.services.errors import ConflictError, InvalidInputError, NotFoundError
from nassort.services.identify import IdentifyService

KINDS = ("identification",)
STATUSES = ("pending", "accepted", "rejected")


class ProposalsService:
    def __init__(self, db: Database, identify: IdentifyService) -> None:
        self.db = db
        self.identify = identify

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

    def _decide(self, proposal_id: int, status: str) -> None:
        ts = now_iso()
        changed = self.db.library.writer.run(
            lambda c: (
                c.execute(
                    "UPDATE proposals SET status = ?, decided_at = ?, decided_by = 'user'"
                    " WHERE id = ? AND status = 'pending'",
                    (status, ts, proposal_id),
                ).rowcount
            )
        )
        if not changed:
            raise ConflictError("La propuesta ya estaba decidida")

    def accept(
        self, proposal_id: int, choice: int = 0, ordering: str | None = None
    ) -> dict[str, Any]:
        """Aceptar una propuesta es una decisión del usuario: la identificación queda con autor
        `user`, aunque la propuesta la hiciera una regla o una IA."""
        p = self.get(proposal_id)
        if p["status"] != "pending":
            raise ConflictError("La propuesta ya estaba decidida")
        if p["kind"] != "identification":
            raise InvalidInputError(f"Tipo de propuesta no admitido: {p['kind']}")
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
        self._decide(proposal_id, "accepted")
        result = self.identify.set_manual(
            existing[0],
            provider=c["provider"],
            provider_id=c["provider_id"],
            ordering=ordering,
            media_type=c.get("media_type"),
            apply_to_siblings=True,
            author=Author.USER,
        )
        marks = ",".join("?" * len(existing))
        self.db.library.writer.run(
            lambda conn: conn.execute(
                f"UPDATE groups SET status = 'new' WHERE status = 'review' AND id IN ({marks})",
                existing,
            )
        )
        return {"proposal": self.get(proposal_id), **result}

    def reject(self, proposal_id: int) -> dict[str, Any]:
        self._decide(proposal_id, "rejected")
        return self.get(proposal_id)
