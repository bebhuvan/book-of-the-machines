"""SQLite operational ledger for cursors, artifact deduplication, atoms, chapters, lexicon, prophecies, and spores."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from machines.schema import Artifact, Atom, ChapterAST, LexiconEntry, ProphecyRecord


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

CREATE TABLE IF NOT EXISTS chapters (
    chapter_number INTEGER PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    stratum_id TEXT NOT NULL,
    stratum_roman TEXT NOT NULL,
    stratum_title TEXT NOT NULL,
    span TEXT NOT NULL,
    title TEXT NOT NULL,
    subtitle TEXT NOT NULL,
    edition TEXT NOT NULL,
    section_count INTEGER NOT NULL DEFAULT 0,
    block_count INTEGER NOT NULL DEFAULT 0,
    atom_count INTEGER NOT NULL DEFAULT 0,
    fossil_count INTEGER NOT NULL DEFAULT 0,
    chapter_dir TEXT NOT NULL,
    ast_json TEXT NOT NULL,
    compiled_at TEXT NOT NULL,
    indexed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS prophecies (
    prophecy_id TEXT PRIMARY KEY,
    speaker TEXT NOT NULL,
    stated_at TEXT NOT NULL,
    target_date TEXT NOT NULL,
    claim TEXT NOT NULL,
    falsifiable_condition TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    verdict_summary TEXT NOT NULL DEFAULT '',
    chapter_number INTEGER NOT NULL DEFAULT 0,
    atom_ids_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lexicon (
    slug TEXT PRIMARY KEY,
    term TEXT NOT NULL,
    category TEXT NOT NULL,
    primer_title TEXT NOT NULL,
    primer_summary TEXT NOT NULL,
    coined_at TEXT NOT NULL DEFAULT '',
    coined_by TEXT NOT NULL DEFAULT '',
    semantic_drift TEXT NOT NULL DEFAULT '',
    chapter_refs_json TEXT NOT NULL DEFAULT '[]',
    atom_ids_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS spores (
    spore_id TEXT PRIMARY KEY,
    slug TEXT NOT NULL,
    title TEXT NOT NULL,
    stratum_id TEXT NOT NULL DEFAULT 'stratum_3_canopy',
    target_chapter INTEGER,
    summary TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'incubating',
    newsworthiness_score REAL NOT NULL DEFAULT 0.0,
    atom_ids_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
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

    def get_sources(self) -> list[dict[str, Any]]:
        rows = self._conn.execute("SELECT * FROM sources ORDER BY source_id").fetchall()
        return [dict(r) for r in rows]

    def get_cursor(self, source_id: str) -> str | None:
        row = self._conn.execute(
            "SELECT cursor_state FROM sources WHERE source_id = ?",
            (source_id,),
        ).fetchone()
        return str(row["cursor_state"]) if (row and row["cursor_state"] is not None) else None

    def update_cursor(self, source_id: str, cursor_state: str) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE sources SET cursor_state = ?, last_polled_at = ? WHERE source_id = ?",
                (cursor_state, utc_now_iso(), source_id),
            )

    def get_known_sha256(self) -> set[str]:
        rows = self._conn.execute("SELECT content_sha256 FROM artifacts").fetchall()
        return {str(r["content_sha256"]) for r in rows}

    def upsert_artifact(self, art: Artifact) -> str:
        """Insert or update an Artifact, returning the canonical artifact_id in SQLite."""
        with self._conn:
            existing = self._conn.execute(
                "SELECT artifact_id FROM artifacts WHERE content_sha256 = ? AND artifact_id != ?",
                (art.content_sha256, art.artifact_id),
            ).fetchone()
            sha_to_store = art.content_sha256
            if existing is not None:
                # Preserve distinct artifact_id referenced by chapter bundles while keeping content_sha256 unique
                sha_to_store = f"{art.content_sha256[:52]}:{art.artifact_id}"

            self._conn.execute(
                """
                INSERT INTO artifacts (
                    artifact_id, source_id, title, canonical_url, published_at,
                    ingested_at, media_type, content_sha256, authors_json, archive_uri
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(artifact_id) DO UPDATE SET
                    title=excluded.title,
                    canonical_url=CASE WHEN excluded.canonical_url != '' THEN excluded.canonical_url ELSE artifacts.canonical_url END,
                    published_at=CASE WHEN excluded.published_at != '' THEN excluded.published_at ELSE artifacts.published_at END,
                    authors_json=excluded.authors_json,
                    archive_uri=COALESCE(excluded.archive_uri, artifacts.archive_uri)
                """,
                (
                    art.artifact_id,
                    art.source_id,
                    art.title,
                    art.canonical_url,
                    art.published_at,
                    utc_now_iso(),
                    art.media_type,
                    sha_to_store,
                    json.dumps(art.authors),
                    art.archive_uri,
                ),
            )
        return art.artifact_id

    def upsert_atoms(self, atoms: list[Atom], *, status: str | None = None) -> int:
        now = utc_now_iso()
        row_status = status or "unassigned"
        with self._conn:
            for a in atoms:
                if status is not None:
                    self._conn.execute(
                        """
                        INSERT INTO atoms (
                            atom_id, artifact_id, atom_type, locator, verbatim_excerpt,
                            summary, entities_json, role_affinity, target_date,
                            falsifiable_condition, status, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(atom_id) DO UPDATE SET
                            locator=excluded.locator,
                            verbatim_excerpt=excluded.verbatim_excerpt,
                            summary=excluded.summary,
                            entities_json=excluded.entities_json,
                            role_affinity=excluded.role_affinity,
                            target_date=COALESCE(excluded.target_date, atoms.target_date),
                            falsifiable_condition=COALESCE(excluded.falsifiable_condition, atoms.falsifiable_condition),
                            status=excluded.status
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
                            row_status,
                            now,
                        ),
                    )
                else:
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

    def get_unassigned_atoms(self, limit: int = 200) -> list[Atom]:
        rows = self._conn.execute(
            "SELECT * FROM atoms WHERE status = 'unassigned' ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            Atom(
                atom_id=str(r["atom_id"]),
                artifact_id=str(r["artifact_id"]),
                atom_type=str(r["atom_type"]),
                locator=str(r["locator"]),
                verbatim_excerpt=str(r["verbatim_excerpt"]),
                summary=str(r["summary"]),
                entities=list(json.loads(r["entities_json"] or "[]")),
                role_affinity=str(r["role_affinity"]),
                target_date=r["target_date"],
                falsifiable_condition=r["falsifiable_condition"],
            )
            for r in rows
        ]

    def mark_atoms_status(self, atom_ids: list[str], status: str = "compiled") -> int:
        if not atom_ids:
            return 0
        placeholders = ",".join("?" for _ in atom_ids)
        with self._conn:
            cur = self._conn.execute(
                f"UPDATE atoms SET status = ? WHERE atom_id IN ({placeholders})",
                [status, *atom_ids],
            )
            return int(cur.rowcount or 0)

    def upsert_chapter(
        self,
        ast: ChapterAST,
        *,
        atom_count: int = 0,
        chapter_dir: str = "",
    ) -> None:
        now = utc_now_iso()
        blocks = ast.all_blocks
        fossil_count = sum(len(b.fossils) for b in blocks)
        effective_atom_count = atom_count or len(ast.all_referenced_atom_ids)
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO chapters (
                    chapter_number, slug, stratum_id, stratum_roman, stratum_title,
                    span, title, subtitle, edition, section_count, block_count,
                    atom_count, fossil_count, chapter_dir, ast_json, compiled_at, indexed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(chapter_number) DO UPDATE SET
                    slug=excluded.slug,
                    stratum_id=excluded.stratum_id,
                    stratum_roman=excluded.stratum_roman,
                    stratum_title=excluded.stratum_title,
                    span=excluded.span,
                    title=excluded.title,
                    subtitle=excluded.subtitle,
                    edition=excluded.edition,
                    section_count=excluded.section_count,
                    block_count=excluded.block_count,
                    atom_count=excluded.atom_count,
                    fossil_count=excluded.fossil_count,
                    chapter_dir=excluded.chapter_dir,
                    ast_json=excluded.ast_json,
                    compiled_at=excluded.compiled_at,
                    indexed_at=excluded.indexed_at
                """,
                (
                    ast.chapter_number,
                    ast.slug,
                    ast.stratum_id,
                    ast.stratum_roman,
                    ast.stratum_title,
                    ast.span,
                    ast.title,
                    ast.subtitle,
                    ast.edition,
                    len(ast.sections),
                    len(blocks),
                    effective_atom_count,
                    fossil_count,
                    chapter_dir or ast.chapter_dir_name,
                    json.dumps(ast.to_dict(), ensure_ascii=False),
                    ast.compiled_at or now,
                    now,
                ),
            )

    def get_chapters(self) -> list[ChapterAST]:
        rows = self._conn.execute(
            "SELECT ast_json FROM chapters ORDER BY chapter_number ASC"
        ).fetchall()
        return [ChapterAST.from_dict(json.loads(r["ast_json"])) for r in rows]

    def upsert_prophecies(self, prophecies: list[ProphecyRecord]) -> int:
        now = utc_now_iso()
        with self._conn:
            for p in prophecies:
                self._conn.execute(
                    """
                    INSERT INTO prophecies (
                        prophecy_id, speaker, stated_at, target_date, claim,
                        falsifiable_condition, status, verdict_summary,
                        chapter_number, atom_ids_json, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(prophecy_id) DO UPDATE SET
                        speaker=excluded.speaker,
                        stated_at=excluded.stated_at,
                        target_date=excluded.target_date,
                        claim=excluded.claim,
                        falsifiable_condition=excluded.falsifiable_condition,
                        status=excluded.status,
                        verdict_summary=CASE
                            WHEN excluded.verdict_summary != '' THEN excluded.verdict_summary
                            ELSE prophecies.verdict_summary
                        END,
                        chapter_number=CASE
                            WHEN excluded.chapter_number != 0 THEN excluded.chapter_number
                            ELSE prophecies.chapter_number
                        END,
                        atom_ids_json=excluded.atom_ids_json,
                        updated_at=excluded.updated_at
                    """,
                    (
                        p.prophecy_id,
                        p.speaker,
                        p.stated_at,
                        p.target_date,
                        p.claim,
                        p.falsifiable_condition,
                        p.status,
                        p.verdict_summary,
                        p.chapter_number,
                        json.dumps(p.atom_ids),
                        now,
                    ),
                )
        return len(prophecies)

    def get_prophecies(self, status: str | None = None) -> list[ProphecyRecord]:
        if status:
            rows = self._conn.execute(
                "SELECT * FROM prophecies WHERE status = ? ORDER BY target_date ASC, prophecy_id ASC",
                (status,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM prophecies ORDER BY target_date ASC, prophecy_id ASC"
            ).fetchall()
        return [
            ProphecyRecord(
                prophecy_id=str(r["prophecy_id"]),
                speaker=str(r["speaker"]),
                stated_at=str(r["stated_at"]),
                target_date=str(r["target_date"]),
                claim=str(r["claim"]),
                falsifiable_condition=str(r["falsifiable_condition"]),
                status=str(r["status"]),
                verdict_summary=str(r["verdict_summary"]),
                chapter_number=int(r["chapter_number"]),
                atom_ids=list(json.loads(r["atom_ids_json"] or "[]")),
            )
            for r in rows
        ]

    def upsert_lexicon(self, entries: list[LexiconEntry]) -> int:
        now = utc_now_iso()
        with self._conn:
            for e in entries:
                existing = self._conn.execute(
                    "SELECT chapter_refs_json, atom_ids_json, semantic_drift FROM lexicon WHERE slug = ?",
                    (e.slug,),
                ).fetchone()
                ch_refs = list(e.chapter_refs)
                a_ids = list(e.atom_ids)
                drift = e.semantic_drift
                if existing is not None:
                    for c in json.loads(existing["chapter_refs_json"] or "[]"):
                        if int(c) not in ch_refs:
                            ch_refs.append(int(c))
                    for aid in json.loads(existing["atom_ids_json"] or "[]"):
                        if str(aid) not in a_ids:
                            a_ids.append(str(aid))
                    if not drift and existing["semantic_drift"]:
                        drift = str(existing["semantic_drift"])
                ch_refs.sort()

                self._conn.execute(
                    """
                    INSERT INTO lexicon (
                        slug, term, category, primer_title, primer_summary,
                        coined_at, coined_by, semantic_drift,
                        chapter_refs_json, atom_ids_json, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(slug) DO UPDATE SET
                        term=excluded.term,
                        category=excluded.category,
                        primer_title=excluded.primer_title,
                        primer_summary=excluded.primer_summary,
                        coined_at=CASE WHEN excluded.coined_at != '' THEN excluded.coined_at ELSE lexicon.coined_at END,
                        coined_by=CASE WHEN excluded.coined_by != '' THEN excluded.coined_by ELSE lexicon.coined_by END,
                        semantic_drift=excluded.semantic_drift,
                        chapter_refs_json=excluded.chapter_refs_json,
                        atom_ids_json=excluded.atom_ids_json,
                        updated_at=excluded.updated_at
                    """,
                    (
                        e.slug,
                        e.term,
                        e.category,
                        e.primer_title,
                        e.primer_summary,
                        e.coined_at,
                        e.coined_by,
                        drift,
                        json.dumps(ch_refs),
                        json.dumps(a_ids),
                        now,
                    ),
                )
        return len(entries)

    def get_lexicon(self) -> list[LexiconEntry]:
        rows = self._conn.execute("SELECT * FROM lexicon ORDER BY slug ASC").fetchall()
        return [
            LexiconEntry(
                term=str(r["term"]),
                slug=str(r["slug"]),
                category=str(r["category"]),
                primer_title=str(r["primer_title"]),
                primer_summary=str(r["primer_summary"]),
                coined_at=str(r["coined_at"]),
                coined_by=str(r["coined_by"]),
                semantic_drift=str(r["semantic_drift"]),
                chapter_refs=[int(x) for x in json.loads(r["chapter_refs_json"] or "[]")],
                atom_ids=list(json.loads(r["atom_ids_json"] or "[]")),
            )
            for r in rows
        ]

    def upsert_spores(self, spores: list[dict[str, Any]]) -> int:
        now = utc_now_iso()
        with self._conn:
            for sp in spores:
                self._conn.execute(
                    """
                    INSERT INTO spores (
                        spore_id, slug, title, stratum_id, target_chapter,
                        summary, status, newsworthiness_score, atom_ids_json,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(spore_id) DO UPDATE SET
                        slug=excluded.slug,
                        title=excluded.title,
                        stratum_id=excluded.stratum_id,
                        target_chapter=excluded.target_chapter,
                        summary=excluded.summary,
                        status=excluded.status,
                        newsworthiness_score=excluded.newsworthiness_score,
                        atom_ids_json=excluded.atom_ids_json,
                        updated_at=excluded.updated_at
                    """,
                    (
                        str(sp["spore_id"]),
                        str(sp.get("slug") or sp["spore_id"]),
                        str(sp["title"]),
                        str(sp.get("stratum_id") or "stratum_3_canopy"),
                        int(sp["target_chapter"]) if sp.get("target_chapter") is not None else None,
                        str(sp.get("summary") or ""),
                        str(sp.get("status") or "incubating"),
                        float(sp.get("newsworthiness_score") or 0.0),
                        json.dumps(list(sp.get("atom_ids") or [])),
                        str(sp.get("created_at") or now),
                        now,
                    ),
                )
        return len(spores)

    def get_spores(self, status: str | None = None) -> list[dict[str, Any]]:
        if status:
            rows = self._conn.execute(
                "SELECT * FROM spores WHERE status = ? ORDER BY newsworthiness_score DESC, updated_at DESC",
                (status,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM spores ORDER BY newsworthiness_score DESC, updated_at DESC"
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            d["atom_ids"] = list(json.loads(d.pop("atom_ids_json", "[]") or "[]"))
            out.append(d)
        return out

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for tbl in ("sources", "artifacts", "atoms", "chapters", "lexicon", "spores"):
            row = self._conn.execute(f"SELECT COUNT(*) AS n FROM {tbl}").fetchone()
            out[tbl] = int(row["n"]) if row else 0
        prop_tbl = self._conn.execute("SELECT COUNT(*) AS n FROM prophecies").fetchone()
        prop_tbl_n = int(prop_tbl["n"]) if prop_tbl else 0
        if prop_tbl_n > 0:
            out["prophecies"] = prop_tbl_n
        else:
            prop_atm = self._conn.execute(
                "SELECT COUNT(*) AS n FROM atoms WHERE atom_type = 'prediction'"
            ).fetchone()
            out["prophecies"] = int(prop_atm["n"]) if prop_atm else 0
        return out
