"""Deterministic Swiss Minimalist Static Web Monograph Compiler.

Compiles `corpus/` + `config/` into a zero-bloat static site (`index.html`,
`chapters/chXX-<slug>.html`, `lexicon.html`, `prophecies.html`, `styles/`,
`scripts/`, `assets/`, and optional `downloads/` + `radio/`).
"""

from __future__ import annotations

import argparse
import html
import json
import math
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

_WEB_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _WEB_DIR.parent
_SRC_DIR = _REPO_ROOT / "src"
if str(_SRC_DIR) not in sys.path and _SRC_DIR.exists():
    sys.path.insert(0, str(_SRC_DIR))

from machines.schema import (  # noqa: E402
    Artifact,
    Atom,
    ChapterAST,
    CrossStratumLink,
    FigurePlate,
    LexiconEntry,
    ProphecyRecord,
    discover_chapter_dirs,
    load_chapter_bundle,
    read_jsonl,
)


BASELINE_LEXICON_ENTRIES: list[LexiconEntry] = [
    LexiconEntry(
        term="pass@1",
        slug="pass-at-1",
        category="benchmark",
        primer_title="First-Attempt Solve Rate (pass@1)",
        primer_summary=(
            "Percentage of benchmark problems solved accurately on the very first generated "
            "response, without majority voting, retries, or cherry-picking."
        ),
        coined_at="2021",
        coined_by="Chen et al. (Codex / HumanEval)",
    ),
    LexiconEntry(
        term="GRPO",
        slug="grpo",
        category="mechanism",
        primer_title="Group Relative Policy Optimization",
        primer_summary=(
            "Reinforcement learning method that normalizes rewards across a sampled group of "
            "candidate rollouts for the same prompt, deleting the separate critic network."
        ),
        coined_at="2024",
        coined_by="Shao et al. (DeepSeekMath)",
    ),
    LexiconEntry(
        term="supervised fine-tuning",
        slug="supervised-fine-tuning",
        category="mechanism",
        primer_title="Supervised Fine-Tuning (SFT)",
        primer_summary=(
            "Post-training stage that teaches a base model by imitating curated human-written "
            "or teacher-generated demonstration pairs before reinforcement learning."
        ),
        coined_at="2018",
        coined_by="Transfer Learning / InstructGPT lineage",
    ),
    LexiconEntry(
        term="AIME 2024",
        slug="aime-2024",
        category="benchmark",
        primer_title="American Invitational Mathematics Examination",
        primer_summary=(
            "Thirty multi-step olympiad-qualifier problems with integer answers between 000 and 999; "
            "qualified human contestants average roughly 38%."
        ),
        coined_at="2024",
        coined_by="Mathematical Association of America",
    ),
    LexiconEntry(
        term="tokens",
        slug="tokens",
        category="mechanism",
        primer_title="Sub-Word Compute Units (Tokens)",
        primer_summary=(
            "Discrete byte-pair vocabulary chunks processed by language models; one token averages "
            "roughly three-quarters of an English word."
        ),
        coined_at="2016",
        coined_by="Sennrich et al. (BPE Neural MT)",
    ),
]

CANONICAL_LENS_MAP: dict[str, tuple[str, str]] = {
    "systems_builder": ("systems_builder", "SYSTEMS"),
    "systems": ("systems_builder", "SYSTEMS"),
    "long_duree_historian": ("long_duree_historian", "HISTORY"),
    "history": ("long_duree_historian", "HISTORY"),
    "historian": ("long_duree_historian", "HISTORY"),
    "ethnographer": ("ethnographer", "ETHNOGRAPHY"),
    "ethnography": ("ethnographer", "ETHNOGRAPHY"),
    "adversarial_auditor": ("adversarial_auditor", "AUDIT"),
    "audit": ("adversarial_auditor", "AUDIT"),
    "auditor": ("adversarial_auditor", "AUDIT"),
}

STATUS_LABELS: dict[str, str] = {
    "falsified": "FALSIFIED",
    "vindicated": "VINDICATED",
    "partially_vindicated": "PARTIALLY VINDICATED",
    "molted": "MOLTED",
    "pending": "PENDING",
}

THEME_BOOT_SCRIPT = (
    "<script>"
    "(function(){try{"
    "var q=new URLSearchParams(window.location.search).get('theme');"
    "var t=(q==='dark'||q==='light')?q:localStorage.getItem('botm-theme');"
    "if(!t&&window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches){t='dark';}"
    "document.documentElement.setAttribute('data-theme',t==='dark'?'dark':'light');"
    "}catch(e){document.documentElement.setAttribute('data-theme','light');}})();"
    "</script>"
)


@dataclass
class CompiledChapterRecord:
    chapter_dir: Path
    ast: ChapterAST
    atoms: list[Atom]
    artifacts: list[Artifact]

    @property
    def number(self) -> int:
        return self.ast.chapter_number

    @property
    def slug(self) -> str:
        return self.ast.slug

    @property
    def html_filename(self) -> str:
        return f"ch{self.number:02d}-{self.slug}.html"

    @property
    def rel_url_from_root(self) -> str:
        return f"chapters/{self.html_filename}"

    @property
    def fossil_count(self) -> int:
        return sum(len(b.fossils) for b in self.ast.all_blocks)

    @property
    def atom_count(self) -> int:
        ids = set(self.ast.all_referenced_atom_ids)
        for a in self.atoms:
            ids.add(a.atom_id)
        return len(ids)


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""), quote=True)


def _normalize_lens(lens_id: str, label: str) -> tuple[str, str]:
    for candidate in (lens_id.strip().lower(), label.strip().lower()):
        if candidate in CANONICAL_LENS_MAP:
            return CANONICAL_LENS_MAP[candidate]
    fallback_id = re.sub(r"[^a-z0-9_]+", "_", lens_id.strip().lower()) or "systems_builder"
    fallback_label = label.strip().upper() or lens_id.strip().upper() or "LENS"
    return fallback_id, fallback_label


def _strip_xml_preamble(svg_text: str) -> str:
    cleaned = svg_text.lstrip("\ufeff").strip()
    cleaned = re.sub(r"^<\?xml[^>]*\?>\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^<!DOCTYPE[^>]*>\s*", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def _resolve_config_dir(corpus_dir: Path, root_dir: Path | None) -> Path:
    candidates: list[Path] = []
    if root_dir is not None:
        candidates.append(root_dir / "config")
    candidates.append(corpus_dir.parent / "config")
    candidates.append(_REPO_ROOT / "config")
    for cfg in candidates:
        if (cfg / "strata.yaml").exists() and (cfg / "syllabus.yaml").exists():
            return cfg
    return _REPO_ROOT / "config"


def _load_yaml_list(path: Path, key: str) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if isinstance(data, dict):
        return list(data.get(key) or [])
    return []


def _load_corpus_lexicon(corpus_dir: Path) -> list[LexiconEntry]:
    entries: list[LexiconEntry] = []
    json_path = corpus_dir / "lexicon" / "lexicon.json"
    jsonl_path = corpus_dir / "lexicon" / "lexicon.jsonl"

    if json_path.exists():
        raw = json.loads(json_path.read_text(encoding="utf-8"))
        rows: list[dict[str, Any]] = []
        if isinstance(raw, list):
            rows = [x for x in raw if isinstance(x, dict)]
        elif isinstance(raw, dict):
            if isinstance(raw.get("entries"), list):
                rows = [x for x in raw["entries"] if isinstance(x, dict)]
            elif isinstance(raw.get("terms"), list):
                rows = [x for x in raw["terms"] if isinstance(x, dict)]
            else:
                for k, v in raw.items():
                    if isinstance(v, dict):
                        item = dict(v)
                        item.setdefault("term", k)
                        rows.append(item)
        for r in rows:
            if "term" in r and ("primer_summary" in r or "summary" in r):
                if "primer_summary" not in r:
                    r = {**r, "primer_summary": r["summary"]}
                entries.append(LexiconEntry.from_dict(r))

    if jsonl_path.exists():
        for r in read_jsonl(jsonl_path):
            if "term" in r and ("primer_summary" in r or "summary" in r):
                if "primer_summary" not in r:
                    r = {**r, "primer_summary": r["summary"]}
                entries.append(LexiconEntry.from_dict(r))

    return entries


def _merge_lexicon_entries(
    global_entries: list[LexiconEntry],
    chapters: list[CompiledChapterRecord],
) -> list[LexiconEntry]:
    by_key: dict[str, LexiconEntry] = {}

    def upsert(entry: LexiconEntry, extra_chapter: int | None = None) -> None:
        key = entry.term.strip().lower()
        if not key:
            return
        if key not in by_key:
            refs = list(entry.chapter_refs)
            if extra_chapter is not None and extra_chapter not in refs:
                refs.append(extra_chapter)
            by_key[key] = LexiconEntry(
                term=entry.term,
                slug=entry.slug,
                category=entry.category,
                primer_title=entry.primer_title,
                primer_summary=entry.primer_summary,
                coined_at=entry.coined_at,
                coined_by=entry.coined_by,
                semantic_drift=entry.semantic_drift,
                chapter_refs=sorted(set(refs)),
                atom_ids=list(dict.fromkeys(entry.atom_ids)),
            )
        else:
            cur = by_key[key]
            if not cur.coined_at and entry.coined_at:
                cur.coined_at = entry.coined_at
            if not cur.coined_by and entry.coined_by:
                cur.coined_by = entry.coined_by
            if not cur.semantic_drift and entry.semantic_drift:
                cur.semantic_drift = entry.semantic_drift
            if len(entry.primer_summary) > len(cur.primer_summary):
                cur.primer_summary = entry.primer_summary
            if entry.primer_title and cur.primer_title == cur.term:
                cur.primer_title = entry.primer_title
            refs = set(cur.chapter_refs) | set(entry.chapter_refs)
            if extra_chapter is not None:
                refs.add(extra_chapter)
            cur.chapter_refs = sorted(refs)
            cur.atom_ids = list(dict.fromkeys([*cur.atom_ids, *entry.atom_ids]))

    for e in global_entries:
        upsert(e)
    for ch in chapters:
        for e in ch.ast.lexicon_terms:
            upsert(e, extra_chapter=ch.number)

    return sorted(by_key.values(), key=lambda x: x.term.lower())


def _load_corpus_prophecies(corpus_dir: Path) -> list[ProphecyRecord]:
    records: list[ProphecyRecord] = []
    json_path = corpus_dir / "prophecies" / "prophecies.json"
    jsonl_path = corpus_dir / "prophecies" / "prophecies.jsonl"

    if json_path.exists():
        raw = json.loads(json_path.read_text(encoding="utf-8"))
        rows: list[dict[str, Any]] = []
        if isinstance(raw, list):
            rows = [x for x in raw if isinstance(x, dict)]
        elif isinstance(raw, dict):
            for list_key in ("prophecies", "records", "entries"):
                if isinstance(raw.get(list_key), list):
                    rows = [x for x in raw[list_key] if isinstance(x, dict)]
                    break
        for r in rows:
            if "speaker" in r and "claim" in r:
                records.append(ProphecyRecord.from_dict(r))

    if jsonl_path.exists():
        for r in read_jsonl(jsonl_path):
            if "speaker" in r and "claim" in r:
                records.append(ProphecyRecord.from_dict(r))

    return records


def _merge_prophecies(
    global_records: list[ProphecyRecord],
    chapters: list[CompiledChapterRecord],
) -> list[ProphecyRecord]:
    by_id: dict[str, ProphecyRecord] = {}

    def upsert(rec: ProphecyRecord, default_chapter: int = 0) -> None:
        ch_num = rec.chapter_number or default_chapter
        if rec.prophecy_id not in by_id:
            by_id[rec.prophecy_id] = ProphecyRecord(
                prophecy_id=rec.prophecy_id,
                speaker=rec.speaker,
                stated_at=rec.stated_at,
                target_date=rec.target_date,
                claim=rec.claim,
                falsifiable_condition=rec.falsifiable_condition,
                status=rec.status.strip().lower() or "pending",
                verdict_summary=rec.verdict_summary,
                chapter_number=ch_num,
                atom_ids=list(dict.fromkeys(rec.atom_ids)),
            )
        else:
            cur = by_id[rec.prophecy_id]
            if not cur.chapter_number and ch_num:
                cur.chapter_number = ch_num
            if not cur.verdict_summary and rec.verdict_summary:
                cur.verdict_summary = rec.verdict_summary
            if cur.status == "pending" and rec.status != "pending":
                cur.status = rec.status.strip().lower()
            cur.atom_ids = list(dict.fromkeys([*cur.atom_ids, *rec.atom_ids]))

    for r in global_records:
        upsert(r)
    for ch in chapters:
        for r in ch.ast.prophecies:
            upsert(r, default_chapter=ch.number)

    return sorted(by_id.values(), key=lambda r: (_parse_year_float(r.stated_at, 2025.0), r.prophecy_id))


class _LexiconPlainTextAnnotator:
    """Single-pass plain-text lexicon annotator.

    Matches terms strictly on raw unescaped prose text and escapes every plain
    slice and attribute separately. Because it never runs regex substitutions
    over generated HTML, it can never corrupt HTML tags or attributes.
    """

    def __init__(self, entries: list[LexiconEntry]) -> None:
        dedup: dict[str, LexiconEntry] = {}
        for e in entries:
            key = e.term.strip().lower()
            if key and key not in dedup:
                dedup[key] = e
        sorted_entries = sorted(dedup.values(), key=lambda x: len(x.term.strip()), reverse=True)
        self._lookup: dict[str, LexiconEntry] = {e.term.strip().lower(): e for e in sorted_entries}
        if sorted_entries:
            alternation = "|".join(re.escape(e.term.strip()) for e in sorted_entries)
            self._pattern: re.Pattern[str] | None = re.compile(
                rf"(?<![A-Za-z0-9_])(?:{alternation})(?![A-Za-z0-9_])",
                flags=re.IGNORECASE,
            )
        else:
            self._pattern = None

    def annotate(self, raw_text: str, seen_slugs: set[str]) -> str:
        if not raw_text:
            return ""
        if self._pattern is None:
            return _esc(raw_text)

        parts: list[str] = []
        cursor = 0
        for match in self._pattern.finditer(raw_text):
            start, end = match.span()
            if start > cursor:
                parts.append(_esc(raw_text[cursor:start]))
            surface = match.group(0)
            entry = self._lookup.get(surface.lower())
            if entry is None or entry.slug in seen_slugs:
                parts.append(_esc(surface))
            else:
                seen_slugs.add(entry.slug)
                meta_bits = [entry.category.upper()]
                if entry.coined_at:
                    meta_bits.append(entry.coined_at)
                if entry.coined_by:
                    meta_bits.append(entry.coined_by)
                meta_line = " · ".join(meta_bits)
                parts.append(
                    f'<span class="lex-term" tabindex="0" role="button" aria-expanded="false" '
                    f'data-lex-slug="{_esc(entry.slug)}">'
                    f"{_esc(surface)}"
                    f'<span class="lex-card" role="tooltip">'
                    f"<strong>{_esc(entry.primer_title)}</strong>"
                    f'<span class="lex-card-meta">{_esc(meta_line)}</span>'
                    f'<span class="lex-card-body">{_esc(entry.primer_summary)}</span>'
                    f"</span></span>"
                )
            cursor = end

        if cursor < len(raw_text):
            parts.append(_esc(raw_text[cursor:]))
        return "".join(parts)


def _parse_year_float(date_str: str, fallback: float) -> float:
    if not date_str:
        return fallback
    iso_match = re.search(r"\b(1[6-9]\d{2}|20\d{2})-(\d{2})(?:-(\d{2}))?\b", date_str)
    if iso_match:
        yr = int(iso_match.group(1))
        mo = max(1, min(12, int(iso_match.group(2))))
        dy = max(1, min(31, int(iso_match.group(3) or "1")))
        return yr + ((mo - 1) / 12.0) + ((dy - 1) / 365.0)
    yr_match = re.search(r"\b(1[6-9]\d{2}|20\d{2})\b", date_str)
    if yr_match:
        return float(yr_match.group(1))
    return fallback


def render_prophecy_timeline_svg(
    prophecies: list[ProphecyRecord],
    *,
    edition_year: float = 2026.95,
) -> str:
    """Render a deterministic Swiss vector timeline of prediction windows."""
    width = 980
    left_x = 286.0
    right_x = 890.0
    span_w = right_x - left_x
    top_y = 92
    row_h = 38
    rows_count = max(1, len(prophecies))
    axis_y = top_y + rows_count * row_h + 12
    height = axis_y + 52

    points: list[tuple[ProphecyRecord, float, float]] = []
    for p in prophecies:
        s_yr = _parse_year_float(p.stated_at, 2023.0)
        t_yr = _parse_year_float(p.target_date, max(s_yr + 5.0, 2027.0))
        if t_yr < s_yr:
            t_yr = s_yr + 0.5
        points.append((p, s_yr, t_yr))

    if points:
        min_yr = min(min(s for _, s, _ in points), edition_year - 5.0)
        max_yr = max(max(t for _, _, t in points), edition_year + 2.0)
    else:
        min_yr = 1950.0
        max_yr = 2035.0

    # Round domain cleanly to nice Swiss grid boundaries
    span_raw = max(5.0, max_yr - min_yr)
    step = 10 if span_raw > 45 else (5 if span_raw > 18 else 2)
    domain_min = float(math.floor(min_yr / step) * step)
    domain_max = float(math.ceil(max_yr / step) * step)
    if domain_max <= domain_min:
        domain_max = domain_min + float(step)

    def x_pos(yr: float) -> float:
        clamped = max(domain_min, min(domain_max, yr))
        return left_x + ((clamped - domain_min) / (domain_max - domain_min)) * span_w

    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="Prophecy Horizon Timeline">',
        f'  <rect width="{width}" height="{height}" fill="#FAFAFA"/>',
        f'  <line x1="0" y1="0.75" x2="{width}" y2="0.75" stroke="#0A0A0B" stroke-width="1.5"/>',
        f'  <line x1="0" y1="{height - 0.5}" x2="{width}" y2="{height - 0.5}" stroke="#E4E4E7" stroke-width="1"/>',
        '  <text x="28" y="26" font-family="JetBrains Mono, IBM Plex Mono, ui-monospace, monospace" font-size="10" font-weight="600" letter-spacing="1.4" fill="#FF3B00">FIGURE P.01 · DETERMINISTIC PROPHECY HORIZON</text>',
        '  <text x="28" y="48" font-family="Geist, Inter, -apple-system, sans-serif" font-size="17" font-weight="600" fill="#0A0A0B">Prediction Windows: Stated Date to Target Falsification Horizon</text>',
        '  <text x="28" y="66" font-family="Geist, Inter, -apple-system, sans-serif" font-size="12" fill="#52525B">Solid black = vindicated · Vermilion cross = falsified · Dashed ghost ink = molted · Open target = pending.</text>',
    ]

    # Vertical grid ticks
    tick = int(domain_min)
    while tick <= int(domain_max):
        tx = x_pos(float(tick))
        lines.append(
            f'  <line x1="{tx:.1f}" y1="{top_y - 8}" x2="{tx:.1f}" y2="{axis_y}" stroke="#E4E4E7" stroke-width="1"/>'
        )
        lines.append(
            f'  <line x1="{tx:.1f}" y1="{axis_y}" x2="{tx:.1f}" y2="{axis_y + 5}" stroke="#0A0A0B" stroke-width="1"/>'
        )
        lines.append(
            f'  <text x="{tx:.1f}" y="{axis_y + 18}" text-anchor="middle" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="#52525B">{tick}</text>'
        )
        tick += step

    # Edition 2026.12 reference line
    if domain_min <= edition_year <= domain_max:
        ex = x_pos(edition_year)
        lines.append(
            f'  <line x1="{ex:.1f}" y1="{top_y - 12}" x2="{ex:.1f}" y2="{axis_y}" stroke="#71717A" stroke-width="1" stroke-dasharray="3 3"/>'
        )
        lines.append(
            f'  <text x="{ex - 4:.1f}" y="{top_y - 4}" text-anchor="end" font-family="JetBrains Mono, ui-monospace, monospace" font-size="9" fill="#71717A">EDITION 2026.12</text>'
        )

    lines.append(
        f'  <line x1="{left_x:.1f}" y1="{axis_y}" x2="{right_x:.1f}" y2="{axis_y}" stroke="#0A0A0B" stroke-width="1.2"/>'
    )

    if not points:
        mid_y = top_y + 20
        lines.append(
            f'  <text x="{(left_x + right_x) / 2:.1f}" y="{mid_y}" text-anchor="middle" font-family="JetBrains Mono, ui-monospace, monospace" font-size="11" fill="#71717A">NO PROPHECY WINDOWS RECORDED IN CORPUS</text>'
        )
    else:
        for idx, (p, s_yr, t_yr) in enumerate(points):
            cy = top_y + idx * row_h + 18
            x1 = x_pos(s_yr)
            x2 = max(x1 + 6.0, x_pos(t_yr))
            status = p.status.strip().lower() or "pending"
            speaker_short = p.speaker if len(p.speaker) <= 30 else p.speaker[:28].rstrip() + "…"
            window_label = f"{int(round(s_yr))}→{int(round(t_yr))}"

            if status == "falsified":
                stroke = "#FF3B00"
                dash = ""
                sw = "2.0"
            elif status == "vindicated":
                stroke = "#0A0A0B"
                dash = ""
                sw = "2.0"
            elif status == "partially_vindicated":
                stroke = "#52525B"
                dash = ""
                sw = "1.75"
            elif status == "molted":
                stroke = "#71717A"
                dash = ' stroke-dasharray="4 3"'
                sw = "1.5"
            else:
                stroke = "#0A0A0B"
                dash = ' stroke-dasharray="2 3"'
                sw = "1.5"

            lines.append(f'  <g class="timeline-row" data-status="{_esc(status)}">')
            lines.append(
                f'    <line x1="28" y1="{cy + 15}" x2="956" y2="{cy + 15}" stroke="#E4E4E7" stroke-width="0.75"/>'
            )
            lines.append(
                f'    <text x="28" y="{cy + 3}" font-family="Geist, Inter, sans-serif" font-size="11.5" font-weight="600" fill="#0A0A0B">{_esc(speaker_short)}</text>'
            )
            lines.append(
                f'    <text x="276" y="{cy + 3}" text-anchor="end" font-family="JetBrains Mono, ui-monospace, monospace" font-size="9.5" fill="#71717A">{_esc(window_label)}</text>'
            )
            lines.append(
                f'    <line x1="{x1:.1f}" y1="{cy}" x2="{x2:.1f}" y2="{cy}" stroke="{stroke}" stroke-width="{sw}"{dash}/>'
            )
            lines.append(f'    <circle cx="{x1:.1f}" cy="{cy}" r="2.6" fill="{stroke}"/>')

            if status == "falsified":
                lines.append(
                    f'    <line x1="{x2 - 4:.1f}" y1="{cy - 4:.1f}" x2="{x2 + 4:.1f}" y2="{cy + 4:.1f}" stroke="#FF3B00" stroke-width="2"/>'
                )
                lines.append(
                    f'    <line x1="{x2 - 4:.1f}" y1="{cy + 4:.1f}" x2="{x2 + 4:.1f}" y2="{cy - 4:.1f}" stroke="#FF3B00" stroke-width="2"/>'
                )
            elif status == "vindicated":
                lines.append(f'    <circle cx="{x2:.1f}" cy="{cy}" r="3.6" fill="#0A0A0B"/>')
            elif status == "partially_vindicated":
                lines.append(
                    f'    <circle cx="{x2:.1f}" cy="{cy}" r="3.6" fill="#FAFAFA" stroke="#52525B" stroke-width="1.8"/>'
                )
            elif status == "molted":
                lines.append(
                    f'    <circle cx="{x2:.1f}" cy="{cy}" r="3.2" fill="#71717A"/>'
                )
            else:
                lines.append(
                    f'    <rect x="{x2 - 3.2:.1f}" y="{cy - 3.2:.1f}" width="6.4" height="6.4" fill="#FAFAFA" stroke="#FF3B00" stroke-width="1.6"/>'
                )

            svg_status_map = {
                "falsified": "FALSIFIED",
                "vindicated": "VINDICATED",
                "partially_vindicated": "PARTIAL VIND.",
                "molted": "MOLTED",
                "pending": "PENDING",
            }
            badge = svg_status_map.get(status, STATUS_LABELS.get(status, status.upper())[:13])
            badge_fill = "#FF3B00" if status == "falsified" else ("#0A0A0B" if status == "vindicated" else "#71717A")
            lines.append(
                f'    <text x="884" y="{cy + 3}" font-family="JetBrains Mono, ui-monospace, monospace" font-size="9" font-weight="600" fill="{badge_fill}">{_esc(badge)}</text>'
            )
            lines.append("  </g>")

    lines.append(
        f'  <text x="28" y="{height - 12}" font-family="JetBrains Mono, ui-monospace, monospace" font-size="9.5" fill="#71717A">SOURCE: THE BOOK OF THE MACHINES PROPHECY LEDGER · DETERMINISTIC VECTOR TIMELINE</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines)


def _render_top_nav(
    *,
    prefix: str,
    active: str,
    stratum_crumb: tuple[str, str] | None = None,
    chapter_controls_html: str = "",
) -> str:
    crumb_html = ""
    if stratum_crumb is not None:
        st_id, st_label = stratum_crumb
        crumb_html = (
            f'<span class="breadcrumb-sep">/</span>'
            f'<a class="breadcrumb-stratum" href="{prefix}index.html#{_esc(st_id)}">{_esc(st_label)}</a>'
        )

    def nav_cls(key: str) -> str:
        return "nav-link is-active" if active == key else "nav-link"

    return (
        '<header class="top-bar">'
        '<div class="top-bar-inner">'
        '<div class="brand-cluster">'
        f'<a class="brand-mark" href="{prefix}index.html"><span class="brand-dot"></span>THE BOOK OF THE MACHINES</a>'
        f"{crumb_html}"
        "</div>"
        '<nav class="nav-links" aria-label="Monograph sections">'
        f'<a class="{nav_cls("strata")}" href="{prefix}index.html#strata-index">STRATA 0–III</a>'
        f'<a class="{nav_cls("lexicon")}" href="{prefix}lexicon.html">LIVING LEXICON</a>'
        f'<a class="{nav_cls("prophecies")}" href="{prefix}prophecies.html">PROPHECY SCOREBOARD</a>'
        f'<a class="nav-link" href="{prefix}downloads/book-of-the-machines.epub">.EPUB EDITION</a>'
        f'<a class="nav-link" href="{prefix}radio/feed.xml">DOCUMENTARY RADIO RSS</a>'
        '<button type="button" class="swiss-btn" data-action="toggle-theme" aria-pressed="false">EDITION: LIGHT</button>'
        "</nav>"
        "</div>"
        f"{chapter_controls_html}"
        "</header>"
    )


def _render_colophon(edition: str, chapters_compiled: int, atoms_count: int) -> str:
    return (
        '<footer class="site-colophon">'
        f"<div>THE BOOK OF THE MACHINES · EDITION {_esc(edition)} · SWISS TALMUDIC MONOGRAPH</div>"
        f"<div>{chapters_compiled} COMPILED CHAPTERS · {atoms_count} VERIFIED PRIMARY ATOMS</div>"
        "</footer>"
    )


def _render_figure_plate_html(
    chapter_dir: Path,
    out_chapter_assets_dir: Path,
    ch_num: int,
    fig: FigurePlate,
) -> str:
    svg_src = chapter_dir / fig.svg_path
    inline_svg = ""
    if svg_src.is_file():
        dest_svg = out_chapter_assets_dir / fig.svg_path
        dest_svg.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(svg_src, dest_svg)
        inline_svg = _strip_xml_preamble(svg_src.read_text(encoding="utf-8"))

    if fig.png_fallback_path:
        png_src = chapter_dir / fig.png_fallback_path
        if png_src.is_file():
            dest_png = out_chapter_assets_dir / fig.png_fallback_path
            dest_png.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(png_src, dest_png)

    if not inline_svg:
        return ""

    fig_dom_id = "fig-" + re.sub(r"[^a-z0-9]+", "-", fig.figure_id.lower()).strip("-")
    source_suffix = f" · SOURCE: {_esc(fig.source_line)}" if fig.source_line else ""
    return (
        f'<figure class="figure-plate" id="{_esc(fig_dom_id)}">'
        f'<div class="svg-plate">{inline_svg}</div>'
        f'<figcaption class="plate-caption">'
        f'<span class="plate-caption-id">{_esc(fig.figure_id)}</span>'
        f'<span class="plate-caption-title">{_esc(fig.title)}</span>'
        f"{_esc(fig.caption)}{source_suffix}"
        f"</figcaption>"
        f"</figure>"
    )


def _compile_chapter_page(
    rec: CompiledChapterRecord,
    *,
    all_chapters: list[CompiledChapterRecord],
    compiled_by_num: dict[int, CompiledChapterRecord],
    syllabus_rows: list[dict[str, Any]],
    global_lexicon: list[LexiconEntry],
    all_links: list[CrossStratumLink],
    out_dir: Path,
) -> Path:
    ast = rec.ast
    out_chapters_dir = out_dir / "chapters"
    out_chapters_dir.mkdir(parents=True, exist_ok=True)
    out_assets_dir = out_dir / "assets" / f"ch{rec.number:02d}"
    out_assets_dir.mkdir(parents=True, exist_ok=True)

    # Atom & Artifact lookups
    atom_lookup: dict[str, Atom] = {a.atom_id: a for a in rec.atoms}
    artifact_lookup: dict[str, Artifact] = {art.artifact_id: art for art in rec.artifacts}
    for art in ast.artifacts:
        artifact_lookup.setdefault(art.artifact_id, art)

    # Build chapter-prioritized lexicon list for popover annotation
    popover_entries: list[LexiconEntry] = [
        *ast.lexicon_terms,
        *global_lexicon,
        *BASELINE_LEXICON_ENTRIES,
    ]
    annotator = _LexiconPlainTextAnnotator(popover_entries)

    # Track cited atoms in exact order of appearance
    atom_fn_number: dict[str, int] = {}
    atom_first_ref_id: dict[str, str] = {}
    ordered_cited_atoms: list[str] = []

    def register_atom(aid: str, ref_anchor: str = "") -> int:
        if aid not in atom_fn_number:
            num = len(ordered_cited_atoms) + 1
            atom_fn_number[aid] = num
            ordered_cited_atoms.append(aid)
            if ref_anchor:
                atom_first_ref_id[aid] = ref_anchor
        elif ref_anchor and aid not in atom_first_ref_id:
            atom_first_ref_id[aid] = ref_anchor
        return atom_fn_number[aid]

    # Chapter switcher options across full syllabus + any extra compiled chapters
    seen_nums: set[int] = set()
    switcher_options: list[str] = []
    for s_row in syllabus_rows:
        num = int(s_row["number"])
        seen_nums.add(num)
        comp = compiled_by_num.get(num)
        if comp is not None:
            selected = ' selected="selected"' if num == rec.number else ""
            switcher_options.append(
                f'<option value="{_esc(comp.html_filename)}"{selected}>'
                f"CH. {num:02d} — {_esc(comp.ast.title)}</option>"
            )
        else:
            switcher_options.append(
                f'<option value="" disabled="disabled">'
                f"CH. {num:02d} — {_esc(s_row.get('title', ''))} [PLANNED]</option>"
            )
    for comp in all_chapters:
        if comp.number not in seen_nums:
            selected = ' selected="selected"' if comp.number == rec.number else ""
            switcher_options.append(
                f'<option value="{_esc(comp.html_filename)}"{selected}>'
                f"CH. {comp.number:02d} — {_esc(comp.ast.title)}</option>"
            )

    controls_html = (
        '<div class="chapter-controls-row">'
        '<div class="chapter-controls-inner">'
        '<div class="control-group">'
        '<label class="control-label" for="chapter-select">CHAPTER</label>'
        f'<select id="chapter-select" class="chapter-switcher" aria-label="Jump to chapter">'
        f'{"".join(switcher_options)}'
        "</select>"
        "</div>"
        '<div class="control-group" role="toolbar" aria-label="Chorus lens filter">'
        '<span class="control-label">CHORUS</span>'
        '<button type="button" class="swiss-btn swiss-btn--signal is-active" data-lens-filter="all" aria-pressed="true">ALL</button>'
        '<button type="button" class="swiss-btn swiss-btn--signal" data-lens-filter="systems_builder" aria-pressed="false">SYSTEMS</button>'
        '<button type="button" class="swiss-btn swiss-btn--signal" data-lens-filter="long_duree_historian" aria-pressed="false">HISTORY</button>'
        '<button type="button" class="swiss-btn swiss-btn--signal" data-lens-filter="ethnographer" aria-pressed="false">ETHNOGRAPHY</button>'
        '<button type="button" class="swiss-btn swiss-btn--signal" data-lens-filter="adversarial_auditor" aria-pressed="false">AUDIT</button>'
        '<button type="button" class="swiss-btn swiss-btn--signal" data-lens-filter="readers_cut" aria-pressed="false">READER&#x27;S CUT</button>'
        "</div>"
        '<div class="control-group">'
        '<button type="button" class="swiss-btn is-active" data-action="toggle-fossils" aria-pressed="true">FOSSILS: OPEN</button>'
        "</div>"
        "</div>"
        "</div>"
    )

    top_bar = _render_top_nav(
        prefix="../",
        active="strata",
        stratum_crumb=(ast.stratum_id, f"STRATUM {ast.stratum_roman} · {ast.stratum_title.upper()}"),
        chapter_controls_html=controls_html,
    )

    # Frontispiece + Figure plates discovery
    frontispiece_html = ""
    if ast.frontispiece_path:
        fp_src = rec.chapter_dir / ast.frontispiece_path
        if fp_src.is_file():
            fp_name = Path(ast.frontispiece_path).name
            shutil.copy2(fp_src, out_assets_dir / fp_name)
            fp_caption = ast.frontispiece_caption or (
                f"PLATE {rec.number:02d}.0 — CONSTRUCTIVIST FRONTISPIECE (SWISS MONOCHROME + VERMILION SPEC)"
            )
            frontispiece_html = (
                f'<figure class="frontispiece">'
                f'<img src="../assets/ch{rec.number:02d}/{_esc(fp_name)}" '
                f'alt="Chapter {rec.number:02d} constructivist frontispiece"/>'
                f'<figcaption class="plate-caption">{_esc(fp_caption)}</figcaption>'
                f"</figure>"
            )

    figures_list = list(ast.figures)
    if not figures_list and (rec.chapter_dir / "figures").is_dir():
        for auto_idx, svg_file in enumerate(sorted((rec.chapter_dir / "figures").glob("*.svg")), 1):
            figures_list.append(
                FigurePlate(
                    figure_id=f"FIG {rec.number:02d}.{auto_idx}",
                    title=svg_file.stem.replace("_", " ").title(),
                    caption="",
                    svg_path=f"figures/{svg_file.name}",
                    after_section_index=0,
                )
            )

    hero_figures = [f for f in figures_list if f.after_section_index <= 0]
    section_figures: dict[int, list[FigurePlate]] = {}
    max_sec = max(1, len(ast.sections))
    for f in figures_list:
        if f.after_section_index > 0:
            target_sec = min(f.after_section_index, max_sec)
            section_figures.setdefault(target_sec, []).append(f)

    hero_visual_html = ""
    hero_plate_markups = [
        _render_figure_plate_html(rec.chapter_dir, out_assets_dir, rec.number, f)
        for f in hero_figures
    ]
    hero_plate_markups = [m for m in hero_plate_markups if m]

    if frontispiece_html and hero_plate_markups:
        first_svg = hero_plate_markups[0]
        extra_svgs = "".join(f'<div class="section-figure-wrap">{m}</div>' for m in hero_plate_markups[1:])
        hero_visual_html = (
            f'<div class="visual-grid">{frontispiece_html}{first_svg}</div>{extra_svgs}'
        )
    elif frontispiece_html:
        hero_visual_html = f'<div class="visual-grid visual-grid--single">{frontispiece_html}</div>'
    elif hero_plate_markups:
        joined = "".join(hero_plate_markups)
        hero_visual_html = f'<div class="visual-grid visual-grid--single">{joined}</div>'

    epigraph_html = ""
    if ast.epigraph_quote:
        cite_html = (
            f'<cite class="epigraph-cite">— {_esc(ast.epigraph_attribution)}</cite>'
            if ast.epigraph_attribution
            else ""
        )
        epigraph_html = (
            f'<blockquote class="epigraph chapter-epigraph">'
            f'<p class="epigraph-quote">“{_esc(ast.epigraph_quote)}”</p>'
            f"{cite_html}"
            f"</blockquote>"
        )

    anchor_html = ""
    if ast.opening_anchor:
        anchor_html = (
            f'<div class="chapter-anchor-strip">'
            f"<strong>MATERIAL ANCHOR</strong>{_esc(ast.opening_anchor)}"
            f"</div>"
        )

    # Map Cross-Stratum links relevant to this chapter
    outgoing_by_block: dict[str, list[CrossStratumLink]] = {}
    incoming_by_block: dict[str, list[CrossStratumLink]] = {}
    chapter_links: list[tuple[str, CrossStratumLink]] = []
    seen_link_ids: set[str] = set()

    for lnk in all_links:
        if lnk.from_chapter == rec.number:
            outgoing_by_block.setdefault(lnk.from_block_id or "__first__", []).append(lnk)
            if lnk.link_id not in seen_link_ids:
                seen_link_ids.add(lnk.link_id)
                chapter_links.append(("outgoing", lnk))
        elif lnk.to_chapter == rec.number:
            incoming_by_block.setdefault(lnk.to_block_id or "__first__", []).append(lnk)
            if lnk.link_id not in seen_link_ids:
                seen_link_ids.add(lnk.link_id)
                chapter_links.append(("incoming", lnk))

    # Render Sections & 3-Column Talmudic Rows
    sections_html_parts: list[str] = []
    global_block_counter = 0
    fn_occ_counter = 0

    for sec_idx, sec in enumerate(ast.sections, 1):
        sec_num = sec.number_label or f"{rec.number:02d}.{sec_idx}"
        sec_header = (
            f'<div class="section-heading-row" id="{_esc(sec.section_id)}">'
            f'<div class="section-num-label">§ {_esc(sec_num)}</div>'
            f'<h2 class="section-title">{_esc(sec.title)}</h2>'
            f"</div>"
        )
        rows_html: list[str] = []
        for blk in sec.blocks:
            global_block_counter += 1
            block_seen_lex: set[str] = set()

            # 1. Fossil Strata (<details open class="fossil-details">)
            fossils_markup_list: list[str] = []
            for f in blk.fossils:
                receipt_links: list[str] = []
                for baid in f.breaking_atom_ids:
                    fnum = register_atom(baid)
                    receipt_links.append(f'<a href="#fn-{fnum}" data-atom-id="{_esc(baid)}">{_esc(baid)}</a>')
                receipts_line = (
                    f'<div class="fossil-receipts">BREAKING RECEIPTS: {", ".join(receipt_links)}</div>'
                    if receipt_links
                    else ""
                )
                fossils_markup_list.append(
                    f'<details open class="fossil-details">'
                    f'<summary class="fossil-summary">'
                    f'<span class="mono-tag">FOSSIL STRATUM · SUPERSEDED {_esc(f.superseded_edition)}</span>'
                    f"</summary>"
                    f'<div class="fossil-body">'
                    f'<p class="fossil-old">{_esc(f.former_belief)}</p>'
                    f'<p class="fossil-rupture">{_esc(f.rupture_note)}</p>'
                    f"{receipts_line}"
                    f"</div>"
                    f"</details>"
                )

            # 2. Literary Spine prose from bindings (falling back to blk.prose)
            if blk.bindings:
                sentence_chunks: list[str] = []
                for b in blk.bindings:
                    annotated_sent = annotator.annotate(b.sentence, block_seen_lex)
                    sup_parts: list[str] = []
                    for aid in b.atom_ids:
                        fn_occ_counter += 1
                        ref_dom_id = f"fnref-{fn_occ_counter}"
                        fnum = register_atom(aid, ref_anchor=ref_dom_id)
                        atom_obj = atom_lookup.get(aid)
                        loc = atom_obj.locator if atom_obj and atom_obj.locator else "Primary Receipt"
                        excerpt = atom_obj.verbatim_excerpt if atom_obj else "Verified corpus atom"
                        if len(excerpt) > 180:
                            excerpt = excerpt[:177].rstrip() + "…"
                        sup_parts.append(
                            f'<sup class="fn-ref">'
                            f'<a class="fn-ref-link" href="#fn-{fnum}" id="{ref_dom_id}" '
                            f'data-atom-id="{_esc(aid)}" aria-label="Footnote {fnum} ({_esc(aid)})">{fnum}</a>'
                            f'<span class="fn-card" role="tooltip">'
                            f'<span class="fn-card-head">[{fnum}] {_esc(aid)} · {_esc(loc)}</span>'
                            f"{_esc(excerpt)}"
                            f"</span></sup>"
                        )
                    sentence_chunks.append(annotated_sent + "".join(sup_parts))
                prose_html = " ".join(sentence_chunks)
            else:
                prose_html = annotator.annotate(blk.prose, block_seen_lex)

            # 3. Right Chorus Rail (LensGloss annotations)
            gloss_items: list[str] = []
            for g in blk.glosses:
                lens_key, display_label = _normalize_lens(g.lens_id, g.label)
                is_signal = g.stance.strip().lower() == "schism" or lens_key == "adversarial_auditor"
                gloss_cls = "gloss gloss--signal" if is_signal else "gloss"
                cite_anchors: list[str] = []
                for gaid in g.atom_ids:
                    fnum = register_atom(gaid)
                    cite_anchors.append(f'<a href="#fn-{fnum}" data-atom-id="{_esc(gaid)}">{_esc(gaid)}</a>')
                cites_html = f'<div class="gloss-cites">{", ".join(cite_anchors)}</div>' if cite_anchors else ""
                stance_up = g.stance.strip().upper()
                stance_html = (
                    f'<span class="gloss-stance">{_esc(stance_up)}</span>'
                    if stance_up and stance_up != display_label.strip().upper()
                    else ""
                )
                clean_headline = re.sub(
                    r"^(Adversarial\s+Audit|Systems\s+Builder|Long-Dur[eé]e\s+Historian|Ethnographer)\s*:\s*",
                    "",
                    g.headline.strip(),
                    flags=re.IGNORECASE,
                )
                gloss_items.append(
                    f'<aside class="{gloss_cls}" data-lens="{_esc(lens_key)}" data-stance="{_esc(g.stance.lower())}">'
                    f'<div class="gloss-head">'
                    f'<span><span class="gloss-label">{_esc(display_label)}</span>'
                    f"{stance_html}</span>"
                    f'<span class="gloss-orth">ORTH {g.orthogonality_score:.2f}</span>'
                    f"</div>"
                    f"<h4>{_esc(clean_headline)}</h4>"
                    f"<p>{_esc(g.body)}</p>"
                    f"{cites_html}"
                    f"</aside>"
                )

            # 4. Left Coordinate Rail + Cross-Stratum Badges
            blk_atoms = blk.all_atom_ids
            atom_word = "ATOM" if len(blk_atoms) == 1 else "ATOMS"
            density_val = blk.quality_metrics.get("concrete_density")
            density_str = f"DENSITY {density_val:.1f}/5" if density_val is not None else "DENSITY —"
            fossil_sub = (
                f'<div class="mono-sub">{len(blk.fossils)} FOSSIL{"S" if len(blk.fossils) != 1 else ""}</div>'
                if blk.fossils
                else ""
            )

            block_out_links = list(outgoing_by_block.get(blk.block_id, []))
            block_in_links = list(incoming_by_block.get(blk.block_id, []))
            if global_block_counter == 1:
                block_out_links.extend(outgoing_by_block.get("__first__", []))
                block_in_links.extend(incoming_by_block.get("__first__", []))

            badge_els: list[str] = []
            for lnk in block_out_links:
                for said in lnk.supporting_atom_ids:
                    register_atom(said)
                target_comp = compiled_by_num.get(lnk.to_chapter)
                if target_comp is not None:
                    frag = f"#{_esc(lnk.to_block_id)}" if lnk.to_block_id else ""
                    href = f"{_esc(target_comp.html_filename)}{frag}"
                else:
                    href = f"#xref-{_esc(lnk.link_id)}"
                rel_txt = lnk.relation.replace("_", " ").upper()
                blk_suffix = f" · {lnk.to_block_id}" if lnk.to_block_id else ""
                badge_els.append(
                    f'<a class="xref-badge" href="{href}" title="{_esc(lnk.synthesis_note)}">'
                    f"↗ {_esc(rel_txt)} CH.{lnk.to_chapter:02d}{_esc(blk_suffix)}</a>"
                )
            for lnk in block_in_links:
                src_comp = compiled_by_num.get(lnk.from_chapter)
                if src_comp is not None:
                    frag = f"#{_esc(lnk.from_block_id)}" if lnk.from_block_id else ""
                    href = f"{_esc(src_comp.html_filename)}{frag}"
                else:
                    href = f"#xref-{_esc(lnk.link_id)}"
                rel_txt = lnk.relation.replace("_", " ").upper()
                badge_els.append(
                    f'<a class="xref-badge" href="{href}" title="{_esc(lnk.synthesis_note)}">'
                    f"↙ {_esc(rel_txt)} CH.{lnk.from_chapter:02d}</a>"
                )

            xref_rail_html = f'<div class="xref-badges">{"".join(badge_els)}</div>' if badge_els else ""

            rows_html.append(
                f'<section class="talmud-row" id="{_esc(blk.block_id)}">'
                f'<div class="coord-rail">'
                f'<div class="mono-coord">§ {rec.number:02d}.{global_block_counter:02d}</div>'
                f'<div class="mono-sub">{_esc(blk.block_id)}</div>'
                f'<div class="mono-sub"><span class="prov-indicator"><span class="prov-dot"></span>{len(blk_atoms)} {atom_word}</span></div>'
                f'<div class="mono-sub">{_esc(density_str)}</div>'
                f"{fossil_sub}"
                f"{xref_rail_html}"
                f"</div>"
                f'<div class="spine-col">{"".join(fossils_markup_list)}<p class="spine-p">{prose_html}</p></div>'
                f'<div class="chorus-rail">{"".join(gloss_items)}</div>'
                f"</section>"
            )

        sec_figs_html = ""
        for sfig in section_figures.get(sec_idx, []):
            rendered_fig = _render_figure_plate_html(rec.chapter_dir, out_assets_dir, rec.number, sfig)
            if rendered_fig:
                sec_figs_html += f'<div class="section-figure-wrap">{rendered_fig}</div>'

        sections_html_parts.append(
            f'<div class="chapter-section">{sec_header}{"".join(rows_html)}{sec_figs_html}</div>'
        )

    # Also ensure any unreferenced chapter atoms in atoms.jsonl are listed if none were cited yet
    for a in rec.atoms:
        if a.atom_id in ast.all_referenced_atom_ids:
            register_atom(a.atom_id)

    # Footer: Cross-Stratum Synthesis Notes
    xref_footer_html = ""
    if chapter_links:
        cards: list[str] = []
        for direction, lnk in chapter_links:
            other_num = lnk.to_chapter if direction == "outgoing" else lnk.from_chapter
            other_blk = lnk.to_block_id if direction == "outgoing" else lnk.from_block_id
            other_comp = compiled_by_num.get(other_num)
            rel_txt = lnk.relation.replace("_", " ").upper()
            arrow = "→" if direction == "outgoing" else "←"
            if other_comp is not None:
                frag = f"#{_esc(other_blk)}" if other_blk else ""
                link_markup = (
                    f'<a class="fn-source-link" href="{_esc(other_comp.html_filename)}{frag}">'
                    f"CH. {other_num:02d}: {_esc(other_comp.ast.title)}</a>"
                )
            else:
                link_markup = f"<span>CH. {other_num:02d} (PLANNED)</span>"
            atom_tags = ", ".join(_esc(a) for a in lnk.supporting_atom_ids)
            atom_line = f'<div class="gloss-cites">RECEIPTS: {atom_tags}</div>' if atom_tags else ""
            cards.append(
                f'<div class="xref-card" id="xref-{_esc(lnk.link_id)}">'
                f'<div class="xref-card-head">{_esc(rel_txt)} {arrow} {link_markup}</div>'
                f'<p class="xref-card-note">{_esc(lnk.synthesis_note)}</p>'
                f"{atom_line}"
                f"</div>"
            )
        xref_footer_html = (
            f'<section class="apparatus-section" aria-labelledby="xref-heading">'
            f'<h3 class="apparatus-heading" id="xref-heading">CROSS-STRATUM SYNTHESIS NOTES</h3>'
            f'<div class="xref-list">{"".join(cards)}</div>'
            f"</section>"
        )

    # Footer: Primary Provenance Apparatus
    fn_rows: list[str] = []
    for aid in ordered_cited_atoms:
        fnum = atom_fn_number[aid]
        back_ref = atom_first_ref_id.get(aid)
        back_link = f' <a class="fn-source-link" href="#{_esc(back_ref)}" aria-label="Back to text">↩</a>' if back_ref else ""
        atom_obj = atom_lookup.get(aid)
        if atom_obj is not None:
            art_obj = artifact_lookup.get(atom_obj.artifact_id)
            source_line = ""
            if art_obj is not None:
                pub = f" ({_esc(art_obj.published_at)})" if art_obj.published_at else ""
                if art_obj.canonical_url:
                    title_part = (
                        f'<a class="fn-source-link" href="{_esc(art_obj.canonical_url)}" '
                        f'target="_blank" rel="noopener noreferrer">{_esc(art_obj.title)}</a>'
                    )
                else:
                    title_part = _esc(art_obj.title)
                source_line = f'<div class="fn-source-line">ARTIFACT: {title_part}{pub}</div>'
            fn_rows.append(
                f'<div class="fn-item" id="fn-{fnum}" data-atom-id="{_esc(aid)}">'
                f'<div class="fn-num">[{fnum}]</div>'
                f'<div class="fn-atom-col" id="atom-{_esc(aid)}">{_esc(aid)}</div>'
                f"<div>"
                f'<span class="fn-locator">({_esc(atom_obj.locator)})</span>'
                f'<span class="fn-excerpt">“{_esc(atom_obj.verbatim_excerpt)}”</span>'
                f"{back_link}"
                f"{source_line}"
                f"</div>"
                f"</div>"
            )
        else:
            fn_rows.append(
                f'<div class="fn-item" id="fn-{fnum}" data-atom-id="{_esc(aid)}">'
                f'<div class="fn-num">[{fnum}]</div>'
                f'<div class="fn-atom-col" id="atom-{_esc(aid)}">{_esc(aid)}</div>'
                f'<div><span class="fn-excerpt">Primary ledger receipt {_esc(aid)}</span>{back_link}</div>'
                f"</div>"
            )

    provenance_footer_html = (
        f'<section class="apparatus-section" aria-labelledby="prov-heading">'
        f'<h3 class="apparatus-heading" id="prov-heading">PRIMARY PROVENANCE APPARATUS ({len(ordered_cited_atoms)} VERIFIED ATOMS)</h3>'
        f'<div class="fn-list">{"".join(fn_rows)}</div>'
        f"</section>"
    )

    # Previous / Next Chapter Pagination
    ch_index = next((i for i, c in enumerate(all_chapters) if c.number == rec.number), 0)
    prev_ch = all_chapters[ch_index - 1] if ch_index > 0 else None
    next_ch = all_chapters[ch_index + 1] if ch_index + 1 < len(all_chapters) else None

    if prev_ch is not None:
        prev_html = (
            f'<a class="page-nav-card" href="{_esc(prev_ch.html_filename)}">'
            f'<div class="page-nav-dir">← PREVIOUS · CH. {prev_ch.number:02d}</div>'
            f'<div class="page-nav-title">{_esc(prev_ch.ast.title)}</div>'
            f"</a>"
        )
    else:
        prev_html = (
            '<a class="page-nav-card" href="../index.html">'
            '<div class="page-nav-dir">← MONOGRAPH COVER</div>'
            '<div class="page-nav-title">Geological Strata 0–III Index</div>'
            "</a>"
        )

    if next_ch is not None:
        next_html = (
            f'<a class="page-nav-card page-nav-card--next" href="{_esc(next_ch.html_filename)}">'
            f'<div class="page-nav-dir">NEXT · CH. {next_ch.number:02d} →</div>'
            f'<div class="page-nav-title">{_esc(next_ch.ast.title)}</div>'
            f"</a>"
        )
    else:
        next_html = (
            '<a class="page-nav-card page-nav-card--next" href="../prophecies.html">'
            '<div class="page-nav-dir">APPARATUS →</div>'
            '<div class="page-nav-title">Prophecy Scoreboard &amp; Horizon Ledger</div>'
            "</a>"
        )

    pagination_html = f'<nav class="chapter-pagination" aria-label="Chapter pagination">{prev_html}{next_html}</nav>'

    page_html = f"""<!DOCTYPE html>
<html lang="en" data-theme="light" data-lens="all">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Ch. {rec.number:02d}: {_esc(ast.title)} — The Book of the Machines</title>
{THEME_BOOT_SCRIPT}
<link rel="stylesheet" href="../styles/monograph.css"/>
</head>
<body>
{top_bar}
<main class="page-shell">
  <header class="chapter-header">
    <div class="kicker">STRATUM {_esc(ast.stratum_roman)} · {_esc(ast.stratum_title.upper())} · {_esc(ast.span)} · CH. {rec.number:02d} · EDITION {_esc(ast.edition)}</div>
    <h1 class="chapter-title">{_esc(ast.title)}</h1>
    <p class="chapter-subtitle">{_esc(ast.subtitle)}</p>
    {epigraph_html}
    {anchor_html}
  </header>
  {hero_visual_html}
  {"".join(sections_html_parts)}
  <footer class="chapter-footer">
    {xref_footer_html}
    {provenance_footer_html}
    {pagination_html}
  </footer>
  {_render_colophon(ast.edition, len(all_chapters), len(ordered_cited_atoms))}
</main>
<script src="../scripts/monograph.js" defer></script>
</body>
</html>
"""
    dest_path = out_chapters_dir / rec.html_filename
    dest_path.write_text(page_html, encoding="utf-8")
    return dest_path


def _compile_index_page(
    *,
    strata_rows: list[dict[str, Any]],
    syllabus_rows: list[dict[str, Any]],
    compiled_chapters: list[CompiledChapterRecord],
    compiled_by_num: dict[int, CompiledChapterRecord],
    atoms_total: int,
    fossils_total: int,
    prophecies_total: int,
    edition: str,
    out_dir: Path,
) -> Path:
    top_bar = _render_top_nav(prefix="", active="strata")

    # Group chapters by stratum_id
    syllabus_by_stratum: dict[str, list[dict[str, Any]]] = {}
    known_numbers: set[int] = set()
    for row in syllabus_rows:
        st_id = str(row["stratum"])
        syllabus_by_stratum.setdefault(st_id, []).append(row)
        known_numbers.add(int(row["number"]))

    # Include any compiled chapters beyond the 14 seed chapters (e.g. Ch 15+ in Stratum III)
    default_canopy_id = strata_rows[-1]["id"] if strata_rows else "stratum_3_canopy"
    for comp in compiled_chapters:
        if comp.number not in known_numbers:
            st_id = comp.ast.stratum_id or default_canopy_id
            syllabus_by_stratum.setdefault(st_id, []).append(
                {
                    "number": comp.number,
                    "slug": comp.slug,
                    "stratum": st_id,
                    "span": comp.ast.span,
                    "title": comp.ast.title,
                    "subtitle": comp.ast.subtitle,
                    "planned_svg_plate": comp.ast.figures[0].figure_id if comp.ast.figures else f"FIG {comp.number:02d}.1",
                }
            )

    strata_sections_html: list[str] = []
    for st in strata_rows:
        st_id = str(st["id"])
        st_roman = str(st.get("roman", "0"))
        st_title = str(st.get("title", ""))
        st_sub = str(st.get("subtitle", ""))
        st_span = str(st.get("span", ""))
        ch_items = sorted(syllabus_by_stratum.get(st_id, []), key=lambda x: int(x["number"]))

        chapter_rows_html: list[str] = []
        for ch_meta in ch_items:
            num = int(ch_meta["number"])
            comp = compiled_by_num.get(num)
            planned_plate_raw = str(ch_meta.get("planned_svg_plate", f"FIG {num:02d}.1"))
            short_plate = planned_plate_raw.split("—")[0].strip() if "—" in planned_plate_raw else planned_plate_raw[:24]

            if comp is not None:
                plate_label = comp.ast.figures[0].figure_id if comp.ast.figures else short_plate
                fig_count = len(comp.ast.figures)
                plate_badge = f"{plate_label} ({fig_count} SVG)" if fig_count else plate_label
                chapter_rows_html.append(
                    f'<a class="chapter-row chapter-row--compiled" href="{_esc(comp.rel_url_from_root)}">'
                    f'<div class="chapter-num-col">'
                    f'<span class="chapter-num">CH. {num:02d}</span>'
                    f'<span class="chapter-status-tag chapter-status-tag--compiled">COMPILED</span>'
                    f"</div>"
                    f"<div>"
                    f'<h3 class="chapter-row-title">{_esc(comp.ast.title)}</h3>'
                    f'<p class="chapter-row-sub">{_esc(comp.ast.subtitle)}</p>'
                    f'<div class="chapter-row-span">{_esc(comp.ast.span)}</div>'
                    f"</div>"
                    f'<div class="chapter-metrics-col">'
                    f'<span class="plate-badge">{_esc(plate_badge)}</span>'
                    f'<span class="chapter-counts">{comp.atom_count} ATOM{"" if comp.atom_count == 1 else "S"} · {comp.fossil_count} FOSSIL{"" if comp.fossil_count == 1 else "S"}</span>'
                    f"</div>"
                    f"</a>"
                )
            else:
                chapter_rows_html.append(
                    f'<div class="chapter-row chapter-row--planned">'
                    f'<div class="chapter-num-col">'
                    f'<span class="chapter-num">CH. {num:02d}</span>'
                    f'<span class="chapter-status-tag chapter-status-tag--planned">SYLLABUS</span>'
                    f"</div>"
                    f"<div>"
                    f'<h3 class="chapter-row-title">{_esc(ch_meta.get("title", ""))}</h3>'
                    f'<p class="chapter-row-sub">{_esc(ch_meta.get("subtitle", ""))}</p>'
                    f'<div class="chapter-row-span">{_esc(ch_meta.get("span", ""))}</div>'
                    f"</div>"
                    f'<div class="chapter-metrics-col">'
                    f'<span class="plate-badge">{_esc(short_plate)}</span>'
                    f'<span class="chapter-counts">0 ATOMS · 0 FOSSILS</span>'
                    f"</div>"
                    f"</div>"
                )

        strata_sections_html.append(
            f'<section class="stratum-block" id="{_esc(st_id)}">'
            f'<div class="stratum-grid">'
            f'<div class="stratum-meta">'
            f'<div class="stratum-roman-tag">STRATUM {_esc(st_roman)}</div>'
            f'<h2 class="stratum-title">{_esc(st_title)}</h2>'
            f'<div class="stratum-span">{_esc(st_span)}</div>'
            f'<p class="stratum-desc">{_esc(st_sub)}</p>'
            f"</div>"
            f'<div class="syllabus-list">{"".join(chapter_rows_html)}</div>'
            f"</div>"
            f"</section>"
        )

    total_syllabus_count = max(len(syllabus_rows), len(known_numbers))
    index_html = f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>The Book of the Machines — Autonomous Historical Monograph</title>
{THEME_BOOT_SCRIPT}
<link rel="stylesheet" href="styles/monograph.css"/>
</head>
<body>
{top_bar}
<main class="page-shell">
  <section class="cover-header" aria-label="Monograph cover">
    <div class="cover-main">
      <div class="kicker">AUTONOMOUS HISTORICAL MONOGRAPH &amp; PRIMARY ARCHIVE · EDITION {_esc(edition)}</div>
      <h1 class="cover-title">The Book of the Machines</h1>
      <p class="cover-subtitle">A continuously mutating historical monograph, sidecar provenance codex, nightly <code>.epub</code>, and Documentary Radio archive chronicling artificial intelligence from ancient automata and nineteenth-century symbolic logic to the unfolding daily canopy.</p>
    </div>
    <div class="cover-epigraph-col">
      <blockquote class="epigraph">
        <p class="epigraph-quote">“The machines are gaining ground upon us; day by day we are becoming more subservient to them... What sort of creature man&#x27;s next successor in the supremacy of the earth is likely to be.”</p>
        <cite class="epigraph-cite">— Samuel Butler, Darwin Among the Machines (1863) / Erewhon (1872)</cite>
      </blockquote>
    </div>
  </section>

  <section class="telemetry-strip" aria-label="Live corpus telemetry">
    <div class="telemetry-cell">
      <div class="telemetry-label">COMPILED CHAPTERS</div>
      <div class="telemetry-value telemetry-value--signal">{len(compiled_chapters)} <span style="font-size:14px;color:var(--ink-fossil)">/ {total_syllabus_count}</span></div>
      <div class="telemetry-note">STRATA 0–III SYLLABUS</div>
    </div>
    <div class="telemetry-cell">
      <div class="telemetry-label">PRIMARY ATOMS</div>
      <div class="telemetry-value">{atoms_total}</div>
      <div class="telemetry-note">VERIFIED CONTENT-HASH RECEIPTS</div>
    </div>
    <div class="telemetry-cell">
      <div class="telemetry-label">FOSSIL STRATA</div>
      <div class="telemetry-value">{fossils_total}</div>
      <div class="telemetry-note">SUPERSEDED CONSENSUS LAYERS</div>
    </div>
    <div class="telemetry-cell">
      <div class="telemetry-label">PROPHECIES TRACKED</div>
      <div class="telemetry-value">{prophecies_total}</div>
      <div class="telemetry-note">FALSIFIABLE HORIZON CLAIMS</div>
    </div>
    <div class="telemetry-cell">
      <div class="telemetry-label">EDITION</div>
      <div class="telemetry-value">{_esc(edition)}</div>
      <div class="telemetry-note">SWISS TALMUDIC CODEX</div>
    </div>
  </section>

  <div id="strata-index">
    {"".join(strata_sections_html)}
  </div>

  {_render_colophon(edition, len(compiled_chapters), atoms_total)}
</main>
<script src="scripts/monograph.js" defer></script>
</body>
</html>
"""
    dest = out_dir / "index.html"
    dest.write_text(index_html, encoding="utf-8")
    return dest


def _compile_lexicon_page(
    *,
    entries: list[LexiconEntry],
    compiled_by_num: dict[int, CompiledChapterRecord],
    chapters_compiled: int,
    atoms_total: int,
    edition: str,
    out_dir: Path,
) -> Path:
    top_bar = _render_top_nav(prefix="", active="lexicon")

    standard_cats = ["mechanism", "vernacular", "paradigm", "benchmark", "doctrine"]
    extra_cats = sorted({e.category.strip().lower() for e in entries if e.category.strip().lower() not in standard_cats})
    all_cats = standard_cats + [c for c in extra_cats if c]

    cat_buttons: list[str] = [
        '<button type="button" class="swiss-btn swiss-btn--signal is-active" data-lex-category="all" aria-pressed="true">ALL</button>'
    ]
    for cat in all_cats:
        cat_buttons.append(
            f'<button type="button" class="swiss-btn swiss-btn--signal" '
            f'data-lex-category="{_esc(cat)}" aria-pressed="false">{_esc(cat.upper())}</button>'
        )

    entry_rows: list[str] = []
    for e in entries:
        coinage_parts = [x for x in (e.coined_at, e.coined_by) if x]
        coinage_html = (
            f'<div class="lex-coinage">COINED: {_esc(" · ".join(coinage_parts))}</div>'
            if coinage_parts
            else ""
        )
        drift_html = (
            f'<div class="lex-drift-box"><strong>SEMANTIC DRIFT:</strong> {_esc(e.semantic_drift)}</div>'
            if e.semantic_drift
            else ""
        )

        ref_pills: list[str] = []
        for ch_num in e.chapter_refs:
            comp = compiled_by_num.get(ch_num)
            if comp is not None:
                ref_pills.append(
                    f'<a class="ch-ref-link" href="{_esc(comp.rel_url_from_root)}">CH. {ch_num:02d}</a>'
                )
            else:
                ref_pills.append(f'<span class="ch-ref-planned">CH. {ch_num:02d}</span>')

        refs_html = (
            f'<div class="ch-ref-pills">{"".join(ref_pills)}</div>'
            if ref_pills
            else '<div class="mono-sub">CORPUS WIDE</div>'
        )
        search_blob = " ".join(
            [e.term, e.primer_title, e.primer_summary, e.category, e.coined_at, e.coined_by, e.semantic_drift]
        )

        entry_rows.append(
            f'<article class="lexicon-entry" id="term-{_esc(e.slug)}" '
            f'data-category="{_esc(e.category.strip().lower())}" data-search="{_esc(search_blob)}">'
            f'<div class="lex-col-term">'
            f'<h2 class="lex-entry-term">{_esc(e.term)}</h2>'
            f'<span class="lex-category-tag">{_esc(e.category.upper())}</span>'
            f"{coinage_html}"
            f"</div>"
            f'<div class="lex-col-body">'
            f'<h3 class="lex-primer-title">{_esc(e.primer_title)}</h3>'
            f'<p class="lex-primer-summary">{_esc(e.primer_summary)}</p>'
            f"{drift_html}"
            f"</div>"
            f'<div class="lex-col-refs">'
            f'<div class="control-label">CHAPTER REFERENCES</div>'
            f"{refs_html}"
            f"</div>"
            f"</article>"
        )

    lexicon_html = f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Living Lexicon — The Book of the Machines</title>
{THEME_BOOT_SCRIPT}
<link rel="stylesheet" href="styles/monograph.css"/>
</head>
<body>
{top_bar}
<main class="page-shell">
  <header class="chapter-header">
    <div class="kicker">APPARATUS I · TECHNICAL &amp; CULTURAL COINAGE LEDGER · EDITION {_esc(edition)}</div>
    <h1 class="chapter-title">Living Lexicon</h1>
    <p class="chapter-subtitle">Plain-language primers, first-seen attributions, and semantic-drift records across technical mechanisms, benchmarks, paradigms, and human vernacular (<span id="lexicon-visible-count">{len(entries)}</span> terms).</p>
  </header>

  <div class="filter-toolbar" role="region" aria-label="Lexicon search and category filters">
    <input type="search" id="lexicon-search" class="search-input" placeholder="Search terms, coinages, primers, or semantic drift..." aria-label="Search lexicon"/>
    <div class="control-group" role="toolbar" aria-label="Lexicon categories">
      {"".join(cat_buttons)}
    </div>
  </div>

  <section class="lexicon-grid" aria-label="Lexicon entries">
    {"".join(entry_rows)}
  </section>

  {_render_colophon(edition, chapters_compiled, atoms_total)}
</main>
<script src="scripts/monograph.js" defer></script>
</body>
</html>
"""
    dest = out_dir / "lexicon.html"
    dest.write_text(lexicon_html, encoding="utf-8")
    return dest


def _compile_prophecies_page(
    *,
    prophecies: list[ProphecyRecord],
    compiled_by_num: dict[int, CompiledChapterRecord],
    chapters_compiled: int,
    atoms_total: int,
    edition: str,
    out_dir: Path,
) -> Path:
    top_bar = _render_top_nav(prefix="", active="prophecies")
    svg_timeline = render_prophecy_timeline_svg(prophecies)

    counts_by_status: dict[str, int] = {k: 0 for k in STATUS_LABELS}
    for p in prophecies:
        st = p.status.strip().lower()
        counts_by_status[st] = counts_by_status.get(st, 0) + 1

    table_rows: list[str] = []
    for p in prophecies:
        st = p.status.strip().lower() or "pending"
        st_label = STATUS_LABELS.get(st, st.upper())
        pill_cls = f"status-pill status-pill--{_esc(st)}"

        ch_html = ""
        if p.chapter_number:
            comp = compiled_by_num.get(p.chapter_number)
            if comp is not None:
                ch_html = (
                    f'<div style="margin-top:6px"><a class="ch-ref-link" '
                    f'href="{_esc(comp.rel_url_from_root)}">CH. {p.chapter_number:02d}</a></div>'
                )
            else:
                ch_html = f'<div style="margin-top:6px"><span class="ch-ref-planned">CH. {p.chapter_number:02d}</span></div>'

        cond_html = (
            f'<p class="prophecy-condition"><strong>FALSIFIABLE CONDITION:</strong> {_esc(p.falsifiable_condition)}</p>'
            if p.falsifiable_condition
            else ""
        )
        verdict_text = _esc(p.verdict_summary) if p.verdict_summary else "Awaiting target horizon evaluation."

        table_rows.append(
            f'<tr class="prophecy-row" id="{_esc(p.prophecy_id)}" data-status="{_esc(st)}">'
            f"<td>"
            f'<span class="{pill_cls}">{_esc(st_label)}</span>'
            f'<div class="mono-sub" style="margin-top:6px;color:var(--ink-fossil)">{_esc(p.prophecy_id)}</div>'
            f"</td>"
            f"<td><strong>{_esc(p.speaker)}</strong></td>"
            f'<td class="apparatus">{_esc(p.stated_at)} → {_esc(p.target_date)}</td>'
            f"<td>"
            f'<p class="prophecy-claim">“{_esc(p.claim)}”</p>'
            f"{cond_html}"
            f"</td>"
            f"<td>{verdict_text}{ch_html}</td>"
            f"</tr>"
        )

    prophecies_html = f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Prophecy Scoreboard — The Book of the Machines</title>
{THEME_BOOT_SCRIPT}
<link rel="stylesheet" href="styles/monograph.css"/>
</head>
<body>
{top_bar}
<main class="page-shell">
  <header class="chapter-header">
    <div class="kicker">APPARATUS II · FALSIFIABLE PREDICTION LEDGER · EDITION {_esc(edition)}</div>
    <h1 class="chapter-title">Prophecy Scoreboard</h1>
    <p class="chapter-subtitle">Dated falsifiable claims from pioneers, laboratories, and executives audited continuously against primary outcomes (<span id="prophecy-visible-count">{len(prophecies)}</span> tracked).</p>
  </header>

  <section class="telemetry-strip" aria-label="Prophecy verdict summary">
    <div class="telemetry-cell">
      <div class="telemetry-label">FALSIFIED</div>
      <div class="telemetry-value telemetry-value--signal">{counts_by_status.get("falsified", 0)}</div>
      <div class="telemetry-note">BROKEN TIMELINES</div>
    </div>
    <div class="telemetry-cell">
      <div class="telemetry-label">VINDICATED</div>
      <div class="telemetry-value">{counts_by_status.get("vindicated", 0)}</div>
      <div class="telemetry-note">CONFIRMED BY RECEIPTS</div>
    </div>
    <div class="telemetry-cell">
      <div class="telemetry-label">PARTIALLY VINDICATED</div>
      <div class="telemetry-value">{counts_by_status.get("partially_vindicated", 0)}</div>
      <div class="telemetry-note">TASK VS. JOB SPLIT</div>
    </div>
    <div class="telemetry-cell">
      <div class="telemetry-label">MOLTED</div>
      <div class="telemetry-value">{counts_by_status.get("molted", 0)}</div>
      <div class="telemetry-note">PREMISE SUPERSEDED</div>
    </div>
    <div class="telemetry-cell">
      <div class="telemetry-label">PENDING</div>
      <div class="telemetry-value">{counts_by_status.get("pending", 0)}</div>
      <div class="telemetry-note">ACTIVE HORIZON</div>
    </div>
  </section>

  <section class="prophecy-timeline-wrap" aria-label="Prophecy timeline plate">
    <div class="svg-plate">{svg_timeline}</div>
  </section>

  <div class="filter-toolbar" role="toolbar" aria-label="Filter prophecies by verdict">
    <span class="control-label">FILTER VERDICT</span>
    <div class="control-group">
      <button type="button" class="swiss-btn swiss-btn--signal is-active" data-status-filter="all" aria-pressed="true">ALL</button>
      <button type="button" class="swiss-btn swiss-btn--signal" data-status-filter="falsified" aria-pressed="false">FALSIFIED</button>
      <button type="button" class="swiss-btn swiss-btn--signal" data-status-filter="vindicated" aria-pressed="false">VINDICATED</button>
      <button type="button" class="swiss-btn swiss-btn--signal" data-status-filter="partially_vindicated" aria-pressed="false">PARTIALLY VINDICATED</button>
      <button type="button" class="swiss-btn swiss-btn--signal" data-status-filter="molted" aria-pressed="false">MOLTED</button>
      <button type="button" class="swiss-btn swiss-btn--signal" data-status-filter="pending" aria-pressed="false">PENDING</button>
    </div>
  </div>

  <div class="scoreboard-table-wrap">
    <table class="scoreboard-table">
      <thead>
        <tr>
          <th>STATUS / ID</th>
          <th>SPEAKER</th>
          <th>WINDOW</th>
          <th>CLAIM &amp; FALSIFIABLE CONDITION</th>
          <th>VERDICT &amp; STRATUM</th>
        </tr>
      </thead>
      <tbody>
        {"".join(table_rows)}
      </tbody>
    </table>
  </div>

  {_render_colophon(edition, chapters_compiled, atoms_total)}
</main>
<script src="scripts/monograph.js" defer></script>
</body>
</html>
"""
    dest = out_dir / "prophecies.html"
    dest.write_text(prophecies_html, encoding="utf-8")
    return dest


def build_web_monograph(
    corpus_dir: Path,
    out_dir: Path,
    root_dir: Path | None = None,
) -> dict[str, Any]:
    """Compile the static Swiss Web Monograph from `corpus_dir` into `out_dir`."""
    corpus_dir = Path(corpus_dir)
    out_dir = Path(out_dir)
    resolved_root = Path(root_dir) if root_dir is not None else None

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "styles").mkdir(parents=True, exist_ok=True)
    (out_dir / "scripts").mkdir(parents=True, exist_ok=True)
    (out_dir / "chapters").mkdir(parents=True, exist_ok=True)

    # Copy Swiss stylesheet and interaction controller
    shutil.copy2(_WEB_DIR / "styles" / "monograph.css", out_dir / "styles" / "monograph.css")
    shutil.copy2(_WEB_DIR / "scripts" / "monograph.js", out_dir / "scripts" / "monograph.js")

    # Load Strata and Syllabus configuration
    cfg_dir = _resolve_config_dir(corpus_dir, resolved_root)
    strata_rows = _load_yaml_list(cfg_dir / "strata.yaml", "strata")
    syllabus_rows = _load_yaml_list(cfg_dir / "syllabus.yaml", "chapters")

    # Discover and load compiled chapter bundles
    compiled_chapters: list[CompiledChapterRecord] = []
    for ch_dir in discover_chapter_dirs(corpus_dir):
        ast, atoms, artifacts = load_chapter_bundle(ch_dir)
        compiled_chapters.append(
            CompiledChapterRecord(
                chapter_dir=ch_dir,
                ast=ast,
                atoms=atoms,
                artifacts=artifacts,
            )
        )
    compiled_chapters.sort(key=lambda r: (r.number, r.slug))
    compiled_by_num: dict[int, CompiledChapterRecord] = {c.number: c for c in compiled_chapters}

    # Aggregate unique atoms, fossils, cross-stratum links, lexicon, and prophecies
    unique_atom_ids: set[str] = set()
    fossils_total = 0
    all_links: list[CrossStratumLink] = []
    seen_link_ids: set[str] = set()
    edition = "2026.12"

    for ch in compiled_chapters:
        if ch.ast.edition:
            edition = ch.ast.edition
        for a in ch.atoms:
            unique_atom_ids.add(a.atom_id)
        for aid in ch.ast.all_referenced_atom_ids:
            unique_atom_ids.add(aid)
        fossils_total += ch.fossil_count
        for lnk in ch.ast.cross_stratum_links:
            if lnk.link_id not in seen_link_ids:
                seen_link_ids.add(lnk.link_id)
                all_links.append(lnk)

    global_lexicon = _load_corpus_lexicon(corpus_dir)
    merged_lexicon = _merge_lexicon_entries(global_lexicon, compiled_chapters)

    global_prophecies = _load_corpus_prophecies(corpus_dir)
    merged_prophecies = _merge_prophecies(global_prophecies, compiled_chapters)

    # Compile chapter pages
    chapter_page_paths: list[Path] = []
    for ch in compiled_chapters:
        p = _compile_chapter_page(
            ch,
            all_chapters=compiled_chapters,
            compiled_by_num=compiled_by_num,
            syllabus_rows=syllabus_rows,
            global_lexicon=merged_lexicon,
            all_links=all_links,
            out_dir=out_dir,
        )
        chapter_page_paths.append(p)

    # Compile Cover & Strata Index, Living Lexicon, and Prophecy Scoreboard
    index_path = _compile_index_page(
        strata_rows=strata_rows,
        syllabus_rows=syllabus_rows,
        compiled_chapters=compiled_chapters,
        compiled_by_num=compiled_by_num,
        atoms_total=len(unique_atom_ids),
        fossils_total=fossils_total,
        prophecies_total=len(merged_prophecies),
        edition=edition,
        out_dir=out_dir,
    )
    lexicon_path = _compile_lexicon_page(
        entries=merged_lexicon,
        compiled_by_num=compiled_by_num,
        chapters_compiled=len(compiled_chapters),
        atoms_total=len(unique_atom_ids),
        edition=edition,
        out_dir=out_dir,
    )
    prophecies_path = _compile_prophecies_page(
        prophecies=merged_prophecies,
        compiled_by_num=compiled_by_num,
        chapters_compiled=len(compiled_chapters),
        atoms_total=len(unique_atom_ids),
        edition=edition,
        out_dir=out_dir,
    )

    # Downloadable Assets Hook (.epub and Documentary Radio RSS/audio)
    dist_base = (resolved_root if resolved_root is not None else corpus_dir.parent) / "dist"
    epub_copied = False
    radio_copied = False

    epub_src = dist_base / "book-of-the-machines.epub"
    if epub_src.is_file():
        downloads_dir = out_dir / "downloads"
        downloads_dir.mkdir(parents=True, exist_ok=True)
        for epub_file in sorted(dist_base.glob("*.epub")):
            if epub_file.is_file():
                shutil.copy2(epub_file, downloads_dir / epub_file.name)
        epub_copied = True

    radio_src = dist_base / "radio"
    if radio_src.is_dir():
        shutil.copytree(radio_src, out_dir / "radio", dirs_exist_ok=True)
        radio_copied = True

    return {
        "out_dir": str(out_dir),
        "index_html": str(index_path),
        "lexicon_html": str(lexicon_path),
        "prophecies_html": str(prophecies_path),
        "chapter_pages": [str(p) for p in chapter_page_paths],
        "chapters_compiled": len(compiled_chapters),
        "syllabus_chapters": len(syllabus_rows),
        "atoms_total": len(unique_atom_ids),
        "fossils_total": fossils_total,
        "lexicon_entries": len(merged_lexicon),
        "prophecies_total": len(merged_prophecies),
        "edition": edition,
        "epub_copied": epub_copied,
        "radio_copied": radio_copied,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m web.compiler",
        description="Compile the Swiss Minimalist Static Web Monograph.",
    )
    parser.add_argument(
        "--root-dir",
        type=Path,
        default=_REPO_ROOT,
        help="Workspace root directory (defaults to repository root).",
    )
    parser.add_argument(
        "--corpus-dir",
        type=Path,
        default=None,
        help="Path to corpus directory (defaults to <root-dir>/corpus).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output static site directory (defaults to <root-dir>/web/dist).",
    )
    args = parser.parse_args(argv)
    root_dir: Path = args.root_dir.resolve()
    corpus_dir: Path = (args.corpus_dir or (root_dir / "corpus")).resolve()
    out_dir: Path = (args.out_dir or (root_dir / "web" / "dist")).resolve()

    summary = build_web_monograph(corpus_dir=corpus_dir, out_dir=out_dir, root_dir=root_dir)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
