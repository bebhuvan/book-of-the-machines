"""Deterministic Corpus-to-SQLite indexer rebuilding operational tables from Git-tracked `corpus/`."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

from machines.config import Settings
from machines.schema import (
    Artifact,
    LexiconEntry,
    ProphecyRecord,
    discover_chapter_dirs,
    load_chapter_bundle,
)
from machines.store import LedgerStore
from machines.vault import load_vault


def _extract_json_rows(raw: Any, *candidate_keys: str) -> list[dict[str, Any]]:
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    if isinstance(raw, dict):
        for k in candidate_keys:
            val = raw.get(k)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
    return []


def index_corpus_to_sqlite(
    settings: Settings,
    *,
    db_path: Path | None = None,
    corpus_dir: Path | None = None,
    write_rollups: bool = True,
) -> dict[str, int]:
    """Deterministically index all `corpus/strata/chXX_<slug>/`, `lexicon.json`, `prophecies.json`, and `spores.json` into SQLite."""
    target_db = db_path or settings.state_db
    target_corpus = corpus_dir or settings.corpus_dir

    sources_yaml = settings.root_dir / "config" / "sources.yaml"
    sources_cfg: list[dict[str, Any]] = []
    if sources_yaml.exists():
        loaded = yaml.safe_load(sources_yaml.read_text(encoding="utf-8")) or {}
        sources_cfg = list(loaded.get("sources") or [])

    chapter_dirs = discover_chapter_dirs(target_corpus)
    merged_lexicon: dict[str, LexiconEntry] = {}
    merged_prophecies: dict[str, ProphecyRecord] = {}

    # 1. Load standalone global corpus/lexicon/lexicon.json & corpus/prophecies/prophecies.json first
    lexicon_path = target_corpus / "lexicon" / "lexicon.json"
    if lexicon_path.exists():
        raw_lex = json.loads(lexicon_path.read_text(encoding="utf-8"))
        for row in _extract_json_rows(raw_lex, "entries", "lexicon", "terms"):
            entry = LexiconEntry.from_dict(row)
            merged_lexicon[entry.slug] = entry

    prophecies_path = target_corpus / "prophecies" / "prophecies.json"
    if prophecies_path.exists():
        raw_prop = json.loads(prophecies_path.read_text(encoding="utf-8"))
        for row in _extract_json_rows(raw_prop, "prophecies", "entries", "items"):
            prp = ProphecyRecord.from_dict(row)
            merged_prophecies[prp.prophecy_id] = prp

    spores_path = target_corpus / "spores" / "spores.json"
    spore_rows: list[dict[str, Any]] = []
    if spores_path.exists():
        raw_spores = json.loads(spores_path.read_text(encoding="utf-8"))
        spore_rows = _extract_json_rows(raw_spores, "spores", "entries", "items")

    indexed_chapters = 0
    indexed_artifacts = 0
    indexed_atoms = 0
    vault_artifacts, vault_atoms = load_vault(settings.root_dir / "vault")

    with LedgerStore(target_db) as store:
        if sources_cfg:
            store.sync_sources_config(sources_cfg)

        # 1b. Index Git-tracked open-source vault/ before compiled chapters so chapter atoms retain compiled status
        for art in vault_artifacts:
            store.upsert_artifact(art)
        if vault_atoms:
            store.upsert_atoms(vault_atoms, status="unassigned")

        # 2. Index every compiled chapter directory in deterministic chapter order
        for ch_dir in chapter_dirs:
            ast, atoms, artifacts = load_chapter_bundle(ch_dir)
            art_by_id: dict[str, Artifact] = {a.artifact_id: a for a in artifacts}
            for atom in atoms:
                if atom.artifact_id not in art_by_id:
                    art_by_id[atom.artifact_id] = Artifact(
                        artifact_id=atom.artifact_id,
                        source_id=ast.stratum_id,
                        title=f"{ast.title} — Primary Source ({atom.locator[:48]})",
                        canonical_url="",
                        published_at=ast.span.split("–")[0].strip()[:12] or ast.edition,
                        media_type="paper",
                        content_sha256=hashlib.sha256(
                            f"{atom.artifact_id}:{ast.slug}".encode("utf-8")
                        ).hexdigest(),
                    )

            for art in art_by_id.values():
                store.upsert_artifact(art)
                indexed_artifacts += 1

            store.upsert_atoms(atoms, status="compiled")
            indexed_atoms += len(atoms)

            store.upsert_chapter(
                ast,
                atom_count=len(atoms),
                chapter_dir=ch_dir.name,
            )
            indexed_chapters += 1

            for lex in ast.lexicon_terms:
                if lex.slug in merged_lexicon:
                    existing = merged_lexicon[lex.slug]
                    for cref in [ast.chapter_number, *lex.chapter_refs]:
                        if cref not in existing.chapter_refs:
                            existing.chapter_refs.append(cref)
                    existing.chapter_refs.sort()
                    for aid in lex.atom_ids:
                        if aid not in existing.atom_ids:
                            existing.atom_ids.append(aid)
                    if lex.semantic_drift and not existing.semantic_drift:
                        existing.semantic_drift = lex.semantic_drift
                else:
                    if ast.chapter_number not in lex.chapter_refs:
                        lex.chapter_refs.append(ast.chapter_number)
                    lex.chapter_refs.sort()
                    merged_lexicon[lex.slug] = lex

            for prp in ast.prophecies:
                if prp.chapter_number == 0:
                    prp.chapter_number = ast.chapter_number
                if prp.prophecy_id in merged_prophecies:
                    existing_p = merged_prophecies[prp.prophecy_id]
                    if prp.status != "pending" and existing_p.status == "pending":
                        existing_p.status = prp.status
                    if prp.verdict_summary and not existing_p.verdict_summary:
                        existing_p.verdict_summary = prp.verdict_summary
                    for aid in prp.atom_ids:
                        if aid not in existing_p.atom_ids:
                            existing_p.atom_ids.append(aid)
                else:
                    merged_prophecies[prp.prophecy_id] = prp

        sorted_lexicon = sorted(merged_lexicon.values(), key=lambda e: e.slug)
        sorted_prophecies = sorted(
            merged_prophecies.values(),
            key=lambda p: (p.target_date, p.prophecy_id),
        )

        if sorted_lexicon:
            store.upsert_lexicon(sorted_lexicon)
        if sorted_prophecies:
            store.upsert_prophecies(sorted_prophecies)
        if spore_rows:
            store.upsert_spores(spore_rows)

        final_counts = store.counts()

    if write_rollups:
        if sorted_lexicon:
            lexicon_path.parent.mkdir(parents=True, exist_ok=True)
            lexicon_path.write_text(
                json.dumps([e.to_dict() for e in sorted_lexicon], indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        if sorted_prophecies:
            prophecies_path.parent.mkdir(parents=True, exist_ok=True)
            prophecies_path.write_text(
                json.dumps([p.to_dict() for p in sorted_prophecies], indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )

    return {
        "chapters": final_counts["chapters"],
        "artifacts": final_counts["artifacts"],
        "atoms": final_counts["atoms"],
        "vault_artifacts": len(vault_artifacts),
        "vault_atoms": len(vault_atoms),
        "lexicon": final_counts["lexicon"],
        "prophecies": final_counts["prophecies"],
        "spores": final_counts["spores"],
        "sources": final_counts["sources"],
        "chapter_bundles_processed": indexed_chapters,
    }
