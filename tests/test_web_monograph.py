"""Unit tests for Wave 1 Track 2 — Swiss Minimalist Static Web Monograph (`web/`)."""

from __future__ import annotations

import base64
import json
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

from machines.schema import (
    Artifact,
    Atom,
    ChapterAST,
    ChapterSection,
    CrossStratumLink,
    FigurePlate,
    FossilLayer,
    LensGloss,
    LexiconEntry,
    ProphecyRecord,
    SentenceBinding,
    SpineBlock,
    save_chapter_bundle,
)
from web.compiler import build_web_monograph

# Valid 1x1 monochrome PNG bytes
_TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/iZk9HQAAAABJRU5ErkJggg=="
)

_SAMPLE_SVG_WITH_PREAMBLE = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 220" width="600" height="220">
  <rect width="600" height="220" fill="#FAFAFA"/>
  <line x1="40" y1="180" x2="560" y2="180" stroke="#0A0A0B" stroke-width="1.2"/>
  <line x1="40" y1="120" x2="560" y2="120" stroke="#E4E4E7" stroke-width="1"/>
  <polyline fill="none" stroke="#FF3B00" stroke-width="2" points="40,170 220,130 410,80 560,48"/>
  <text x="40" y="28" font-family="JetBrains Mono, monospace" font-size="10" fill="#0A0A0B">SWISS VECTOR PLATE</text>
</svg>
"""

_VOID_HTML_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}

_FORBIDDEN_BEIGE_HEXES = {
    "#f5f5dc",
    "#faf0e6",
    "#fdf6e3",
    "#f4ecd8",
    "#eee8d5",
    "#fff8dc",
    "#faebd7",
    "#ffe4c4",
    "#ffdead",
    "#deb887",
    "#d2b48c",
    "#f5deb3",
    "#fdf5e6",
    "#efece6",
}


class _StrictHTMLAuditParser(HTMLParser):
    """Validates tag nesting, attribute integrity, and zero nested `.lex-term` popovers."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.stack: list[tuple[str, dict[str, str | None]]] = []
        self.errors: list[str] = []
        self.in_svg_depth = 0
        self.lex_card_depth = 0
        self.lex_terms_seen = 0

    def _audit_attrs(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        raw_tag = self.get_starttag_text() or ""
        if len(raw_tag) > 2 and "<" in raw_tag[1:]:
            self.errors.append(f"Raw unescaped '<' inside HTML tag/attribute: {raw_tag!r}")
        for k, _v in attrs:
            if any(ch in k for ch in ('<', '>', '"', "'")):
                self.errors.append(f"Malformed attribute name {k!r} on <{tag}>")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        self._audit_attrs(t, attrs)
        attr_map = dict(attrs)

        classes = set((attr_map.get("class") or "").split())
        if "lex-term" in classes:
            self.lex_terms_seen += 1
            if self.lex_card_depth > 0:
                self.errors.append("Nested .lex-term found inside .lex-card popover")
        if "lex-card" in classes:
            self.lex_card_depth += 1

        if t == "svg":
            self.in_svg_depth += 1
            self.stack.append((t, attr_map))
            return

        if self.in_svg_depth > 0:
            self.stack.append((t, attr_map))
            return

        if t not in _VOID_HTML_TAGS:
            self.stack.append((t, attr_map))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._audit_attrs(tag.lower(), attrs)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in _VOID_HTML_TAGS and self.in_svg_depth == 0:
            return
        if not self.stack:
            self.errors.append(f"Unexpected closing tag </{t}> with empty stack")
            return
        top_tag, top_attrs = self.stack.pop()
        if top_tag != t:
            self.errors.append(f"Mismatched tag: expected </{top_tag}>, got </{t}>")
        classes = set((top_attrs.get("class") or "").split())
        if "lex-card" in classes:
            self.lex_card_depth = max(0, self.lex_card_depth - 1)
        if t == "svg":
            self.in_svg_depth = max(0, self.in_svg_depth - 1)

    def finalize(self) -> None:
        if self.stack:
            unclosed = [t for t, _ in self.stack]
            self.errors.append(f"Unclosed HTML tags remaining at EOF: {unclosed}")


class WebMonographCompilerTests(unittest.TestCase):
    def _populate_fixture_workspace(self, root: Path) -> tuple[Path, Path]:
        corpus_dir = root / "corpus"
        out_dir = root / "web_out"

        # 1. Chapter 01 (Stratum 0)
        art_butler = Artifact(
            artifact_id="art_butler63",
            source_id="press_1863",
            title="Darwin Among the Machines",
            canonical_url="https://example.org/butler-1863",
            published_at="1863-06-13",
            media_type="paper",
            content_sha256="a" * 64,
            authors=["Samuel Butler"],
        )
        atm_butler = Atom(
            atom_id="atm_b1863a",
            artifact_id=art_butler.artifact_id,
            atom_type="verbatim_quote",
            locator="The Press, June 13, 1863, p. 1",
            verbatim_excerpt="Day by day, however, the machines are gaining ground upon us.",
            summary="Butler frames mechanical evolution in Christchurch.",
            role_affinity="spine",
        )
        atm_lovelace = Atom(
            atom_id="atm_ada843",
            artifact_id=art_butler.artifact_id,
            atom_type="claim",
            locator="Note G (1843)",
            verbatim_excerpt="The Analytical Engine has no pretensions whatever to originate anything.",
            summary="Lovelace bounds symbolic machinery to explicit human instruction.",
            role_affinity="long_duree_historian",
        )

        ch01_ast = ChapterAST(
            chapter_number=1,
            slug="brass-escapements-and-clay-foreheads",
            stratum_id="stratum_0_dreaming",
            stratum_roman="0",
            stratum_title="The Dreaming",
            span="Antiquity – 1863",
            title="Brass Escapements and Clay Foreheads",
            subtitle="From Mythic Automata and Lovelace's Note G to Butler's Machine Kingdom",
            opening_anchor="June 13, 1863, Christchurch: Samuel Butler mails Cellarius to The Press.",
            epigraph_quote="The machines are gaining ground upon us.",
            epigraph_attribution="Samuel Butler (1863)",
            frontispiece_path="frontispiece.png",
            frontispiece_caption="PLATE 01.0 — ESCAPEMENT CONSTRUCTIVIST STUDY",
            figures=[
                FigurePlate(
                    figure_id="FIG 01.1",
                    title="Punched Loom Cards to Symbolic Logic",
                    caption="Discrete mechanical representation milestones.",
                    svg_path="figures/fig_01_1.svg",
                    source_line="Primary Archive 1725–1863",
                    after_section_index=0,
                ),
                FigurePlate(
                    figure_id="FIG 01.2",
                    title="Escapement Miniaturization",
                    caption="Secondary plate placed after section 1.",
                    svg_path="figures/fig_01_2.svg",
                    source_line="Christchurch Watch Ledger",
                    after_section_index=1,
                ),
            ],
            sections=[
                ChapterSection(
                    section_id="sec-01-1",
                    number_label="01.1",
                    title="The Watchmaker in Canterbury",
                    blocks=[
                        SpineBlock(
                            block_id="blk_butler_01",
                            prose=(
                                "In Christchurch in 1863, Samuel Butler watched brass pocket watches shrink "
                                "generation after generation while R.U.R. remained decades in the future."
                            ),
                            bindings=[
                                SentenceBinding(
                                    sentence=(
                                        "In Christchurch in 1863, Samuel Butler watched brass pocket watches shrink "
                                        "generation after generation while R.U.R. remained decades in the future."
                                    ),
                                    atom_ids=["atm_b1863a"],
                                    grounded=True,
                                )
                            ],
                            glosses=[
                                LensGloss(
                                    lens_id="long_duree_historian",
                                    label="HISTORY",
                                    stance="precedent",
                                    headline="Lovelace's Boundary vs. Butler's Speciation",
                                    body="Note G insisted engines originate nothing; Butler saw selection pressure in capital.",
                                    atom_ids=["atm_ada843"],
                                    orthogonality_score=0.98,
                                ),
                                LensGloss(
                                    lens_id="systems_builder",
                                    label="SYSTEMS",
                                    stance="schism",
                                    headline="Feedback Loops Precede Silicon",
                                    body="Watt's centrifugal governor closed a continuous control loop without symbolic tokens.",
                                    atom_ids=["atm_b1863a"],
                                    orthogonality_score=0.95,
                                ),
                            ],
                            fossils=[
                                FossilLayer(
                                    superseded_edition="1843.09",
                                    former_belief="Machines execute only deterministic arithmetic ordered step by step.",
                                    rupture_note="Adaptive statistical optimization broke the strictly rule-ordered premise.",
                                    breaking_atom_ids=["atm_b1863a"],
                                )
                            ],
                            quality_metrics={"concrete_density": 4.6},
                        )
                    ],
                )
            ],
            lexicon_terms=[
                LexiconEntry(
                    term="R.U.R.",
                    slug="r-u-r",
                    category="vernacular",
                    primer_title="Rossum's Universal Robots (R.U.R.)",
                    primer_summary="Karel Čapek's 1920/1921 play introducing 'robota' (forced serf labor) and tokens of revolt.",
                    coined_at="1920",
                    coined_by="Karel Čapek",
                    semantic_drift="Shifted from bio-engineered serf labor to electromechanical automation.",
                    chapter_refs=[1, 2],
                )
            ],
            prophecies=[
                ProphecyRecord(
                    prophecy_id="prp_simon57",
                    speaker="Herbert Simon & Allen Newell",
                    stated_at="1957-11-14",
                    target_date="1967-12-31",
                    claim="Within ten years a digital computer will be the world's chess champion.",
                    falsifiable_condition="Computer defeats reigning human world chess champion by Dec 1967.",
                    status="falsified",
                    verdict_summary="Missed by 30 years; Deep Blue defeated Kasparov in May 1997.",
                    chapter_number=1,
                    atom_ids=["atm_b1863a"],
                )
            ],
            artifacts=[art_butler],
            edition="2026.12",
        )

        ch01_dir = corpus_dir / "strata" / ch01_ast.chapter_dir_name
        save_chapter_bundle(ch01_dir, ch01_ast, [atm_butler, atm_lovelace], [art_butler])
        (ch01_dir / "frontispiece.png").write_bytes(_TINY_PNG)
        (ch01_dir / "figures").mkdir(parents=True, exist_ok=True)
        (ch01_dir / "figures" / "fig_01_1.svg").write_text(_SAMPLE_SVG_WITH_PREAMBLE, encoding="utf-8")
        (ch01_dir / "figures" / "fig_01_2.svg").write_text(_SAMPLE_SVG_WITH_PREAMBLE, encoding="utf-8")

        # 2. Chapter 10 (Stratum III) with adversarial HTML/attribute lexicon terms & cross-stratum link
        art_r1 = Artifact(
            artifact_id="art_r1_2025",
            source_id="arxiv_2501",
            title="DeepSeek-R1: Incentivizing Reasoning Capability in LLMs via Reinforcement Learning",
            canonical_url="https://arxiv.org/abs/2501.12948",
            published_at="2025-01-20",
            media_type="pdf",
            content_sha256="b" * 64,
            authors=["DeepSeek-AI"],
        )
        atm_r1 = Atom(
            atom_id="atm_r1zero",
            artifact_id=art_r1.artifact_id,
            atom_type="metric",
            locator="arXiv:2501.12948, p. 4, Fig. 1",
            verbatim_excerpt="AIME 2024 pass@1 jumped from 15.6% to 77.9% under pure GRPO.",
            summary="Pure RL drove emergent reasoning chains.",
            role_affinity="spine",
        )
        atm_audit = Atom(
            atom_id="atm_r1aud",
            artifact_id=art_r1.artifact_id,
            atom_type="claim",
            locator="arXiv:2501.12948, §2.3.1",
            verbatim_excerpt="Cold-start SFT chains were restored for production legibility.",
            summary="Shipped R1 reintroduced supervised stages.",
            role_affinity="adversarial_auditor",
        )

        ch10_ast = ChapterAST(
            chapter_number=10,
            slug="when-reasoning-shed-its-human-scaffolding",
            stratum_id="stratum_3_canopy",
            stratum_roman="III",
            stratum_title="The Living Canopy",
            span="2024 – Early 2025",
            title="When Reasoning Shed Its Human Scaffolding",
            subtitle="Test-Time Compute, Verifiable RL, and the $589 Billion Morning",
            frontispiece_path="frontispiece.png",
            figures=[
                FigurePlate(
                    figure_id="FIG 10.1",
                    title="AIME 2024 Solve Rate & Thinking Length",
                    caption="Dual-panel trajectory across 10,400 RL steps.",
                    svg_path="figures/fig_10_1.svg",
                    after_section_index=0,
                )
            ],
            sections=[
                ChapterSection(
                    section_id="sec-10-1",
                    number_label="10.1",
                    title="Zero Human Demonstrations",
                    blocks=[
                        SpineBlock(
                            block_id="blk_r1_01",
                            prose="",
                            bindings=[
                                SentenceBinding(
                                    sentence=(
                                        "Without supervised fine-tuning, DeepSeek-R1-Zero used GRPO to lift "
                                        "pass@1 on AIME 2024 to 77.9% while streaming raw <think> tokens "
                                        "across a whole class of span benchmarks."
                                    ),
                                    atom_ids=["atm_r1zero"],
                                    grounded=True,
                                )
                            ],
                            glosses=[
                                LensGloss(
                                    lens_id="ethnographer",
                                    label="ETHNOGRAPHY",
                                    stance="testimony",
                                    headline="Public Machine Hesitation",
                                    body="Users watched raw self-doubt scroll across phone screens before answers arrived.",
                                    atom_ids=["atm_r1zero"],
                                    orthogonality_score=0.99,
                                ),
                                LensGloss(
                                    lens_id="adversarial_auditor",
                                    label="AUDIT",
                                    stance="audit",
                                    headline="Cold-Start SFT Returned in Production",
                                    body="R1-Zero mixed languages; shipped R1 restored curated supervised scaffolding.",
                                    atom_ids=["atm_r1aud"],
                                    orthogonality_score=1.0,
                                ),
                            ],
                            fossils=[
                                FossilLayer(
                                    superseded_edition="2024.11",
                                    former_belief="Multi-step reasoning requires proprietary neural Process Reward Models and MCTS.",
                                    rupture_note="Outcome-only rule verification matched frontier reasoning without PRMs.",
                                    breaking_atom_ids=["atm_r1zero"],
                                )
                            ],
                            quality_metrics={"concrete_density": 4.8},
                        )
                    ],
                )
            ],
            lexicon_terms=[
                LexiconEntry(
                    term="<think>",
                    slug="think-tag",
                    category="vernacular",
                    primer_title="Exposed Chain-of-Thought Delimiter (<think>)",
                    primer_summary='Literal XML-like tag "<think>" wrapping raw self-correction tokens & span traces.',
                    coined_at="2025",
                    coined_by="DeepSeek-R1",
                    chapter_refs=[10],
                ),
                # Adversarial HTML tag/attribute names as lexicon terms to verify zero HTML corruption!
                LexiconEntry(
                    term="class",
                    slug="complexity-class",
                    category="paradigm",
                    primer_title='Problem Class ("class" & span safety test)',
                    primer_summary='Tests that matching the word "class" never corrupts <span class="lex-term"> attributes.',
                ),
                LexiconEntry(
                    term="span",
                    slug="attention-span",
                    category="mechanism",
                    primer_title='Token Span ("span" tag safety test)',
                    primer_summary="Tests that matching 'span' never corrupts HTML <span> elements or GRPO tokens.",
                ),
            ],
            cross_stratum_links=[
                CrossStratumLink(
                    link_id="lnk_r1_to_butler",
                    from_chapter=10,
                    from_block_id="blk_r1_01",
                    to_chapter=1,
                    to_block_id="blk_butler_01",
                    relation="overturns",
                    synthesis_note="Self-discovered reasoning rollouts overturn Lovelace's 1843 Note G constraint recorded in Ch. 01.",
                    supporting_atom_ids=["atm_r1zero", "atm_ada843"],
                )
            ],
            artifacts=[art_r1],
            edition="2026.12",
        )

        ch10_dir = corpus_dir / "strata" / ch10_ast.chapter_dir_name
        save_chapter_bundle(ch10_dir, ch10_ast, [atm_r1, atm_audit], [art_r1])
        (ch10_dir / "frontispiece.png").write_bytes(_TINY_PNG)
        (ch10_dir / "figures").mkdir(parents=True, exist_ok=True)
        (ch10_dir / "figures" / "fig_10_1.svg").write_text(_SAMPLE_SVG_WITH_PREAMBLE, encoding="utf-8")

        # 3. Global Lexicon JSON
        (corpus_dir / "lexicon").mkdir(parents=True, exist_ok=True)
        (corpus_dir / "lexicon" / "lexicon.json").write_text(
            json.dumps(
                [
                    {
                        "term": "slop",
                        "slug": "slop",
                        "category": "vernacular",
                        "primer_title": "Synthetic Filler Vernacular ('Slop')",
                        "primer_summary": "Everyday four-letter dismissal of uncurated low-effort generative media.",
                        "coined_at": "2024",
                        "coined_by": " Vernacular Internet Culture",
                        "semantic_drift": "Generalized from spam imagery to synthetic prose, audio, and video.",
                        "chapter_refs": [10, 12],
                    }
                ],
                indent=2,
            ),
            encoding="utf-8",
        )

        # 4. Global Prophecies JSON covering remaining statuses
        (corpus_dir / "prophecies").mkdir(parents=True, exist_ok=True)
        (corpus_dir / "prophecies" / "prophecies.json").write_text(
            json.dumps(
                [
                    {
                        "prophecy_id": "prp_hinton16",
                        "speaker": "Geoffrey Hinton",
                        "stated_at": "2016-11-24",
                        "target_date": "2021-11-24",
                        "claim": "People should stop training radiologists now.",
                        "falsifiable_condition": "Radiologist hiring collapses within 5 years.",
                        "status": "partially_vindicated",
                        "verdict_summary": "Vision benchmarks fell, yet clinical radiologist demand hit record highs.",
                        "chapter_number": 6,
                    },
                    {
                        "prophecy_id": "prp_chinchilla22",
                        "speaker": "Hoffmann et al. (Chinchilla)",
                        "stated_at": "2022-03-29",
                        "target_date": "2024-01-01",
                        "claim": "70B models trained on 1.4T tokens outperform parameter-heavy 280B–530B models.",
                        "falsifiable_condition": "Compute-optimal token scaling adopted across frontier pretraining.",
                        "status": "vindicated",
                        "verdict_summary": "Adopted universally; later extended even further for inference-optimal small models.",
                        "chapter_number": 10,
                    },
                    {
                        "prophecy_id": "prp_nomoat23",
                        "speaker": "Leaked May 2023 'No Moat' Memo",
                        "stated_at": "2023-05-04",
                        "target_date": "2024-06-01",
                        "claim": "Laptop LoRA fine-tunes will permanently eclipse giant frontier lab clusters.",
                        "falsifiable_condition": "Consumer LoRA checkpoints beat frontier clusters on hard reasoning.",
                        "status": "molted",
                        "verdict_summary": "Premise molted when test-time RL and multi-megawatt training returned scale advantages.",
                        "chapter_number": 9,
                    },
                    {
                        "prophecy_id": "prp_vinge93",
                        "speaker": "Vernor Vinge",
                        "stated_at": "1993-03-30",
                        "target_date": "2030-01-01",
                        "claim": "Technological means to create superhuman intelligence before 2030.",
                        "falsifiable_condition": "Autonomous superhuman general intelligence demonstrated prior to 2030.",
                        "status": "pending",
                        "verdict_summary": "",
                        "chapter_number": 1,
                    },
                ],
                indent=2,
            ),
            encoding="utf-8",
        )

        # 5. Downloadable assets in root/dist (.epub and radio/)
        (root / "dist" / "radio").mkdir(parents=True, exist_ok=True)
        (root / "dist" / "book-of-the-machines.epub").write_bytes(b"PK\x03\x04dummy-epub-payload")
        (root / "dist" / "radio" / "feed.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Radio</title></channel></rss>',
            encoding="utf-8",
        )

        return corpus_dir, out_dir

    def test_full_swiss_monograph_build_and_invariants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            corpus_dir, out_dir = self._populate_fixture_workspace(root)

            result = build_web_monograph(corpus_dir=corpus_dir, out_dir=out_dir, root_dir=root)

            # Summary telemetry assertions
            self.assertEqual(result["chapters_compiled"], 2)
            self.assertEqual(result["syllabus_chapters"], 14)
            self.assertEqual(result["atoms_total"], 4)
            self.assertEqual(result["fossils_total"], 2)
            self.assertEqual(result["prophecies_total"], 5)
            self.assertEqual(result["lexicon_entries"], 5)
            self.assertEqual(result["edition"], "2026.12")
            self.assertTrue(result["epub_copied"])
            self.assertTrue(result["radio_copied"])

            # Verify expected static output files
            index_file = out_dir / "index.html"
            lexicon_file = out_dir / "lexicon.html"
            prophecies_file = out_dir / "prophecies.html"
            ch01_file = out_dir / "chapters" / "ch01-brass-escapements-and-clay-foreheads.html"
            ch10_file = out_dir / "chapters" / "ch10-when-reasoning-shed-its-human-scaffolding.html"
            css_file = out_dir / "styles" / "monograph.css"
            js_file = out_dir / "scripts" / "monograph.js"

            for expected in (
                index_file,
                lexicon_file,
                prophecies_file,
                ch01_file,
                ch10_file,
                css_file,
                js_file,
                out_dir / "assets" / "ch01" / "frontispiece.png",
                out_dir / "assets" / "ch10" / "frontispiece.png",
                out_dir / "assets" / "ch01" / "figures" / "fig_01_1.svg",
                out_dir / "assets" / "ch01" / "figures" / "fig_01_2.svg",
                out_dir / "downloads" / "book-of-the-machines.epub",
                out_dir / "radio" / "feed.xml",
            ):
                self.assertTrue(expected.exists(), f"Missing expected build artifact: {expected}")

            # 1. CSS Design System Audit: Light/Dark tokens, 3 registers, zero beige, zero box-shadow cards
            css_text = css_file.read_text(encoding="utf-8")
            for required_token in (
                "--surface: #FAFAFA;",
                "--surface-rail: #F4F4F5;",
                "--ink: #0A0A0B;",
                "--ink-muted: #52525B;",
                "--ink-fossil: #71717A;",
                "--rule: #E4E4E7;",
                "--signal: #FF3B00;",
                '[data-theme="dark"]',
                "--surface: #09090B;",
                "--surface-rail: #111113;",
                "--ink: #F4F4F5;",
                "--ink-muted: #A1A1AA;",
                "--rule: #27272A;",
                "--signal: #FF440A;",
                '"Newsreader"',
                '"Geist", "Inter"',
                '"JetBrains Mono", "IBM Plex Mono"',
                "tabular-nums",
                "grid-template-columns: 14% 54% 32%;",
                "@media (max-width: 1024px)",
                '[data-theme="dark"] .svg-plate svg',
            ):
                self.assertIn(required_token, css_text)

            # Ensure zero non-none box-shadows and zero backdrop blurs
            shadow_vals = re.findall(r"box-shadow\s*:\s*([^;]+);", css_text, flags=re.IGNORECASE)
            for val in shadow_vals:
                self.assertEqual(val.strip().lower(), "none", f"Forbidden drop shadow in CSS: {val}")
            self.assertNotIn("backdrop-filter", css_text.lower())

            # Ensure zero forbidden beige/parchment/sepia colors across all HTML/CSS/JS files
            all_built_text_files = [
                index_file,
                lexicon_file,
                prophecies_file,
                ch01_file,
                ch10_file,
                css_file,
                js_file,
            ]
            for tf in all_built_text_files:
                lower_content = tf.read_text(encoding="utf-8").lower()
                for bad_hex in _FORBIDDEN_BEIGE_HEXES:
                    self.assertNotIn(bad_hex, lower_content, f"Forbidden beige hex {bad_hex} found in {tf.name}")
                self.assertNotIn("sepia(", lower_content)

            # 2. Strict HTML Structural Validation & Popover Tag/Attribute Integrity on every page
            for html_file in (index_file, lexicon_file, prophecies_file, ch01_file, ch10_file):
                raw_html = html_file.read_text(encoding="utf-8")
                self.assertNotIn("<?xml", raw_html, f"Unstripped XML preamble inside HTML5 page {html_file.name}")
                auditor = _StrictHTMLAuditParser()
                auditor.feed(raw_html)
                auditor.finalize()
                self.assertEqual(
                    auditor.errors,
                    [],
                    f"HTML corruption/nesting errors in {html_file.name}: {auditor.errors}",
                )

            # 3. Verify Cover & Strata Index (`index.html`)
            index_html = index_file.read_text(encoding="utf-8")
            self.assertIn("Darwin Among the Machines", index_html)
            self.assertIn("STRATA 0–III", index_html)
            self.assertIn("LIVING LEXICON", index_html)
            self.assertIn("PROPHECY SCOREBOARD", index_html)
            self.assertIn("downloads/book-of-the-machines.epub", index_html)
            self.assertIn("radio/feed.xml", index_html)
            self.assertIn("stratum_0_dreaming", index_html)
            self.assertIn("stratum_1_winters", index_html)
            self.assertIn("stratum_2_ignition", index_html)
            self.assertIn("stratum_3_canopy", index_html)
            self.assertIn('href="chapters/ch01-brass-escapements-and-clay-foreheads.html"', index_html)
            self.assertIn('href="chapters/ch10-when-reasoning-shed-its-human-scaffolding.html"', index_html)
            self.assertIn("One Summer in Hanover", index_html)  # Planned syllabus chapter present

            # 4. Verify Chapter Pages (3-column Talmudic layout, lenses, fossils, cross-stratum links, popovers)
            ch01_html = ch01_file.read_text(encoding="utf-8")
            ch10_html = ch10_file.read_text(encoding="utf-8")

            # Chorus lens toggle controls
            for lens_attr in (
                'data-lens-filter="all"',
                'data-lens-filter="systems_builder"',
                'data-lens-filter="long_duree_historian"',
                'data-lens-filter="ethnographer"',
                'data-lens-filter="adversarial_auditor"',
                'data-lens-filter="readers_cut"',
                'data-action="toggle-fossils"',
                'data-action="toggle-theme"',
            ):
                self.assertIn(lens_attr, ch10_html)

            # Collapsible fossil strata (<details open class="fossil-details">)
            self.assertIn('<details open class="fossil-details">', ch10_html)
            self.assertIn("fossil-old", ch10_html)

            # Signal vermilion left tick on schism (Ch 01 systems_builder) & adversarial_auditor (Ch 10)
            self.assertIn(
                '<aside class="gloss gloss--signal" data-lens="systems_builder" data-stance="schism">',
                ch01_html,
            )
            self.assertIn(
                '<aside class="gloss" data-lens="long_duree_historian" data-stance="precedent">',
                ch01_html,
            )
            self.assertIn(
                '<aside class="gloss gloss--signal" data-lens="adversarial_auditor" data-stance="audit">',
                ch10_html,
            )
            self.assertIn(
                '<aside class="gloss" data-lens="ethnographer" data-stance="testimony">',
                ch10_html,
            )

            # Cross-stratum bidirectional badges linking directly to target chapter & block
            self.assertIn(
                'href="ch01-brass-escapements-and-clay-foreheads.html#blk_butler_01"',
                ch10_html,
            )
            self.assertIn(
                'href="ch10-when-reasoning-shed-its-human-scaffolding.html#blk_r1_01"',
                ch01_html,
            )
            self.assertIn("CROSS-STRATUM SYNTHESIS NOTES", ch10_html)

            # Lexicon Primer popovers including punctuation/angle-bracket/HTML-keyword terms
            self.assertIn('data-lex-slug="r-u-r"', ch01_html)
            for slug in (
                "supervised-fine-tuning",
                "grpo",
                "pass-at-1",
                "aime-2024",
                "think-tag",
                "tokens",
                "complexity-class",
                "attention-span",
            ):
                self.assertIn(f'data-lex-slug="{slug}"', ch10_html)

            # Provenance footnotes & Artifact canonical URLs + prev/next navigation
            self.assertIn("https://arxiv.org/abs/2501.12948", ch10_html)
            self.assertIn("atm_r1zero", ch10_html)
            self.assertIn('href="ch01-brass-escapements-and-clay-foreheads.html"', ch10_html)
            self.assertIn('href="ch10-when-reasoning-shed-its-human-scaffolding.html"', ch01_html)

            # Both hero SVG and after_section_index=1 SVG embedded on Ch 01
            self.assertIn("FIG 01.1", ch01_html)
            self.assertIn("FIG 01.2", ch01_html)
            self.assertEqual(ch01_html.count("<svg "), 2)

            # 5. Verify Living Lexicon (`lexicon.html`)
            lex_html = lexicon_file.read_text(encoding="utf-8")
            self.assertIn('id="lexicon-search"', lex_html)
            self.assertIn('id="term-slop"', lex_html)
            self.assertIn('id="term-r-u-r"', lex_html)
            self.assertIn("SEMANTIC DRIFT:", lex_html)
            self.assertIn('href="chapters/ch01-brass-escapements-and-clay-foreheads.html"', lex_html)
            self.assertIn('href="chapters/ch10-when-reasoning-shed-its-human-scaffolding.html"', lex_html)

            # 6. Verify Prophecy Scoreboard (`prophecies.html`) & Inline SVG XML Validity
            prop_html = prophecies_file.read_text(encoding="utf-8")
            for status_btn in (
                'data-status-filter="all"',
                'data-status-filter="falsified"',
                'data-status-filter="vindicated"',
                'data-status-filter="partially_vindicated"',
                'data-status-filter="molted"',
                'data-status-filter="pending"',
            ):
                self.assertIn(status_btn, prop_html)

            svg_match = re.search(r"(<svg\b.*?</svg>)", prop_html, flags=re.DOTALL)
            self.assertIsNotNone(svg_match, "Expected inline SVG timeline in prophecies.html")
            assert svg_match is not None
            svg_root = ET.fromstring(svg_match.group(1))
            self.assertTrue(svg_root.tag.endswith("svg"))
            self.assertIn("Herbert Simon", prop_html)
            self.assertIn("Geoffrey Hinton", prop_html)
            self.assertIn("Vernor Vinge", prop_html)

    def test_cli_module_execution(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            corpus_dir = tmp_path / "empty_corpus"
            (corpus_dir / "strata").mkdir(parents=True)
            out_dir = tmp_path / "cli_dist"

            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "web.compiler",
                    "--root-dir",
                    str(repo_root),
                    "--corpus-dir",
                    str(corpus_dir),
                    "--out-dir",
                    str(out_dir),
                ],
                cwd=repo_root,
                capture_output=True,
                text=True,
                check=True,
            )
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["chapters_compiled"], 0)
            self.assertEqual(payload["syllabus_chapters"], 14)
            self.assertTrue((out_dir / "index.html").is_file())
            self.assertTrue((out_dir / "lexicon.html").is_file())
            self.assertTrue((out_dir / "prophecies.html").is_file())

            # Empty-state prophecy timeline SVG must also parse cleanly as valid XML
            prop_html = (out_dir / "prophecies.html").read_text(encoding="utf-8")
            svg_match = re.search(r"(<svg\b.*?</svg>)", prop_html, flags=re.DOTALL)
            self.assertIsNotNone(svg_match)
            assert svg_match is not None
            ET.fromstring(svg_match.group(1))

    def test_prose_fallback_when_bindings_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            corpus_dir = root / "corpus"
            out_dir = root / "out"
            ast = ChapterAST(
                chapter_number=7,
                slug="killing-recurrence",
                stratum_id="stratum_2_ignition",
                stratum_roman="II",
                stratum_title="The Ignition",
                span="2017 – 2019",
                title="Killing Recurrence",
                subtitle="Transformers and Parallel Silicon",
                frontispiece_path=None,
                sections=[
                    ChapterSection(
                        section_id="sec-07-1",
                        number_label="07.1",
                        title="All-to-All Attention",
                        blocks=[
                            SpineBlock(
                                block_id="blk_attn_01",
                                prose="Parallel attention saturated GPU tokens without recurrence or supervised fine-tuning.",
                                bindings=[],
                            )
                        ],
                    )
                ],
            )
            save_chapter_bundle(corpus_dir / "strata" / ast.chapter_dir_name, ast, [], [])
            res = build_web_monograph(corpus_dir=corpus_dir, out_dir=out_dir)
            self.assertEqual(res["chapters_compiled"], 1)
            ch_file = out_dir / "chapters" / "ch07-killing-recurrence.html"
            self.assertTrue(ch_file.is_file())
            html_text = ch_file.read_text(encoding="utf-8")
            self.assertIn('data-lex-slug="tokens"', html_text)
            self.assertIn('data-lex-slug="supervised-fine-tuning"', html_text)
            auditor = _StrictHTMLAuditParser()
            auditor.feed(html_text)
            auditor.finalize()
            self.assertEqual(auditor.errors, [])


if __name__ == "__main__":
    unittest.main()
