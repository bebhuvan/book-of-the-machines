"""Nightly .epub 3.0 Monograph Exporter and Validator for The Book of the Machines.

Supports two editorial cuts compiled from corpus/strata/:
- cut="talmudic": Narrative Spine + Ghost-Ink Fossil Strata + Marginalia Chorus callouts
  + EPUB 3 pop-up Lexicon & Provenance footnotes.
- cut="readers": Uninterrupted Narrative Spine + figure plates + EPUB 3 pop-up footnotes.

Design invariants (docs/DESIGN_SYSTEM.md):
- Strictly zero beige, sepia, oatmeal, or parchment colors.
- Swiss monochrome (#FAFAFA / #FFFFFF / #F4F4F5 surfaces, #0A0A0B / #52525B / #71717A ink,
  1px #E4E4E7 structural hairlines, and sole #FF3B00 Signal Vermilion accent).
- Deterministic vector SVGs paired with 1400px PNG fallbacks rendered via paced rsvg-convert.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import posixpath
import re
import shutil
import struct
import subprocess
import tempfile
import uuid
import xml.etree.ElementTree as ET
import zipfile
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import yaml

from machines.config import ROOT_DIR, assert_disk_headroom
from machines.schema import (
    Artifact,
    Atom,
    ChapterAST,
    FigurePlate,
    FossilLayer,
    LensGloss,
    LexiconEntry,
    ProphecyRecord,
    SpineBlock,
    discover_chapter_dirs,
    load_chapter_bundle,
    read_jsonl,
)

EPUB_UUID_NAMESPACE = uuid.UUID("7f3b5c90-2e81-4b2a-9a35-186318720001")

DEFAULT_STRATA: list[dict[str, Any]] = [
    {
        "id": "stratum_0_dreaming",
        "roman": "0",
        "title": "The Dreaming",
        "subtitle": "Automata, Mechanical Logic, and the Speculative Script",
        "span": "Antiquity – 1942",
    },
    {
        "id": "stratum_1_winters",
        "roman": "I",
        "title": "The Winters & The Bitter Lesson",
        "subtitle": "Cybernetics, Symbolic Pride, and the Connectionist Underground",
        "span": "1943 – 2011",
    },
    {
        "id": "stratum_2_ignition",
        "roman": "II",
        "title": "The Ignition",
        "subtitle": "GPUs, Attention, and the Scaling Discovery",
        "span": "2012 – October 2022",
    },
    {
        "id": "stratum_3_canopy",
        "roman": "III",
        "title": "The Living Canopy",
        "subtitle": "The Unfolding Rupture in Real Time",
        "span": "November 2022 – Ongoing",
    },
]

FORBIDDEN_BEIGE_HEXES: frozenset[str] = frozenset(
    {
        "#f5f5dc",  # beige
        "#fdf6e3",  # solarized cream
        "#faf0e6",  # linen
        "#faebd7",  # antiquewhite
        "#fff8dc",  # cornsilk
        "#fdf5e6",  # oldlace
        "#ffefd5",  # papayawhip
        "#ffebcd",  # blanchedalmond
        "#ffe4c4",  # bisque
        "#f5deb3",  # wheat
        "#d2b48c",  # tan
        "#deb887",  # burlywood
        "#f4ecd8",  # sepia parchment
        "#fbf0d9",  # warm parchment
        "#efe6d5",  # oatmeal
        "#f8f1e3",  # cream paper
        "#ede0c8",  # antique parchment
        "#e8dcb8",  # aged paper
        "#f2e8c9",  # sepia tint
        "#fcf5e5",  # warm ivory
    }
)

FORBIDDEN_COLOR_NAMES_RE = re.compile(
    r"(?:color|background(?:-color)?|fill|stroke)\s*:\s*"
    r"(beige|cornsilk|antiquewhite|oldlace|papayawhip|blanchedalmond|bisque|wheat|burlywood|linen)\b",
    re.IGNORECASE,
)

HEX_COLOR_RE = re.compile(r"#([0-9a-fA-F]{6})\b")

MONOGRAPH_CSS = """\
/* The Book of the Machines — Pure Swiss Monograph Stylesheet (EPUB 3.0)
   Zero beige, zero parchment, zero drop-shadows. */

@page {
  margin: 1.4cm 1.2cm;
}

html, body {
  margin: 0;
  padding: 0;
  background-color: #FAFAFA;
  color: #0A0A0B;
  font-family: "Iowan Old Style", "Source Serif 4", "Newsreader", Georgia, serif;
  font-size: 1rem;
  line-height: 1.68;
  -webkit-font-smoothing: antialiased;
}

main, section.monograph-page {
  max-width: 65ch;
  margin: 0 auto;
  padding: 1.25rem 0.75rem 2.5rem 0.75rem;
}

/* Apparatus & Coordinate Headers */
.apparatus-kicker,
.stratum-kicker {
  font-family: "JetBrains Mono", "IBM Plex Mono", ui-monospace, monospace;
  font-size: 0.72rem;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: #FF3B00;
  margin: 0 0 0.45rem 0;
}

.coordinate-stamp {
  font-family: "JetBrains Mono", "IBM Plex Mono", ui-monospace, monospace;
  font-size: 0.70rem;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #52525B;
}

h1, h2, h3, h4 {
  font-family: "Iowan Old Style", "Source Serif 4", Georgia, serif;
  color: #0A0A0B;
  font-weight: 600;
  line-height: 1.22;
  margin-top: 1.8rem;
  margin-bottom: 0.6rem;
}

h1.book-title {
  font-size: 2.05rem;
  letter-spacing: -0.02em;
  margin-top: 0.5rem;
  padding-bottom: 0.75rem;
  border-bottom: 1px solid #0A0A0B;
}

h1.chapter-title {
  font-size: 1.75rem;
  letter-spacing: -0.015em;
  margin-top: 0.25rem;
}

p.chapter-subtitle,
p.book-subtitle {
  font-family: "Inter", "Geist", -apple-system, "Helvetica Neue", sans-serif;
  font-size: 0.98rem;
  line-height: 1.5;
  color: #52525B;
  margin: 0.35rem 0 1.25rem 0;
}

h2.section-heading {
  font-size: 1.22rem;
  padding-top: 1.1rem;
  border-top: 1px solid #E4E4E7;
}

span.section-num {
  font-family: "JetBrains Mono", "IBM Plex Mono", ui-monospace, monospace;
  font-size: 0.78rem;
  color: #FF3B00;
  margin-right: 0.55rem;
  letter-spacing: 0.05em;
}

/* Epigraph & Opening Anchor */
blockquote.epigraph {
  margin: 1.25rem 0 1.6rem 0;
  padding: 0.5rem 0 0.5rem 0.95rem;
  border-left: 1px solid #0A0A0B;
  color: #52525B;
  font-style: italic;
}

blockquote.epigraph footer {
  font-family: "JetBrains Mono", "IBM Plex Mono", ui-monospace, monospace;
  font-style: normal;
  font-size: 0.72rem;
  letter-spacing: 0.04em;
  color: #71717A;
  margin-top: 0.35rem;
}

p.opening-anchor {
  font-family: "JetBrains Mono", "IBM Plex Mono", ui-monospace, monospace;
  font-size: 0.76rem;
  color: #52525B;
  padding: 0.45rem 0;
  border-top: 1px solid #E4E4E7;
  border-bottom: 1px solid #E4E4E7;
  margin: 1rem 0 1.4rem 0;
}

/* Spine Prose */
div.spine-block {
  margin: 0 0 1.35rem 0;
}

p.spine-prose {
  margin: 0 0 0.75rem 0;
  text-align: left;
}

/* Pop-Up Noteref Triggers */
a.lex-ref {
  color: #0A0A0B;
  text-decoration: none;
  border-bottom: 1px dotted #FF3B00;
}

a.fn-ref {
  font-family: "JetBrains Mono", "IBM Plex Mono", ui-monospace, monospace;
  font-size: 0.68em;
  vertical-align: super;
  line-height: 0;
  color: #FF3B00;
  text-decoration: none;
  margin-left: 0.12em;
}

/* Fossil Strata — Superseded Ghost Ink */
aside.fossil-stratum {
  margin: 0.65rem 0 0.85rem 0;
  padding: 0.55rem 0.75rem;
  background-color: #F4F4F5;
  border-top: 1px solid #E4E4E7;
  border-bottom: 1px solid #E4E4E7;
  border-left: 2px solid #71717A;
  font-family: "Inter", "Geist", -apple-system, "Helvetica Neue", sans-serif;
  font-size: 0.83rem;
  line-height: 1.5;
  color: #71717A;
}

aside.fossil-stratum .fossil-header {
  font-family: "JetBrains Mono", "IBM Plex Mono", ui-monospace, monospace;
  font-size: 0.68rem;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #71717A;
  margin: 0 0 0.25rem 0;
}

aside.fossil-stratum .fossil-belief {
  color: #71717A;
  text-decoration: line-through;
  margin: 0 0 0.25rem 0;
}

aside.fossil-stratum .fossil-rupture {
  color: #52525B;
  margin: 0;
}

/* Marginalia Chorus Callouts */
aside.marginalia-gloss {
  margin: 0.65rem 0 0.95rem 0.5rem;
  padding: 0.6rem 0.8rem;
  background-color: #F4F4F5;
  border-top: 1px solid #E4E4E7;
  border-left: 2px solid #0A0A0B;
  font-family: "Inter", "Geist", -apple-system, "Helvetica Neue", sans-serif;
  font-size: 0.84rem;
  line-height: 1.52;
  color: #52525B;
}

aside.marginalia-gloss.stance-schism,
aside.marginalia-gloss.stance-audit {
  border-left: 2px solid #FF3B00;
}

.gloss-meta {
  font-family: "JetBrains Mono", "IBM Plex Mono", ui-monospace, monospace;
  font-size: 0.68rem;
  font-weight: 600;
  letter-spacing: 0.07em;
  text-transform: uppercase;
  color: #0A0A0B;
  margin: 0 0 0.2rem 0;
}

.gloss-meta .signal-dot {
  color: #FF3B00;
}

.gloss-headline {
  font-weight: 600;
  color: #0A0A0B;
  margin: 0 0 0.2rem 0;
}

.gloss-body {
  margin: 0;
}

/* Figures & Plates */
figure.plate,
figure.frontispiece {
  margin: 1.5rem 0;
  padding: 0.75rem 0;
  border-top: 1px solid #E4E4E7;
  border-bottom: 1px solid #E4E4E7;
  background-color: #FFFFFF;
}

figure.plate object,
figure.plate img,
figure.frontispiece img {
  display: block;
  max-width: 100%;
  height: auto;
  margin: 0 auto;
}

figcaption {
  font-family: "JetBrains Mono", "IBM Plex Mono", ui-monospace, monospace;
  font-size: 0.72rem;
  line-height: 1.48;
  color: #52525B;
  margin-top: 0.6rem;
  padding: 0 0.35rem;
}

figcaption strong {
  color: #0A0A0B;
}

/* Tables & Ledgers */
table.swiss-ledger {
  width: 100%;
  border-collapse: collapse;
  margin: 1.2rem 0;
  font-family: "Inter", "Geist", -apple-system, "Helvetica Neue", sans-serif;
  font-size: 0.82rem;
}

table.swiss-ledger th {
  font-family: "JetBrains Mono", "IBM Plex Mono", ui-monospace, monospace;
  font-size: 0.68rem;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  text-align: left;
  color: #52525B;
  padding: 0.45rem 0.4rem;
  border-bottom: 1px solid #0A0A0B;
}

table.swiss-ledger td {
  padding: 0.5rem 0.4rem;
  border-bottom: 1px solid #E4E4E7;
  vertical-align: top;
}

.badge-signal {
  font-family: "JetBrains Mono", "IBM Plex Mono", ui-monospace, monospace;
  font-size: 0.68rem;
  font-weight: 600;
  text-transform: uppercase;
  color: #FF3B00;
}

/* Footnotes & Apparatus Section */
section.footnotes-apparatus {
  margin-top: 2.4rem;
  padding-top: 1rem;
  border-top: 1px solid #E4E4E7;
  font-family: "Inter", "Geist", -apple-system, "Helvetica Neue", sans-serif;
  font-size: 0.80rem;
  line-height: 1.48;
  color: #52525B;
}

aside.footnote-item {
  margin: 0 0 0.65rem 0;
  padding-bottom: 0.5rem;
  border-bottom: 1px solid #E4E4E7;
}

aside.footnote-item code,
code.mono-id {
  font-family: "JetBrains Mono", "IBM Plex Mono", ui-monospace, monospace;
  font-size: 0.74rem;
  color: #0A0A0B;
}

dl.lexicon-list dt {
  font-family: "Inter", "Geist", -apple-system, sans-serif;
  font-weight: 600;
  color: #0A0A0B;
  margin-top: 1rem;
  padding-top: 0.65rem;
  border-top: 1px solid #E4E4E7;
}

dl.lexicon-list dd {
  margin: 0.25rem 0 0.75rem 0;
  color: #52525B;
  font-size: 0.9rem;
}

nav ol {
  padding-left: 1.2rem;
}

nav li {
  margin: 0.3rem 0;
}

nav a {
  color: #0A0A0B;
  text-decoration: none;
  border-bottom: 1px solid #E4E4E7;
}
"""


def _esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def _safe_xml_id(prefix: str, raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", raw).strip("-")
    if not cleaned:
        cleaned = hashlib.blake2b(raw.encode("utf-8"), digest_size=4).hexdigest()
    return f"{prefix}-{cleaned}"


def _utc_modified_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _paced_cmd(args: list[str]) -> list[str]:
    if shutil.which("nice"):
        return ["nice", "-n", "10", *args]
    return args


def _paced_env() -> dict[str, str]:
    env = dict(os.environ)
    env["OMP_NUM_THREADS"] = "2"
    return env


def _minimal_png_bytes(width: int = 1400, height: int = 900) -> bytes:
    """Deterministic pure-Python Swiss monochrome PNG fallback if rsvg-convert is absent."""
    raw_rows = bytearray()
    row = b"\x00" + (b"\xfa\xfa\xfa" * width)
    for _ in range(height):
        raw_rows.extend(row)

    def _chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), level=6)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def _rasterize_svg_to_png(svg_path: Path, out_png: Path, width: int = 1400) -> Path:
    """Rasterize an SVG into a crisp PNG fallback using OMP_NUM_THREADS=2 nice -n 10 rsvg-convert."""
    out_png.parent.mkdir(parents=True, exist_ok=True)
    if shutil.which("rsvg-convert"):
        cmd = _paced_cmd(["rsvg-convert", "-w", str(width), "-o", str(out_png), str(svg_path)])
        subprocess.run(cmd, env=_paced_env(), check=True, capture_output=True)
    else:
        out_png.write_bytes(_minimal_png_bytes(width=width, height=max(400, int(width * 0.5))))
    return out_png


def _render_cover_svg(edition: str, cut_label: str, chapter_count: int) -> str:
    """Stark Swiss geometric constructivist cover plate (#0A0A0B carbon ground + #FF3B00 vector accent)."""
    return "\n".join(
        [
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1400 2100" width="1400" height="2100">',
            '  <rect width="1400" height="2100" fill="#0A0A0B"/>',
            '  <line x1="120" y1="140" x2="1280" y2="140" stroke="#27272A" stroke-width="2"/>',
            '  <line x1="120" y1="1960" x2="1280" y2="1960" stroke="#27272A" stroke-width="2"/>',
            '  <line x1="120" y1="140" x2="120" y2="1960" stroke="#27272A" stroke-width="1"/>',
            '  <rect x="120" y="620" width="18" height="460" fill="#FF3B00"/>',
            '  <circle cx="1060" cy="850" r="190" fill="none" stroke="#FAFAFA" stroke-width="2.5"/>',
            '  <line x1="870" y1="850" x2="1250" y2="850" stroke="#FF3B00" stroke-width="3"/>',
            '  <text x="176" y="210" font-family="JetBrains Mono, monospace" font-size="26" letter-spacing="5" fill="#FF3B00">'
            f"MACHINES PRESS · EDITION {_esc(edition)}</text>",
            '  <text x="176" y="730" font-family="Iowan Old Style, Georgia, serif" font-size="92" font-weight="600" fill="#FAFAFA">'
            "The Book of</text>",
            '  <text x="176" y="845" font-family="Iowan Old Style, Georgia, serif" font-size="92" font-weight="600" fill="#FAFAFA">'
            "the Machines</text>",
            '  <text x="176" y="945" font-family="Inter, Helvetica Neue, sans-serif" font-size="32" fill="#A1A1AA">'
            f"{_esc(cut_label)} · {chapter_count} Compiled Strata Chapters</text>",
            '  <text x="176" y="1910" font-family="JetBrains Mono, monospace" font-size="22" letter-spacing="3" fill="#71717A">'
            "STRATUM 0 (ANTIQUITY) → STRATUM III (THE LIVING CANOPY)</text>",
            "</svg>\n",
        ]
    )


def _render_strata_timeline_svg(strata: list[dict[str, Any]], counts_by_stratum: dict[str, int]) -> str:
    """Deterministic Swiss vector diagram of the 4 Geological Strata for 01_strata_map.xhtml."""
    w, h = 960, 320
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">',
        f'  <rect width="{w}" height="{h}" fill="#FAFAFA"/>',
        f'  <line x1="0" y1="1" x2="{w}" y2="1" stroke="#0A0A0B" stroke-width="1.5"/>',
        f'  <line x1="0" y1="{h - 1}" x2="{w}" y2="{h - 1}" stroke="#E4E4E7" stroke-width="1"/>',
        '  <text x="36" y="30" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10.5" font-weight="600" letter-spacing="1.4" fill="#FF3B00">PLATE 00.1 · TEMPORAL ARCHITECTURE OF THE CODEX</text>',
        '  <text x="36" y="54" font-family="Inter, Helvetica Neue, sans-serif" font-size="16" font-weight="600" fill="#0A0A0B">Four Geological Strata of Increasing Temporal Resolution</text>',
        '  <line x1="36" y1="148" x2="924" y2="148" stroke="#0A0A0B" stroke-width="1.5"/>',
    ]
    col_w = 216
    for idx, st in enumerate(strata[:4]):
        x = 36 + idx * (col_w + 8)
        n_ch = counts_by_stratum.get(str(st["id"]), 0)
        dot_fill = "#FF3B00" if n_ch > 0 or idx == 3 else "#0A0A0B"
        lines.extend(
            [
                f'  <line x1="{x}" y1="100" x2="{x}" y2="265" stroke="#E4E4E7" stroke-width="1"/>',
                f'  <circle cx="{x + 10}" cy="148" r="4.5" fill="{dot_fill}"/>',
                f'  <text x="{x + 10}" y="118" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" font-weight="600" fill="#FF3B00">STRATUM {_esc(str(st["roman"]))}</text>',
                f'  <text x="{x + 10}" y="135" font-family="JetBrains Mono, ui-monospace, monospace" font-size="9.5" fill="#52525B">{_esc(str(st["span"]))}</text>',
                f'  <text x="{x + 10}" y="176" font-family="Inter, Helvetica Neue, sans-serif" font-size="13" font-weight="600" fill="#0A0A0B">{_esc(str(st["title"]))}</text>',
                f'  <text x="{x + 10}" y="198" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="#71717A">{n_ch} compiled chapter{"s" if n_ch != 1 else ""}</text>',
            ]
        )
    lines.append(
        '  <text x="36" y="296" font-family="JetBrains Mono, ui-monospace, monospace" font-size="9.5" fill="#71717A">RESOLUTION GRADIENT: BEDROCK PREHISTORY → FORENSIC FOSSIL BED → CHRONOLOGICAL MOLTS → HIGH-FREQUENCY CANOPY</text>'
    )
    lines.append("</svg>\n")
    return "\n".join(lines)


def _load_strata_definitions(corpus_dir: Path) -> list[dict[str, Any]]:
    candidates = [
        corpus_dir.parent / "config" / "strata.yaml",
        ROOT_DIR / "config" / "strata.yaml",
    ]
    for cfg in candidates:
        if cfg.is_file():
            data = yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}
            if isinstance(data.get("strata"), list) and data["strata"]:
                return list(data["strata"])
    return list(DEFAULT_STRATA)


def _load_global_lexicon(corpus_dir: Path) -> list[LexiconEntry]:
    entries: list[LexiconEntry] = []
    candidates: list[Path] = [
        corpus_dir / "lexicon.jsonl",
        corpus_dir / "lexicon.json",
    ]
    lex_dir = corpus_dir / "lexicon"
    if lex_dir.is_dir():
        candidates.extend(sorted(lex_dir.glob("*.jsonl")))
        candidates.extend(sorted(lex_dir.glob("*.json")))
    for path in candidates:
        if not path.is_file():
            continue
        if path.suffix == ".jsonl":
            for row in read_jsonl(path):
                entries.append(LexiconEntry.from_dict(row))
        else:
            raw = json.loads(path.read_text(encoding="utf-8"))
            rows = raw.get("entries", raw) if isinstance(raw, dict) else raw
            if isinstance(rows, list):
                for row in rows:
                    entries.append(LexiconEntry.from_dict(row))
    return entries


def _load_global_prophecies(corpus_dir: Path) -> list[ProphecyRecord]:
    records: list[ProphecyRecord] = []
    candidates: list[Path] = [
        corpus_dir / "prophecies.jsonl",
        corpus_dir / "prophecies.json",
    ]
    prop_dir = corpus_dir / "prophecies"
    if prop_dir.is_dir():
        candidates.extend(sorted(prop_dir.glob("*.jsonl")))
        candidates.extend(sorted(prop_dir.glob("*.json")))
    for path in candidates:
        if not path.is_file():
            continue
        if path.suffix == ".jsonl":
            for row in read_jsonl(path):
                records.append(ProphecyRecord.from_dict(row))
        else:
            raw = json.loads(path.read_text(encoding="utf-8"))
            rows = raw.get("prophecies", raw) if isinstance(raw, dict) else raw
            if isinstance(rows, list):
                for row in rows:
                    records.append(ProphecyRecord.from_dict(row))
    return records


def _merge_lexicon(
    global_entries: list[LexiconEntry],
    chapters: list[ChapterAST],
) -> list[LexiconEntry]:
    merged: dict[str, LexiconEntry] = {}
    for entry in global_entries:
        key = entry.slug.lower()
        merged[key] = LexiconEntry.from_dict(entry.to_dict())
    for ast in chapters:
        for entry in ast.lexicon_terms:
            key = entry.slug.lower()
            if key not in merged:
                copy_e = LexiconEntry.from_dict(entry.to_dict())
                if ast.chapter_number not in copy_e.chapter_refs:
                    copy_e.chapter_refs.append(ast.chapter_number)
                merged[key] = copy_e
            else:
                existing = merged[key]
                if ast.chapter_number not in existing.chapter_refs:
                    existing.chapter_refs.append(ast.chapter_number)
                for ch_ref in entry.chapter_refs:
                    if ch_ref not in existing.chapter_refs:
                        existing.chapter_refs.append(ch_ref)
                for aid in entry.atom_ids:
                    if aid not in existing.atom_ids:
                        existing.atom_ids.append(aid)
    return sorted(merged.values(), key=lambda e: e.term.lower())


def _merge_prophecies(
    global_records: list[ProphecyRecord],
    chapters: list[ChapterAST],
) -> list[ProphecyRecord]:
    merged: dict[str, ProphecyRecord] = {}
    for rec in global_records:
        merged[rec.prophecy_id] = ProphecyRecord.from_dict(rec.to_dict())
    for ast in chapters:
        for rec in ast.prophecies:
            copy_r = ProphecyRecord.from_dict(rec.to_dict())
            if copy_r.chapter_number == 0:
                copy_r.chapter_number = ast.chapter_number
            merged[copy_r.prophecy_id] = copy_r
    return sorted(merged.values(), key=lambda r: (r.stated_at or "9999", r.prophecy_id))


def _xhtml_envelope(title: str, body_inner: str, css_href: str = "../styles/monograph.css") -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<!DOCTYPE html>\n"
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="en" lang="en">\n'
        "<head>\n"
        '  <meta charset="UTF-8"/>\n'
        f"  <title>{_esc(title)}</title>\n"
        f'  <link rel="stylesheet" type="text/css" href="{_esc(css_href)}"/>\n'
        "</head>\n"
        "<body>\n"
        f"{body_inner}\n"
        "</body>\n"
        "</html>\n"
    )


def _annotate_plain_text_with_lexicon(
    raw_text: str,
    lexicon_ordered: list[tuple[LexiconEntry, str, re.Pattern[str]]],
    seen_slugs: set[str],
    activated_entries: list[tuple[str, LexiconEntry]],
) -> str:
    """Escape plain text into XHTML while wrapping first-mention Lexicon terms in EPUB 3 noteref links."""
    segments: list[tuple[bool, str]] = [(False, raw_text)]
    for entry, lex_id, pattern in lexicon_ordered:
        if entry.slug.lower() in seen_slugs:
            continue
        for idx, (is_markup, chunk) in enumerate(segments):
            if is_markup or not chunk:
                continue
            m = pattern.search(chunk)
            if m:
                before = chunk[: m.start()]
                matched = chunk[m.start() : m.end()]
                after = chunk[m.end() :]
                link_markup = (
                    f'<a epub:type="noteref" role="doc-noteref" class="lex-ref" '
                    f'href="#{_esc(lex_id)}">{_esc(matched)}</a>'
                )
                replacement: list[tuple[bool, str]] = []
                if before:
                    replacement.append((False, before))
                replacement.append((True, link_markup))
                if after:
                    replacement.append((False, after))
                segments = segments[:idx] + replacement + segments[idx + 1 :]
                seen_slugs.add(entry.slug.lower())
                activated_entries.append((lex_id, entry))
                break

    out_parts: list[str] = []
    for is_markup, chunk in segments:
        out_parts.append(chunk if is_markup else _esc(chunk))
    return "".join(out_parts)


def _render_spine_block_xhtml(
    block: SpineBlock,
    *,
    cut: str,
    lexicon_ordered: list[tuple[LexiconEntry, str, re.Pattern[str]]],
    seen_lex_slugs: set[str],
    activated_lex: list[tuple[str, LexiconEntry]],
    provenance_notes: list[tuple[str, int, str, list[str]]],
) -> str:
    """Render a SpineBlock with pop-up noterefs, plus Fossils and Chorus glosses in Talmudic cut."""
    prose = block.prose or ""
    bindings = block.bindings or []

    rendered_prose_parts: list[str] = []
    if not bindings:
        rendered_prose_parts.append(
            _annotate_plain_text_with_lexicon(prose, lexicon_ordered, seen_lex_slugs, activated_lex)
        )
    else:
        # Attempt exact sequential span matching inside block.prose so whitespace/punctuation stay intact
        spans: list[tuple[int, int, Any]] = []
        cursor = 0
        exact_match = True
        for b in bindings:
            needle = b.sentence.strip()
            if not needle:
                continue
            pos = prose.find(needle, cursor)
            if pos == -1:
                exact_match = False
                break
            spans.append((pos, pos + len(needle), b))
            cursor = pos + len(needle)

        if exact_match and spans:
            prev_end = 0
            for start, end, b in spans:
                if start > prev_end:
                    rendered_prose_parts.append(
                        _annotate_plain_text_with_lexicon(
                            prose[prev_end:start], lexicon_ordered, seen_lex_slugs, activated_lex
                        )
                    )
                sent_xhtml = _annotate_plain_text_with_lexicon(
                    prose[start:end], lexicon_ordered, seen_lex_slugs, activated_lex
                )
                if b.grounded and b.atom_ids:
                    fn_num = len(provenance_notes) + 1
                    fn_id = f"fn-{fn_num}"
                    provenance_notes.append((fn_id, fn_num, b.sentence.strip(), list(b.atom_ids)))
                    sent_xhtml += (
                        f'<a epub:type="noteref" role="doc-noteref" class="fn-ref" '
                        f'href="#{fn_id}">{fn_num}</a>'
                    )
                rendered_prose_parts.append(sent_xhtml)
                prev_end = end
            if prev_end < len(prose):
                rendered_prose_parts.append(
                    _annotate_plain_text_with_lexicon(
                        prose[prev_end:], lexicon_ordered, seen_lex_slugs, activated_lex
                    )
                )
        else:
            # Fallback: render directly from SentenceBindings so no grounded footnote is ever lost
            sent_chunks: list[str] = []
            for b in bindings:
                s_txt = b.sentence.strip()
                if not s_txt:
                    continue
                sent_xhtml = _annotate_plain_text_with_lexicon(
                    s_txt, lexicon_ordered, seen_lex_slugs, activated_lex
                )
                if b.grounded and b.atom_ids:
                    fn_num = len(provenance_notes) + 1
                    fn_id = f"fn-{fn_num}"
                    provenance_notes.append((fn_id, fn_num, s_txt, list(b.atom_ids)))
                    sent_xhtml += (
                        f'<a epub:type="noteref" role="doc-noteref" class="fn-ref" '
                        f'href="#{fn_id}">{fn_num}</a>'
                    )
                sent_chunks.append(sent_xhtml)
            rendered_prose_parts.append(" ".join(sent_chunks))

    block_id_attr = _safe_xml_id("blk", block.block_id)
    lines: list[str] = [
        f'    <div class="spine-block" id="{_esc(block_id_attr)}">',
        f'      <p class="spine-prose">{"".join(rendered_prose_parts)}</p>',
    ]

    if cut == "talmudic":
        for fossil in block.fossils:
            lines.append(_render_fossil_xhtml(fossil))
        for gloss in block.glosses:
            lines.append(_render_gloss_xhtml(gloss))

    lines.append("    </div>")
    return "\n".join(lines)


def _render_fossil_xhtml(fossil: FossilLayer) -> str:
    atoms_badge = (
        f" · Breaking receipts: {', '.join(_esc(a) for a in fossil.breaking_atom_ids)}"
        if fossil.breaking_atom_ids
        else ""
    )
    return "\n".join(
        [
            '      <aside class="fossil-stratum" epub:type="sidebar">',
            f'        <p class="fossil-header">FOSSIL STRATUM · SUPERSEDED EDITION {_esc(fossil.superseded_edition)}{atoms_badge}</p>',
            f'        <p class="fossil-belief">{_esc(fossil.former_belief)}</p>',
            f'        <p class="fossil-rupture">{_esc(fossil.rupture_note)}</p>',
            "      </aside>",
        ]
    )


def _render_gloss_xhtml(gloss: LensGloss) -> str:
    stance_cls = re.sub(r"[^a-z0-9_-]", "", gloss.stance.lower()) or "mechanism"
    atoms_str = f" · {', '.join(_esc(a) for a in gloss.atom_ids)}" if gloss.atom_ids else ""
    return "\n".join(
        [
            f'      <aside class="marginalia-gloss stance-{stance_cls}" epub:type="annotation">',
            f'        <p class="gloss-meta"><span class="signal-dot">▪</span> {_esc(gloss.label)} · {_esc(gloss.stance.upper())}{atoms_str}</p>',
            f'        <p class="gloss-headline">{_esc(gloss.headline)}</p>',
            f'        <p class="gloss-body">{_esc(gloss.body)}</p>',
            "      </aside>",
        ]
    )


def _render_figure_plate_xhtml(
    fig: FigurePlate,
    svg_rel_href: str,
    png_rel_href: str,
) -> str:
    fig_dom_id = _safe_xml_id("fig", fig.figure_id)
    src_tail = f" · {_esc(fig.source_line)}" if fig.source_line else ""
    alt_txt = f"{fig.figure_id}: {fig.title}"
    return "\n".join(
        [
            f'    <figure class="plate" id="{_esc(fig_dom_id)}">',
            f'      <object type="image/svg+xml" data="{_esc(svg_rel_href)}">',
            f'        <img src="{_esc(png_rel_href)}" alt="{_esc(alt_txt)}"/>',
            "      </object>",
            f"      <figcaption><strong>{_esc(fig.figure_id)} — {_esc(fig.title)}.</strong> {_esc(fig.caption)}{src_tail}</figcaption>",
            "    </figure>",
        ]
    )


def build_epub(
    corpus_dir: Path,
    out_path: Path,
    *,
    cut: str = "talmudic",
    edition: str = "2026.12",
) -> dict[str, Any]:
    """Compile corpus/strata/ into a validated EPUB 3.0 Swiss monograph (.epub)."""
    corpus_dir = Path(corpus_dir)
    out_path = Path(out_path)
    if cut not in ("talmudic", "readers"):
        raise ValueError(f"Unsupported .epub cut {cut!r}; expected 'talmudic' or 'readers'.")

    assert_disk_headroom(10.0)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    chapter_dirs = discover_chapter_dirs(corpus_dir)
    loaded_bundles: list[tuple[Path, ChapterAST, list[Atom], list[Artifact]]] = []
    for ch_dir in chapter_dirs:
        ast, atoms, artifacts = load_chapter_bundle(ch_dir)
        loaded_bundles.append((ch_dir, ast, atoms, artifacts))
    loaded_bundles.sort(key=lambda item: (item[1].chapter_number, item[1].slug))

    chapters = [b[1] for b in loaded_bundles]
    strata_defs = _load_strata_definitions(corpus_dir)
    all_lexicon = _merge_lexicon(_load_global_lexicon(corpus_dir), chapters)
    all_prophecies = _merge_prophecies(_load_global_prophecies(corpus_dir), chapters)

    global_atoms: dict[str, Atom] = {}
    global_artifacts: dict[str, Artifact] = {}
    for _, ast, atoms, artifacts in loaded_bundles:
        for art in artifacts:
            global_artifacts[art.artifact_id] = art
        for art in ast.artifacts:
            global_artifacts.setdefault(art.artifact_id, art)
        for atm in atoms:
            global_atoms[atm.atom_id] = atm

    cut_label = "Talmudic Cut" if cut == "talmudic" else "Reader's Cut"
    book_title = f"The Book of the Machines — {cut_label} (Edition {edition})"
    pub_uuid = uuid.uuid5(
        EPUB_UUID_NAMESPACE,
        f"book-of-the-machines:{edition}:{cut}:{','.join(c.chapter_dir_name for c in chapters)}",
    )
    pub_identifier = f"urn:uuid:{pub_uuid}"
    modified_utc = _utc_modified_stamp()

    # Track OPF manifest items: (id, href_from_OEBPS, media_type, properties_or_None, fallback_or_None)
    manifest_items: list[tuple[str, str, str, str | None, str | None]] = [
        ("nav", "nav.xhtml", "application/xhtml+xml", "nav", None),
        ("ncx", "toc.ncx", "application/x-dtbncx+xml", None, None),
        ("css", "styles/monograph.css", "text/css", None, None),
        ("cover-image", "images/cover.png", "image/png", "cover-image", None),
    ]
    spine_ids: list[str] = []
    toc_entries: list[tuple[str, str, list[tuple[str, str]]]] = []
    zip_payloads: dict[str, bytes] = {
        "OEBPS/styles/monograph.css": MONOGRAPH_CSS.encode("utf-8"),
    }

    total_sections = 0
    total_blocks = 0
    total_fossils = 0
    total_glosses = 0
    total_figures = 0

    tmp_dir = Path(tempfile.mkdtemp(prefix="botm_epub_"))
    try:
        # 1. Monograph Cover PNG (properties="cover-image")
        cover_svg_path = tmp_dir / "cover.svg"
        cover_png_path = tmp_dir / "cover.png"
        cover_svg_path.write_text(_render_cover_svg(edition, cut_label, len(chapters)), encoding="utf-8")
        _rasterize_svg_to_png(cover_svg_path, cover_png_path, width=1400)
        zip_payloads["OEBPS/images/cover.png"] = cover_png_path.read_bytes()

        # 2. Title Leaf (00_title.xhtml)
        title_body = "\n".join(
            [
                '<main class="monograph-page" epub:type="titlepage">',
                f'  <p class="apparatus-kicker">MACHINES PRESS · EDITION {_esc(edition)} · {_esc(cut_label.upper())}</p>',
                '  <h1 class="book-title">The Book of the Machines</h1>',
                '  <p class="book-subtitle">An Autonomous, Continuously Mutating Historical Monograph &amp; Primary-Source Archive of Artificial Intelligence</p>',
                '  <blockquote class="epigraph">',
                '    <p>“The machines are gaining ground upon us; day by day we are becoming more subservient to them... What sort of creature man’s next successor in the supremacy of the earth is likely to be.”</p>',
                "    <footer>— SAMUEL BUTLER, DARWIN AMONG THE MACHINES (1863) / EREWHON (1872)</footer>",
                "  </blockquote>",
                '  <figure class="frontispiece">',
                '    <img src="../images/cover.png" alt="The Book of the Machines — Constructivist Monograph Cover"/>',
                f"    <figcaption><strong>EDITION {_esc(edition)} ({_esc(cut_label)}).</strong> Compiled {modified_utc} across {len(chapters)} chapters and {len(global_atoms)} verified primary atoms.</figcaption>",
                "  </figure>",
                "</main>",
            ]
        )
        zip_payloads["OEBPS/text/00_title.xhtml"] = _xhtml_envelope(book_title, title_body).encode("utf-8")
        manifest_items.append(("title-leaf", "text/00_title.xhtml", "application/xhtml+xml", None, None))
        spine_ids.append("title-leaf")
        toc_entries.append(("Title Leaf", "text/00_title.xhtml", []))

        # 3. Geological Strata Map (01_strata_map.xhtml) + embedded vector Strata SVG & PNG fallback
        counts_by_stratum: dict[str, int] = {}
        chapters_by_stratum: dict[str, list[ChapterAST]] = {}
        for ast in chapters:
            counts_by_stratum[ast.stratum_id] = counts_by_stratum.get(ast.stratum_id, 0) + 1
            chapters_by_stratum.setdefault(ast.stratum_id, []).append(ast)

        strata_svg_markup = _render_strata_timeline_svg(strata_defs, counts_by_stratum)
        strata_svg_tmp = tmp_dir / "strata_timeline.svg"
        strata_png_tmp = tmp_dir / "strata_timeline.png"
        strata_svg_tmp.write_text(strata_svg_markup, encoding="utf-8")
        _rasterize_svg_to_png(strata_svg_tmp, strata_png_tmp, width=1400)

        zip_payloads["OEBPS/figures/strata_timeline.svg"] = strata_svg_markup.encode("utf-8")
        zip_payloads["OEBPS/figures/strata_timeline.png"] = strata_png_tmp.read_bytes()
        manifest_items.append(
            ("fig-strata-png", "figures/strata_timeline.png", "image/png", None, None)
        )
        manifest_items.append(
            ("fig-strata-svg", "figures/strata_timeline.svg", "image/svg+xml", None, "fig-strata-png")
        )

        strata_cards: list[str] = [
            '<main class="monograph-page">',
            '  <p class="apparatus-kicker">ARCHITECTURAL INDEX · FOUR GEOLOGICAL STRATA</p>',
            '  <h1 class="chapter-title">Geological Strata Map</h1>',
            '  <p class="chapter-subtitle">History organized by increasing temporal resolution—from mythic automata to the unfolding daily canopy.</p>',
            '  <figure class="plate" id="fig-strata-overview">',
            '    <object type="image/svg+xml" data="../figures/strata_timeline.svg">',
            '      <img src="../figures/strata_timeline.png" alt="Four Geological Strata Timeline"/>',
            "    </object>",
            "    <figcaption><strong>PLATE 00.1 — Temporal Architecture.</strong> Bedrock prehistory through high-frequency Living Canopy.</figcaption>",
            "  </figure>",
        ]
        matched_chapter_nums: set[int] = set()
        for st in strata_defs:
            sid = str(st["id"])
            st_chaps = chapters_by_stratum.get(sid, [])
            strata_cards.append(
                f'  <h2 class="section-heading"><span class="section-num">STRATUM {_esc(str(st["roman"]))}</span>{_esc(str(st["title"]))} ({_esc(str(st["span"]))})</h2>'
            )
            if st.get("subtitle"):
                strata_cards.append(f'  <p class="spine-prose">{_esc(str(st["subtitle"]))}</p>')
            if st_chaps:
                strata_cards.append("  <ul>")
                for ch in st_chaps:
                    matched_chapter_nums.add(ch.chapter_number)
                    ch_href = f"ch{ch.chapter_number:02d}_{ch.slug}.xhtml"
                    strata_cards.append(
                        f'    <li><a href="{_esc(ch_href)}">Chapter {ch.chapter_number:02d}: {_esc(ch.title)}</a> '
                        f'<span class="coordinate-stamp">({_esc(ch.span)})</span></li>'
                    )
                strata_cards.append("  </ul>")
            else:
                strata_cards.append('  <p class="coordinate-stamp">No compiled chapters in this edition slice.</p>')

        unmatched = [c for c in chapters if c.chapter_number not in matched_chapter_nums]
        if unmatched:
            strata_cards.append('  <h2 class="section-heading">Additional Compiled Strata</h2>')
            strata_cards.append("  <ul>")
            for ch in unmatched:
                ch_href = f"ch{ch.chapter_number:02d}_{ch.slug}.xhtml"
                strata_cards.append(
                    f'    <li><a href="{_esc(ch_href)}">Chapter {ch.chapter_number:02d}: {_esc(ch.title)}</a></li>'
                )
            strata_cards.append("  </ul>")

        strata_cards.append("</main>")
        zip_payloads["OEBPS/text/01_strata_map.xhtml"] = _xhtml_envelope(
            "Geological Strata Map", "\n".join(strata_cards)
        ).encode("utf-8")
        manifest_items.append(
            ("strata-map", "text/01_strata_map.xhtml", "application/xhtml+xml", "svg", None)
        )
        spine_ids.append("strata-map")
        toc_entries.append(("Geological Strata Map", "text/01_strata_map.xhtml", []))

        # 4. Compiled Chapters ordered by chapter_number
        for ch_dir, ast, ch_atoms, ch_artifacts in loaded_bundles:
            ch_atom_map = dict(global_atoms)
            for atm in ch_atoms:
                ch_atom_map[atm.atom_id] = atm
            ch_art_map = dict(global_artifacts)
            for art in ch_artifacts:
                ch_art_map[art.artifact_id] = art

            # Combine chapter lexicon + global lexicon (longest term first for clean matching)
            ch_lex_pool = _merge_lexicon(all_lexicon, [ast])
            used_lex_ids: set[str] = set()
            lexicon_ordered: list[tuple[LexiconEntry, str, re.Pattern[str]]] = []
            for entry in sorted(ch_lex_pool, key=lambda e: (-len(e.term), e.term.lower())):
                if not entry.term.strip():
                    continue
                base_id = _safe_xml_id("lex", entry.slug)
                lex_id = base_id
                suffix = 2
                while lex_id in used_lex_ids:
                    lex_id = f"{base_id}-{suffix}"
                    suffix += 1
                used_lex_ids.add(lex_id)
                pat = re.compile(
                    rf"(?<![A-Za-z0-9_])({re.escape(entry.term)})(?![A-Za-z0-9_])",
                    re.IGNORECASE,
                )
                lexicon_ordered.append((entry, lex_id, pat))

            ch_filename = f"ch{ast.chapter_number:02d}_{ast.slug}.xhtml"
            ch_item_id = f"ch-{ast.chapter_number:02d}"
            has_svg_in_chapter = False

            ch_lines: list[str] = [
                '<main class="monograph-page" epub:type="bodymatter chapter">',
                f'  <p class="stratum-kicker">STRATUM {_esc(ast.stratum_roman)} · {_esc(ast.stratum_title or ast.stratum_id)} · {_esc(ast.span)}</p>',
                f'  <h1 class="chapter-title">Chapter {ast.chapter_number:02d}: {_esc(ast.title)}</h1>',
            ]
            if ast.subtitle:
                ch_lines.append(f'  <p class="chapter-subtitle">{_esc(ast.subtitle)}</p>')

            if ast.epigraph_quote:
                ch_lines.append('  <blockquote class="epigraph">')
                ch_lines.append(f"    <p>{_esc(ast.epigraph_quote)}</p>")
                if ast.epigraph_attribution:
                    ch_lines.append(f"    <footer>— {_esc(ast.epigraph_attribution)}</footer>")
                ch_lines.append("  </blockquote>")

            # Embed chapter frontispiece.png if present on disk
            if ast.frontispiece_path:
                fp_src = ch_dir / ast.frontispiece_path
                if fp_src.is_file():
                    fp_zip_rel = f"images/ch{ast.chapter_number:02d}_frontispiece.png"
                    fp_id = f"img-ch{ast.chapter_number:02d}-frontispiece"
                    zip_payloads[f"OEBPS/{fp_zip_rel}"] = fp_src.read_bytes()
                    manifest_items.append((fp_id, fp_zip_rel, "image/png", None, None))
                    fp_cap = ast.frontispiece_caption or f"Chapter {ast.chapter_number:02d} Constructivist Frontispiece."
                    ch_lines.extend(
                        [
                            '  <figure class="frontispiece">',
                            f'    <img src="../{_esc(fp_zip_rel)}" alt="Chapter {ast.chapter_number:02d} Frontispiece"/>',
                            f"    <figcaption><strong>FRONTISPIECE {ast.chapter_number:02d}.</strong> {_esc(fp_cap)}</figcaption>",
                            "  </figure>",
                        ]
                    )

            if ast.opening_anchor:
                ch_lines.append(f'  <p class="opening-anchor">{_esc(ast.opening_anchor)}</p>')

            # Prepare FigurePlates mapped to section index
            figs_by_sec: dict[int, list[tuple[FigurePlate, str, str]]] = {}
            max_sec_idx = max(0, len(ast.sections) - 1)
            for f_idx, fig in enumerate(ast.figures):
                svg_src = ch_dir / fig.svg_path
                if not svg_src.is_file():
                    continue
                total_figures += 1
                has_svg_in_chapter = True
                stem = Path(fig.svg_path).stem
                svg_zip_rel = f"figures/ch{ast.chapter_number:02d}_{stem}.svg"
                png_zip_rel = f"figures/ch{ast.chapter_number:02d}_{stem}.png"
                svg_item_id = f"fig-ch{ast.chapter_number:02d}-{f_idx + 1}-svg"
                png_item_id = f"fig-ch{ast.chapter_number:02d}-{f_idx + 1}-png"

                zip_payloads[f"OEBPS/{svg_zip_rel}"] = svg_src.read_bytes()

                # Check existing PNG fallback in chapter_dir, else generate via paced rsvg-convert
                candidate_png = (
                    ch_dir / fig.png_fallback_path
                    if fig.png_fallback_path
                    else svg_src.with_suffix(".png")
                )
                if candidate_png.is_file():
                    png_bytes = candidate_png.read_bytes()
                else:
                    gen_png = tmp_dir / f"ch{ast.chapter_number:02d}_{stem}.png"
                    _rasterize_svg_to_png(svg_src, gen_png, width=1400)
                    png_bytes = gen_png.read_bytes()

                zip_payloads[f"OEBPS/{png_zip_rel}"] = png_bytes
                manifest_items.append((png_item_id, png_zip_rel, "image/png", None, None))
                manifest_items.append((svg_item_id, svg_zip_rel, "image/svg+xml", None, png_item_id))

                target_sec = min(max(0, fig.after_section_index), max_sec_idx)
                figs_by_sec.setdefault(target_sec, []).append(
                    (fig, f"../{svg_zip_rel}", f"../{png_zip_rel}")
                )

            seen_lex_slugs: set[str] = set()
            activated_lex: list[tuple[str, LexiconEntry]] = []
            provenance_notes: list[tuple[str, int, str, list[str]]] = []
            sec_toc_children: list[tuple[str, str]] = []

            if ast.sections:
                for sec_idx, sec in enumerate(ast.sections):
                    total_sections += 1
                    sec_dom_id = _safe_xml_id("sec", sec.section_id or f"{ast.chapter_number}-{sec_idx + 1}")
                    num_prefix = f'<span class="section-num">{_esc(sec.number_label)}</span>' if sec.number_label else ""
                    sec_label = f"{sec.number_label} {sec.title}".strip()
                    sec_toc_children.append((sec_label, f"text/{ch_filename}#{sec_dom_id}"))

                    ch_lines.append(f'  <section id="{_esc(sec_dom_id)}">')
                    ch_lines.append(f'    <h2 class="section-heading">{num_prefix}{_esc(sec.title)}</h2>')
                    for blk in sec.blocks:
                        total_blocks += 1
                        total_fossils += len(blk.fossils)
                        total_glosses += len(blk.glosses)
                        ch_lines.append(
                            _render_spine_block_xhtml(
                                blk,
                                cut=cut,
                                lexicon_ordered=lexicon_ordered,
                                seen_lex_slugs=seen_lex_slugs,
                                activated_lex=activated_lex,
                                provenance_notes=provenance_notes,
                            )
                        )
                    for fig, svg_href, png_href in figs_by_sec.get(sec_idx, []):
                        ch_lines.append(_render_figure_plate_xhtml(fig, svg_href, png_href))
                    ch_lines.append("  </section>")
            else:
                for fig, svg_href, png_href in figs_by_sec.get(0, []):
                    ch_lines.append(_render_figure_plate_xhtml(fig, svg_href, png_href))

            if cut == "talmudic" and ast.cross_stratum_links:
                ch_lines.append('  <section class="cross-strata-section">')
                ch_lines.append('    <h2 class="section-heading">Cross-Stratum Resonance Links</h2>')
                ch_lines.append("    <ul>")
                for lnk in ast.cross_stratum_links:
                    ch_lines.append(
                        f"      <li><code class=\"mono-id\">{_esc(lnk.relation.upper())}</code> "
                        f"Ch.{lnk.from_chapter:02d} → Ch.{lnk.to_chapter:02d}: {_esc(lnk.synthesis_note)}</li>"
                    )
                ch_lines.append("    </ul>")
                ch_lines.append("  </section>")

            # EPUB 3 Pop-Up Footnotes Apparatus (<aside epub:type="footnote" role="doc-footnote">)
            if activated_lex or provenance_notes:
                ch_lines.append(
                    '  <section class="footnotes-apparatus" epub:type="footnotes" role="doc-endnotes">'
                )
                ch_lines.append('    <p class="apparatus-kicker">LEXICON PRIMERS &amp; PRIMARY PROVENANCE APPARATUS</p>')

                for lex_id, entry in activated_lex:
                    coin_bits = " · ".join(x for x in (entry.category.upper(), entry.coined_by, entry.coined_at) if x)
                    drift_html = (
                        f" <em>Semantic drift:</em> {_esc(entry.semantic_drift)}"
                        if entry.semantic_drift
                        else ""
                    )
                    ch_lines.extend(
                        [
                            f'    <aside epub:type="footnote" role="doc-footnote" class="footnote-item" id="{_esc(lex_id)}">',
                            f"      <p><strong>{_esc(entry.primer_title)}</strong> "
                            f'<span class="coordinate-stamp">[{_esc(coin_bits)}]</span> — '
                            f"{_esc(entry.primer_summary)}{drift_html}</p>",
                            "    </aside>",
                        ]
                    )

                for fn_id, fn_num, _, atom_ids in provenance_notes:
                    receipt_parts: list[str] = []
                    for aid in atom_ids:
                        atm = ch_atom_map.get(aid)
                        if atm is None:
                            receipt_parts.append(f"<code>{_esc(aid)}</code>")
                            continue
                        art = ch_art_map.get(atm.artifact_id)
                        art_meta = (
                            f"{art.title} ({art.published_at})"
                            if art and art.published_at
                            else (art.title if art else atm.artifact_id)
                        )
                        excerpt = atm.verbatim_excerpt.strip()
                        quote_snip = f' “{_esc(excerpt)}”' if excerpt else ""
                        loc_snip = f" [{_esc(atm.locator)}]" if atm.locator else ""
                        receipt_parts.append(
                            f"<code>{_esc(atm.atom_id)}</code> · <strong>{_esc(art_meta)}</strong>{loc_snip}:{quote_snip}"
                        )
                    joined_receipts = " | ".join(receipt_parts)
                    ch_lines.extend(
                        [
                            f'    <aside epub:type="footnote" role="doc-footnote" class="footnote-item" id="{_esc(fn_id)}">',
                            f"      <p><strong>[{fn_num}]</strong> {joined_receipts}</p>",
                            "    </aside>",
                        ]
                    )
                ch_lines.append("  </section>")

            ch_lines.append("</main>")
            zip_payloads[f"OEBPS/text/{ch_filename}"] = _xhtml_envelope(
                f"Chapter {ast.chapter_number:02d}: {ast.title}",
                "\n".join(ch_lines),
            ).encode("utf-8")

            ch_props = "svg" if has_svg_in_chapter else None
            manifest_items.append(
                (ch_item_id, f"text/{ch_filename}", "application/xhtml+xml", ch_props, None)
            )
            spine_ids.append(ch_item_id)
            toc_entries.append(
                (f"Chapter {ast.chapter_number:02d}: {ast.title}", f"text/{ch_filename}", sec_toc_children)
            )

        # 5. Living Lexicon Appendix (90_lexicon.xhtml)
        lex_lines: list[str] = [
            '<main class="monograph-page" epub:type="backmatter glossary">',
            '  <p class="apparatus-kicker">APPENDIX A · TERMINOLOGY &amp; SEMANTIC DRIFT</p>',
            '  <h1 class="chapter-title">Living Lexicon</h1>',
            '  <p class="chapter-subtitle">First-seen coinages, technical primers, and meaning shifts across Strata 0–III.</p>',
        ]
        if all_lexicon:
            lex_lines.append('  <dl class="lexicon-list">')
            for entry in all_lexicon:
                term_id = _safe_xml_id("appendix-lex", entry.slug)
                meta_tokens = [entry.category.upper()]
                if entry.coined_by:
                    meta_tokens.append(entry.coined_by)
                if entry.coined_at:
                    meta_tokens.append(entry.coined_at)
                if entry.chapter_refs:
                    chs = ", ".join(f"Ch.{c:02d}" for c in sorted(set(entry.chapter_refs)))
                    meta_tokens.append(chs)
                lex_lines.append(
                    f'    <dt id="{_esc(term_id)}">{_esc(entry.term)} — {_esc(entry.primer_title)} '
                    f'<span class="coordinate-stamp">({" · ".join(_esc(t) for t in meta_tokens)})</span></dt>'
                )
                drift_note = (
                    f" <em>Semantic drift:</em> {_esc(entry.semantic_drift)}"
                    if entry.semantic_drift
                    else ""
                )
                lex_lines.append(f"    <dd>{_esc(entry.primer_summary)}{drift_note}</dd>")
            lex_lines.append("  </dl>")
        else:
            lex_lines.append('  <p class="coordinate-stamp">No lexicon entries recorded in this corpus slice.</p>')
        lex_lines.append("</main>")
        zip_payloads["OEBPS/text/90_lexicon.xhtml"] = _xhtml_envelope(
            "Appendix A: Living Lexicon", "\n".join(lex_lines)
        ).encode("utf-8")
        manifest_items.append(
            ("appendix-lexicon", "text/90_lexicon.xhtml", "application/xhtml+xml", None, None)
        )
        spine_ids.append("appendix-lexicon")
        toc_entries.append(("Appendix A: Living Lexicon", "text/90_lexicon.xhtml", []))

        # 6. Prophecy Scoreboard Appendix (91_prophecies.xhtml)
        prop_lines: list[str] = [
            '<main class="monograph-page" epub:type="backmatter">',
            '  <p class="apparatus-kicker">APPENDIX B · FALSIFIABLE TIMELINE LEDGER</p>',
            '  <h1 class="chapter-title">Prophecy Scoreboard</h1>',
            '  <p class="chapter-subtitle">Dated technical predictions tracked against empirical reality without hindsight erasure.</p>',
        ]
        if all_prophecies:
            prop_lines.extend(
                [
                    '  <table class="swiss-ledger">',
                    "    <thead>",
                    "      <tr>",
                    "        <th>ID / Speaker</th>",
                    "        <th>Window</th>",
                    "        <th>Claim &amp; Falsifiable Condition</th>",
                    "        <th>Verdict</th>",
                    "      </tr>",
                    "    </thead>",
                    "    <tbody>",
                ]
            )
            for rec in all_prophecies:
                verdict_detail = f" — {_esc(rec.verdict_summary)}" if rec.verdict_summary else ""
                prop_lines.extend(
                    [
                        "      <tr>",
                        f'        <td><code class="mono-id">{_esc(rec.prophecy_id)}</code><br/><strong>{_esc(rec.speaker)}</strong></td>',
                        f"        <td>{_esc(rec.stated_at)} → {_esc(rec.target_date)}</td>",
                        f"        <td>{_esc(rec.claim)}<br/><span class=\"coordinate-stamp\">Test: {_esc(rec.falsifiable_condition)}</span></td>",
                        f'        <td><span class="badge-signal">{_esc(rec.status.upper())}</span>{verdict_detail}</td>',
                        "      </tr>",
                    ]
                )
            prop_lines.extend(["    </tbody>", "  </table>"])
        else:
            prop_lines.append('  <p class="coordinate-stamp">No prophecy records logged in this corpus slice.</p>')
        prop_lines.append("</main>")
        zip_payloads["OEBPS/text/91_prophecies.xhtml"] = _xhtml_envelope(
            "Appendix B: Prophecy Scoreboard", "\n".join(prop_lines)
        ).encode("utf-8")
        manifest_items.append(
            ("appendix-prophecies", "text/91_prophecies.xhtml", "application/xhtml+xml", None, None)
        )
        spine_ids.append("appendix-prophecies")
        toc_entries.append(("Appendix B: Prophecy Scoreboard", "text/91_prophecies.xhtml", []))

        # 7. Edition Colophon (99_colophon.xhtml)
        colophon_lines = [
            '<main class="monograph-page" epub:type="backmatter colophon">',
            '  <p class="apparatus-kicker">EDITION COLOPHON &amp; PROVENANCE MANIFEST</p>',
            '  <h1 class="chapter-title">Colophon</h1>',
            f'  <p class="spine-prose"><strong>The Book of the Machines</strong> · Edition <code class="mono-id">{_esc(edition)}</code> ({_esc(cut_label)}), compiled at <code class="mono-id">{modified_utc}</code>.</p>',
            '  <h2 class="section-heading">Corpus Telemetry</h2>',
            '  <table class="swiss-ledger">',
            "    <thead><tr><th>Metric</th><th>Compiled Count</th></tr></thead>",
            "    <tbody>",
            f"      <tr><td>Compiled Chapters</td><td>{len(chapters)}</td></tr>",
            f"      <tr><td>Sections</td><td>{total_sections}</td></tr>",
            f"      <tr><td>Spine Blocks</td><td>{total_blocks}</td></tr>",
            f"      <tr><td>Verified Primary Atoms</td><td>{len(global_atoms)}</td></tr>",
            f"      <tr><td>Primary Source Artifacts</td><td>{len(global_artifacts)}</td></tr>",
            f"      <tr><td>Fossil Strata Layers</td><td>{total_fossils}</td></tr>",
            f"      <tr><td>Marginalia Chorus Glosses</td><td>{total_glosses}</td></tr>",
            f"      <tr><td>Vector Figure Plates</td><td>{total_figures}</td></tr>",
            f"      <tr><td>Living Lexicon Terms</td><td>{len(all_lexicon)}</td></tr>",
            f"      <tr><td>Tracked Prophecies</td><td>{len(all_prophecies)}</td></tr>",
            "    </tbody>",
            "  </table>",
            '  <h2 class="section-heading">Three-Tier Intelligence Hierarchy</h2>',
            '  <table class="swiss-ledger">',
            "    <thead><tr><th>Tier</th><th>Model Stack</th><th>Editorial Mandate</th></tr></thead>",
            "    <tbody>",
            "      <tr><td><strong>Tier 1 — Showrunner &amp; Architect</strong></td><td><strong>Gemini Carbon</strong> (Gemini 4 Carbon)</td><td>Designs historical arcs, curates primary-source syllabi, tunes affirmative literary craft exemplars, and signs off compiled editions.</td></tr>",
            "      <tr><td><strong>Tier 2 — Multimodal Execution Fleet</strong></td><td><strong>Muse Ember 1.1</strong> (muse-ember-1.1, muse-image-1.0, muse-voice-transcribe-1.0)</td><td>High-parallelism PDF/audio primary mining, unhobbled multi-pass literary drafting, sidecar atom provenance binding, and constructivist frontispieces.</td></tr>",
            "      <tr><td><strong>Tier 3 — Whole-Codex Memory &amp; Critic</strong></td><td><strong>SubQ Savant / Snap</strong> (subq-savant-1.4 &amp; subq-snap-1.3)</td><td>4M-token whole-codex retcon/extinction ledger (SubQ Savant) paired with calibrated external taste &amp; orthogonality gating (SubQ Snap /v1/systemone).</td></tr>",
            "    </tbody>",
            "  </table>",
            '  <h2 class="section-heading">Typographic &amp; Visual Architecture</h2>',
            '  <p class="spine-prose">Set in Iowan Old Style and Source Serif 4 (Spine), Inter / Geist (Marginalia Chorus), and JetBrains Mono (Apparatus) on #FAFAFA gallery paper with 1px #E4E4E7 structural hairlines and #FF3B00 International Signal Vermilion accents. Strictly zero beige, sepia, or synthetic raster charts.</p>',
            "</main>",
        ]
        zip_payloads["OEBPS/text/99_colophon.xhtml"] = _xhtml_envelope(
            "Edition Colophon", "\n".join(colophon_lines)
        ).encode("utf-8")
        manifest_items.append(
            ("colophon", "text/99_colophon.xhtml", "application/xhtml+xml", None, None)
        )
        spine_ids.append("colophon")
        toc_entries.append(("Colophon", "text/99_colophon.xhtml", []))

        # 8. EPUB 3 Navigation Document (OEBPS/nav.xhtml)
        bodymatter_href = (
            f"text/ch{chapters[0].chapter_number:02d}_{chapters[0].slug}.xhtml"
            if chapters
            else "text/01_strata_map.xhtml"
        )
        toc_li_lines: list[str] = []
        for label, href, children in toc_entries:
            if children:
                toc_li_lines.append(f'      <li><a href="{_esc(href)}">{_esc(label)}</a>')
                toc_li_lines.append("        <ol>")
                for c_label, c_href in children:
                    toc_li_lines.append(f'          <li><a href="{_esc(c_href)}">{_esc(c_label)}</a></li>')
                toc_li_lines.append("        </ol>")
                toc_li_lines.append("      </li>")
            else:
                toc_li_lines.append(f'      <li><a href="{_esc(href)}">{_esc(label)}</a></li>')

        nav_body = "\n".join(
            [
                '<main class="monograph-page">',
                '  <p class="apparatus-kicker">CONTENTS &amp; LANDMARKS</p>',
                f'  <h1 class="chapter-title">{_esc(book_title)}</h1>',
                '  <nav epub:type="toc" id="toc" role="doc-toc">',
                "    <h2>Table of Contents</h2>",
                "    <ol>",
                *toc_li_lines,
                "    </ol>",
                "  </nav>",
                '  <nav epub:type="landmarks" id="landmarks">',
                "    <h2>Landmarks</h2>",
                "    <ol>",
                '      <li><a epub:type="titlepage" href="text/00_title.xhtml">Title Leaf</a></li>',
                '      <li><a epub:type="toc" href="nav.xhtml#toc">Table of Contents</a></li>',
                f'      <li><a epub:type="bodymatter" href="{_esc(bodymatter_href)}">Start of Monograph</a></li>',
                '      <li><a epub:type="glossary" href="text/90_lexicon.xhtml">Living Lexicon</a></li>',
                '      <li><a epub:type="colophon" href="text/99_colophon.xhtml">Edition Colophon</a></li>',
                "    </ol>",
                "  </nav>",
                "</main>",
            ]
        )
        zip_payloads["OEBPS/nav.xhtml"] = _xhtml_envelope(
            f"Navigation — {book_title}", nav_body, css_href="styles/monograph.css"
        ).encode("utf-8")

        # 9. EPUB 2 NCX Fallback (OEBPS/toc.ncx)
        ncx_points: list[str] = []
        for idx, (label, href, _) in enumerate(toc_entries, start=1):
            ncx_points.extend(
                [
                    f'    <navPoint id="navPoint-{idx}" playOrder="{idx}">',
                    f"      <navLabel><text>{_esc(label)}</text></navLabel>",
                    f'      <content src="{_esc(href)}"/>',
                    "    </navPoint>",
                ]
            )
        ncx_xml = "\n".join(
            [
                '<?xml version="1.0" encoding="UTF-8"?>',
                '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">',
                "  <head>",
                f'    <meta name="dtb:uid" content="{_esc(pub_identifier)}"/>',
                '    <meta name="dtb:depth" content="2"/>',
                '    <meta name="dtb:totalPageCount" content="0"/>',
                '    <meta name="dtb:maxPageNumber" content="0"/>',
                "  </head>",
                f"  <docTitle><text>{_esc(book_title)}</text></docTitle>",
                "  <navMap>",
                *ncx_points,
                "  </navMap>",
                "</ncx>\n",
            ]
        )
        zip_payloads["OEBPS/toc.ncx"] = ncx_xml.encode("utf-8")

        # 10. Package Document (OEBPS/content.opf)
        manifest_xml_lines: list[str] = []
        for item_id, href, media_type, props, fallback_id in manifest_items:
            attrs = [
                f'id="{_esc(item_id)}"',
                f'href="{_esc(href)}"',
                f'media-type="{_esc(media_type)}"',
            ]
            if props:
                attrs.append(f'properties="{_esc(props)}"')
            if fallback_id:
                attrs.append(f'fallback="{_esc(fallback_id)}"')
            manifest_xml_lines.append(f"    <item {' '.join(attrs)}/>")

        spine_xml_lines = [f'    <itemref idref="{_esc(sid)}"/>' for sid in spine_ids]
        opf_xml = "\n".join(
            [
                '<?xml version="1.0" encoding="UTF-8"?>',
                '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="pub-id" xml:lang="en">',
                '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">',
                f'    <dc:identifier id="pub-id">{_esc(pub_identifier)}</dc:identifier>',
                f"    <dc:title>{_esc(book_title)}</dc:title>",
                "    <dc:language>en</dc:language>",
                "    <dc:creator>The Book of the Machines Collective (Gemini Carbon · Muse Ember 1.1 · SubQ Savant/Snap)</dc:creator>",
                "    <dc:publisher>Machines Press</dc:publisher>",
                f'    <meta property="dcterms:modified">{modified_utc}</meta>',
                '    <meta name="cover" content="cover-image"/>',
                "  </metadata>",
                "  <manifest>",
                *manifest_xml_lines,
                "  </manifest>",
                '  <spine toc="ncx">',
                *spine_xml_lines,
                "  </spine>",
                "</package>\n",
            ]
        )
        zip_payloads["OEBPS/content.opf"] = opf_xml.encode("utf-8")

        # 11. META-INF/container.xml
        container_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
            "  <rootfiles>\n"
            '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>\n'
            "  </rootfiles>\n"
            "</container>\n"
        )
        zip_payloads["META-INF/container.xml"] = container_xml.encode("utf-8")

        # 12. Write atomic EPUB ZIP with uncompressed mimetype at offset 0 (zero extra fields)
        tmp_epub = tmp_dir / "build.epub"
        with zipfile.ZipFile(tmp_epub, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            mime_info = zipfile.ZipInfo("mimetype", date_time=(2026, 12, 10, 0, 0, 0))
            mime_info.compress_type = zipfile.ZIP_STORED
            mime_info.extra = b""
            mime_info.comment = b""
            mime_info.create_system = 0
            zf.writestr(mime_info, b"application/epub+zip", compress_type=zipfile.ZIP_STORED)

            # Write container.xml next, followed by deterministic sorted OEBPS entries
            ordered_paths = ["META-INF/container.xml"] + sorted(
                k for k in zip_payloads if k != "META-INF/container.xml"
            )
            for arcname in ordered_paths:
                zi = zipfile.ZipInfo(arcname, date_time=(2026, 12, 10, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.extra = b""
                zi.external_attr = 0o644 << 16
                zf.writestr(zi, zip_payloads[arcname], compress_type=zipfile.ZIP_DEFLATED)

        shutil.move(str(tmp_epub), str(out_path))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    validation = validate_epub(out_path)
    if not validation["valid"]:
        raise RuntimeError(f"Generated EPUB failed validation: {validation['errors']}")

    return {
        "epub_path": str(out_path),
        "cut": cut,
        "edition": edition,
        "identifier": pub_identifier,
        "modified": modified_utc,
        "bytes": out_path.stat().st_size,
        "chapters": len(chapters),
        "sections": total_sections,
        "blocks": total_blocks,
        "atoms": len(global_atoms),
        "artifacts": len(global_artifacts),
        "fossils": total_fossils,
        "glosses": total_glosses,
        "figures": total_figures,
        "lexicon_terms": len(all_lexicon),
        "prophecies": len(all_prophecies),
        "validation": validation,
    }


def _is_warm_beige_hex(hex6: str) -> bool:
    full = f"#{hex6.lower()}"
    if full in FORBIDDEN_BEIGE_HEXES:
        return True
    r = int(hex6[0:2], 16)
    g = int(hex6[2:4], 16)
    b = int(hex6[4:6], 16)
    # Catch light warm parchment/cream/sepia tints while allowing neutral greys and Signal Vermilion (#FF3B00)
    if r >= 230 and g >= 210 and 155 <= b <= 238 and (r - b) >= 18 and (g - b) >= 10:
        return True
    return False


def _resolve_zip_rel(base_file: str, rel_ref: str) -> str:
    base_dir = posixpath.dirname(base_file)
    joined = posixpath.normpath(posixpath.join(base_dir, rel_ref)) if base_dir else posixpath.normpath(rel_ref)
    return joined.lstrip("/")


def validate_epub(epub_path: Path) -> dict[str, Any]:
    """Validate EPUB 3.0 structure, XML well-formedness, manifest/link integrity, and zero-beige palette."""
    epub_path = Path(epub_path)
    if not epub_path.is_file():
        raise FileNotFoundError(f"EPUB file not found: {epub_path}")

    errors: list[str] = []
    xml_files_parsed = 0
    manifest_count = 0
    spine_count = 0
    links_verified = 0
    has_nav = False
    has_svg_property = False
    has_cover_image = False

    raw_header = epub_path.read_bytes()[:80]
    if len(raw_header) < 58 or raw_header[:4] != b"PK\x03\x04":
        errors.append("File does not start with a valid ZIP local header.")
    else:
        if raw_header[30:38] != b"mimetype":
            errors.append(f"ZIP offset 30 filename is {raw_header[30:38]!r}, expected b'mimetype'.")
        if raw_header[38:58] != b"application/epub+zip":
            errors.append(
                "Uncompressed 'application/epub+zip' payload missing immediately at offset 38 (extra fields present or compressed)."
            )

    if not zipfile.is_zipfile(epub_path):
        errors.append("Archive is not a readable ZIP file.")
        return {
            "valid": False,
            "epub_path": str(epub_path),
            "errors": errors,
            "xml_files_parsed": 0,
            "manifest_items": 0,
            "spine_items": 0,
            "links_verified": 0,
            "has_nav": False,
            "has_svg_property": False,
            "has_cover_image": False,
        }

    with zipfile.ZipFile(epub_path, "r") as zf:
        infos = zf.infolist()
        all_names = {info.filename for info in infos}

        if not infos:
            errors.append("ZIP archive is empty.")
        else:
            first = infos[0]
            if first.filename != "mimetype":
                errors.append(f"First ZIP entry is {first.filename!r}, expected 'mimetype'.")
            if first.compress_type != zipfile.ZIP_STORED:
                errors.append("Entry 'mimetype' is not stored uncompressed (ZIP_STORED).")
            if first.extra:
                errors.append(f"Entry 'mimetype' has non-empty extra field ({len(first.extra)} bytes).")
            if zf.read("mimetype") != b"application/epub+zip":
                errors.append("Entry 'mimetype' content does not equal 'application/epub+zip'.")

        # Parse every XML / XHTML / OPF / NCX / SVG file and collect element IDs per document
        parsed_trees: dict[str, ET.Element] = {}
        doc_ids: dict[str, set[str]] = {}
        xml_exts = (".xml", ".xhtml", ".opf", ".ncx", ".svg")

        for name in sorted(all_names):
            if name.endswith(xml_exts):
                data = zf.read(name)
                try:
                    root = ET.fromstring(data)
                    parsed_trees[name] = root
                    xml_files_parsed += 1
                    ids_in_doc: set[str] = set()
                    for elem in root.iter():
                        eid = elem.attrib.get("id") or elem.attrib.get("{http://www.w3.org/XML/1998/namespace}id")
                        if eid:
                            ids_in_doc.add(eid)
                    doc_ids[name] = ids_in_doc
                except ET.ParseError as exc:
                    errors.append(f"XML parse failure in {name}: {exc}")

            # Zero-beige scan on stylesheets, SVGs, and XHTML style/color attributes
            if name.endswith((".css", ".svg", ".xhtml")):
                text_content = zf.read(name).decode("utf-8", errors="replace")
                if FORBIDDEN_COLOR_NAMES_RE.search(text_content):
                    errors.append(f"Forbidden beige/parchment named CSS color found in {name}.")
                if name.endswith((".css", ".svg")):
                    for m in HEX_COLOR_RE.finditer(text_content):
                        if _is_warm_beige_hex(m.group(1)):
                            errors.append(f"Forbidden beige/sepia hex #{m.group(1)} found in {name}.")
                else:
                    # In XHTML, scan style/fill/stroke/bgcolor attributes and explicit forbidden hexes
                    low = text_content.lower()
                    for bad_hex in FORBIDDEN_BEIGE_HEXES:
                        if bad_hex in low:
                            errors.append(f"Forbidden beige/sepia hex {bad_hex} found in {name}.")

        # Verify META-INF/container.xml -> OPF rootfile
        opf_path = "OEBPS/content.opf"
        if "META-INF/container.xml" not in parsed_trees:
            errors.append("Missing or invalid META-INF/container.xml.")
        else:
            c_root = parsed_trees["META-INF/container.xml"]
            rf = c_root.find(".//{urn:oasis:names:tc:opendocument:xmlns:container}rootfile")
            if rf is None or not rf.attrib.get("full-path"):
                errors.append("META-INF/container.xml missing <rootfile full-path='...'/>.")
            else:
                opf_path = rf.attrib["full-path"]
                if opf_path not in all_names:
                    errors.append(f"OPF rootfile {opf_path!r} missing from archive.")

        # Verify OPF metadata, manifest, properties, and spine
        if opf_path in parsed_trees:
            opf_root = parsed_trees[opf_path]
            ns = {
                "opf": "http://www.idpf.org/2007/opf",
                "dc": "http://purl.org/dc/elements/1.1/",
            }
            for dc_tag in ("identifier", "title", "language"):
                el = opf_root.find(f".//dc:{dc_tag}", ns)
                if el is None or not (el.text or "").strip():
                    errors.append(f"OPF metadata missing required dc:{dc_tag}.")

            mod_found = any(
                m.attrib.get("property") == "dcterms:modified" and (m.text or "").strip()
                for m in opf_root.findall(".//opf:meta", ns)
            )
            if not mod_found:
                errors.append("OPF metadata missing <meta property='dcterms:modified'>.")

            manifest_ids: dict[str, str] = {}
            fallback_refs: list[tuple[str, str]] = []
            for item in opf_root.findall(".//opf:manifest/opf:item", ns):
                manifest_count += 1
                iid = item.attrib.get("id", "")
                href = item.attrib.get("href", "")
                props = set((item.attrib.get("properties") or "").split())
                if "nav" in props:
                    has_nav = True
                if "svg" in props:
                    has_svg_property = True
                if "cover-image" in props:
                    has_cover_image = True
                if not iid or not href:
                    errors.append("OPF manifest <item> missing id or href.")
                    continue
                resolved = _resolve_zip_rel(opf_path, unquote(href))
                manifest_ids[iid] = resolved
                if resolved not in all_names:
                    errors.append(f"Manifest item {iid!r} points to missing entry {resolved!r}.")
                links_verified += 1
                fb = item.attrib.get("fallback")
                if fb:
                    fallback_refs.append((iid, fb))

            for iid, fb in fallback_refs:
                if fb not in manifest_ids:
                    errors.append(f"Manifest item {iid!r} fallback {fb!r} not declared in manifest.")

            if not has_nav:
                errors.append("OPF manifest missing item with properties='nav'.")
            if not has_svg_property:
                errors.append("OPF manifest missing item with properties='svg'.")
            if not has_cover_image:
                errors.append("OPF manifest missing item with properties='cover-image'.")

            for itemref in opf_root.findall(".//opf:spine/opf:itemref", ns):
                spine_count += 1
                idref = itemref.attrib.get("idref", "")
                if idref not in manifest_ids:
                    errors.append(f"OPF spine itemref {idref!r} missing from manifest.")

        # Verify every href / src / data across all XHTML and NCX documents
        for doc_name, root in parsed_trees.items():
            if not doc_name.endswith((".xhtml", ".ncx")):
                continue
            for elem in root.iter():
                for attr_name in ("href", "src", "data"):
                    raw_ref = elem.attrib.get(attr_name)
                    if not raw_ref:
                        continue
                    parsed = urlsplit(raw_ref)
                    if parsed.scheme in ("http", "https", "mailto", "urn", "data"):
                        continue
                    target_rel = unquote(parsed.path)
                    fragment = unquote(parsed.fragment)
                    target_doc = (
                        _resolve_zip_rel(doc_name, target_rel) if target_rel else doc_name
                    )
                    links_verified += 1
                    if target_doc not in all_names:
                        errors.append(
                            f"Broken {attr_name}={raw_ref!r} in {doc_name} (missing {target_doc!r})."
                        )
                        continue
                    if fragment and target_doc in doc_ids:
                        if fragment not in doc_ids[target_doc]:
                            errors.append(
                                f"Broken fragment #{fragment!r} in {doc_name} -> {target_doc}."
                            )

    return {
        "valid": len(errors) == 0,
        "epub_path": str(epub_path),
        "errors": errors,
        "xml_files_parsed": xml_files_parsed,
        "manifest_items": manifest_count,
        "spine_items": spine_count,
        "links_verified": links_verified,
        "has_nav": has_nav,
        "has_svg_property": has_svg_property,
        "has_cover_image": has_cover_image,
    }
