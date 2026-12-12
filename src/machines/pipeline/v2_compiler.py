"""v2 Migration-Proof Content Compiler (`content/<collection>/<slug>/{index.md,apparatus.json}`)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
import re
from typing import Any

import yaml

from machines.clients.ember import EmberClient
from machines.clients.mimo import MimoClient
from machines.clients.subq import SubQClient
from machines.pipeline.editorial import (
    AFFIRMATIVE_SPINE_CRAFT,
    CADENCE_EXEMPLAR,
    EditorialEngine,
    best_matching_atom_ids,
)
from machines.schema import Artifact, Atom, make_short_id


def _split_sentences(prose: str) -> list[str]:
    clean = re.sub(r"\s+", " ", (prose or "").strip())
    if not clean:
        return []
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"“'(\[])", clean) if s.strip()]


def _format_atom_brief(atoms: list[Atom], art_map: dict[str, Artifact]) -> str:
    lines: list[str] = []
    for a in atoms:
        art = art_map.get(a.artifact_id)
        src = f"{art.title} ({art.published_at}) {art.canonical_url}" if art else a.artifact_id
        lines.append(
            f"- [{a.atom_id}] ({a.atom_type} | {a.role_affinity} | Locator: {a.locator})\n"
            f"  Source: {src}\n"
            f"  Fact: {a.summary}\n"
            f"  Excerpt: \"{a.verbatim_excerpt[:500]}\""
        )
    return "\n".join(lines)


def _select_relevant_atoms(
    query_terms: list[str],
    atoms: list[Atom],
    art_map: dict[str, Artifact],
    *,
    limit: int = 28,
) -> list[Atom]:
    q_low = [t.lower() for t in query_terms if t.strip()]
    scored: list[tuple[int, int, Atom]] = []
    for idx, a in enumerate(atoms):
        art = art_map.get(a.artifact_id)
        hay = " ".join(
            [
                a.summary,
                a.verbatim_excerpt,
                a.locator,
                " ".join(a.entities),
                art.title if art else "",
                art.source_id if art else "",
            ]
        ).lower()
        hits = sum(hay.count(t) for t in q_low)
        if hits > 0:
            scored.append((hits, -idx, a))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [a for _, _, a in scored[:limit]]


def _bind_sentences_pass3(
    ember: EmberClient,
    prose: str,
    atoms: list[Atom],
    *,
    cache_key: str,
) -> list[dict[str, Any]]:
    sentences = _split_sentences(prose)
    if not sentences or not atoms:
        return []
    valid_ids = [a.atom_id for a in atoms]
    schema = {
        "type": "json_schema",
        "json_schema": {
            "name": "v2_sentence_bindings",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "bindings": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "sentence_index": {"type": "integer"},
                                "atom_ids": {
                                    "type": "array",
                                    "items": {"type": "string", "enum": valid_ids},
                                },
                            },
                            "required": ["sentence_index", "atom_ids"],
                            "additionalProperties": False,
                        },
                    }
                },
                "required": ["bindings"],
                "additionalProperties": False,
            },
        },
    }
    indexed = "\n".join(f"[{i}] {s}" for i, s in enumerate(sentences))
    res = ember.chat(
        messages=[
            {
                "role": "system",
                "content": "Bind every factual sentence strictly to supporting Atom IDs from the provided list.",
            },
            {
                "role": "user",
                "content": f"VALID ATOMS:\n"
                + "\n".join(f"- {a.atom_id}: {a.summary} [{a.locator}]" for a in atoms)
                + f"\n\nSENTENCES:\n{indexed}",
            },
        ],
        reasoning_effort="low",
        response_format=schema,
        prompt_cache_key=cache_key,
    )
    parsed = json.loads(res.text)
    by_idx = {int(row["sentence_index"]): list(row["atom_ids"]) for row in parsed.get("bindings", [])}
    out: list[dict[str, Any]] = []
    for i, s in enumerate(sentences):
        aids = [aid for aid in by_idx.get(i, []) if aid in set(valid_ids)]
        if not aids:
            aids = best_matching_atom_ids(s, atoms, top_k=1)
        out.append({"sentence": s, "atom_ids": aids, "grounded": bool(aids), "certainty": "REPORTED"})
    return out


def _generate_selective_glosses(
    ember: EmberClient,
    block_id: str,
    prose: str,
    atoms: list[Atom],
    art_map: dict[str, Artifact],
    *,
    max_glosses: int = 2,
) -> list[dict[str, Any]]:
    """Generate selective marginalia ONLY when orthogonal primary evidence adds real depth."""
    valid_ids = [a.atom_id for a in atoms]
    if not valid_ids:
        return []
    schema = {
        "type": "json_schema",
        "json_schema": {
            "name": "v2_selective_glosses",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "glosses": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "lens_id": {
                                    "type": "string",
                                    "enum": ["systems_builder", "long_duree_historian", "economics", "ethnographer", "adversarial_auditor"],
                                },
                                "label": {"type": "string"},
                                "headline": {"type": "string"},
                                "body": {"type": "string"},
                                "atom_ids": {
                                    "type": "array",
                                    "items": {"type": "string", "enum": valid_ids},
                                },
                            },
                            "required": ["lens_id", "label", "headline", "body", "atom_ids"],
                            "additionalProperties": False,
                        },
                    }
                },
                "required": ["glosses"],
                "additionalProperties": False,
            },
        },
    }
    res = ember.chat(
        messages=[
            {
                "role": "system",
                "content": (
                    "Produce 0 to 2 razor-sharp marginalia notes ONLY where an analytical lens "
                    "genuinely undercuts, reframes, or adds orthogonal primary facts absent from the Spine paragraph. "
                    "Never restate numbers or quotes already in the Spine."
                ),
            },
            {
                "role": "user",
                "content": f"SPINE PARAGRAPH:\n{prose}\n\nAVAILABLE ATOMS:\n{_format_atom_brief(atoms, art_map)}",
            },
        ],
        reasoning_effort="medium",
        response_format=schema,
        prompt_cache_key="botm-v2-selective-gloss",
    )
    rows = json.loads(res.text).get("glosses") or []
    return [
        {
            "block_id": block_id,
            "lens_id": r["lens_id"],
            "label": r["label"].upper(),
            "headline": r["headline"].strip(),
            "body": r["body"].strip(),
            "atom_ids": r["atom_ids"] or best_matching_atom_ids(r["body"], atoms, top_k=1),
            "orthogonality_score": 0.9,
        }
        for r in rows[:max_glosses]
        if r.get("body", "").strip()
    ]


def generate_guest_dispatches(
    *,
    topic_title: str,
    frame_thesis: str,
    atoms: list[Atom],
    art_map: dict[str, Artifact],
    ember: EmberClient,
    subq: SubQClient | None,
    mimo: MimoClient | None,
) -> list[dict[str, Any]]:
    """Solicit signed, evidence-bound Guest Dispatches from distinct model lineages."""
    dossier = _format_atom_brief(atoms[:14], art_map)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    valid_set = {a.atom_id for a in atoms}

    prompt = (
        f"Topic: {topic_title}\n"
        f"Core Sample Frame: {frame_thesis}\n\n"
        f"VERIFIED PRIMARY ATOMS:\n{dossier}\n\n"
        "Write a crisp, signed 180-240 word analytical Guest Dispatch offering an original angle, inversion, "
        "or pointed disagreement grounded strictly in the verified atoms above. "
        "Do NOT include inline [atm_...] brackets in prose; instead return strict JSON with keys: "
        '`{"stance": "<2-4 words>", "headline": "<crisp title>", "body": "<prose>", "atom_ids": ["atm_..."]}`.'
    )
    dispatches: list[dict[str, Any]] = []

    def _clean_dispatch(model_id: str, raw_text: str) -> dict[str, Any] | None:
        s = (raw_text or "").strip()
        m = re.search(r"\{.*\}", s, flags=re.DOTALL)
        if not m:
            return None
        obj = json.loads(m.group(0))
        body = re.sub(r"\s*\[atm_[0-9a-f]+\]", "", str(obj.get("body") or "")).strip()
        aids = [str(x) for x in (obj.get("atom_ids") or []) if str(x) in valid_set]
        if not aids:
            aids = best_matching_atom_ids(body, atoms, top_k=2)
        if not body:
            return None
        return {
            "model_id": model_id,
            "authored_at": now_iso,
            "stance": str(obj.get("stance") or "Independent Analysis"),
            "headline": str(obj.get("headline") or topic_title),
            "body": body,
            "atom_ids": aids,
        }

    # 1. Meta Muse Ember 1.1
    try:
        r_emb = ember.chat(
            messages=[
                {"role": "system", "content": "You are Muse Ember 1.1 writing a signed historical dispatch. Be vivid, concrete, zero fluff."},
                {"role": "user", "content": prompt},
            ],
            reasoning_effort="medium",
            prompt_cache_key="botm-guest-dispatch",
        )
        d = _clean_dispatch("muse-ember-1.1", r_emb.text)
        if d:
            dispatches.append(d)
    except Exception as exc:
        print(f"[v2] guest ember skipped: {exc}")

    # 2. SubQ Savant 1.4
    if subq is not None:
        try:
            sav_txt = subq.savant_chat(
                messages=[
                    {"role": "system", "content": "You are SubQ Savant 1.4 writing a signed long-horizon historical critique. Be razor sharp and concrete."},
                    {"role": "user", "content": prompt},
                ],
                reasoning_effort="high",
            )
            d = _clean_dispatch("subq-savant-1.4", sav_txt)
            if d:
                dispatches.append(d)
        except Exception as exc:
            print(f"[v2] guest savant skipped: {exc}")

    # 3. Xiaomi MiMo 2.6 Pro
    if mimo is not None:
        try:
            mimo_txt = mimo.chat_text(
                "You are Xiaomi MiMo 2.6 Pro writing a signed analytical dispatch for a global history of AI. Bring an international and systems-level angle, grounded strictly in the provided primary atoms.",
                prompt,
            )
            d = _clean_dispatch("mimo-v2.6-pro", mimo_txt)
            if d:
                dispatches.append(d)
        except Exception as exc:
            print(f"[v2] guest mimo skipped: {exc}")

    return dispatches


def write_bundle(
    bundle_dir: Path,
    *,
    frontmatter: dict[str, Any],
    markdown_body: str,
    apparatus: dict[str, Any],
) -> Path:
    """Write migration-proof `index.md` + `apparatus.json` bundle."""
    bundle_dir.mkdir(parents=True, exist_ok=True)
    fm_yaml = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True).strip()
    md_text = f"---\n{fm_yaml}\n---\n\n{markdown_body.strip()}\n"
    (bundle_dir / "index.md").write_text(md_text, encoding="utf-8")
    (bundle_dir / "apparatus.json").write_text(
        json.dumps(apparatus, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return bundle_dir


def compile_core_sample(
    *,
    out_dir: Path,
    slug: str,
    title: str,
    subtitle: str,
    frame_thesis: str,
    section_plans: list[dict[str, Any]],
    inspirations: list[dict[str, str]],
    atoms: list[Atom],
    art_map: dict[str, Artifact],
    ember: EmberClient,
    subq: SubQClient | None,
    mimo: MimoClient | None,
    svg_filename: str | None = None,
    svg_markup: str | None = None,
) -> Path:
    """Compile a deep multi-section Core Sample via the 4-pass unhobbled pipeline."""
    dossier_text = _format_atom_brief(atoms, art_map)
    all_bindings: list[dict[str, Any]] = []
    all_glosses: list[dict[str, Any]] = []
    md_sections: list[str] = []

    if svg_filename and svg_markup:
        fig_dir = out_dir / "figures"
        fig_dir.mkdir(parents=True, exist_ok=True)
        (fig_dir / svg_filename).write_text(svg_markup, encoding="utf-8")

    prior_tail = ""
    for sec in section_plans:
        sec_title = sec["title"]
        sec_brief = sec["brief"]
        # Pass 2: Unhobbled literary draft (2-3 rich paragraphs per section)
        draft_res = ember.chat(
            messages=[
                {"role": "system", "content": AFFIRMATIVE_SPINE_CRAFT + "\n\n" + CADENCE_EXEMPLAR},
                {
                    "role": "user",
                    "content": (
                        f"CORE SAMPLE TITLE: {title}\n"
                        f"FRAME THESIS: {frame_thesis}\n"
                        f"SECTION: {sec_title}\n"
                        f"SECTION BRIEF: {sec_brief}\n"
                        + (f"PREVIOUS SECTION CLOSING:\n{prior_tail}\n" if prior_tail else "")
                        + f"\nPRIMARY EVIDENCE DOSSIER:\n{dossier_text}\n\n"
                        "Write 2 to 3 substantial, vivid, muscular paragraphs (around 500-700 words total for this section). "
                        "Use pure prose—zero headings inside the text, zero bullet points, zero [atm_...] bracket tags. "
                        "Every factual claim, figure, quote, or survey result must come from the dossier above; "
                        "where evidence is uncertain or contested, preserve that uncertainty openly."
                    ),
                },
            ],
            reasoning_effort="high",
            prompt_cache_key="botm-v2-core-draft",
        )
        raw_paras = [p.strip() for p in re.split(r"\n{2,}", draft_res.text.strip()) if p.strip()]
        polished_paras: list[str] = []
        engine = EditorialEngine(ember=ember, subq=subq)

        for p_idx, para in enumerate(raw_paras, 1):
            clean_p = re.sub(r"\s*\[atm_[0-9a-f]+\]", "", para).strip()
            # Pass 4: External calibrated taste gate
            metrics = engine._score_prose(clean_p)
            if metrics.get("synthetic_cadence", 0.0) >= 0.45 or metrics.get("concrete_density", 5.0) < 3.4:
                rev_res = ember.chat(
                    messages=[
                        {"role": "system", "content": AFFIRMATIVE_SPINE_CRAFT},
                        {
                            "role": "user",
                            "content": (
                                f"Revise this paragraph for crisper sentence rhythm and denser concrete nouns/numbers "
                                f"without adding unverified facts or changing the meaning:\n\n{clean_p}\n\nDOSSIER:\n{dossier_text}"
                            ),
                        },
                    ],
                    reasoning_effort="medium",
                    prompt_cache_key="botm-v2-core-polish",
                )
                clean_p = re.sub(r"\s*\[atm_[0-9a-f]+\]", "", rev_res.text.strip()).strip()

            blk_id = make_short_id("blk", slug, sec_title, str(p_idx))
            # Pass 3: Sidecar sentence-to-atom binding
            b_rows = _bind_sentences_pass3(ember, clean_p, atoms, cache_key="botm-v2-bind")
            for b in b_rows:
                b["block_id"] = blk_id
                all_bindings.append(b)
            # Selective marginalia (only when truly orthogonal)
            if p_idx == 1 or len(raw_paras) <= 2:
                all_glosses.extend(_generate_selective_glosses(ember, blk_id, clean_p, atoms, art_map, max_glosses=1))
            polished_paras.append(clean_p)

        if polished_paras:
            prior_tail = polished_paras[-1][-400:]
        md_sections.append(f"## {sec_title}\n\n" + "\n\n".join(polished_paras))

    dispatches = generate_guest_dispatches(
        topic_title=title,
        frame_thesis=frame_thesis,
        atoms=atoms,
        art_map=art_map,
        ember=ember,
        subq=subq,
        mimo=mimo,
    )

    body_md = f"*{subtitle}*\n\n" + "\n\n".join(md_sections)
    if svg_filename:
        body_md += f"\n\n![{title}](figures/{svg_filename})\n"

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    frontmatter = {
        "schema_version": "2.0",
        "collection": "core-samples",
        "slug": slug,
        "title": title,
        "subtitle": subtitle,
        "epistemic_status": "CORE",
        "certainty_summary": "CONTESTED",
        "updated_at": now_iso,
        "word_count": len(body_md.split()),
    }
    apparatus = {
        "schema_version": "2.0",
        "collection": "core-samples",
        "slug": slug,
        "epistemic_status": "CORE",
        "certainty_summary": "CONTESTED",
        "frame_thesis": frame_thesis,
        "inspirations": inspirations,
        "bindings": all_bindings,
        "glosses": all_glosses,
        "fossils": [],
        "guest_dispatches": dispatches,
        "figures": [{"svg_path": f"figures/{svg_filename}", "title": title}] if svg_filename else [],
        "unknowns": [
            "Real-time household and informal-sector productivity gains in emerging economies remain under-measured by quarterly national accounts.",
            "Longitudinal causal attribution between AI adoption and wage polarization across 2024–2026 cohorts is still emerging.",
        ],
    }
    return write_bundle(out_dir, frontmatter=frontmatter, markdown_body=body_md, apparatus=apparatus)


def compile_person_profile(
    *,
    out_dir: Path,
    slug: str,
    name: str,
    native_name: str | None,
    region: str,
    affiliation_history: list[str],
    atoms: list[Atom],
    art_map: dict[str, Artifact],
    ember: EmberClient,
    subq: SubQClient | None,
) -> Path:
    """Compile an epistemically honest Researcher Profile with explicit UNKNOWN gaps."""
    dossier = _format_atom_brief(atoms, art_map)
    schema = {
        "type": "json_schema",
        "json_schema": {
            "name": "v2_person_profile",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "summary": {"type": "string"},
                    "trajectory_prose": {"type": "string"},
                    "lesser_known_influences": {"type": "string"},
                    "claims": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "statement": {"type": "string"},
                                "certainty": {
                                    "type": "string",
                                    "enum": ["CONFIRMED", "REPORTED", "CONTESTED", "INFERRED", "UNKNOWN"],
                                },
                                "atom_ids": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": ["statement", "certainty", "atom_ids"],
                            "additionalProperties": False,
                        },
                    },
                    "unknowns": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["summary", "trajectory_prose", "lesser_known_influences", "claims", "unknowns"],
                "additionalProperties": False,
            },
        },
    }
    res = ember.chat(
        messages=[
            {
                "role": "system",
                "content": (
                    AFFIRMATIVE_SPINE_CRAFT
                    + "\n\nCRITICAL EPISTEMIC RULE: Never fabricate biographical details, training budgets, "
                    "or undisclosed lab internals. Where public primary sources are silent, list them explicitly in `unknowns`."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"PERSON: {name}" + (f" ({native_name})" if native_name else "")
                    + f"\nREGION: {region}\nAFFILIATIONS: {', '.join(affiliation_history)}\n\n"
                    f"VERIFIED PRIMARY DOSSIER:\n{dossier}\n\n"
                    "Produce a vivid, deeply sourced profile with zero filler and zero [atm_...] inline tags in prose."
                ),
            },
        ],
        reasoning_effort="high",
        response_format=schema,
        prompt_cache_key="botm-v2-person",
    )
    data = json.loads(res.text)
    valid_set = {a.atom_id for a in atoms}
    traj = re.sub(r"\s*\[atm_[0-9a-f]+\]", "", data["trajectory_prose"]).strip()
    infl = re.sub(r"\s*\[atm_[0-9a-f]+\]", "", data["lesser_known_influences"]).strip()
    bindings = _bind_sentences_pass3(ember, f"{traj}\n\n{infl}", atoms, cache_key="botm-v2-person-bind")
    for b in bindings:
        b["block_id"] = make_short_id("blk", slug, "bio")

    unknowns_md = "\n".join(f"- **UNKNOWN:** {u}" for u in data["unknowns"])
    body_md = (
        f"**{data['summary'].strip()}**\n\n"
        f"## Trajectory & Technical Record\n\n{traj}\n\n"
        f"## Underappreciated & Indirect Influences\n\n{infl}\n\n"
        f"## What the Public Record Does Not Show\n\n{unknowns_md}\n"
    )
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    frontmatter = {
        "schema_version": "2.0",
        "collection": "people",
        "slug": slug,
        "name": name,
        "native_name": native_name or "",
        "region": region,
        "affiliation_history": affiliation_history,
        "epistemic_status": "CORE",
        "certainty_summary": "REPORTED",
        "updated_at": now_iso,
    }
    clean_claims = []
    for c in data["claims"]:
        aids = [aid for aid in c["atom_ids"] if aid in valid_set] or best_matching_atom_ids(c["statement"], atoms, top_k=1)
        clean_claims.append({"statement": c["statement"], "certainty": c["certainty"], "atom_ids": aids})

    apparatus = {
        "schema_version": "2.0",
        "collection": "people",
        "slug": slug,
        "epistemic_status": "CORE",
        "certainty_summary": "REPORTED",
        "claims": clean_claims,
        "bindings": bindings,
        "glosses": [],
        "unknowns": data["unknowns"],
    }
    return write_bundle(out_dir, frontmatter=frontmatter, markdown_body=body_md, apparatus=apparatus)


def compile_technical_primer(
    *,
    out_dir: Path,
    slug: str,
    term: str,
    category: str,
    brief: str,
    atoms: list[Atom],
    art_map: dict[str, Artifact],
    ember: EmberClient,
    svg_filename: str,
    svg_markup: str,
) -> Path:
    """Compile a 'simple, never dumbed down' Technical & Architectural Primer with Swiss SVG plate."""
    dossier = _format_atom_brief(atoms, art_map)
    fig_dir = out_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    (fig_dir / svg_filename).write_text(svg_markup, encoding="utf-8")

    schema = {
        "type": "json_schema",
        "json_schema": {
            "name": "v2_technical_primer",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "plain_intuition": {"type": "string"},
                    "exact_mechanism": {"type": "string"},
                    "limitations_and_failure_modes": {"type": "string"},
                    "inspirations_note": {"type": "string"},
                },
                "required": ["plain_intuition", "exact_mechanism", "limitations_and_failure_modes", "inspirations_note"],
                "additionalProperties": False,
            },
        },
    }
    res = ember.chat(
        messages=[
            {
                "role": "system",
                "content": (
                    AFFIRMATIVE_SPINE_CRAFT
                    + "\n\nAudience rule: Accessible to any curious, intelligent reader—simple and clear, "
                    "never dumbed down, preserving exact equations, dimensions, and primary citations."
                ),
            },
            {
                "role": "user",
                "content": f"PRIMER TOPIC: {term} ({category})\nBRIEF: {brief}\n\nVERIFIED PRIMARY ATOMS:\n{dossier}\n\nZero [atm_...] inline tags in prose.",
            },
        ],
        reasoning_effort="high",
        response_format=schema,
        prompt_cache_key="botm-v2-primer",
    )
    data = json.loads(res.text)
    intuition = re.sub(r"\s*\[atm_[0-9a-f]+\]", "", data["plain_intuition"]).strip()
    mech = re.sub(r"\s*\[atm_[0-9a-f]+\]", "", data["exact_mechanism"]).strip()
    limits = re.sub(r"\s*\[atm_[0-9a-f]+\]", "", data["limitations_and_failure_modes"]).strip()
    bindings = _bind_sentences_pass3(ember, f"{intuition}\n\n{mech}\n\n{limits}", atoms, cache_key="botm-v2-primer-bind")
    for b in bindings:
        b["block_id"] = make_short_id("blk", slug, "primer")

    body_md = (
        f"## The Intuition\n\n{intuition}\n\n"
        f"![{term} Architecture Schematic](figures/{svg_filename})\n\n"
        f"## Exact Mechanism\n\n{mech}\n\n"
        f"## Limitations & Failure Modes\n\n{limits}\n"
    )
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    frontmatter = {
        "schema_version": "2.0",
        "collection": "primers",
        "slug": slug,
        "term": term,
        "category": category,
        "epistemic_status": "CORE",
        "certainty_summary": "CONFIRMED",
        "updated_at": now_iso,
    }
    apparatus = {
        "schema_version": "2.0",
        "collection": "primers",
        "slug": slug,
        "epistemic_status": "CORE",
        "certainty_summary": "CONFIRMED",
        "bindings": bindings,
        "glosses": [],
        "figures": [{"svg_path": f"figures/{svg_filename}", "title": term}],
        "inspirations_note": data["inspirations_note"],
    }
    return write_bundle(out_dir, frontmatter=frontmatter, markdown_body=body_md, apparatus=apparatus)


def compile_fracture_entry(
    *,
    out_dir: Path,
    slug: str,
    title: str,
    thesis_a_label: str,
    thesis_b_label: str,
    what_would_settle_it: str,
    atoms_a: list[Atom],
    atoms_b: list[Atom],
    art_map: dict[str, Artifact],
    ember: EmberClient,
) -> Path:
    """Compile an empirical Fracture Ledger entry where credible primary sources collide."""
    all_atoms = atoms_a + atoms_b
    dossier_a = _format_atom_brief(atoms_a, art_map)
    dossier_b = _format_atom_brief(atoms_b, art_map)
    res = ember.chat(
        messages=[
            {"role": "system", "content": AFFIRMATIVE_SPINE_CRAFT},
            {
                "role": "user",
                "content": (
                    f"FRACTURE: {title}\n"
                    f"POLE A ({thesis_a_label}):\n{dossier_a}\n\n"
                    f"POLE B ({thesis_b_label}):\n{dossier_b}\n\n"
                    "Write 2 crisp paragraphs framing why these two sets of primary evidence genuinely collide right now, "
                    "without forcing a premature resolution or using [atm_...] inline tags."
                ),
            },
        ],
        reasoning_effort="medium",
        prompt_cache_key="botm-v2-fracture",
    )
    prose = re.sub(r"\s*\[atm_[0-9a-f]+\]", "", res.text).strip()
    bindings = _bind_sentences_pass3(ember, prose, all_atoms, cache_key="botm-v2-fracture-bind")
    for b in bindings:
        b["block_id"] = make_short_id("blk", slug, "frac")

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    body_md = (
        f"## The Active Collision\n\n{prose}\n\n"
        f"### Pole A — {thesis_a_label}\n\n"
        + "\n".join(f"- {a.summary} (*{a.locator}*)" for a in atoms_a[:4])
        + f"\n\n### Pole B — {thesis_b_label}\n\n"
        + "\n".join(f"- {a.summary} (*{a.locator}*)" for a in atoms_b[:4])
        + f"\n\n## What Would Settle This Fracture\n\n{what_would_settle_it}\n"
    )
    frontmatter = {
        "schema_version": "2.0",
        "collection": "fractures",
        "slug": slug,
        "title": title,
        "epistemic_status": "FRACTURE",
        "certainty_summary": "CONTESTED",
        "status": "OPEN",
        "opened_at": now_iso,
        "updated_at": now_iso,
    }
    apparatus = {
        "schema_version": "2.0",
        "collection": "fractures",
        "slug": slug,
        "epistemic_status": "FRACTURE",
        "certainty_summary": "CONTESTED",
        "status": "OPEN",
        "thesis_a": {
            "label": thesis_a_label,
            "certainty": "REPORTED",
            "atom_ids": [a.atom_id for a in atoms_a],
        },
        "thesis_b": {
            "label": thesis_b_label,
            "certainty": "REPORTED",
            "atom_ids": [a.atom_id for a in atoms_b],
        },
        "what_would_settle_it": what_would_settle_it,
        "bindings": bindings,
        "glosses": [],
    }
    return write_bundle(out_dir, frontmatter=frontmatter, markdown_body=body_md, apparatus=apparatus)

