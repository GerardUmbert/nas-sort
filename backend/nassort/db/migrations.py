"""Migraciones versionadas con `PRAGMA user_version` (spec `persistence`).

Cada BD tiene una lista de pasos; el paso N deja la BD en `user_version = N`. Se aplican en el
arranque, desde el hilo escritor, antes de abrir la API. Una BD de una versión más nueva que este
código no se toca: el arranque se detiene.

Nunca editar un paso publicado: añadir uno nuevo al final.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

Step = Sequence[str]


class FutureSchemaError(RuntimeError):
    pass


LIBRARY: list[Step] = [
    # 1: modelo de datos inicial (PLAN §6.7)
    [
        """CREATE TABLE roots (
            id INTEGER PRIMARY KEY,
            path TEXT NOT NULL UNIQUE,
            kind TEXT NOT NULL CHECK (kind IN ('source', 'dest')),
            dev INTEGER,
            writable INTEGER NOT NULL DEFAULT 0,
            added_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
            author TEXT NOT NULL DEFAULT 'user' CHECK (author IN ('user', 'ai', 'auto'))
        )""",
        """CREATE TABLE scans (
            id INTEGER PRIMARY KEY,
            root_id INTEGER NOT NULL REFERENCES roots(id),
            started_at TEXT NOT NULL,
            finished_at TEXT,
            status TEXT NOT NULL,
            files_seen INTEGER NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE files (
            id INTEGER PRIMARY KEY,
            root_id INTEGER NOT NULL REFERENCES roots(id),
            relpath TEXT NOT NULL,
            size INTEGER NOT NULL,
            mtime_ns INTEGER NOT NULL,
            dev INTEGER,
            ino INTEGER,
            ext TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('video', 'subtitle', 'image', 'other')),
            last_scan_id INTEGER REFERENCES scans(id),
            gone INTEGER NOT NULL DEFAULT 0,
            UNIQUE (root_id, relpath)
        )""",
        "CREATE INDEX files_kind ON files(kind, id)",
        """CREATE TABLE parses (
            file_id INTEGER PRIMARY KEY REFERENCES files(id),
            parser_version INTEGER NOT NULL,
            season INTEGER,
            episode INTEGER,
            episode_end INTEGER,
            absolute INTEGER,
            title_guess TEXT,
            tags_json TEXT,
            confidence REAL
        )""",
        """CREATE TABLE groups (
            id INTEGER PRIMARY KEY,
            label TEXT NOT NULL,
            source_dir TEXT,
            variant_label TEXT,
            status TEXT NOT NULL DEFAULT 'new'
                CHECK (status IN ('new', 'review', 'ok', 'ignored')),
            author TEXT NOT NULL DEFAULT 'auto' CHECK (author IN ('user', 'ai', 'auto'))
        )""",
        """CREATE TABLE group_files (
            group_id INTEGER NOT NULL REFERENCES groups(id),
            file_id INTEGER NOT NULL REFERENCES files(id),
            PRIMARY KEY (group_id, file_id)
        )""",
        """CREATE TABLE identifications (
            group_id INTEGER PRIMARY KEY REFERENCES groups(id),
            provider TEXT NOT NULL CHECK (provider IN ('tmdb', 'tvdb')),
            provider_id TEXT NOT NULL,
            ordering TEXT,
            language TEXT,
            confidence REAL,
            source TEXT NOT NULL CHECK (source IN ('auto', 'jellyfin', 'manual')),
            author TEXT NOT NULL CHECK (author IN ('user', 'ai', 'auto')),
            decided_at TEXT NOT NULL
        )""",
        """CREATE TABLE mappings (
            file_id INTEGER PRIMARY KEY REFERENCES files(id),
            group_id INTEGER NOT NULL REFERENCES groups(id),
            season INTEGER,
            episode INTEGER,
            episode_end INTEGER,
            method TEXT NOT NULL CHECK (method IN ('number', 'absolute', 'title', 'manual')),
            confidence REAL,
            author TEXT NOT NULL CHECK (author IN ('user', 'ai', 'auto'))
        )""",
        """CREATE TABLE proposals (
            id INTEGER PRIMARY KEY,
            kind TEXT NOT NULL,
            target TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            author TEXT NOT NULL CHECK (author IN ('ai', 'auto')),
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'accepted', 'rejected')),
            created_at TEXT NOT NULL,
            decided_at TEXT,
            decided_by TEXT CHECK (decided_by IS NULL OR decided_by = 'user')
        )""",
        "CREATE INDEX proposals_status ON proposals(status, id)",
        """CREATE TABLE plans (
            id INTEGER PRIMARY KEY,
            created_at TEXT NOT NULL,
            layout TEXT NOT NULL CHECK (layout IN ('split', 'versions')),
            hash TEXT NOT NULL,
            status TEXT NOT NULL,
            stats_json TEXT,
            author TEXT NOT NULL CHECK (author IN ('user', 'ai', 'auto'))
        )""",
        """CREATE TABLE plan_ops (
            id INTEGER PRIMARY KEY,
            plan_id INTEGER NOT NULL REFERENCES plans(id),
            seq INTEGER NOT NULL,
            op TEXT NOT NULL,
            src_file_id INTEGER REFERENCES files(id),
            dst_relpath TEXT NOT NULL,
            payload TEXT,
            status TEXT NOT NULL DEFAULT 'planned',
            conflict TEXT,
            UNIQUE (plan_id, seq)
        )""",
        """CREATE TABLE jobs (
            id INTEGER PRIMARY KEY,
            kind TEXT NOT NULL,
            status TEXT NOT NULL
                CHECK (status IN ('queued', 'running', 'done', 'failed', 'cancelled')),
            progress REAL NOT NULL DEFAULT 0,
            message TEXT,
            error TEXT,
            created_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            author TEXT NOT NULL DEFAULT 'user' CHECK (author IN ('user', 'ai', 'auto'))
        )""",
        "CREATE INDEX jobs_status ON jobs(status, id)",
        """CREATE TABLE settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )""",
    ],
    # 2: inventario (add-library-inventory, D-024, D-025)
    [
        """CREATE TABLE roots_v2 (
            id INTEGER PRIMARY KEY,
            path TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('source', 'dest')),
            origin TEXT NOT NULL DEFAULT 'mount' CHECK (origin IN ('mount', 'inventory')),
            dev INTEGER,
            writable INTEGER NOT NULL DEFAULT 0,
            added_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
            author TEXT NOT NULL DEFAULT 'user' CHECK (author IN ('user', 'ai', 'auto')),
            UNIQUE (path, origin)
        )""",
        """INSERT INTO roots_v2 (id, path, kind, dev, writable, added_at, author)
           SELECT id, path, kind, dev, writable, added_at, author FROM roots""",
        "DROP TABLE roots",
        "ALTER TABLE roots_v2 RENAME TO roots",
        "ALTER TABLE files ADD COLUMN parent TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE files ADD COLUMN nlink INTEGER",
        "CREATE INDEX files_parent ON files(root_id, parent, relpath)",
        "ALTER TABLE scans ADD COLUMN origin TEXT NOT NULL DEFAULT 'mount'",
        "ALTER TABLE scans ADD COLUMN warnings_json TEXT",
        """CREATE TABLE dirs (
            root_id INTEGER NOT NULL REFERENCES roots(id),
            relpath TEXT NOT NULL,
            parent TEXT NOT NULL,
            name TEXT NOT NULL,
            file_count INTEGER NOT NULL,
            video_count INTEGER NOT NULL,
            total_bytes INTEGER NOT NULL,
            PRIMARY KEY (root_id, relpath)
        )""",
        "CREATE INDEX dirs_parent ON dirs(root_id, parent, name)",
    ],
    # 3: parseo y agrupación (add-media-parsing, D-026, D-027, D-028)
    [
        "ALTER TABLE parses ADD COLUMN absolute_end INTEGER",
        "ALTER TABLE parses ADD COLUMN year INTEGER",
        "ALTER TABLE parses ADD COLUMN episode_title TEXT",
        "ALTER TABLE parses ADD COLUMN sub_lang TEXT",
        "ALTER TABLE parses ADD COLUMN rule TEXT",
        "ALTER TABLE parses ADD COLUMN media_type TEXT",
        "ALTER TABLE parses ADD COLUMN is_sample INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE groups ADD COLUMN root_id INTEGER REFERENCES roots(id)",
        "ALTER TABLE groups ADD COLUMN series_key TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE groups ADD COLUMN auto_variant TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE groups ADD COLUMN media_type TEXT NOT NULL DEFAULT 'series'",
        "ALTER TABLE groups ADD COLUMN year INTEGER",
        "ALTER TABLE groups ADD COLUMN context_json TEXT",
        "ALTER TABLE groups ADD COLUMN edited INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE groups ADD COLUMN updated_at TEXT",
        """CREATE UNIQUE INDEX groups_natural
           ON groups(root_id, source_dir, series_key, auto_variant, media_type)""",
        "CREATE INDEX groups_list ON groups(series_key, id)",
        "CREATE INDEX groups_status ON groups(status, series_key, id)",
        "ALTER TABLE group_files ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE group_files ADD COLUMN role TEXT NOT NULL DEFAULT 'video'",
        "CREATE UNIQUE INDEX group_files_file ON group_files(file_id)",
    ],
    # 4: identificación y mapeo (add-metadata-identification, D-029..D-033)
    [
        """CREATE TABLE catalog_series (
            provider TEXT NOT NULL,
            provider_id TEXT NOT NULL,
            ordering TEXT NOT NULL,
            media_type TEXT NOT NULL,
            title TEXT NOT NULL,
            original_title TEXT,
            year INTEGER,
            titles_json TEXT,
            fetched_at TEXT NOT NULL,
            PRIMARY KEY (provider, provider_id, ordering)
        )""",
        """CREATE TABLE catalog_episodes (
            provider TEXT NOT NULL,
            provider_id TEXT NOT NULL,
            ordering TEXT NOT NULL,
            season INTEGER NOT NULL,
            episode INTEGER NOT NULL,
            absolute INTEGER,
            titles_json TEXT,
            air_date TEXT,
            PRIMARY KEY (provider, provider_id, ordering, season, episode)
        )""",
        """CREATE INDEX catalog_abs
           ON catalog_episodes(provider, provider_id, ordering, absolute)""",
        """CREATE TABLE jellyfin_items (
            item_id TEXT PRIMARY KEY,
            type TEXT NOT NULL,
            name TEXT,
            original_title TEXT,
            series_id TEXT,
            series_name TEXT,
            path TEXT,
            year INTEGER,
            season INTEGER,
            episode INTEGER,
            episode_end INTEGER,
            tmdb TEXT,
            tvdb TEXT,
            origin TEXT NOT NULL CHECK (origin IN ('import', 'api')),
            imported_at TEXT NOT NULL
        )""",
        "CREATE INDEX jellyfin_type ON jellyfin_items(type, name)",
        "CREATE INDEX jellyfin_series ON jellyfin_items(series_id)",
        "ALTER TABLE identifications ADD COLUMN title TEXT",
        "ALTER TABLE identifications ADD COLUMN year INTEGER",
        "ALTER TABLE identifications ADD COLUMN media_type TEXT NOT NULL DEFAULT 'series'",
        "CREATE INDEX identifications_series ON identifications(provider, provider_id, ordering)",
        "CREATE INDEX mappings_group ON mappings(group_id, season, episode)",
        "CREATE INDEX proposals_target ON proposals(kind, target, status)",
    ],
    # 5: plan de organización (add-organization-plan, D-034..D-036)
    [
        "ALTER TABLE plans ADD COLUMN dest_root_id INTEGER REFERENCES roots(id)",
        "ALTER TABLE plans ADD COLUMN scope_json TEXT",
        "ALTER TABLE plans ADD COLUMN warnings_json TEXT",
        "ALTER TABLE plan_ops ADD COLUMN warning TEXT",
        "CREATE INDEX plan_ops_conflict ON plan_ops(plan_id, conflict, seq)",
    ],
    # 6: salud de enlaces (add-link-execution, D-038)
    [
        """CREATE TABLE link_health (
            run_id INTEGER NOT NULL,
            seq INTEGER NOT NULL,
            dst_path TEXT NOT NULL,
            target TEXT NOT NULL,
            state TEXT NOT NULL
                CHECK (state IN ('ok', 'broken', 'changed', 'missing', 'repaired')),
            candidate_file_id INTEGER REFERENCES files(id),
            candidate_path TEXT,
            checked_at TEXT NOT NULL,
            PRIMARY KEY (run_id, seq)
        )""",
        "CREATE INDEX link_health_state ON link_health(state, run_id, seq)",
        "CREATE INDEX files_size ON files(size)",
        "CREATE INDEX files_ino ON files(ino)",
    ],
    # 7: calidad de vídeo (add-version-merging, D-040..D-042)
    [
        """CREATE TABLE media_info (
            file_id INTEGER PRIMARY KEY REFERENCES files(id),
            size INTEGER NOT NULL,
            mtime_ns INTEGER NOT NULL,
            width INTEGER,
            height INTEGER,
            vcodec TEXT,
            duration REAL,
            bitrate INTEGER,
            audio_json TEXT,
            subs_json TEXT,
            error TEXT,
            probed_at TEXT NOT NULL
        )""",
    ],
    # 8: un agente por MCP puede decidir propuestas (add-mcp-actions, D-046)
    [
        """CREATE TABLE proposals_new (
            id INTEGER PRIMARY KEY,
            kind TEXT NOT NULL,
            target TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            author TEXT NOT NULL CHECK (author IN ('ai', 'auto')),
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'accepted', 'rejected')),
            created_at TEXT NOT NULL,
            decided_at TEXT,
            decided_by TEXT CHECK (decided_by IS NULL OR decided_by IN ('user', 'ai'))
        )""",
        "INSERT INTO proposals_new SELECT * FROM proposals",
        "DROP TABLE proposals",
        "ALTER TABLE proposals_new RENAME TO proposals",
        "CREATE INDEX proposals_status ON proposals(status, id)",
        "CREATE INDEX proposals_target ON proposals(kind, target, status)",
    ],
    # 9: reorganizar los originales (add-source-reorganization, D-047..D-049)
    [
        """CREATE TABLE reorg_plans (
            id INTEGER PRIMARY KEY,
            created_at TEXT NOT NULL,
            root_id INTEGER NOT NULL REFERENCES roots(id),
            subdir TEXT NOT NULL,
            prefix TEXT,
            remove_empty INTEGER NOT NULL DEFAULT 1,
            hash TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('ready', 'blocked', 'applied')),
            stats_json TEXT NOT NULL,
            warnings_json TEXT NOT NULL DEFAULT '[]',
            author TEXT NOT NULL CHECK (author IN ('user', 'ai', 'auto'))
        )""",
        """CREATE TABLE reorg_ops (
            plan_id INTEGER NOT NULL REFERENCES reorg_plans(id),
            seq INTEGER NOT NULL,
            op TEXT NOT NULL CHECK (op IN ('mkdir', 'rename', 'relink', 'rmdir')),
            file_id INTEGER REFERENCES files(id),
            src TEXT,
            dst TEXT NOT NULL,
            size INTEGER,
            mtime_ns INTEGER,
            ino INTEGER,
            link_run_id INTEGER,
            link_seq INTEGER,
            conflict TEXT,
            PRIMARY KEY (plan_id, seq)
        )""",
        "CREATE INDEX reorg_ops_conflict ON reorg_ops(plan_id, conflict)",
    ],
    # 10: datos de clasificación por obra (add-destination-libraries, D-060, D-061)
    [
        """CREATE TABLE work_info (
            provider TEXT NOT NULL,
            provider_id TEXT NOT NULL,
            media_type TEXT NOT NULL,
            genres_json TEXT NOT NULL DEFAULT '[]',
            original_language TEXT,
            anime INTEGER NOT NULL DEFAULT 0,
            ratings_json TEXT NOT NULL DEFAULT '{}',
            fetched_at TEXT NOT NULL,
            PRIMARY KEY (provider, provider_id, media_type)
        )""",
    ],
]

JOURNAL: list[Step] = [
    [
        """CREATE TABLE runs (
            id INTEGER PRIMARY KEY,
            plan_id INTEGER,
            plan_hash TEXT,
            mode TEXT NOT NULL CHECK (mode IN ('apply', 'undo')),
            started_at TEXT NOT NULL,
            finished_at TEXT,
            status TEXT NOT NULL,
            author TEXT NOT NULL DEFAULT 'user' CHECK (author IN ('user', 'ai', 'auto'))
        )""",
        """CREATE TABLE ops (
            id INTEGER PRIMARY KEY,
            run_id INTEGER NOT NULL REFERENCES runs(id),
            seq INTEGER NOT NULL,
            op TEXT NOT NULL,
            src_path TEXT,
            dst_path TEXT NOT NULL,
            link_target TEXT,
            size INTEGER,
            mtime_ns INTEGER,
            content_hash TEXT,
            state TEXT NOT NULL
                CHECK (state IN ('pending', 'done', 'failed', 'undone', 'skipped')),
            error TEXT,
            ts TEXT NOT NULL,
            UNIQUE (run_id, seq)
        )""",
    ],
    # 2: ejecución (add-link-execution, D-037..D-039)
    [
        "ALTER TABLE runs ADD COLUMN source_run_id INTEGER REFERENCES runs(id)",
        "ALTER TABLE runs ADD COLUMN dest_root TEXT",
        "ALTER TABLE runs ADD COLUMN note TEXT",
        "CREATE INDEX ops_state ON ops(state, run_id, seq)",
        "CREATE INDEX ops_dst ON ops(dst_path)",
        "CREATE INDEX runs_plan ON runs(plan_id, id)",
    ],
    # 3: reorganizar los originales (add-source-reorganization, D-048, D-049)
    [
        "ALTER TABLE runs ADD COLUMN kind TEXT NOT NULL DEFAULT 'links'",
        "CREATE INDEX ops_src ON ops(src_path)",
    ],
]

CACHE: list[Step] = [
    [
        """CREATE TABLE http_cache (
            key TEXT PRIMARY KEY,
            provider TEXT NOT NULL,
            url TEXT NOT NULL,
            status INTEGER NOT NULL,
            etag TEXT,
            body BLOB,
            fetched_at TEXT NOT NULL,
            expires_at TEXT
        )""",
        """CREATE TABLE images (
            key TEXT PRIMARY KEY,
            mime TEXT NOT NULL,
            bytes BLOB NOT NULL,
            fetched_at TEXT NOT NULL
        )""",
    ],
]


def current_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def migrate(conn: sqlite3.Connection, steps: Sequence[Step], *, name: str) -> int:
    """Lleva la BD a la última versión. Devuelve la versión final."""
    version = current_version(conn)
    target = len(steps)
    if version > target:
        raise FutureSchemaError(
            f"{name} está en la versión {version} y este nas-sort solo conoce hasta la {target}. "
            "Actualiza la imagen o restaura una copia; la BD no se ha modificado."
        )
    # Procedimiento de SQLite para cambios de esquema: claves foráneas desactivadas durante el
    # paso (solo tiene efecto fuera de una transacción) y `foreign_key_check` antes de confirmar.
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        for number in range(version + 1, target + 1):
            conn.execute("BEGIN IMMEDIATE")
            try:
                for statement in steps[number - 1]:
                    conn.execute(statement)
                broken = conn.execute("PRAGMA foreign_key_check").fetchall()
                if broken:
                    raise RuntimeError(f"La migración {number} de {name} rompe claves foráneas")
                conn.execute(f"PRAGMA user_version = {number}")
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")
    return target
