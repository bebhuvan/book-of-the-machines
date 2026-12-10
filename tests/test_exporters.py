"""Unit & integration tests for Nightly .epub 3.0 and Documentary Radio exporters."""

from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
import tempfile
import unittest
import wave
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

from machines.exporters import (
    build_documentary_radio,
    build_epub,
    slice_primary_audio_clip,
    validate_epub,
)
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
    write_jsonl,
)
from machines.svg import render_r1_dual_monograph_svg


def _make_swiss_frontispiece_png(width: int = 320, height: int = 200) -> bytes:
    """Create a valid minimal monochrome RGB PNG (#0A0A0B ground) using stdlib struct+zlib."""
    raw = bytearray()
    row = b"\x00" + (b"\x0a\x0a\x0b" * width)
    for _ in range(height):
        raw.extend(row)

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(bytes(raw), level=6))
        + _chunk(b"IEND", b"")
    )


def _write_test_wav(path: Path, duration_sec: float = 3.0, sample_rate: int = 44100) -> None:
    """Generate a deterministic 440 Hz mono PCM WAV file for audio slicing verification."""
    n_frames = int(duration_sec * sample_rate)
    samples = bytearray()
    for i in range(n_frames):
        val = int(14000 * math.sin(2.0 * math.pi * 440.0 * (i / sample_rate)))
        samples.extend(struct.pack("<h", val))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(samples))


def _populate_multi_chapter_corpus(corpus_dir: Path) -> None:
    """Build a two-chapter multi-stratum corpus fixture with SVGs, frontispieces, fossils, chorus, lexicon & prophecies."""
    # Chapter 01 (Stratum 0: The Dreaming)
    art1 = Artifact(
        artifact_id="art_lovelace1843",
        source_id="primary_archive",
        title="Sketch of the Analytical Engine Invented by Charles Babbage, Note G",
        canonical_url="https://archive.org/details/lovelace-1843-note-g",
        published_at="1843-09-01",
        media_type="paper",
        content_sha256="a" * 64,
        authors=["Ada Lovelace"],
    )
    atm1 = Atom.create(
        artifact_id=art1.artifact_id,
        atom_type="verbatim_quote",
        locator="Note G, p. 722",
        verbatim_excerpt="The Analytical Engine has no pretensions whatever to originate anything.",
        summary="Lovelace formulates the non-origination objection for symbolic machinery.",
        entities=["Ada Lovelace", "Analytical Engine"],
    )
    atm2 = Atom.create(
        artifact_id=art1.artifact_id,
        atom_type="claim",
        locator="Note G, Bernoulli Table",
        verbatim_excerpt="It can do whatever we know how to order it to perform.",
        summary="First published loop-and-branching algorithm trace for Bernoulli numbers.",
        entities=["Bernoulli numbers"],
    )

    s1_a = "In September 1843, Ada Lovelace appended Note G to her translation of Menabrea, tracing how an Analytical Engine would compute Bernoulli numbers without human intervention."
    s1_b = "She drew a bright boundary around mechanical agency: the Analytical Engine could execute any ordered algebra, yet held zero capacity to originate an independent rule."
    blk1 = SpineBlock(
        block_id="ch01_b01",
        prose=f"{s1_a} {s1_b}",
        bindings=[
            SentenceBinding(sentence=s1_a, atom_ids=[atm2.atom_id], grounded=True),
            SentenceBinding(sentence=s1_b, atom_ids=[atm1.atom_id], grounded=True),
        ],
        glosses=[
            LensGloss(
                lens_id="long_duree_historian",
                label="HISTORY",
                stance="precedent",
                headline="Lady Lovelace's Objection Enters 1950",
                body="Alan Turing singled out Note G a century later as the strongest philosophical case against machine learning.",
                atom_ids=[atm1.atom_id],
            ),
            LensGloss(
                lens_id="ethnographer",
                label="ETHNOGRAPHY",
                stance="testimony",
                headline="Victorian Parlors & Loom Punchcards",
                body="Visitors compared Babbage's brass columns directly to Jacquard silk looms in Spitalfields workshops.",
                atom_ids=[atm2.atom_id],
            ),
        ],
        fossils=[],
    )

    ch1_dir = corpus_dir / "strata" / "ch01_brass_and_note_g"
    ch1_dir.mkdir(parents=True, exist_ok=True)
    (ch1_dir / "frontispiece.png").write_bytes(_make_swiss_frontispiece_png())
    (ch1_dir / "figures").mkdir(parents=True, exist_ok=True)
    (ch1_dir / "figures" / "fig_01_1.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 220" width="600" height="220">'
        '<rect width="600" height="220" fill="#FAFAFA"/>'
        '<line x1="30" y1="180" x2="570" y2="180" stroke="#0A0A0B" stroke-width="1.5"/>'
        '<polyline fill="none" stroke="#FF3B00" stroke-width="2" points="40,165 220,120 420,75 550,40"/>'
        '<text x="30" y="28" font-family="monospace" font-size="11" fill="#0A0A0B">FIG 01.1 · ANALYTICAL ENGINE OPERATIONS</text>'
        "</svg>\n",
        encoding="utf-8",
    )

    ch1_ast = ChapterAST(
        chapter_number=1,
        slug="brass_and_note_g",
        stratum_id="stratum_0_dreaming",
        stratum_roman="0",
        stratum_title="The Dreaming",
        span="1833 – 1872",
        title="Brass Mills and Note G",
        subtitle="Jacquard cards, Babbage's gears, and the non-origination boundary.",
        opening_anchor="LONDON · SEPTEMBER 1843 · TAYLOR'S SCIENTIFIC MEMOIRS VOL. III",
        epigraph_quote="The Analytical Engine weaves algebraic patterns just as the Jacquard-loom weaves flowers and leaves.",
        epigraph_attribution="Ada Lovelace, 1843",
        frontispiece_path="frontispiece.png",
        frontispiece_caption="Constructivist abstraction of Analytical Engine store columns.",
        figures=[
            FigurePlate(
                figure_id="FIG 01.1",
                title="Operation Cycle Count in Note G",
                caption="Stepwise card operations required to isolate the seventh Bernoulli number.",
                svg_path="figures/fig_01_1.svg",
                png_fallback_path=None,  # Forces automatic rsvg-convert 1400px PNG generation
                source_line="SOURCE: LOVELACE (1843), TABLE G",
                after_section_index=0,
            )
        ],
        sections=[
            ChapterSection(
                section_id="sec_01_1",
                number_label="01.1",
                title="The Loom and the Store",
                blocks=[blk1],
            )
        ],
        lexicon_terms=[
            LexiconEntry(
                term="Analytical Engine",
                slug="analytical-engine",
                category="mechanism",
                primer_title="Babbage's General-Purpose Mechanical Computer",
                primer_summary="Decimal gear-and-card architecture separating arithmetic 'Mill' from memory 'Store'.",
                coined_at="1837",
                coined_by="Charles Babbage",
                chapter_refs=[1],
                atom_ids=[atm1.atom_id],
            )
        ],
        prophecies=[
            ProphecyRecord.create(
                speaker="Ada Lovelace",
                stated_at="1843-09",
                target_date="1950-10",
                claim="Calculating machinery will never originate behavior outside explicit human-programmed rules.",
                falsifiable_condition="A machine modifies its own policy via reinforcement without explicit step rules.",
                status="molted",
                verdict_summary="Overturned by TD-Gammon, AlphaGo Move 37, and pure RL verification.",
                chapter_number=1,
                atom_ids=[atm1.atom_id],
            )
        ],
        artifacts=[art1],
        edition="2026.12",
    )
    save_chapter_bundle(ch1_dir, ch1_ast, [atm1, atm2], [art1])

    # Chapter 03 (Stratum III: The Living Canopy) — tests multi-chapter ordering, fossils, GRPO/pass@1 lexicon & R1 SVG
    art3 = Artifact(
        artifact_id="art_r1_2501",
        source_id="arxiv_cs_ai",
        title="DeepSeek-R1: Incentivizing Reasoning Capability in LLMs via Reinforcement Learning",
        canonical_url="https://arxiv.org/abs/2501.12948",
        published_at="2025-01-22",
        media_type="pdf",
        content_sha256="b" * 64,
        authors=["DeepSeek-AI"],
    )
    atm3 = Atom.create(
        artifact_id=art3.artifact_id,
        atom_type="metric",
        locator="p. 4, Fig. 1(a)",
        verbatim_excerpt="DeepSeek-R1-Zero pass@1 on AIME 2024 rises from 15.6% to 77.9% over 10,400 RL steps.",
        summary="Pure outcome RL under GRPO lifts AIME 2024 pass@1 from 15.6% to 77.9% without SFT.",
        entities=["DeepSeek-R1-Zero", "GRPO", "AIME 2024"],
    )

    s3_a = "Trained directly from base weights under GRPO with zero human chain-of-thought templates, DeepSeek-R1-Zero drove AIME 2024 pass@1 from 15.6% to 77.9%."
    s3_b = "As pass@1 climbed past human Olympiad averages, GRPO spontaneously allocated over ten thousand thinking tokens to self-verification."
    blk3 = SpineBlock(
        block_id="ch03_b01",
        prose=f"{s3_a} {s3_b}",
        bindings=[
            SentenceBinding(sentence=s3_a, atom_ids=[atm3.atom_id], grounded=True),
            SentenceBinding(sentence=s3_b, atom_ids=[atm3.atom_id], grounded=True),
        ],
        glosses=[
            LensGloss(
                lens_id="systems_builder",
                label="SYSTEMS",
                stance="mechanism",
                headline="Eliminating the Critic Network",
                body="Group-relative baselines cut value-model VRAM overhead nearly in half during long rollouts.",
                atom_ids=[atm3.atom_id],
            ),
            LensGloss(
                lens_id="adversarial_auditor",
                label="AUDIT",
                stance="schism",
                headline="Readability Tax in Raw R1-Zero Traces",
                body="Unconstrained RL mixed English and Mandarin mid-proof until cold-start formatting was reintroduced.",
                atom_ids=[atm3.atom_id],
            ),
        ],
        fossils=[
            FossilLayer(
                superseded_edition="2024.11",
                former_belief="Frontier math reasoning requires dense human-labeled process reward models (PRMs) before RL.",
                rupture_note="Overturned January 2025 when pure outcome verification under GRPO induced self-reflection autonomously.",
                breaking_atom_ids=[atm3.atom_id],
            )
        ],
    )

    ch3_dir = corpus_dir / "strata" / "ch03_pure_verification"
    ch3_dir.mkdir(parents=True, exist_ok=True)
    (ch3_dir / "frontispiece.png").write_bytes(_make_swiss_frontispiece_png())
    render_r1_dual_monograph_svg(ch3_dir / "figures" / "fig_03_1.svg")

    ch3_ast = ChapterAST(
        chapter_number=3,
        slug="pure_verification",
        stratum_id="stratum_3_canopy",
        stratum_roman="III",
        stratum_title="The Living Canopy",
        span="January 2025",
        title="Reasoning Without Demonstrations",
        subtitle="Outcome verification, emergent length scaling, and the collapse of PRM orthodoxy.",
        opening_anchor="HANGZHOU · 22 JANUARY 2025 · ARXIV:2501.12948",
        frontispiece_path="frontispiece.png",
        frontispiece_caption="Single vermilion trajectory bifurcating across matte carbon grid.",
        figures=[
            FigurePlate(
                figure_id="FIG 03.1",
                title="AIME 2024 Accuracy and Thinking Length Under Pure RL",
                caption="Pass@1 solve rate and mean rollout length co-evolve across 10,400 steps.",
                svg_path="figures/fig_03_1.svg",
                png_fallback_path=None,
                source_line="SOURCE: ARXIV:2501.12948, FIG. 1",
                after_section_index=0,
            )
        ],
        sections=[
            ChapterSection(
                section_id="sec_03_1",
                number_label="03.1",
                title="Zero Human Templates",
                blocks=[blk3],
            )
        ],
        lexicon_terms=[
            LexiconEntry(
                term="GRPO",
                slug="grpo",
                category="mechanism",
                primer_title="Group Relative Policy Optimization",
                primer_summary="Critic-free RL update scoring sampled rollouts against their group mean reward.",
                coined_at="2024-02",
                coined_by="DeepSeekMath",
                chapter_refs=[3],
                atom_ids=[atm3.atom_id],
            )
        ],
        cross_stratum_links=[
            CrossStratumLink(
                link_id="lnk_lovelace_r1",
                from_chapter=3,
                from_block_id="ch03_b01",
                to_chapter=1,
                to_block_id="ch01_b01",
                relation="overturns",
                synthesis_note="R1-Zero originates backtracking heuristics never specified in its reward script.",
                supporting_atom_ids=[atm3.atom_id, atm1.atom_id],
            )
        ],
        artifacts=[art3],
        edition="2026.12",
    )
    save_chapter_bundle(ch3_dir, ch3_ast, [atm3], [art3])

    # Global Lexicon term ("pass@1") + Global Prophecy record to verify corpus-wide merging
    write_jsonl(
        corpus_dir / "lexicon" / "global_lexicon.jsonl",
        [
            LexiconEntry(
                term="pass@1",
                slug="pass@1",
                category="benchmark",
                primer_title="First-Attempt Solve Rate",
                primer_summary="Share of problems solved on the first generated sample with zero majority voting.",
                coined_at="2021-07",
                coined_by="Codex / HumanEval",
                semantic_drift="Shifted from short code synthesis to multi-thousand-token reasoning rollouts.",
                chapter_refs=[3],
                atom_ids=[atm3.atom_id],
            ).to_dict()
        ],
    )
    write_jsonl(
        corpus_dir / "prophecies" / "global_prophecies.jsonl",
        [
            ProphecyRecord.create(
                speaker="Herbert Simon",
                stated_at="1958-01",
                target_date="1968-01",
                claim="Within ten years a digital computer will be the world's chess champion.",
                falsifiable_condition="Undisputed world chess champion defeated in standard match play by 1968.",
                status="falsified",
                verdict_summary="Missed target date by 29 years until Deep Blue in May 1997.",
                chapter_number=1,
                atom_ids=[atm1.atom_id],
            ).to_dict()
        ],
    )


class ExportersTestSuite(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_root = Path(tempfile.mkdtemp(prefix="botm_test_exporters_"))
        self.corpus_dir = self.tmp_root / "corpus"
        _populate_multi_chapter_corpus(self.corpus_dir)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_root, ignore_errors=True)

    def test_epub_talmudic_and_readers_cuts_and_validator(self) -> None:
        talmudic_path = self.tmp_root / "out" / "machines_talmudic.epub"
        readers_path = self.tmp_root / "out" / "machines_readers.epub"

        res_talmudic = build_epub(self.corpus_dir, talmudic_path, cut="talmudic", edition="2026.12")
        res_readers = build_epub(self.corpus_dir, readers_path, cut="readers", edition="2026.12")

        self.assertTrue(talmudic_path.is_file())
        self.assertTrue(readers_path.is_file())
        self.assertEqual(res_talmudic["chapters"], 2)
        self.assertEqual(res_talmudic["atoms"], 3)
        self.assertEqual(res_talmudic["fossils"], 1)
        self.assertEqual(res_talmudic["glosses"], 4)
        self.assertEqual(res_talmudic["lexicon_terms"], 3)
        self.assertEqual(res_talmudic["prophecies"], 2)

        val_tal = validate_epub(talmudic_path)
        val_rdr = validate_epub(readers_path)
        self.assertTrue(val_tal["valid"], msg=f"Talmudic validation errors: {val_tal['errors']}")
        self.assertTrue(val_rdr["valid"], msg=f"Readers validation errors: {val_rdr['errors']}")
        self.assertTrue(val_tal["has_nav"])
        self.assertTrue(val_tal["has_svg_property"])
        self.assertTrue(val_tal["has_cover_image"])

        # Inspect Talmudic EPUB internals
        with zipfile.ZipFile(talmudic_path, "r") as zf:
            names = set(zf.namelist())
            self.assertEqual(zf.infolist()[0].filename, "mimetype")
            self.assertEqual(zf.infolist()[0].compress_type, zipfile.ZIP_STORED)
            self.assertEqual(zf.infolist()[0].extra, b"")

            for expected in (
                "META-INF/container.xml",
                "OEBPS/content.opf",
                "OEBPS/nav.xhtml",
                "OEBPS/toc.ncx",
                "OEBPS/styles/monograph.css",
                "OEBPS/images/cover.png",
                "OEBPS/images/ch01_frontispiece.png",
                "OEBPS/images/ch03_frontispiece.png",
                "OEBPS/figures/ch01_fig_01_1.svg",
                "OEBPS/figures/ch01_fig_01_1.png",
                "OEBPS/figures/ch03_fig_03_1.svg",
                "OEBPS/figures/ch03_fig_03_1.png",
                "OEBPS/text/00_title.xhtml",
                "OEBPS/text/01_strata_map.xhtml",
                "OEBPS/text/ch01_brass_and_note_g.xhtml",
                "OEBPS/text/ch03_pure_verification.xhtml",
                "OEBPS/text/90_lexicon.xhtml",
                "OEBPS/text/91_prophecies.xhtml",
                "OEBPS/text/99_colophon.xhtml",
            ):
                self.assertIn(expected, names)

            # Verify PNG fallback was rasterized cleanly with PNG magic header
            self.assertTrue(zf.read("OEBPS/figures/ch01_fig_01_1.png").startswith(b"\x89PNG\r\n\x1a\n"))

            ch3_xhtml = zf.read("OEBPS/text/ch03_pure_verification.xhtml").decode("utf-8")
            # Verify <object type="image/svg+xml" ...><img .../></object>
            self.assertIn('<object type="image/svg+xml" data="../figures/ch03_fig_03_1.svg">', ch3_xhtml)
            self.assertIn('<img src="../figures/ch03_fig_03_1.png"', ch3_xhtml)

            # Verify first-mention Lexicon pop-up noterefs (GRPO and pass@1 appear twice in prose, linked once!)
            self.assertEqual(ch3_xhtml.count('href="#lex-grpo"'), 1)
            self.assertEqual(ch3_xhtml.count('href="#lex-pass-1"'), 1)
            self.assertIn('epub:type="footnote" role="doc-footnote" class="footnote-item" id="lex-grpo"', ch3_xhtml)
            self.assertIn('epub:type="footnote" role="doc-footnote" class="footnote-item" id="lex-pass-1"', ch3_xhtml)

            # Verify grounded sentence provenance pop-up footnotes contain atom_id, locator, verbatim_excerpt & Artifact title/date
            self.assertIn('class="fn-ref" href="#fn-1"', ch3_xhtml)
            self.assertIn('id="fn-1"', ch3_xhtml)
            self.assertIn("p. 4, Fig. 1(a)", ch3_xhtml)
            self.assertIn("2025-01-22", ch3_xhtml)
            self.assertIn("DeepSeek-R1: Incentivizing Reasoning Capability", ch3_xhtml)

            # Verify Talmudic cut includes Fossil Strata and Chorus Marginalia
            self.assertIn('class="fossil-stratum"', ch3_xhtml)
            self.assertIn('class="marginalia-gloss', ch3_xhtml)

            # Verify 3-tier Intelligence Hierarchy colophon
            colophon_xhtml = zf.read("OEBPS/text/99_colophon.xhtml").decode("utf-8")
            self.assertIn("Gemini Carbon", colophon_xhtml)
            self.assertIn("Muse Ember 1.1", colophon_xhtml)
            self.assertIn("SubQ Savant / Snap", colophon_xhtml)

        # Verify Reader's Cut omits inline Fossils and Marginalia while preserving Spine & pop-up footnotes
        with zipfile.ZipFile(readers_path, "r") as zf_r:
            ch3_readers = zf_r.read("OEBPS/text/ch03_pure_verification.xhtml").decode("utf-8")
            self.assertNotIn('class="fossil-stratum"', ch3_readers)
            self.assertNotIn('class="marginalia-gloss', ch3_readers)
            self.assertIn('href="#lex-grpo"', ch3_readers)
            self.assertIn('href="#fn-1"', ch3_readers)

        # Verify validate_epub rejects forbidden beige hexes
        tampered_path = self.tmp_root / "out" / "tampered_beige.epub"
        with zipfile.ZipFile(readers_path, "r") as src_z, zipfile.ZipFile(tampered_path, "w") as dst_z:
            for item in src_z.infolist():
                payload = src_z.read(item.filename)
                if item.filename == "OEBPS/styles/monograph.css":
                    payload = payload.replace(b"#FAFAFA", b"#F5F5DC")
                dst_z.writestr(item, payload)
        bad_report = validate_epub(tampered_path)
        self.assertFalse(bad_report["valid"])
        self.assertTrue(any("#f5f5dc" in err.lower() for err in bad_report["errors"]))

    def test_slice_primary_audio_clip(self) -> None:
        wav_path = self.tmp_root / "source_interview.wav"
        _write_test_wav(wav_path, duration_sec=3.2)
        clip_mp3 = self.tmp_root / "clips" / "quote_01.mp3"

        out = slice_primary_audio_clip(wav_path, start_ms=500, end_ms=2000, out_mp3=clip_mp3)
        self.assertEqual(out, clip_mp3)
        self.assertTrue(clip_mp3.is_file())
        self.assertGreater(clip_mp3.stat().st_size, 1500)

        # Confirm duration ~1.5s via ffprobe
        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(clip_mp3),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        dur = float(probe.stdout.strip())
        self.assertAlmostEqual(dur, 1.5, delta=0.25)

    def test_documentary_radio_scripts_mp3_and_rss_feed(self) -> None:
        radio_dir = self.tmp_root / "radio_out"
        report = build_documentary_radio(
            self.corpus_dir,
            radio_dir,
            base_url="https://machines.press/radio",
            render_audio=True,
        )

        self.assertEqual(report["episode_count"], 2)
        feed_path = radio_dir / "feed.xml"
        self.assertTrue(feed_path.is_file())

        # Verify Episode 01 & Episode 03 JSON, Markdown cue sheets, and playable MP3s
        for ep_stem in ("ep01_brass_and_note_g", "ep03_pure_verification"):
            ep_json_path = radio_dir / "episodes" / f"{ep_stem}.json"
            ep_md_path = radio_dir / "episodes" / f"{ep_stem}.md"
            ep_mp3_path = radio_dir / "episodes" / f"{ep_stem}.mp3"

            self.assertTrue(ep_json_path.is_file())
            self.assertTrue(ep_md_path.is_file())
            self.assertTrue(ep_mp3_path.is_file())
            self.assertGreater(ep_mp3_path.stat().st_size, 2000)

            cue_data = json.loads(ep_json_path.read_text(encoding="utf-8"))
            self.assertEqual(cue_data["audio_bytes"], ep_mp3_path.stat().st_size)
            self.assertGreater(cue_data["audio_duration_sec"], 1.0)

            md_text = ep_md_path.read_text(encoding="utf-8")
            self.assertIn("[NARRATOR — THE CHRONICLER]", md_text)
            self.assertIn("[PRIMARY AUDIO/TEXT RECEIPT —", md_text)
            self.assertIn("[CHORUS —", md_text)

        # Parse and validate Podcast RSS 2.0 + iTunes XML feed
        tree_root = ET.fromstring(feed_path.read_bytes())
        self.assertEqual(tree_root.tag, "rss")
        ns = {"itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd"}

        ch_author = tree_root.find("./channel/itunes:author", ns)
        self.assertIsNotNone(ch_author)
        items = tree_root.findall("./channel/item")
        self.assertEqual(len(items), 2)

        ep_nums = [int(item.findtext("itunes:episode", default="0", namespaces=ns)) for item in items]
        self.assertEqual(ep_nums, [1, 3])

        for item, ep_stem in zip(items, ("ep01_brass_and_note_g", "ep03_pure_verification")):
            enc = item.find("enclosure")
            self.assertIsNotNone(enc)
            assert enc is not None
            self.assertEqual(enc.attrib["type"], "audio/mpeg")
            self.assertEqual(enc.attrib["url"], f"https://machines.press/radio/episodes/{ep_stem}.mp3")
            expected_len = (radio_dir / "episodes" / f"{ep_stem}.mp3").stat().st_size
            self.assertEqual(int(enc.attrib["length"]), expected_len)

            dur_txt = item.findtext("itunes:duration", default="", namespaces=ns)
            self.assertRegex(dur_txt, r"^\d{2}:\d{2}:\d{2}$")
            summary_txt = item.findtext("itunes:summary", default="", namespaces=ns)
            self.assertIn("Primary provenance receipts:", summary_txt)

    def test_empty_corpus_resilience_and_broken_link_detection(self) -> None:
        empty_corpus = self.tmp_root / "empty_corpus"
        (empty_corpus / "strata").mkdir(parents=True, exist_ok=True)

        empty_epub = self.tmp_root / "empty_out" / "empty.epub"
        res_epub = build_epub(empty_corpus, empty_epub, cut="talmudic", edition="2026.12")
        self.assertEqual(res_epub["chapters"], 0)
        self.assertTrue(validate_epub(empty_epub)["valid"])

        # Tamper a link inside 00_title.xhtml and confirm validate_epub catches it
        broken_epub = self.tmp_root / "empty_out" / "broken_link.epub"
        with zipfile.ZipFile(empty_epub, "r") as src_z, zipfile.ZipFile(broken_epub, "w") as dst_z:
            for item in src_z.infolist():
                payload = src_z.read(item.filename)
                if item.filename == "OEBPS/text/00_title.xhtml":
                    payload = payload.replace(b"../images/cover.png", b"../images/missing.png")
                dst_z.writestr(item, payload)
        broken_val = validate_epub(broken_epub)
        self.assertFalse(broken_val["valid"])
        self.assertTrue(any("missing.png" in err for err in broken_val["errors"]))

        # Verify build_documentary_radio with render_audio=False
        script_only_dir = self.tmp_root / "radio_script_only"
        radio_res = build_documentary_radio(
            self.corpus_dir,
            script_only_dir,
            base_url="https://machines.press/radio",
            render_audio=False,
        )
        self.assertEqual(radio_res["episode_count"], 2)
        self.assertFalse(radio_res["render_audio"])
        self.assertTrue((script_only_dir / "feed.xml").is_file())
        self.assertFalse((script_only_dir / "episodes" / "ep01_brass_and_note_g.mp3").exists())


if __name__ == "__main__":
    unittest.main()
