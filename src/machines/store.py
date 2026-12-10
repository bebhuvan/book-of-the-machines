"""SQLite operational ledger for cursors, artifact deduplication, atoms, and prophecies."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from machines.schema import Artifact, Atom


SCHEMA_SQL = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    uri TEXT NOT NULL,
    trust_tier TEXT NOT NULL,
    poll_interval_hours INTEGER NOT NULL DEFAULT 12,
    cursor_state TEXT,
    last_polled_at TEXT
);

CREATE TABLE IF NOT EXISTS artifacts (
    artifact_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    title TEXT NOT NULL,
    canonical_url TEXT NOT NULL,
    published_at TEXT NOT NULL,
    ingested_at TEXT NOT NULL,
    media_type TEXT NOT NULL,
    content_sha256 TEXT NOT NULL UNIQUE,
    authors_json TEXT NOT NULL,
    archive_uri TEXT
);

CREATE TABLE IF NOT EXISTS atoms (
    atom_id TEXT PRIMARY KEY,
    artifact_id TEXT NOT NULL REFERENCES artifacts(artifact_id),
    atom_type TEXT NOT NULL,
    locator TEXT NOT NULL,
    verbatim_excerpt TEXT NOT NULL,
    summary TEXT NOT NULL,
    entities_json TEXT NOT NULL,
    role_affinity TEXT NOT NULL DEFAULT 'spine',
    target_date TEXT,
    falsifiable_condition TEXT,
    status TEXT NOT NULL DEFAULT 'unassigned',
    created_at TEXT NOT NULL
);
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class LedgerStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA_SQL)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "LedgerStore":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def sync_sources_config(self, sources_list: list[dict[str, Any]]) -> int:
        count = 0
        with self._conn:
            for s in sources_list:
                self._conn.execute(
                    """
                    INSERT INTO sources (source_id, kind, uri, trust_tier, poll_interval_hours)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(source_id) DO UPDATE SET
                        kind=excluded.kind,
                        uri=excluded.uri,
                        trust_tier=excluded.trust_tier,
                        poll_interval_hours=excluded.poll_interval_hours
                    """,
                    (
                        s["id"],
                        s["kind"],
                        s["uri"],
                        s.get("trust_tier", "standard"),
                        int(s.get("poll_interval_hours", 12)),
                    ),
                )
                count += 1
        return count

    def update_cursor(self, source_id: str, cursor_state: str) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE sources SET cursor_state = ?, last_polled_at = ? WHERE source_id = ?",
                (cursor_state, utc_now_iso(), source_id),
            )

    def upsert_artifact(self, art: Artifact) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO artifacts (
                    artifact_id, source_id, title, canonical_url, published_at,
                    ingested_at, media_type, content_sha256, authors_json, archive_uri
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(artifact_id) DO NOTHING
                """,
                (
                    art.artifact_id,
                    art.source_id,
                    art.title,
                    art.canonical_url,
                    art.published_at,
                    utc_now_iso(),
                    art.media_type,
                    art.content_sha256,
                    json.dumps(art.authors),
                    art.archive_uri,
                ),
            )

    def upsert_atoms(self, atoms: list[Atom]) -> int:
        now = utc_now_iso()
        with self._conn:
            for a in atoms:
                self._conn.execute(
                    """
                    INSERT INTO atoms (
                        atom_id, artifact_id, atom_type, locator, verbatim_excerpt,
                        summary, entities_json, role_affinity, target_date,
                        falsifiable_condition, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(atom_id) DO UPDATE SET
                        summary=excluded.summary,
                        role_affinity=excluded.role_affinity
                    """,
                    (
                        a.atom_id,
                        a.artifact_id,
                        a.atom_type,
                        a.locator,
                        a.verbatim_excerpt,
                        a.summary,
                        json.dumps(a.entities),
                        a.role_affinity,
                        a.target_date,
                        a.falsifiable_condition,
                        now,
                    ),
                )
        return len(atoms)

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for tbl in ("sources", "artifacts", "atoms"):
            row = self._conn.execute(f"SELECT COUNT(*) AS n FROM {tbl}").fetchone()
            out[tbl] = int(row["n"]) if row else 0
        prop = self._conn.execute(
            "SELECT COUNT(*) AS n FROM atoms WHERE atom_type = 'prediction'"
        ).fetchone()
        out["prophecies"] = int(prop["n"]) if prop else 0
        return out
