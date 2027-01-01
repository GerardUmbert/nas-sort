"""Calidad de vídeo con `ffprobe` y comparación de variantes (spec `media-quality`, D-040, D-041).

Solo lee los vídeos. `ffprobe` corre fuera de cualquier transacción y sin shell.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from collections import Counter
from collections.abc import Callable
from typing import Any

from nassort.db import Database
from nassort.db.journal import now_iso
from nassort.jobs import JobContext
from nassort.services.errors import ConflictError, InvalidInputError, ServiceError
from nassort.services.settings import SettingsService

BATCH = 50
PROBE_TIMEOUT_S = 60
CODECS = {
    "hevc": "HEVC",
    "h264": "H.264",
    "av1": "AV1",
    "vp9": "VP9",
    "mpeg4": "MPEG-4",
    "mpeg2video": "MPEG-2",
    "vc1": "VC-1",
    "msmpeg4v3": "DivX",
}

Runner = Callable[[str], dict[str, Any]]


class FfprobeMissingError(ServiceError):
    status = 503


def run_ffprobe(path: str) -> dict[str, Any]:
    """Ejecuta `ffprobe` sobre un fichero y devuelve su JSON. Nunca usa shell."""
    cmd = [
        "ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
        "-i", f"file:{path}",
    ]  # fmt: skip
    try:
        out = subprocess.run(
            cmd, capture_output=True, timeout=PROBE_TIMEOUT_S, check=False, stdin=subprocess.DEVNULL
        )
    except FileNotFoundError as e:
        raise FfprobeMissingError(
            "ffprobe no está instalado en el contenedor: actualiza la imagen de nas-sort"
        ) from e
    except subprocess.TimeoutExpired as e:
        raise ValueError(f"ffprobe tardó más de {PROBE_TIMEOUT_S} s") from e
    if out.returncode != 0:
        msg = out.stderr.decode("utf-8", errors="replace").strip().splitlines()
        raise ValueError(msg[-1] if msg else f"ffprobe terminó con código {out.returncode}")
    return json.loads(out.stdout or b"{}")


def _int(v: Any) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def parse_ffprobe(data: dict[str, Any]) -> dict[str, Any]:
    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    video = next(
        (
            s
            for s in streams
            if s.get("codec_type") == "video"
            and not (s.get("disposition") or {}).get("attached_pic")
        ),
        None,
    )
    audio, subs = [], []
    for s in streams:
        lang = ((s.get("tags") or {}).get("language") or "").lower() or None
        if s.get("codec_type") == "audio":
            audio.append({"lang": lang, "codec": s.get("codec_name"),
                          "channels": _int(s.get("channels"))})  # fmt: skip
        elif s.get("codec_type") == "subtitle":
            subs.append({"lang": lang, "codec": s.get("codec_name")})
    duration = fmt.get("duration") or (video or {}).get("duration")
    return {
        "width": _int((video or {}).get("width")),
        "height": _int((video or {}).get("height")),
        "vcodec": (video or {}).get("codec_name"),
        "duration": float(duration) if _int(duration) is not None else None,
        "bitrate": _int(fmt.get("bit_rate")) or _int((video or {}).get("bit_rate")),
        "audio": audio,
        "subs": subs,
    }


def quality_label(width: int | None, height: int | None) -> str | None:
    """Etiqueta por resolución (D-041); la anchura cubre los formatos panorámicos."""
    if not height and not width:
        return None
    w, h = width or 0, height or 0
    if w >= 3200 or h >= 1800:
        return "2160p"
    if w >= 1800 or h >= 1000:
        return "1080p"
    if w >= 1200 or h >= 700:
        return "720p"
    if h >= 560:
        return "576p"
    if h >= 440:
        return "480p"
    return f"{h}p" if h else None


def codec_label(codec: str | None) -> str | None:
    return CODECS.get(codec or "", codec.upper() if codec else None)


def _rank(info: dict[str, Any] | None) -> tuple[int, int]:
    if not info or info.get("error"):
        return (-1, -1)
    return (info.get("height") or 0, info.get("bitrate") or 0)


class MediaInfoService:
    def __init__(
        self,
        db: Database,
        settings: SettingsService,
        *,
        runner: Runner = run_ffprobe,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.db = db
        self.settings = settings
        self.runner = runner
        self.sleep = sleep

    # ------------------------------------------------------------------ analizar

    def _targets(self, group_ids: list[int] | None, root_id: int | None) -> list[dict[str, Any]]:
        where, args = ["gf.role = 'video'", "f.gone = 0", "r.origin = 'mount'"], []
        if group_ids:
            where.append(f"gf.group_id IN ({','.join('?' * len(group_ids))})")
            args += group_ids
        if root_id:
            where.append("f.root_id = ?")
            args.append(root_id)
        if not group_ids and not root_id:
            raise InvalidInputError("Indica una serie o un origen que analizar")
        return self.db.library.readers.read(
            lambda c: [
                dict(r)
                for r in c.execute(
                    "SELECT f.id, f.relpath, f.size, f.mtime_ns, r.path AS root_path,"
                    " mi.size AS mi_size, mi.mtime_ns AS mi_mtime, mi.error AS mi_error"
                    " FROM group_files gf JOIN files f ON f.id = gf.file_id"
                    " JOIN roots r ON r.id = f.root_id"
                    " LEFT JOIN media_info mi ON mi.file_id = f.id"
                    f" WHERE {' AND '.join(where)} ORDER BY f.root_id, f.relpath",
                    args,
                )
            ]
        )

    def expand_family(self, group_id: int) -> list[int]:
        """El grupo y las demás variantes con su misma identificación."""
        rows = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT g2.group_id FROM identifications g1 JOIN identifications g2"
                " ON g2.provider = g1.provider AND g2.provider_id = g1.provider_id"
                " AND g2.ordering = g1.ordering WHERE g1.group_id = ?",
                (group_id,),
            ).fetchall()
        )
        return sorted({group_id, *(r[0] for r in rows)})

    def run_probe(self, ctx: JobContext) -> None:
        p = ctx.params
        group_ids = p.get("group_ids")
        if p.get("group_id"):
            group_ids = self.expand_family(int(p["group_id"]))
        targets = self._targets(group_ids, p.get("root_id"))
        todo = [
            t
            for t in targets
            if p.get("force") or t["mi_size"] != t["size"] or t["mi_mtime"] != t["mtime_ns"]
        ]
        pause = (self.settings.get("scan_pause_ms") or 0) / 1000
        ts = now_iso()
        rows: list[tuple] = []
        done = errors = changed = 0
        for i, t in enumerate(todo, 1):
            ctx.checkpoint()
            path = os.path.join(t["root_path"], *t["relpath"].split("/"))
            try:
                st = os.stat(path)
            except OSError as e:
                errors += 1
                rows.append(self._row(t, None, f"No se puede leer: {e.strerror}", ts))
                continue
            if st.st_size != t["size"] or st.st_mtime_ns != t["mtime_ns"]:
                changed += 1
                continue  # cambió desde el escaneo: hay que reescanear antes
            try:
                info = parse_ffprobe(self.runner(path))
                rows.append(self._row(t, info, None, ts))
                done += 1
            except FfprobeMissingError:
                raise
            except (ValueError, OSError) as e:
                errors += 1
                rows.append(self._row(t, None, str(e)[:500], ts))
            if len(rows) >= BATCH:
                self._store(rows)
                rows = []
            ctx.progress(i / len(todo), f"Analizando calidad: {i}/{len(todo)}")
            if pause:
                self.sleep(pause)
        self._store(rows)
        skipped = len(targets) - len(todo)
        msg = f"{done} vídeos analizados, {skipped} ya estaban, {errors} con error"
        if changed:
            msg += f", {changed} han cambiado desde el escaneo (reescanea)"
        ctx.progress(1.0, msg)

    @staticmethod
    def _row(t: dict[str, Any], info: dict[str, Any] | None, error: str | None, ts: str) -> tuple:
        info = info or {}
        return (
            t["id"], t["size"], t["mtime_ns"], info.get("width"), info.get("height"),
            info.get("vcodec"), info.get("duration"), info.get("bitrate"),
            json.dumps(info.get("audio") or [], ensure_ascii=False),
            json.dumps(info.get("subs") or [], ensure_ascii=False), error, ts,
        )  # fmt: skip

    def _store(self, rows: list[tuple]) -> None:
        if not rows:
            return
        self.db.library.writer.run(
            lambda c: c.executemany(
                "INSERT OR REPLACE INTO media_info(file_id, size, mtime_ns, width, height, vcodec,"
                " duration, bitrate, audio_json, subs_json, error, probed_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                rows,
            )
        )

    # ------------------------------------------------------------------ consultar

    def info(self, file_ids: list[int]) -> dict[int, dict[str, Any]]:
        """Calidad de los ficheros analizados cuyo tamaño y mtime siguen siendo los mismos."""
        out: dict[int, dict[str, Any]] = {}
        for i in range(0, len(file_ids), 500):
            chunk = file_ids[i : i + 500]
            marks = ",".join("?" * len(chunk))
            rows = self.db.library.readers.read(
                lambda c, chunk=chunk, marks=marks: c.execute(
                    "SELECT mi.* FROM media_info mi JOIN files f ON f.id = mi.file_id"
                    " AND f.size = mi.size AND f.mtime_ns = mi.mtime_ns"
                    f" WHERE mi.file_id IN ({marks})",
                    chunk,
                ).fetchall()
            )
            for r in rows:
                d = dict(r)
                d["audio"] = json.loads(d.pop("audio_json") or "[]")
                d["subs"] = json.loads(d.pop("subs_json") or "[]")
                d["label"] = quality_label(d["width"], d["height"])
                d["codec"] = codec_label(d["vcodec"])
                out[d["file_id"]] = d
        return out

    def labels(self, file_ids: list[int]) -> dict[int, str]:
        return {fid: d["label"] for fid, d in self.info(file_ids).items() if d.get("label")}

    def versions(self, group_id: int) -> dict[str, Any]:
        """Comparación de las variantes de la obra del grupo, episodio a episodio."""
        ids = self.expand_family(group_id)
        if len(ids) == 1 and not self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT 1 FROM identifications WHERE group_id = ?", (group_id,)
            ).fetchone()
        ):
            raise ConflictError("El grupo no está identificado")
        marks = ",".join("?" * len(ids))

        def read(c):
            cols = [
                dict(r)
                for r in c.execute(
                    f"SELECT id, label, variant_label FROM groups WHERE id IN ({marks})"
                    " ORDER BY variant_label, id",
                    ids,
                )
            ]
            files = [
                dict(r)
                for r in c.execute(
                    "SELECT gf.group_id, f.id AS file_id, f.relpath, f.size, m.season, m.episode,"
                    " m.episode_end FROM group_files gf JOIN files f ON f.id = gf.file_id"
                    " LEFT JOIN mappings m ON m.file_id = f.id AND m.group_id = gf.group_id"
                    f" WHERE gf.role = 'video' AND f.gone = 0 AND gf.group_id IN ({marks})"
                    " ORDER BY m.season, m.episode, f.relpath",
                    ids,
                )
            ]
            return cols, files

        cols, files = self.db.library.readers.read(read)
        info = self.info([f["file_id"] for f in files])
        rows: dict[tuple, dict[str, Any]] = {}
        summary = {
            col["id"]: {"files": 0, "probed": 0, "labels": Counter(), "audio": set(), "subs": set()}
            for col in cols
        }
        for f in files:
            s = summary[f["group_id"]]
            s["files"] += 1
            q = info.get(f["file_id"])
            if q and not q.get("error"):
                s["probed"] += 1
                if q["label"]:
                    s["labels"][q["label"]] += 1
                s["audio"].update(a["lang"] or "?" for a in q["audio"])
                s["subs"].update(x["lang"] or "?" for x in q["subs"])
            if f["season"] is None:
                continue
            key = (f["season"], f["episode"], f["episode_end"])
            row = rows.setdefault(
                key, {"season": key[0], "episode": key[1], "episode_end": key[2], "cells": {}}
            )
            row["cells"].setdefault(str(f["group_id"]), []).append(
                {
                    "file_id": f["file_id"],
                    "relpath": f["relpath"],
                    "size": f["size"],
                    "quality": q,
                }
            )
        only: Counter[int] = Counter()
        for row in rows.values():
            cells = [c for cs in row["cells"].values() for c in cs]
            best = max(cells, key=lambda c: _rank(c["quality"]))
            row["best"] = (
                best["file_id"] if _rank(best["quality"])[0] >= 0 and len(cells) > 1 else None
            )
            if len(row["cells"]) == 1:
                only[int(next(iter(row["cells"])))] += 1
        ordered = sorted(rows.values(), key=lambda r: (r["season"] == 0, r["season"], r["episode"]))
        return {
            "columns": cols,
            "rows": ordered,
            "summary": {
                str(gid): {
                    "files": s["files"],
                    "probed": s["probed"],
                    "labels": dict(s["labels"].most_common()),
                    "audio": sorted(s["audio"]),
                    "subs": sorted(s["subs"]),
                    "only_here": only[gid],
                }
                for gid, s in summary.items()
            },
        }
