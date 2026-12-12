"""Lifecycle operations (`forage`, `synthesize`, and `molt`) for The Book of the Machines."""

from __future__ import annotations

from contextlib import ExitStack
import json
import re
from typing import Any
from urllib.parse import parse_qs, urlparse

import yaml

from machines.clients.ember import EmberClient
from machines.clients.subq import SubQClient
from machines.config import Settings, assert_disk_headroom
from machines.ingest.arxiv import ingest_arxiv_papers
from machines.ingest.bulk_sources import (
    ingest_federal_register,
    ingest_openalex_works,
    ingest_substack_archive,
    ingest_worldbank_reports,
)
from machines.ingest.podcast_audio import ingest_podcast_audio
from machines.ingest.web_archival import ingest_web_or_feed_source, parse_rss_or_atom_feed
from machines.pipeline.chapter_compiler import ChapterCompiler
from machines.pipeline.editorial import best_matching_atom_ids
from machines.pipeline.indexer import index_corpus_to_sqlite
from machines.schema import (
    Atom,
    ChapterAST,
    CrossStratumLink,
    FossilLayer,
    ProphecyRecord,
    discover_chapter_dirs,
    load_chapter_bundle,
    make_short_id,
    save_chapter_bundle,
)
from machines.store import LedgerStore, utc_now_iso
from machines.vault import append_to_vault

VALID_LINK_RELATIONS = {
    "echoes",
    "overturns",
    "fulfills_prophecy",
    "falsifies_prophecy",
    "jevons_rebound",
    "lineage",
}

VALID_PROPHECY_STATUSES = {
    "pending",
    "vindicated",
    "partially_vindicated",
    "falsified",
    "molted",
}


def _coerce_chapter_int(val: Any) -> int:
    if isinstance(val, int):
        return val
    m = re.search(r"\d+", str(val or ""))
    return int(m.group(0)) if m else 0


def _parse_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object cleanly even if wrapped in markdown fences."""
    s = (raw_text or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.IGNORECASE)
        s = re.sub(r"\s*```$", "", s)
    try:
        obj = json.loads(s)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", s, flags=re.DOTALL)
        if match:
            obj = json.loads(match.group(0))
            if isinstance(obj, dict):
                return obj
    raise ValueError(f"Expected JSON object from synthesis model, got: {raw_text[:240]}")


def _extract_arxiv_query(uri: str) -> str:
    parsed = urlparse(uri)
    qs = parse_qs(parsed.query)
    if "search_query" in qs and qs["search_query"]:
        return qs["search_query"][0]
    return "cat:cs.AI OR cat:cs.CL OR cat:cs.LG"


def run_forage(
    settings: Settings,
    *,
    source_ids: list[str] | None = None,
    max_items_per_source: int = 5,
    download_media: bool = False,
    max_workers: int = 6,
    ember: EmberClient | None = None,
    subq: SubQClient | None = None,
) -> dict[str, Any]:
    """Poll configured primary sources + `inbox/`, deduplicate by `content_sha256`, mine Atoms, and advance cursors."""
    assert_disk_headroom(settings.min_free_disk_gb, settings.root_dir)

    sources_yaml = settings.root_dir / "config" / "sources.yaml"
    if sources_yaml.exists():
        sources_cfg = list(
            (yaml.safe_load(sources_yaml.read_text(encoding="utf-8")) or {}).get("sources") or []
        )
    else:
        sources_cfg = [
            {
                "id": "founder_inbox",
                "kind": "local_inbox",
                "uri": "inbox/",
                "poll_interval_hours": 1,
                "trust_tier": "curated_high_signal",
            }
        ]

    filter_set = set(source_ids) if source_ids else None
    selected_sources = [
        s for s in sources_cfg if filter_set is None or str(s.get("id")) in filter_set
    ]

    per_source: dict[str, dict[str, int]] = {}
    errors: list[dict[str, str]] = []
    total_artifacts = 0
    total_atoms = 0
    vault_artifacts_written = 0
    vault_atoms_written = 0
    vault_dir = settings.root_dir / "vault"

    with ExitStack() as stack:
        store = stack.enter_context(LedgerStore(settings.state_db))
        store.sync_sources_config(sources_cfg)
        seen_hashes = store.get_known_sha256()

        active_ember = ember
        if active_ember is None and settings.meta_api_key:
            active_ember = stack.enter_context(
                EmberClient(settings.meta_api_key, settings.meta_base_url, settings.meta_model)
            )
        active_subq = subq
        if active_subq is None and settings.subq_api_key:
            active_subq = stack.enter_context(
                SubQClient(
                    settings.subq_api_key,
                    settings.subq_base_url,
                    settings.subq_snap_model,
                    settings.subq_savant_model,
                )
            )

        for src in selected_sources:
            sid = str(src["id"])
            kind = str(src["kind"])
            cursor = store.get_cursor(sid)
            try:
                if kind == "arxiv_api":
                    query = _extract_arxiv_query(str(src.get("uri") or ""))
                    arts, atoms = ingest_arxiv_papers(
                        active_ember,
                        search_query=query,
                        max_results=max_items_per_source,
                        download_pdf=download_media,
                        scratch_dir=settings.scratch_dir,
                        source_id=sid,
                        seen_sha256=seen_hashes,
                        min_free_gb=settings.min_free_disk_gb,
                    )
                    new_cursor = arts[0].published_at if arts else cursor
                elif kind == "podcast_rss" and download_media and active_ember is not None:
                    import httpx
                    from machines.ingest.arxiv import USER_AGENT

                    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=35.0, follow_redirects=True) as http:
                        rss_resp = http.get(str(src["uri"]))
                        rss_resp.raise_for_status()
                    rss_items = parse_rss_or_atom_feed(rss_resp.text, source_id=sid)
                    arts = []
                    atoms = []
                    new_cursor = cursor
                    for item in rss_items[:max_items_per_source]:
                        ckey = str(item.get("cursor_key") or "")
                        if cursor and ckey and ckey <= cursor:
                            continue
                        enc_url = item.get("enclosure_url")
                        item_art = item["artifact"]
                        if enc_url:
                            p_art, p_atoms = ingest_podcast_audio(
                                active_ember,
                                audio_url=str(enc_url),
                                title=item_art.title,
                                source_id=sid,
                                canonical_url=item_art.canonical_url,
                                published_at=item_art.published_at,
                                authors=item_art.authors,
                                scratch_dir=settings.scratch_dir,
                                min_free_gb=settings.min_free_disk_gb,
                            )
                            if p_art.content_sha256 not in seen_hashes:
                                seen_hashes.add(p_art.content_sha256)
                                arts.append(p_art)
                                atoms.extend(p_atoms)
                        if ckey and (new_cursor is None or ckey > new_cursor):
                            new_cursor = ckey
                elif kind == "substack_archive":
                    arts, atoms, new_cursor = ingest_substack_archive(
                        src,
                        ember=active_ember,
                        subq=active_subq,
                        scratch_dir=settings.scratch_dir,
                        cursor_state=cursor,
                        seen_sha256=seen_hashes,
                        max_items=max_items_per_source,
                        max_workers=max_workers,
                        min_free_gb=settings.min_free_disk_gb,
                    )
                elif kind == "openalex_api":
                    arts, atoms, new_cursor = ingest_openalex_works(
                        src,
                        ember=active_ember,
                        subq=active_subq,
                        cursor_state=cursor,
                        seen_sha256=seen_hashes,
                        max_items=max_items_per_source,
                        max_workers=max_workers,
                        min_free_gb=settings.min_free_disk_gb,
                    )
                elif kind == "worldbank_api":
                    arts, atoms, new_cursor = ingest_worldbank_reports(
                        src,
                        ember=active_ember,
                        subq=active_subq,
                        cursor_state=cursor,
                        seen_sha256=seen_hashes,
                        max_items=max_items_per_source,
                        max_workers=max_workers,
                        min_free_gb=settings.min_free_disk_gb,
                    )
                elif kind == "federal_register_api":
                    arts, atoms, new_cursor = ingest_federal_register(
                        src,
                        ember=active_ember,
                        subq=active_subq,
                        cursor_state=cursor,
                        seen_sha256=seen_hashes,
                        max_items=max_items_per_source,
                        max_workers=max_workers,
                        min_free_gb=settings.min_free_disk_gb,
                    )
                else:
                    arts, atoms, new_cursor = ingest_web_or_feed_source(
                        src,
                        ember=active_ember,
                        scratch_dir=settings.scratch_dir,
                        inbox_dir=settings.inbox_dir,
                        cursor_state=cursor,
                        seen_sha256=seen_hashes,
                        max_items=max_items_per_source,
                        min_free_gb=settings.min_free_disk_gb,
                    )

                for art in arts:
                    store.upsert_artifact(art)
                    seen_hashes.add(art.content_sha256)
                if atoms:
                    store.upsert_atoms(atoms)
                if arts or atoms:
                    v_res = append_to_vault(vault_dir, arts, atoms)
                    vault_artifacts_written += int(v_res["artifacts_written"])
                    vault_atoms_written += int(v_res["atoms_written"])
                if new_cursor:
                    store.update_cursor(sid, new_cursor)

                per_source[sid] = {"artifacts": len(arts), "atoms": len(atoms)}
                total_artifacts += len(arts)
                total_atoms += len(atoms)
            except Exception as exc:
                errors.append({"source_id": sid, "error": str(exc)})
                per_source[sid] = {"artifacts": 0, "atoms": 0}

    return {
        "polled_sources": len(selected_sources),
        "new_artifacts": total_artifacts,
        "new_atoms": total_atoms,
        "vault_written": {
            "artifacts": vault_artifacts_written,
            "atoms": vault_atoms_written,
        },
        "per_source": per_source,
        "errors": errors,
    }


def _score_spore_newsworthiness(
    title: str,
    summary: str,
    atoms: list[Atom],
    *,
    subq: SubQClient | None,
    ember: EmberClient,
) -> float:
    state = {
        "spore_title": title,
        "spore_summary": summary,
        "supporting_facts": [f"[{a.locator}] {a.summary}" for a in atoms[:6]],
    }
    if subq is not None:
        ans = subq.decide(
            state=state,
            questions={
                "monograph_worthy": {
                    "type": "noul",
                    "instructions": "Does this cluster represent a durable historical, technical, or cultural inflection worthy of permanent inclusion in a multi-decade monograph on AI (rather than ephemeral marketing noise)?",
                    "criteria": {
                        "true": "Documents a verifiable mechanism shift, empirical surprise, major prophecy, or lived cultural/economic rupture",
                        "false": "Routine minor product patch, vague PR announcement, or redundant commentary",
                    },
                }
            },
        )
        return round(float(ans["monograph_worthy"]["noul"]), 3)

    score_schema = {
        "type": "json_schema",
        "json_schema": {
            "name": "spore_newsworthiness",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {"score": {"type": "number"}},
                "required": ["score"],
                "additionalProperties": False,
            },
        },
    }
    res = ember.chat(
        messages=[
            {
                "role": "system",
                "content": "Score monograph historical significance from 0.0 (ephemeral noise) to 1.0 (enduring historical/technical signal).",
            },
            {"role": "user", "content": json.dumps(state)},
        ],
        reasoning_effort="minimal",
        response_format=score_schema,
    )
    return round(float(json.loads(res.text)["score"]), 3)


def run_synthesize(
    settings: Settings,
    *,
    chapter_number: int | None = None,
    max_atoms: int = 24,
    with_frontispiece: bool = False,
    compile_chapter: bool = True,
    reindex: bool = True,
    ember: EmberClient | None = None,
    subq: SubQClient | None = None,
) -> dict[str, Any]:
    """Cluster unassigned Atoms into calibrated Spores, compile/update affected chapter bundles, and re-index SQLite."""
    assert_disk_headroom(settings.min_free_disk_gb, settings.root_dir)

    if reindex:
        index_corpus_to_sqlite(settings)

    chapters_compiled: list[str] = []
    spores_created: list[dict[str, Any]] = []
    atoms_processed = 0

    with ExitStack() as stack:
        store = stack.enter_context(LedgerStore(settings.state_db))
        active_ember = ember
        if active_ember is None:
            active_ember = stack.enter_context(
                EmberClient(settings.meta_api_key, settings.meta_base_url, settings.meta_model)
            )
        active_subq = subq
        if active_subq is None and settings.subq_api_key:
            active_subq = stack.enter_context(
                SubQClient(
                    settings.subq_api_key,
                    settings.subq_base_url,
                    snap_model=settings.subq_snap_model,
                    savant_model=settings.subq_savant_model,
                )
            )

        compiler = ChapterCompiler(ember=active_ember, subq=active_subq)
        unassigned = store.get_unassigned_atoms(limit=max_atoms)

        if chapter_number is not None:
            ch_dir, ch_ast = compiler.compile_syllabus_chapter(
                chapter_number,
                corpus_dir=settings.corpus_dir,
                atoms=unassigned if unassigned else None,
                with_frontispiece=with_frontispiece,
                min_free_gb=settings.min_free_disk_gb,
            )
            chapters_compiled.append(ch_dir.name)
            if unassigned:
                store.mark_atoms_status([a.atom_id for a in unassigned], status="compiled")
                atoms_processed += len(unassigned)
        elif unassigned:
            valid_ids = [a.atom_id for a in unassigned]
            cluster_schema = {
                "type": "json_schema",
                "json_schema": {
                    "name": "spore_clusters",
                    "strict": True,
                    "schema": {
                        "type": "object",
                        "properties": {
                            "spores": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "slug": {"type": "string"},
                                        "title": {"type": "string"},
                                        "target_chapter": {"type": "integer"},
                                        "summary": {"type": "string"},
                                        "atom_ids": {
                                            "type": "array",
                                            "items": {"type": "string", "enum": valid_ids},
                                        },
                                    },
                                    "required": [
                                        "slug",
                                        "title",
                                        "target_chapter",
                                        "summary",
                                        "atom_ids",
                                    ],
                                    "additionalProperties": False,
                                },
                            }
                        },
                        "required": ["spores"],
                        "additionalProperties": False,
                    },
                },
            }
            atom_lines = "\n".join(
                f"- [{a.atom_id}] ({a.locator}): {a.summary}" for a in unassigned
            )
            r_clust = active_ember.chat(
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Cluster unassigned primary Atoms into 1–3 coherent historical Spores for *The Book of the Machines*, "
                            "mapping each spore to its nearest syllabus chapter number (1..14, using 14 for open-edge developments)."
                        ),
                    },
                    {"role": "user", "content": f"UNASSIGNED ATOMS:\n{atom_lines}"},
                ],
                reasoning_effort="low",
                response_format=cluster_schema,
            )
            raw_spores = json.loads(r_clust.text).get("spores") or []
            atom_by_id = {a.atom_id: a for a in unassigned}
            now = utc_now_iso()

            for sp in raw_spores:
                sp_atoms = [atom_by_id[aid] for aid in sp.get("atom_ids") or [] if aid in atom_by_id]
                if not sp_atoms:
                    continue
                score = _score_spore_newsworthiness(
                    sp["title"],
                    sp["summary"],
                    sp_atoms,
                    subq=active_subq,
                    ember=active_ember,
                )
                slug_clean = re.sub(r"[^a-z0-9]+", "-", str(sp["slug"]).lower()).strip("-") or "canopy-spore"
                target_ch = max(1, min(14, int(sp.get("target_chapter") or 14)))
                spore_rec = {
                    "spore_id": make_short_id("spr", slug_clean, sp["title"]),
                    "slug": slug_clean,
                    "title": str(sp["title"]),
                    "stratum_id": "stratum_3_canopy",
                    "target_chapter": target_ch,
                    "summary": str(sp["summary"]),
                    "status": "ready" if score >= 0.55 else "incubating",
                    "newsworthiness_score": score,
                    "atom_ids": [a.atom_id for a in sp_atoms],
                    "created_at": now,
                    "updated_at": now,
                }
                spores_created.append(spore_rec)
                store.mark_atoms_status([a.atom_id for a in sp_atoms], status="clustered")
                atoms_processed += len(sp_atoms)

                if compile_chapter and score >= 0.55 and len(sp_atoms) >= 2:
                    ch_dir, _ = compiler.compile_syllabus_chapter(
                        target_ch,
                        corpus_dir=settings.corpus_dir,
                        atoms=sp_atoms,
                        with_frontispiece=with_frontispiece,
                        min_free_gb=settings.min_free_disk_gb,
                    )
                    spore_rec["status"] = "compiled"
                    if ch_dir.name not in chapters_compiled:
                        chapters_compiled.append(ch_dir.name)
                    store.mark_atoms_status([a.atom_id for a in sp_atoms], status="compiled")

            if spores_created:
                store.upsert_spores(spores_created)
                spores_file = settings.corpus_dir / "spores" / "spores.json"
                existing_spores: dict[str, dict[str, Any]] = {}
                if spores_file.exists():
                    try:
                        for row in json.loads(spores_file.read_text(encoding="utf-8")):
                            if isinstance(row, dict) and row.get("spore_id"):
                                existing_spores[str(row["spore_id"])] = row
                    except Exception:
                        pass
                for s_rec in spores_created:
                    existing_spores[s_rec["spore_id"]] = s_rec
                spores_file.parent.mkdir(parents=True, exist_ok=True)
                spores_file.write_text(
                    json.dumps(list(existing_spores.values()), indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )

    indexed_counts = index_corpus_to_sqlite(settings) if reindex else {}
    return {
        "spores_created": len(spores_created),
        "spores": spores_created,
        "chapters_compiled": chapters_compiled,
        "atoms_processed": atoms_processed,
        "indexed": indexed_counts,
    }


def run_molt(
    settings: Settings,
    *,
    apply_to_chapters: bool = True,
    reindex: bool = True,
    subq: SubQClient | None = None,
    ember: EmberClient | None = None,
) -> dict[str, Any]:
    """Run whole-codex cross-century synthesis via `SubQClient.savant_chat(reasoning_effort='high')` (zero `temperature`), stitching CrossStratumLinks, FossilLayers, and Prophecy verdicts, and writing `corpus/molt/codex_synthesis.json`."""
    chapter_dirs = discover_chapter_dirs(settings.corpus_dir)
    loaded_bundles: list[tuple[ Any, ChapterAST, list[Atom], list[Any] ]] = []
    for ch_dir in chapter_dirs:
        ast, atoms, artifacts = load_chapter_bundle(ch_dir)
        loaded_bundles.append((ch_dir, ast, atoms, artifacts))

    molt_dir = settings.corpus_dir / "molt"
    molt_dir.mkdir(parents=True, exist_ok=True)
    out_path = molt_dir / "codex_synthesis.json"

    if not loaded_bundles:
        empty_report = {
            "molted_at": utc_now_iso(),
            "model_used": "none (zero compiled chapters)",
            "chapters_analyzed": 0,
            "codex_thesis": "",
            "cross_stratum_links": [],
            "fossil_detections": [],
            "prophecy_verdicts": [],
            "lexicon_drift_updates": [],
            "output_path": str(out_path),
        }
        out_path.write_text(json.dumps(empty_report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return empty_report

    # Build whole-codex reference tables for deterministic post-synthesis validation
    bundles_by_ch = {ast.chapter_number: (ch_dir, ast, atoms, arts) for ch_dir, ast, atoms, arts in loaded_bundles}
    all_atom_ids: set[str] = set()
    atoms_by_ch: dict[int, list[Atom]] = {}
    blocks_by_ch: dict[int, list[str]] = {}
    all_prophecies: dict[str, ProphecyRecord] = {}

    codex_digest_parts: list[str] = []
    for ch_dir, ast, atoms, _ in loaded_bundles:
        atoms_by_ch[ast.chapter_number] = atoms
        for a in atoms:
            all_atom_ids.add(a.atom_id)
        ch_blocks = ast.all_blocks
        blocks_by_ch[ast.chapter_number] = [b.block_id for b in ch_blocks]
        for p in ast.prophecies:
            all_prophecies[p.prophecy_id] = p

        sec_lines: list[str] = []
        for sec in ast.sections:
            sec_lines.append(f"  Section {sec.number_label}: {sec.title}")
            for blk in sec.blocks:
                sec_lines.append(f"    [{blk.block_id}] {blk.prose}")
                for fos in blk.fossils:
                    sec_lines.append(
                        f"      (Existing Fossil {fos.superseded_edition}: {fos.former_belief} -> {fos.rupture_note})"
                    )
        atom_lines = [
            f"    - [{a.atom_id}] ({a.atom_type} | {a.locator}): {a.summary}"
            for a in atoms
        ]
        prop_lines = [
            f"    - [{p.prophecy_id}] {p.speaker} ({p.stated_at} -> target {p.target_date}, status={p.status}): {p.claim}"
            for p in ast.prophecies
        ]
        lex_lines = [
            f"    - [{l.slug}] {l.term}: {l.primer_summary}"
            for l in ast.lexicon_terms
        ]
        codex_digest_parts.append(
            f"=== CHAPTER {ast.chapter_number:02d} (STRATUM {ast.stratum_roman} · {ast.span}): {ast.title} ===\n"
            f"Subtitle: {ast.subtitle}\n"
            + "\n".join(sec_lines)
            + "\n  Primary Atoms:\n"
            + "\n".join(atom_lines)
            + ("\n  Prophecies:\n" + "\n".join(prop_lines) if prop_lines else "")
            + ("\n  Lexicon:\n" + "\n".join(lex_lines) if lex_lines else "")
        )

    # Also merge standalone prophecies.json if present
    prophecies_file = settings.corpus_dir / "prophecies" / "prophecies.json"
    if prophecies_file.exists():
        for row in json.loads(prophecies_file.read_text(encoding="utf-8")):
            if isinstance(row, dict):
                prp = ProphecyRecord.from_dict(row)
                all_prophecies.setdefault(prp.prophecy_id, prp)

    system_prompt = (
        "You are the Whole-Codex Historian & Molt Arbiter for *The Book of the Machines*, holding the multi-century "
        "record of artificial intelligence in a single window.\n"
        "Analyze every compiled chapter, primary Atom, and tracked Prophecy across Strata 0–III to detect:\n"
        "1. Cross-century structural links (`cross_stratum_links`) where later chapters echo, overturn, fulfill/falsify a prophecy, or exhibit a Jevons rebound relative to earlier strata.\n"
        "2. Retcons and superseded orthodoxies (`fossil_detections`) that belong in Fossil Strata without erasing what practitioners formerly believed.\n"
        "3. Updated empirical verdicts on tracked prophecies (`prophecy_verdicts`).\n"
        "4. Semantic drift updates on Living Lexicon terms (`lexicon_drift_updates`).\n\n"
        "Return ONLY valid JSON with keys: `codex_thesis` (string), `cross_stratum_links` (array of objects with "
        "`from_chapter`, `from_block_id`, `to_chapter`, `to_block_id`, `relation`, `synthesis_note`, `supporting_atom_ids`), "
        "`fossil_detections` (array of objects with `chapter_number`, `target_block_id`, `superseded_edition`, "
        "`former_belief`, `rupture_note`, `breaking_atom_ids`), `prophecy_verdicts` (array of objects with "
        "`prophecy_id`, `status`, `verdict_summary`, `supporting_atom_ids`), and `lexicon_drift_updates` "
        "(array of objects with `slug`, `semantic_drift`). Reference ONLY exact chapter numbers, block_ids, prophecy_ids, and atom_ids present in the codex."
    )
    user_prompt = "WHOLE-CODEX CORPUS:\n\n" + "\n\n".join(codex_digest_parts)
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    molt_schema = {
        "type": "json_schema",
        "json_schema": {
            "name": "whole_codex_molt_synthesis",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "codex_thesis": {"type": "string"},
                    "cross_stratum_links": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "from_chapter": {"type": "integer"},
                                "from_block_id": {"type": "string"},
                                "to_chapter": {"type": "integer"},
                                "to_block_id": {"type": "string"},
                                "relation": {"type": "string", "enum": sorted(VALID_LINK_RELATIONS)},
                                "synthesis_note": {"type": "string"},
                                "supporting_atom_ids": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": [
                                "from_chapter",
                                "from_block_id",
                                "to_chapter",
                                "to_block_id",
                                "relation",
                                "synthesis_note",
                                "supporting_atom_ids",
                            ],
                            "additionalProperties": False,
                        },
                    },
                    "fossil_detections": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "chapter_number": {"type": "integer"},
                                "target_block_id": {"type": "string"},
                                "superseded_edition": {"type": "string"},
                                "former_belief": {"type": "string"},
                                "rupture_note": {"type": "string"},
                                "breaking_atom_ids": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": [
                                "chapter_number",
                                "target_block_id",
                                "superseded_edition",
                                "former_belief",
                                "rupture_note",
                                "breaking_atom_ids",
                            ],
                            "additionalProperties": False,
                        },
                    },
                    "prophecy_verdicts": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "prophecy_id": {"type": "string"},
                                "status": {"type": "string", "enum": sorted(VALID_PROPHECY_STATUSES)},
                                "verdict_summary": {"type": "string"},
                                "supporting_atom_ids": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": [
                                "prophecy_id",
                                "status",
                                "verdict_summary",
                                "supporting_atom_ids",
                            ],
                            "additionalProperties": False,
                        },
                    },
                    "lexicon_drift_updates": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "slug": {"type": "string"},
                                "semantic_drift": {"type": "string"},
                            },
                            "required": ["slug", "semantic_drift"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": [
                    "codex_thesis",
                    "cross_stratum_links",
                    "fossil_detections",
                    "prophecy_verdicts",
                    "lexicon_drift_updates",
                ],
                "additionalProperties": False,
            },
        },
    }

    with ExitStack() as stack:
        active_subq = subq
        if active_subq is None and settings.subq_api_key:
            active_subq = stack.enter_context(
                SubQClient(
                    settings.subq_api_key,
                    settings.subq_base_url,
                    snap_model=settings.subq_snap_model,
                    savant_model=settings.subq_savant_model,
                )
            )

        if active_subq is not None:
            model_used = active_subq.savant_model
            try:
                raw_reply = active_subq.savant_chat(
                    messages,
                    reasoning_effort="high",
                    response_format={"type": "json_object"},
                )
            except RuntimeError as exc:
                if "HTTP 400" in str(exc) or "HTTP 422" in str(exc):
                    raw_reply = active_subq.savant_chat(
                        messages,
                        reasoning_effort="high",
                    )
                else:
                    raise
        else:
            active_ember = ember
            if active_ember is None:
                active_ember = stack.enter_context(
                    EmberClient(settings.meta_api_key, settings.meta_base_url, settings.meta_model)
                )
            model_used = active_ember.default_model
            res = active_ember.chat(
                messages=messages,
                reasoning_effort="high",
                response_format=molt_schema,
            )
            raw_reply = res.text

    parsed = _parse_json_object(raw_reply)

    # Validate & normalize CrossStratumLinks
    validated_links: list[CrossStratumLink] = []
    seen_link_ids: set[str] = set()
    for row in parsed.get("cross_stratum_links") or []:
        if not isinstance(row, dict):
            continue
        f_ch = _coerce_chapter_int(row.get("from_chapter"))
        t_ch = _coerce_chapter_int(row.get("to_chapter"))
        if f_ch not in bundles_by_ch or t_ch not in bundles_by_ch:
            continue
        f_blocks = blocks_by_ch.get(f_ch) or []
        t_blocks = blocks_by_ch.get(t_ch) or []
        if not f_blocks or not t_blocks:
            continue
        f_blk = str(row.get("from_block_id") or "")
        if f_blk not in f_blocks:
            f_blk = f_blocks[0]
        t_blk = str(row.get("to_block_id") or "")
        if t_blk not in t_blocks:
            t_blk = t_blocks[0]
        rel = str(row.get("relation") or "echoes")
        if rel not in VALID_LINK_RELATIONS:
            rel = "echoes"
        note = str(row.get("synthesis_note") or "").strip()
        if not note:
            continue
        # Ensure supporting_atom_ids belong to from_chapter's atoms when attached to from_chapter
        ch_atom_set = {a.atom_id for a in atoms_by_ch[f_ch]}
        supp_ids = [str(aid) for aid in (row.get("supporting_atom_ids") or []) if str(aid) in ch_atom_set]
        if not supp_ids and atoms_by_ch[f_ch]:
            supp_ids = best_matching_atom_ids(note, atoms_by_ch[f_ch], prefer_role=None, top_k=1)

        lnk = CrossStratumLink.from_dict(
            {
                "from_chapter": f_ch,
                "from_block_id": f_blk,
                "to_chapter": t_ch,
                "to_block_id": t_blk,
                "relation": rel,
                "synthesis_note": note,
                "supporting_atom_ids": supp_ids,
            }
        )
        if lnk.link_id not in seen_link_ids:
            seen_link_ids.add(lnk.link_id)
            validated_links.append(lnk)

    # Validate & normalize Fossil Detections
    validated_fossils: list[dict[str, Any]] = []
    for row in parsed.get("fossil_detections") or []:
        if not isinstance(row, dict):
            continue
        ch_num = _coerce_chapter_int(row.get("chapter_number"))
        if ch_num not in bundles_by_ch:
            continue
        ch_blocks = blocks_by_ch.get(ch_num) or []
        if not ch_blocks:
            continue
        t_blk = str(row.get("target_block_id") or "")
        if t_blk not in ch_blocks:
            t_blk = ch_blocks[0]
        former = str(row.get("former_belief") or "").strip()
        rupture = str(row.get("rupture_note") or "").strip()
        if not former or not rupture:
            continue
        ch_atoms = atoms_by_ch[ch_num]
        ch_atom_set = {a.atom_id for a in ch_atoms}
        brk_ids = [str(aid) for aid in (row.get("breaking_atom_ids") or []) if str(aid) in ch_atom_set]
        if not brk_ids and ch_atoms:
            brk_ids = best_matching_atom_ids(rupture, ch_atoms, prefer_role="spine", top_k=1)
        validated_fossils.append(
            {
                "chapter_number": ch_num,
                "target_block_id": t_blk,
                "superseded_edition": str(row.get("superseded_edition") or "Prior Consensus"),
                "former_belief": former,
                "rupture_note": rupture,
                "breaking_atom_ids": brk_ids,
            }
        )

    # Validate & normalize Prophecy Verdicts
    validated_verdicts: list[dict[str, Any]] = []
    for row in parsed.get("prophecy_verdicts") or []:
        if not isinstance(row, dict):
            continue
        pid = str(row.get("prophecy_id") or "").strip().strip("[]")
        if pid not in all_prophecies:
            continue
        st = str(row.get("status") or "pending")
        if st not in VALID_PROPHECY_STATUSES:
            st = "pending"
        verdict = str(row.get("verdict_summary") or "").strip()
        supp = [str(aid) for aid in (row.get("supporting_atom_ids") or []) if str(aid) in all_atom_ids]
        validated_verdicts.append(
            {
                "prophecy_id": pid,
                "status": st,
                "verdict_summary": verdict,
                "supporting_atom_ids": supp,
            }
        )

    drift_map: dict[str, str] = {}
    for row in parsed.get("lexicon_drift_updates") or []:
        if not isinstance(row, dict):
            continue
        sl = str(row.get("slug") or "").strip().strip("[]")
        dr = str(row.get("semantic_drift") or "").strip()
        if sl and dr:
            drift_map[sl] = dr

    if apply_to_chapters:
        verdict_by_id = {v["prophecy_id"]: v for v in validated_verdicts}
        for ch_num, (ch_dir, ast, atoms, arts) in bundles_by_ch.items():
            dirty = False
            ch_atom_set = {a.atom_id for a in atoms}
            existing_lids = {l.link_id for l in ast.cross_stratum_links}
            for lnk in validated_links:
                if lnk.from_chapter == ch_num and lnk.link_id not in existing_lids:
                    ast.cross_stratum_links.append(lnk)
                    existing_lids.add(lnk.link_id)
                    dirty = True

            blk_lookup = {b.block_id: b for b in ast.all_blocks}
            for f_row in validated_fossils:
                if f_row["chapter_number"] == ch_num and f_row["target_block_id"] in blk_lookup:
                    blk = blk_lookup[f_row["target_block_id"]]
                    existing_keys = {f.former_belief[:48].lower() for f in blk.fossils}
                    if f_row["former_belief"][:48].lower() not in existing_keys:
                        blk.fossils.append(
                            FossilLayer(
                                superseded_edition=f_row["superseded_edition"],
                                former_belief=f_row["former_belief"],
                                rupture_note=f_row["rupture_note"],
                                breaking_atom_ids=f_row["breaking_atom_ids"],
                            )
                        )
                        dirty = True

            for prp in ast.prophecies:
                if prp.prophecy_id in verdict_by_id:
                    upd = verdict_by_id[prp.prophecy_id]
                    prp.status = upd["status"]
                    if upd["verdict_summary"]:
                        prp.verdict_summary = upd["verdict_summary"]
                    for aid in upd["supporting_atom_ids"]:
                        if aid in ch_atom_set and aid not in prp.atom_ids:
                            prp.atom_ids.append(aid)
                    dirty = True

            for lex in ast.lexicon_terms:
                if lex.slug in drift_map and drift_map[lex.slug] != lex.semantic_drift:
                    lex.semantic_drift = drift_map[lex.slug]
                    dirty = True

            if dirty:
                save_chapter_bundle(ch_dir, ast, atoms, arts)

    synthesis_doc: dict[str, Any] = {
        "molted_at": utc_now_iso(),
        "model_used": model_used,
        "chapters_analyzed": len(loaded_bundles),
        "codex_thesis": str(parsed.get("codex_thesis") or ""),
        "cross_stratum_links": [l.to_dict() for l in validated_links],
        "fossil_detections": validated_fossils,
        "prophecy_verdicts": validated_verdicts,
        "lexicon_drift_updates": [
            {"slug": sl, "semantic_drift": dr} for sl, dr in sorted(drift_map.items())
        ],
        "output_path": str(out_path),
    }
    out_path.write_text(
        json.dumps(synthesis_doc, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    if reindex:
        synthesis_doc["indexed"] = index_corpus_to_sqlite(settings)

    return synthesis_doc
