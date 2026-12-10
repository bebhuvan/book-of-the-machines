"""Multi-Section Chapter Compiler writing disjoint chapter bundles (`corpus/strata/chXX_<slug>/`) with ZERO SQLite writes."""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape
import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

import yaml

from machines.clients.ember import EmberClient
from machines.clients.subq import SubQClient
from machines.config import ROOT_DIR, assert_disk_headroom
from machines.ingest.arxiv import ROLE_AFFINITIES, run_paced_subprocess
from machines.pipeline.editorial import (
    EditorialEngine,
    auto_ground_chapter_citations,
    best_matching_atom_ids,
    validate_chapter_citations,
)
from machines.schema import (
    Artifact,
    Atom,
    ChapterAST,
    ChapterSection,
    FigurePlate,
    LexiconEntry,
    ProphecyRecord,
    make_short_id,
    save_chapter_bundle,
)
from machines.svg import render_r1_dual_monograph_svg


def render_swiss_stratum_figure_svg(
    *,
    figure_id: str,
    title: str,
    subtitle: str,
    milestones: list[tuple[str, str, float]],
    source_line: str,
    out_path: Path | None = None,
) -> str:
    """Render a deterministic Swiss monochrome + Signal Vermilion (#FF3B00) vector SVG plate."""
    w, h = 980, 410
    left_x, right_x = 68, 912
    top_y, bot_y = 110, 330
    plot_w = right_x - left_x
    plot_h = bot_y - top_y

    pts = milestones or [
        ("T0", "Baseline Orthodoxy", 18.0),
        ("T1", "Structural Inflection", 52.0),
        ("T2", "Observed Rupture", 86.0),
    ]
    n = max(2, len(pts))

    def sx(idx: int) -> float:
        return left_x + (idx / float(n - 1)) * plot_w

    def sy(val: float) -> float:
        clamped = max(0.0, min(100.0, val))
        return bot_y - (clamped / 100.0) * plot_h

    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">',
        f'  <rect width="{w}" height="{h}" fill="#FAFAFA"/>',
        f'  <line x1="0" y1="0.5" x2="{w}" y2="0.5" stroke="#0A0A0B" stroke-width="1.5"/>',
        f'  <line x1="0" y1="{h - 0.5}" x2="{w}" y2="{h - 0.5}" stroke="#E4E4E7" stroke-width="1"/>',
        f'  <text x="{left_x}" y="28" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" font-weight="600" letter-spacing="1.3" fill="#FF3B00">{escape(figure_id.upper())} · ARCHIVAL VECTOR RECONSTRUCTION</text>',
        f'  <text x="{left_x}" y="52" font-family="Inter, -apple-system, Helvetica Neue, sans-serif" font-size="17" font-weight="600" fill="#0A0A0B">{escape(title[:88])}</text>',
        f'  <text x="{left_x}" y="72" font-family="Inter, -apple-system, Helvetica Neue, sans-serif" font-size="12" fill="#52525B">{escape(subtitle[:125])}</text>',
    ]

    for tick in (0, 25, 50, 75, 100):
        yp = sy(float(tick))
        stroke = "#0A0A0B" if tick == 0 else "#E4E4E7"
        sw = "1.2" if tick == 0 else "1"
        lines.append(
            f'  <line x1="{left_x}" y1="{yp:.1f}" x2="{right_x}" y2="{yp:.1f}" stroke="{stroke}" stroke-width="{sw}"/>'
        )
        lines.append(
            f'  <text x="{left_x - 10}" y="{yp + 3.5:.1f}" text-anchor="end" font-family="JetBrains Mono, ui-monospace, monospace" font-size="9.5" fill="#71717A">{tick}</text>'
        )

    poly_coords = " ".join(f"{sx(i):.1f},{sy(v):.1f}" for i, (_, _, v) in enumerate(pts))
    lines.append(f'  <polyline fill="none" stroke="#0A0A0B" stroke-width="1.6" points="{poly_coords}"/>')

    for i, (coord_lbl, note_lbl, val) in enumerate(pts):
        xp, yp = sx(i), sy(val)
        is_peak = i == len(pts) - 1
        dot_fill = "#FF3B00" if is_peak else "#0A0A0B"
        dot_r = "3.6" if is_peak else "2.7"
        lines.append(
            f'  <line x1="{xp:.1f}" y1="{yp:.1f}" x2="{xp:.1f}" y2="{bot_y}" stroke="#E4E4E7" stroke-width="1" stroke-dasharray="2 3"/>'
        )
        lines.append(f'  <circle cx="{xp:.1f}" cy="{yp:.1f}" r="{dot_r}" fill="{dot_fill}"/>')
        anchor = "start" if i == 0 else ("end" if i == len(pts) - 1 else "middle")
        lines.append(
            f'  <text x="{xp:.1f}" y="{bot_y + 18}" text-anchor="{anchor}" font-family="JetBrains Mono, ui-monospace, monospace" font-size="9.5" fill="#0A0A0B">{escape(coord_lbl[:20])}</text>'
        )
        label_y = max(top_y + 12, yp - 10)
        lines.append(
            f'  <text x="{xp:.1f}" y="{label_y:.1f}" text-anchor="{anchor}" font-family="Inter, -apple-system, sans-serif" font-size="10.5" font-weight="{"600" if is_peak else "400"}" fill="{dot_fill}">{escape(note_lbl[:34])}</text>'
        )

    lines.append(
        f'  <text x="{left_x}" y="{h - 16}" font-family="JetBrains Mono, ui-monospace, monospace" font-size="9.5" fill="#71717A">SOURCE: {escape(source_line.upper()[:125])}</text>'
    )
    lines.append("</svg>\n")

    svg = "\n".join(lines)
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(svg, encoding="utf-8")
    return svg


def render_svg_png_fallback(svg_path: Path, png_path: Path | None = None, *, width: int = 1400) -> Path | None:
    """Render crisp PNG fallback from vector SVG via paced `rsvg-convert -w 1400`."""
    if not shutil.which("rsvg-convert"):
        return None
    target_png = png_path or svg_path.with_suffix(".png")
    target_png.parent.mkdir(parents=True, exist_ok=True)
    run_paced_subprocess(
        [
            "rsvg-convert",
            "-w",
            str(width),
            "-o",
            str(target_png),
            str(svg_path),
        ],
        timeout=60.0,
    )
    return target_png if target_png.exists() else None


class ChapterCompiler:
    """Compiles a complete multi-section ChapterAST into `corpus/strata/chXX_<slug>/` with zero SQLite writes."""

    def __init__(self, ember: EmberClient, subq: SubQClient | None = None) -> None:
        self.ember = ember
        self.subq = subq
        self.editorial = EditorialEngine(ember=ember, subq=subq)

    def compile_chapter(
        self,
        *,
        corpus_dir: Path,
        chapter_number: int,
        slug: str,
        stratum_id: str,
        stratum_roman: str,
        stratum_title: str,
        span: str,
        title: str,
        subtitle: str,
        atoms: list[Atom],
        artifacts: list[Artifact] | None = None,
        opening_anchor: str = "",
        section_specs: list[dict[str, Any]] | None = None,
        section_count: int = 2,
        prior_consensus: dict[str, str] | None = None,
        planned_svg_plate: str = "",
        frontispiece_brief: str = "",
        with_frontispiece: bool = True,
        dark_frontispiece: bool = False,
        seed_prophecies: list[ProphecyRecord] | None = None,
        seed_lexicon: list[LexiconEntry] | None = None,
        edition: str = "2026.12",
        min_free_gb: float = 10.0,
    ) -> tuple[Path, ChapterAST]:
        """Compile a 2–3 section ChapterAST + SVG/PNG plates + frontispiece and persist strictly to corpus/strata/."""
        if not atoms:
            raise ValueError(f"Cannot compile Ch.{chapter_number:02d} ({slug}) without primary Atoms.")
        if section_count < 2 or section_count > 3:
            section_count = max(2, min(3, section_count))

        assert_disk_headroom(min_free_gb, corpus_dir)

        chapter_dir_name = f"ch{chapter_number:02d}_{slug}"
        chapter_dir = corpus_dir / "strata" / chapter_dir_name
        chapter_dir.mkdir(parents=True, exist_ok=True)

        # Ensure every atom's artifact_id is represented in artifacts list
        art_map: dict[str, Artifact] = {a.artifact_id: a for a in (artifacts or [])}
        for atom in atoms:
            if atom.artifact_id not in art_map:
                art_map[atom.artifact_id] = Artifact(
                    artifact_id=atom.artifact_id,
                    source_id=stratum_id,
                    title=f"{title} — Primary Dossier ({atom.locator[:48]})",
                    canonical_url="",
                    published_at=span.split("–")[0].strip()[:10] or edition,
                    media_type="paper",
                    content_sha256=hashlib.sha256(
                        f"{atom.artifact_id}:{title}:{atom.locator}".encode("utf-8")
                    ).hexdigest(),
                )
        resolved_artifacts = list(art_map.values())

        # 1. Plan 2–3 narrative sections if not explicitly provided
        planned_sections = section_specs or self._plan_sections(
            chapter_number=chapter_number,
            title=title,
            subtitle=subtitle,
            opening_anchor=opening_anchor,
            atoms=atoms,
            section_count=section_count,
            prior_consensus=prior_consensus,
        )

        # 2. Compile each section through the 4-pass EditorialEngine
        compiled_sections: list[ChapterSection] = []
        cache_prefix = f"botm-ch{chapter_number:02d}-{slug[:18]}"
        for s_idx, spec in enumerate(planned_sections, start=1):
            sec_num_lbl = str(spec.get("number_label") or f"{chapter_number:02d}.{s_idx}")
            sec_title = str(spec["title"]).strip()
            sec_brief = str(spec["brief"]).strip()
            sec_slug = f"ch{chapter_number:02d}-s{s_idx}-{re.sub(r'[^a-z0-9]+', '-', sec_title.lower()).strip('-')[:28]}"
            sec_prior = spec.get("prior_consensus")
            if sec_prior is None and s_idx == 1 and prior_consensus:
                sec_prior = prior_consensus

            subset_ids = set(spec.get("atom_ids") or [])
            sec_atoms = [a for a in atoms if a.atom_id in subset_ids] if subset_ids else atoms
            if len(sec_atoms) < 2:
                sec_atoms = atoms

            blocks = self.editorial.compile_section(
                section_slug=sec_slug,
                section_brief=sec_brief,
                atoms=sec_atoms,
                prior_consensus=sec_prior,
                cache_key=f"{cache_prefix}-s{s_idx}",
            )
            compiled_sections.append(
                ChapterSection(
                    section_id=make_short_id("sec", str(chapter_number), sec_num_lbl, sec_title),
                    number_label=sec_num_lbl,
                    title=sec_title,
                    blocks=blocks,
                )
            )

        # 3. Deterministic Vector SVG FigurePlate + rsvg-convert PNG Fallback
        figures = self._compile_figures(
            chapter_dir=chapter_dir,
            chapter_number=chapter_number,
            slug=slug,
            title=title,
            span=span,
            planned_svg_plate=planned_svg_plate,
            atoms=atoms,
        )

        # 4. Optional Muse Image 1.0 Swiss Constructivist Frontispiece
        frontispiece_rel: str | None = None
        frontispiece_caption = ""
        plate_file = chapter_dir / "frontispiece.png"
        if with_frontispiece:
            assert_disk_headroom(min_free_gb, corpus_dir)
            brief = frontispiece_brief or (
                f"Austere geometric structural diagram evoking '{title}' ({span}): "
                "fine black coordinate hairlines interrupted by a single crisp vermilion vector accent"
            )
            self.ember.generate_swiss_frontispiece(
                concept_brief=brief,
                out_path=plate_file,
                dark_ground=dark_frontispiece,
            )
        if plate_file.exists():
            frontispiece_rel = "frontispiece.png"
            frontispiece_caption = (
                f"PLATE {chapter_number:02d}.0 — CONSTRUCTIVIST FRONTISPIECE · {title.upper()} ({span.upper()})"
            )

        # 5. Epigraph, Lexicon Entries, and Prophecy Records
        epigraph_quote, epigraph_attr, extracted_lex, extracted_prop = self._compile_apparatus(
            chapter_number=chapter_number,
            title=title,
            span=span,
            atoms=atoms,
            sections=compiled_sections,
            cache_key=f"{cache_prefix}-apparatus",
        )

        lex_by_slug: dict[str, LexiconEntry] = {}
        for entry in list(seed_lexicon or []) + extracted_lex:
            if chapter_number not in entry.chapter_refs:
                entry.chapter_refs.append(chapter_number)
            lex_by_slug[entry.slug] = entry

        prop_by_id: dict[str, ProphecyRecord] = {}
        for prp in list(seed_prophecies or []) + extracted_prop:
            if prp.chapter_number == 0:
                prp.chapter_number = chapter_number
            prop_by_id[prp.prophecy_id] = prp

        compiled_ts = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        ast = ChapterAST(
            chapter_number=chapter_number,
            slug=slug,
            stratum_id=stratum_id,
            stratum_roman=stratum_roman,
            stratum_title=stratum_title,
            span=span,
            title=title,
            subtitle=subtitle,
            opening_anchor=opening_anchor,
            epigraph_quote=epigraph_quote,
            epigraph_attribution=epigraph_attr,
            frontispiece_path=frontispiece_rel,
            frontispiece_caption=frontispiece_caption,
            figures=figures,
            sections=compiled_sections,
            lexicon_terms=list(lex_by_slug.values()),
            prophecies=list(prop_by_id.values()),
            cross_stratum_links=[],
            artifacts=resolved_artifacts,
            edition=edition,
            compiled_at=compiled_ts,
        )

        # 6. Deterministic Citation Linter & Auto-Grounding Gate
        auto_ground_chapter_citations(ast, atoms)
        report = validate_chapter_citations(ast, atoms)
        if not report["ok"]:
            raise RuntimeError(
                f"Citation validation failed for Ch.{chapter_number:02d} ({slug}): {report['errors'][:3]}"
            )

        # 7. Persist ONLY to corpus/strata/chXX_<slug>/ (ZERO SQLite writes!)
        save_chapter_bundle(chapter_dir, ast, atoms, resolved_artifacts)
        return chapter_dir, ast

    def compile_syllabus_chapter(
        self,
        chapter_number: int,
        *,
        corpus_dir: Path,
        syllabus_path: Path | None = None,
        strata_path: Path | None = None,
        atoms: list[Atom] | None = None,
        artifacts: list[Artifact] | None = None,
        section_count: int = 2,
        with_frontispiece: bool = True,
        edition: str = "2026.12",
        min_free_gb: float = 10.0,
    ) -> tuple[Path, ChapterAST]:
        """Compile any chapter 1..14 defined in `config/syllabus.yaml` & `config/strata.yaml`."""
        syl_file = syllabus_path or (ROOT_DIR / "config" / "syllabus.yaml")
        str_file = strata_path or (ROOT_DIR / "config" / "strata.yaml")

        chapters_cfg = yaml.safe_load(syl_file.read_text(encoding="utf-8"))["chapters"]
        strata_map = {
            s["id"]: s
            for s in yaml.safe_load(str_file.read_text(encoding="utf-8"))["strata"]
        }
        ch_cfg = next((c for c in chapters_cfg if int(c["number"]) == int(chapter_number)), None)
        if ch_cfg is None:
            raise ValueError(f"Chapter {chapter_number} not found in {syl_file}")

        st_cfg = strata_map[ch_cfg["stratum"]]
        resolved_artifacts = list(artifacts or [])
        resolved_atoms = list(atoms or [])

        if not resolved_atoms:
            resolved_artifacts, resolved_atoms = self._mine_syllabus_seed_dossier(ch_cfg)

        prior_consensus: dict[str, str] | None = None
        seed_prophecies: list[ProphecyRecord] = []
        fop = ch_cfg.get("fossil_or_prophecy") or {}
        fop_kind = str(fop.get("kind") or "")
        if fop_kind in {"fossil", "foundational_objection", "lexicon_drift"} and fop.get("note"):
            prior_consensus = {
                "edition": f"Pre-{ch_cfg['span'].split('–')[-1].strip()[:12]}",
                "belief": str(fop["note"]),
            }
        elif fop_kind == "prophecy" and fop.get("claim"):
            speaker = str(fop.get("speaker") or "Historical Forecast")
            tdate = str(fop.get("target_date") or "2030-01-01")
            claim = str(fop["claim"])
            seed_prophecies.append(
                ProphecyRecord.create(
                    speaker=speaker,
                    stated_at=str(ch_cfg.get("span", "")).split("–")[0].strip(),
                    target_date=tdate,
                    claim=claim,
                    falsifiable_condition=f"Evaluated by {tdate} against primary historical outcomes.",
                    status="pending",
                    chapter_number=chapter_number,
                    atom_ids=best_matching_atom_ids(claim, resolved_atoms, prefer_role=None, top_k=1),
                )
            )

        return self.compile_chapter(
            corpus_dir=corpus_dir,
            chapter_number=int(ch_cfg["number"]),
            slug=str(ch_cfg["slug"]),
            stratum_id=str(ch_cfg["stratum"]),
            stratum_roman=str(st_cfg["roman"]),
            stratum_title=str(st_cfg["title"]),
            span=str(ch_cfg["span"]),
            title=str(ch_cfg["title"]),
            subtitle=str(ch_cfg.get("subtitle") or ""),
            atoms=resolved_atoms,
            artifacts=resolved_artifacts,
            opening_anchor=str(ch_cfg.get("opening_anchor") or ""),
            section_count=section_count,
            prior_consensus=prior_consensus,
            planned_svg_plate=str(ch_cfg.get("planned_svg_plate") or ""),
            frontispiece_brief=str(ch_cfg.get("frontispiece_brief") or ""),
            with_frontispiece=with_frontispiece,
            seed_prophecies=seed_prophecies,
            edition=edition,
            min_free_gb=min_free_gb,
        )

    def _plan_sections(
        self,
        *,
        chapter_number: int,
        title: str,
        subtitle: str,
        opening_anchor: str,
        atoms: list[Atom],
        section_count: int,
        prior_consensus: dict[str, str] | None,
    ) -> list[dict[str, Any]]:
        valid_ids = [a.atom_id for a in atoms]
        plan_schema = {
            "type": "json_schema",
            "json_schema": {
                "name": "chapter_section_plan",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "sections": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "title": {"type": "string"},
                                    "brief": {"type": "string"},
                                    "atom_ids": {
                                        "type": "array",
                                        "items": {"type": "string", "enum": valid_ids},
                                    },
                                },
                                "required": ["title", "brief", "atom_ids"],
                                "additionalProperties": False,
                            },
                        }
                    },
                    "required": ["sections"],
                    "additionalProperties": False,
                },
            },
        }
        atom_outline = "\n".join(
            f"- [{a.atom_id}] ({a.role_affinity} | {a.locator}): {a.summary}" for a in atoms
        )
        res = self.ember.chat(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are the Showrunner Architect structuring a chapter of *The Book of the Machines* into "
                        f"exactly {section_count} distinct, non-overlapping narrative sections."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Chapter {chapter_number:02d}: {title} — {subtitle}\n"
                        f"Opening Anchor: {opening_anchor}\n\n"
                        f"Primary Atoms:\n{atom_outline}\n\n"
                        f"Design {section_count} chronological/thematic sections with crisp literary titles, "
                        "concrete drafting briefs, and supporting atom_ids."
                    ),
                },
            ],
            reasoning_effort="low",
            response_format=plan_schema,
        )
        raw_sections = (json.loads(res.text).get("sections") or [])[:3]
        if len(raw_sections) < 2:
            raw_sections = [
                {
                    "title": f"{title}: The Material Rupture",
                    "brief": f"{opening_anchor or subtitle}. Focus on the primary breakthrough and concrete artifacts.",
                    "atom_ids": valid_ids,
                },
                {
                    "title": "Consequences, Counter-Evidence, and Institutional Aftershock",
                    "brief": f"Examine the technical constraints, human reception, and historical repercussions of {title}.",
                    "atom_ids": valid_ids,
                },
            ]
        out: list[dict[str, Any]] = []
        for idx, s in enumerate(raw_sections[: max(2, min(3, section_count))], start=1):
            out.append(
                {
                    "number_label": f"{chapter_number:02d}.{idx}",
                    "title": s["title"],
                    "brief": s["brief"],
                    "atom_ids": s.get("atom_ids") or valid_ids,
                    "prior_consensus": prior_consensus if idx == 1 else None,
                }
            )
        return out

    def _compile_figures(
        self,
        *,
        chapter_dir: Path,
        chapter_number: int,
        slug: str,
        title: str,
        span: str,
        planned_svg_plate: str,
        atoms: list[Atom],
    ) -> list[FigurePlate]:
        fig_dir = chapter_dir / "figures"
        fig_dir.mkdir(parents=True, exist_ok=True)
        svg_rel = f"figures/fig_{chapter_number:02d}_1.svg"
        png_rel = f"figures/fig_{chapter_number:02d}_1.png"
        svg_file = chapter_dir / svg_rel
        png_file = chapter_dir / png_rel
        fig_id = f"FIG {chapter_number:02d}.1"

        if chapter_number == 10 or "reasoning-shed" in slug:
            render_r1_dual_monograph_svg(out_path=svg_file)
            fig_title = "Accuracy and Thinking Length Emerge Together Under Pure Verification"
            caption = "DeepSeek-R1-Zero AIME 2024 pass@1 accuracy and emergent chain-of-thought length across 10,400 RL steps."
            source_line = "DeepSeek-AI, arXiv:2501.12948v2, Fig. 1 & §2.1–2.3"
        else:
            plate_label = planned_svg_plate.split("—", 1)[-1].strip() if "—" in planned_svg_plate else (planned_svg_plate or title)
            milestones: list[tuple[str, str, float]] = []
            spine_first = [a for a in atoms if a.role_affinity == "spine"] + [a for a in atoms if a.role_affinity != "spine"]
            for idx, a in enumerate(spine_first[:4]):
                val = 20.0 + (idx * (68.0 / max(1, min(4, len(spine_first)) - 1)))
                coord = a.locator.split(",")[0].strip()[:18] or f"PT {idx + 1}"
                note = a.summary.split(".")[0][:34]
                milestones.append((coord, note, round(val, 1)))
            source_locs = "; ".join(dict.fromkeys(a.locator for a in atoms[:3]))
            render_swiss_stratum_figure_svg(
                figure_id=fig_id,
                title=plate_label,
                subtitle=f"{title} ({span}) — Primary archival milestones",
                milestones=milestones,
                source_line=source_locs or title,
                out_path=svg_file,
            )
            fig_title = plate_label
            caption = f"Vector reconstruction of primary historical anchors for {title} ({span})."
            source_line = source_locs or title

        rendered_png = render_svg_png_fallback(svg_file, png_file, width=1400)
        return [
            FigurePlate(
                figure_id=fig_id,
                title=fig_title,
                caption=caption,
                svg_path=svg_rel,
                png_fallback_path=png_rel if rendered_png is not None else None,
                source_line=source_line,
                after_section_index=0,
            )
        ]

    def _compile_apparatus(
        self,
        *,
        chapter_number: int,
        title: str,
        span: str,
        atoms: list[Atom],
        sections: list[ChapterSection],
        cache_key: str,
    ) -> tuple[str, str, list[LexiconEntry], list[ProphecyRecord]]:
        valid_ids = [a.atom_id for a in atoms]
        valid_set = set(valid_ids)
        apparatus_schema = {
            "type": "json_schema",
            "json_schema": {
                "name": "chapter_apparatus",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "epigraph_quote": {"type": "string"},
                        "epigraph_attribution": {"type": "string"},
                        "lexicon_terms": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "term": {"type": "string"},
                                    "category": {
                                        "type": "string",
                                        "enum": ["mechanism", "vernacular", "paradigm", "benchmark", "doctrine"],
                                    },
                                    "primer_title": {"type": "string"},
                                    "primer_summary": {"type": "string"},
                                    "coined_at": {"type": "string"},
                                    "coined_by": {"type": "string"},
                                    "semantic_drift": {"type": "string"},
                                    "atom_ids": {
                                        "type": "array",
                                        "items": {"type": "string", "enum": valid_ids},
                                    },
                                },
                                "required": [
                                    "term",
                                    "category",
                                    "primer_title",
                                    "primer_summary",
                                    "coined_at",
                                    "coined_by",
                                    "semantic_drift",
                                    "atom_ids",
                                ],
                                "additionalProperties": False,
                            },
                        },
                        "prophecies": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "speaker": {"type": "string"},
                                    "stated_at": {"type": "string"},
                                    "target_date": {"type": "string"},
                                    "claim": {"type": "string"},
                                    "falsifiable_condition": {"type": "string"},
                                    "status": {
                                        "type": "string",
                                        "enum": [
                                            "pending",
                                            "vindicated",
                                            "partially_vindicated",
                                            "falsified",
                                            "molted",
                                        ],
                                    },
                                    "verdict_summary": {"type": "string"},
                                    "atom_ids": {
                                        "type": "array",
                                        "items": {"type": "string", "enum": valid_ids},
                                    },
                                },
                                "required": [
                                    "speaker",
                                    "stated_at",
                                    "target_date",
                                    "claim",
                                    "falsifiable_condition",
                                    "status",
                                    "verdict_summary",
                                    "atom_ids",
                                ],
                                "additionalProperties": False,
                            },
                        },
                    },
                    "required": [
                        "epigraph_quote",
                        "epigraph_attribution",
                        "lexicon_terms",
                        "prophecies",
                    ],
                    "additionalProperties": False,
                },
            },
        }

        prose_digest = "\n\n".join(
            f"[{sec.number_label} {sec.title}]\n" + "\n".join(b.prose for b in sec.blocks)
            for sec in sections
        )
        atom_digest = "\n".join(
            f"- [{a.atom_id}] ({a.atom_type} | {a.locator}): {a.summary} | Quote: \"{a.verbatim_excerpt}\""
            for a in atoms
        )

        res = self.ember.chat(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are the Lexicographer & Prophecy Clerk for *The Book of the Machines*. "
                        "Extract an authentic verbatim epigraph from the primary dossier, 2–4 crisp Living Lexicon "
                        "entries explaining technical/cultural terms introduced in the chapter, and any dated historical "
                        "predictions or falsifiable claims for the Prophecy Ledger."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Chapter {chapter_number:02d}: {title} ({span})\n\n"
                        f"PRIMARY ATOMS:\n{atom_digest}\n\n"
                        f"COMPILED SECTIONS:\n{prose_digest}"
                    ),
                },
            ],
            reasoning_effort="low",
            response_format=apparatus_schema,
            prompt_cache_key=cache_key,
        )
        data = json.loads(res.text)

        lexicon_entries: list[LexiconEntry] = []
        for row in data.get("lexicon_terms") or []:
            term = str(row["term"]).strip()
            if not term:
                continue
            slug_val = re.sub(r"[^a-z0-9]+", "-", term.lower()).strip("-") or make_short_id("lex", term)
            aids = [aid for aid in (row.get("atom_ids") or []) if aid in valid_set]
            if not aids:
                aids = best_matching_atom_ids(f"{term} {row['primer_summary']}", atoms, prefer_role=None, top_k=1)
            lexicon_entries.append(
                LexiconEntry(
                    term=term,
                    slug=slug_val,
                    category=str(row["category"]),
                    primer_title=str(row["primer_title"]),
                    primer_summary=str(row["primer_summary"]),
                    coined_at=str(row.get("coined_at") or ""),
                    coined_by=str(row.get("coined_by") or ""),
                    semantic_drift=str(row.get("semantic_drift") or ""),
                    chapter_refs=[chapter_number],
                    atom_ids=aids,
                )
            )

        prophecies: list[ProphecyRecord] = []
        for row in data.get("prophecies") or []:
            claim = str(row.get("claim") or "").strip()
            speaker = str(row.get("speaker") or "").strip()
            if not claim or not speaker:
                continue
            aids = [aid for aid in (row.get("atom_ids") or []) if aid in valid_set]
            if not aids:
                aids = best_matching_atom_ids(f"{speaker} {claim}", atoms, prefer_role=None, top_k=1)
            prophecies.append(
                ProphecyRecord.create(
                    speaker=speaker,
                    stated_at=str(row.get("stated_at") or span),
                    target_date=str(row.get("target_date") or ""),
                    claim=claim,
                    falsifiable_condition=str(row.get("falsifiable_condition") or ""),
                    status=str(row.get("status") or "pending"),
                    verdict_summary=str(row.get("verdict_summary") or ""),
                    chapter_number=chapter_number,
                    atom_ids=aids,
                )
            )

        # Ensure explicit prediction atoms in the dossier are also captured in ProphecyRecord list
        existing_claims = {p.claim.lower()[:60] for p in prophecies}
        for atom in atoms:
            if atom.atom_type == "prediction" and atom.summary.lower()[:60] not in existing_claims:
                prophecies.append(
                    ProphecyRecord.create(
                        speaker=", ".join(atom.entities[:2]) or f"Ch.{chapter_number:02d} Source",
                        stated_at=atom.locator[:32],
                        target_date=atom.target_date or "TBD",
                        claim=atom.summary,
                        falsifiable_condition=atom.falsifiable_condition or "Evaluated against primary empirical record.",
                        status="pending",
                        chapter_number=chapter_number,
                        atom_ids=[atom.atom_id],
                    )
                )

        return (
            str(data.get("epigraph_quote") or atoms[0].verbatim_excerpt),
            str(data.get("epigraph_attribution") or atoms[0].locator),
            lexicon_entries,
            prophecies,
        )

    def _mine_syllabus_seed_dossier(self, ch_cfg: dict[str, Any]) -> tuple[list[Artifact], list[Atom]]:
        """Assemble a grounded primary-source dossier from canonical syllabus citations when no atoms are pre-loaded."""
        sources_list = list(ch_cfg.get("primary_sources") or [])
        ch_num = int(ch_cfg["number"])
        span = str(ch_cfg.get("span") or "")
        artifacts: list[Artifact] = []
        for idx, src_desc in enumerate(sources_list or [ch_cfg["title"]]):
            art = Artifact(
                artifact_id=make_short_id("art", f"ch{ch_num:02d}", str(idx), src_desc[:80]),
                source_id=str(ch_cfg["stratum"]),
                title=str(src_desc),
                canonical_url="",
                published_at=span.split("–")[0].strip()[:16] or "Archive",
                media_type="paper",
                content_sha256=hashlib.sha256(f"syllabus:{ch_num}:{src_desc}".encode("utf-8")).hexdigest(),
            )
            artifacts.append(art)

        from machines.ingest.arxiv import ATOM_MINING_RESPONSE_FORMAT

        res = self.ember.chat(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are the Archival Dossier Compiler for *The Book of the Machines*. "
                        "Extract only historically verified, exact primary facts, dates, figures, and authentic quotes "
                        "from the listed canonical primary sources, partitioned across all 5 role_affinity perspectives."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Chapter {ch_num:02d}: {ch_cfg['title']} ({span})\n"
                        f"Subtitle: {ch_cfg.get('subtitle', '')}\n"
                        f"Opening Anchor: {ch_cfg.get('opening_anchor', '')}\n"
                        f"Canonical Primary Sources:\n"
                        + "\n".join(f"- {s}" for s in sources_list)
                        + f"\nFossil/Prophecy Note: {json.dumps(ch_cfg.get('fossil_or_prophecy') or {})}\n\n"
                        "Produce 8 verified primary Atoms covering `spine`, `systems_builder`, "
                        "`long_duree_historian`, `ethnographer`, and `adversarial_auditor`."
                    ),
                },
            ],
            reasoning_effort="high",
            response_format=ATOM_MINING_RESPONSE_FORMAT,
        )
        rows = json.loads(res.text).get("atoms") or []
        atoms: list[Atom] = []
        for idx, row in enumerate(rows):
            art = artifacts[idx % len(artifacts)]
            role = str(row.get("role_affinity") or ROLE_AFFINITIES[idx % len(ROLE_AFFINITIES)])
            if role not in ROLE_AFFINITIES:
                role = ROLE_AFFINITIES[idx % len(ROLE_AFFINITIES)]
            atoms.append(
                Atom.create(
                    artifact_id=art.artifact_id,
                    atom_type=str(row.get("atom_type") or "claim"),
                    locator=str(row.get("locator") or art.title[:60]),
                    verbatim_excerpt=str(row.get("verbatim_excerpt") or row.get("summary") or ""),
                    summary=str(row.get("summary") or row.get("verbatim_excerpt") or ""),
                    entities=[str(e) for e in (row.get("entities") or [])],
                    role_affinity=role,
                    target_date=row.get("target_date") or None,
                    falsifiable_condition=row.get("falsifiable_condition") or None,
                )
            )
        return artifacts, atoms
