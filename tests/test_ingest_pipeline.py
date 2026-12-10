"""Unit & live integration tests for Wave 1 Track 1 (Ingest, 4-Pass Chapter Compiler, Indexer, Lifecycle)."""

from __future__ import annotations

import hashlib
import json
import math
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from machines.clients.ember import EmberClient
from machines.clients.subq import SubQClient
from machines.config import Settings, assert_disk_headroom
from machines.ingest.arxiv import parse_arxiv_atom_xml, select_high_signal_pdf_pages
from machines.ingest.podcast_audio import (
    format_chunk_window,
    ingest_podcast_audio,
    slice_audio_to_16khz_wav_chunks,
)
from machines.ingest.web_archival import (
    ingest_web_or_feed_source,
    parse_hf_daily_papers,
    parse_hn_algolia,
    parse_rss_or_atom_feed,
    partition_atoms_by_role,
    strip_html_clean,
)
from machines.pipeline.chapter_compiler import ChapterCompiler, render_svg_png_fallback
from machines.pipeline.editorial import (
    EditorialEngine,
    auto_ground_chapter_citations,
    validate_chapter_citations,
)
from machines.pipeline.indexer import index_corpus_to_sqlite
from machines.pipeline.lifecycle import run_forage, run_molt
from machines.schema import (
    Artifact,
    Atom,
    ChapterAST,
    ChapterSection,
    FossilLayer,
    LexiconEntry,
    ProphecyRecord,
    SentenceBinding,
    SpineBlock,
    load_chapter_bundle,
    make_short_id,
    save_chapter_bundle,
)
from machines.store import LedgerStore


SAMPLE_ARXIV_ATOM_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/2501.12948v2</id>
    <updated>2025-01-22T18:00:00Z</updated>
    <published>2025-01-20T17:59:00Z</published>
    <title>DeepSeek-R1: Incentivizing Reasoning Capability in LLMs via
      Reinforcement Learning</title>
    <summary>We introduce DeepSeek-R1-Zero, a model trained via large-scale
      reinforcement learning (GRPO) without supervised fine-tuning, jumping from
      15.6% to 77.9% pass@1 on AIME 2024.</summary>
    <author><name>Daya Guo</name></author>
    <author><name>DeepSeek-AI</name></author>
    <link href="http://arxiv.org/abs/2501.12948v2" rel="alternate" type="text/html"/>
    <link title="pdf" href="http://arxiv.org/pdf/2501.12948v2" rel="related" type="application/pdf"/>
    <category term="cs.CL"/>
    <category term="cs.AI"/>
  </entry>
</feed>
"""


def _make_temp_settings(tmp_root: Path, real_settings: Settings) -> Settings:
    return Settings(
        root_dir=tmp_root,
        state_db=tmp_root / "state" / "test_ledger.db",
        corpus_dir=tmp_root / "corpus",
        inbox_dir=tmp_root / "inbox",
        scratch_dir=tmp_root / "scratch",
        meta_api_key=real_settings.meta_api_key,
        meta_base_url=real_settings.meta_base_url,
        meta_model=real_settings.meta_model,
        subq_api_key=real_settings.subq_api_key,
        subq_base_url=real_settings.subq_base_url,
        subq_savant_model=real_settings.subq_savant_model,
        subq_snap_model=real_settings.subq_snap_model,
        min_free_disk_gb=10.0,
    )


def _write_synthetic_wav(path: Path, *, duration_s: float = 2.4, sample_rate: int = 24000) -> Path:
    """Generate a clean two-tone synthetic PCM WAV (24kHz stereo) to test ffmpeg 16kHz mono slicing."""
    path.parent.mkdir(parents=True, exist_ok=True)
    n_frames = int(duration_s * sample_rate)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_frames):
            t = i / sample_rate
            freq = 440.0 if t < (duration_s / 2.0) else 660.0
            sample = int(9000.0 * math.sin(2.0 * math.pi * freq * t))
            packed = struct.pack("<h", sample)
            frames.extend(packed)
            frames.extend(packed)
        wf.writeframes(bytes(frames))
    return path


class TestIngestAndCompilerPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.real_settings = Settings.load()

    def test_01_disk_headroom_guardrail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            free_gb = assert_disk_headroom(1.0, tmp_path)
            self.assertGreater(free_gb, 1.0)
            with self.assertRaises(RuntimeError) as ctx:
                assert_disk_headroom(999_999.0, tmp_path)
            self.assertIn("Disk guardrail tripped", str(ctx.exception))

    def test_02_arxiv_xml_parsing_and_page_selection(self) -> None:
        entries = parse_arxiv_atom_xml(SAMPLE_ARXIV_ATOM_XML, source_id="arxiv_ai_cl_lg")
        self.assertEqual(len(entries), 1)
        e = entries[0]
        self.assertEqual(e["base_id"], "2501.12948")
        self.assertEqual(e["arxiv_id"], "2501.12948v2")
        self.assertEqual(e["published_at"], "2025-01-20")
        self.assertEqual(e["authors"], ["Daya Guo", "DeepSeek-AI"])
        self.assertIn("cs.AI", e["categories"])
        self.assertEqual(e["pdf_url"], "https://arxiv.org/pdf/2501.12948v2")

        art: Artifact = e["artifact"]
        self.assertTrue(art.artifact_id.startswith("art_"))
        self.assertEqual(art.media_type, "pdf")
        self.assertEqual(len(art.content_sha256), 64)

        sample_pages = [
            (1, "Abstract: DeepSeek-R1-Zero achieves 77.9% on AIME 2024."),
            (2, "Related work overview."),
            (3, "Methodology and GRPO objective equation."),
            (4, "Figure 1(a) and Figure 1(b): AIME accuracy pass@1 15.6% to 77.9%."),
            (5, "Table 1 and Table 2 benchmark evaluation across MATH-500."),
            (6, "Appendix notes."),
            (7, "References."),
        ]
        chosen = select_high_signal_pdf_pages(sample_pages, min_pages=3, max_pages=5)
        self.assertGreaterEqual(len(chosen), 3)
        self.assertLessEqual(len(chosen), 5)
        self.assertIn(1, chosen)
        self.assertIn(4, chosen)
        self.assertIn(5, chosen)

    def test_03_web_archival_cleaning_feeds_and_inbox_forage(self) -> None:
        dirty_html = """
        <html><head><title>Butler 1863</title><script>window.bad = 1;</script>
        <style>body { color: red; }</style></head>
        <body><!-- secret comment --><h1>Darwin Among the Machines</h1>
        <p>Steam engines &amp; pocket watches evolve rapidly.</p></body></html>
        """
        cleaned = strip_html_clean(dirty_html)
        self.assertIn("Darwin Among the Machines", cleaned)
        self.assertIn("Steam engines & pocket watches evolve rapidly.", cleaned)
        self.assertNotIn("window.bad", cleaned)
        self.assertNotIn("secret comment", cleaned)

        rss_xml = """<?xml version="1.0"?>
        <rss version="2.0"><channel>
          <item>
            <title>Latent Space Ep 99</title>
            <link>https://latentspace.ris/ep99</link>
            <pubDate>Tue, 08 Dec 2026 10:00:00 GMT</pubDate>
            <description>&lt;p&gt;Interview on 4M context reasoning harnesses.&lt;/p&gt;</description>
            <enclosure url="https://cdn.example.com/ep99.mp3" type="audio/mpeg" length="12345"/>
          </item>
        </channel></rss>"""
        rss_items = parse_rss_or_atom_feed(rss_xml, source_id="latent_space_podcast")
        self.assertEqual(len(rss_items), 1)
        self.assertEqual(rss_items[0]["enclosure_url"], "https://cdn.example.com/ep99.mp3")
        self.assertEqual(rss_items[0]["artifact"].published_at, "2026-12-08")

        hf_items = parse_hf_daily_papers(
            [{"paper": {"id": "2501.12948", "title": "DeepSeek-R1", "summary": "RL reasoning", "publishedAt": "2025-01-20T00:00:00Z", "authors": [{"name": "Daya Guo"}]}}]
        )
        self.assertEqual(len(hf_items), 1)
        self.assertIn("2501.12948", hf_items[0]["artifact"].canonical_url)

        hn_items = parse_hn_algolia(
            {"hits": [{"objectID": "42", "title": "Open-weight LLM reasoning agent harness", "points": 320, "num_comments": 140, "author": "pg", "created_at": "2026-12-01T12:00:00Z"}]}
        )
        self.assertEqual(len(hn_items), 1)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            t_settings = _make_temp_settings(tmp_root, self.real_settings)
            t_settings.inbox_dir.mkdir(parents=True, exist_ok=True)
            (t_settings.inbox_dir / "drp_test1.json").write_text(
                json.dumps(
                    {
                        "drop_id": "drp_test1",
                        "item": "Ada Lovelace Note G (1843)",
                        "note": "The Analytical Engine has no pretensions whatever to originate anything; yet neural parameters overturned symbolic programming caveats while raising new verification audit questions for workers.",
                        "dropped_at": "2026-12-10T06:00:00Z",
                    }
                ),
                encoding="utf-8",
            )
            # Test offline deterministic forage + deduplication on second run
            offline_settings = Settings(
                **{**t_settings.__dict__, "meta_api_key": ""}
            )
            res1 = run_forage(offline_settings, source_ids=["founder_inbox"])
            self.assertEqual(res1["new_artifacts"], 1)
            self.assertGreaterEqual(res1["new_atoms"], 1)
            res2 = run_forage(offline_settings, source_ids=["founder_inbox"])
            self.assertEqual(res2["new_artifacts"], 0)

    def test_04_jsonl_bundle_roundtrip_and_sqlite_indexer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            t_settings = _make_temp_settings(tmp_root, self.real_settings)

            art = Artifact(
                artifact_id=make_short_id("art", "butler-1863"),
                source_id="stratum_0_dreaming",
                title="Darwin Among the Machines (The Press, June 13, 1863)",
                canonical_url="https://nzetc.victoria.ac.nz/butler-1863",
                published_at="1863-06-13",
                media_type="paper",
                content_sha256=hashlib.sha256(b"butler-1863").hexdigest(),
                authors=["Samuel Butler"],
            )
            atom1 = Atom.create(
                art.artifact_id,
                "verbatim_quote",
                "The Press, Christchurch (June 13, 1863)",
                "Day by day, however, the machines are gaining ground upon us.",
                "Samuel Butler argued in 1863 that pocket watches and steam engines were undergoing rapid Darwinian speciation.",
                entities=["Samuel Butler"],
                role_affinity="spine",
            )
            atom2 = Atom.create(
                art.artifact_id,
                "prediction",
                "Note G (1843) & Simon (1957)",
                "Within ten years a digital computer will be the world's chess champion.",
                "Herbert Simon predicted in 1957 that a digital computer would win the world chess championship by 1967.",
                entities=["Herbert Simon"],
                role_affinity="long_duree_historian",
                target_date="1967-12-31",
                falsifiable_condition="Computer defeats reigning human world chess champion by Dec 1967.",
            )
            atoms = partition_atoms_by_role([atom1, atom2])

            blk = SpineBlock(
                block_id=make_short_id("blk", "ch01", "0"),
                prose="In June 1863 Samuel Butler warned in Christchurch that machines were gaining ground through rapid mechanical speciation.",
                bindings=[
                    SentenceBinding(
                        sentence="In June 1863 Samuel Butler warned in Christchurch that machines were gaining ground through rapid mechanical speciation.",
                        atom_ids=[atom1.atom_id],
                        grounded=True,
                    )
                ],
                fossils=[
                    FossilLayer(
                        superseded_edition="1843.09",
                        former_belief="Machines execute only deterministic instructions ordered beforehand.",
                        rupture_note="Evolutionary selection reframed mechanism iteration.",
                        breaking_atom_ids=[atom1.atom_id],
                    )
                ],
            )
            lex = LexiconEntry(
                term="Mechanical Speciation",
                slug="mechanical-speciation",
                category="paradigm",
                primer_title="Darwinian Selection Applied to Machines",
                primer_summary="Butler's 1863 thesis that human engineers serve as reproductive pollinators for evolving machinery.",
                coined_at="1863-06-13",
                coined_by="Samuel Butler",
                chapter_refs=[1],
                atom_ids=[atom1.atom_id],
            )
            prp = ProphecyRecord.create(
                speaker="Herbert Simon",
                stated_at="1957-11",
                target_date="1967-12-31",
                claim="A digital computer will become world chess champion within ten years.",
                falsifiable_condition="World chess match victory by 1967.",
                status="falsified",
                verdict_summary="Missed 1967 target by 30 years (fulfilled by IBM Deep Blue in May 1997).",
                chapter_number=1,
                atom_ids=[atom2.atom_id],
            )
            ast = ChapterAST(
                chapter_number=1,
                slug="brass-escapements-and-clay-foreheads",
                stratum_id="stratum_0_dreaming",
                stratum_roman="0",
                stratum_title="The Dreaming",
                span="Antiquity – 1863",
                title="Brass Escapements and Clay Foreheads",
                subtitle="From Lovelace to Butler",
                sections=[
                    ChapterSection(
                        section_id=make_short_id("sec", "1", "01.1"),
                        number_label="01.1",
                        title="Christchurch, June 1863",
                        blocks=[blk],
                    )
                ],
                lexicon_terms=[lex],
                prophecies=[prp],
                artifacts=[art],
                compiled_at="2026-12-10T06:00:00+00:00",
            )

            ch_dir = t_settings.corpus_dir / "strata" / ast.chapter_dir_name
            save_chapter_bundle(ch_dir, ast, atoms, [art])
            self.assertFalse(t_settings.state_db.exists(), "save_chapter_bundle must NOT touch SQLite")

            loaded_ast, loaded_atoms, loaded_arts = load_chapter_bundle(ch_dir)
            self.assertEqual(loaded_ast.title, ast.title)
            self.assertEqual(len(loaded_atoms), 2)
            self.assertEqual(len(loaded_arts), 1)

            # Standalonespore + corpus index rebuild
            spores_dir = t_settings.corpus_dir / "spores"
            spores_dir.mkdir(parents=True, exist_ok=True)
            (spores_dir / "spores.json").write_text(
                json.dumps(
                    [
                        {
                            "spore_id": "spr_test01",
                            "slug": "verifiable-rl-wave",
                            "title": "Verifiable RL Wave",
                            "target_chapter": 10,
                            "summary": "Rule-verified RL emergence",
                            "status": "incubating",
                            "newsworthiness_score": 0.88,
                            "atom_ids": [atom1.atom_id],
                        }
                    ]
                ),
                encoding="utf-8",
            )

            counts = index_corpus_to_sqlite(t_settings)
            self.assertEqual(counts["chapters"], 1)
            self.assertEqual(counts["artifacts"], 1)
            self.assertEqual(counts["atoms"], 2)
            self.assertEqual(counts["lexicon"], 1)
            self.assertEqual(counts["prophecies"], 1)
            self.assertEqual(counts["spores"], 1)

            # Verify idempotency on second index run
            counts2 = index_corpus_to_sqlite(t_settings)
            self.assertEqual(counts, counts2)

            with LedgerStore(t_settings.state_db) as store:
                self.assertEqual(len(store.get_chapters()), 1)
                self.assertEqual(len(store.get_lexicon()), 1)
                self.assertEqual(len(store.get_prophecies()), 1)
                self.assertEqual(len(store.get_spores()), 1)

    def test_05_deterministic_citation_linter_and_auto_grounding(self) -> None:
        art_id = make_short_id("art", "r1-paper")
        a1 = Atom.create(
            art_id,
            "metric",
            "arXiv:2501.12948, p. 4",
            "pass@1 jumped from 15.6% to 77.9% over 10,400 steps.",
            "DeepSeek-R1-Zero jumped from 15.6% to 77.9% pass@1 on AIME 2024.",
            entities=["DeepSeek-R1-Zero", "AIME 2024"],
            role_affinity="spine",
        )
        a2 = Atom.create(
            art_id,
            "metric",
            "Jan 27, 2025 Market Close",
            "NVIDIA shed $589 billion in market capitalization.",
            "On January 27, 2025 NVIDIA lost $589 billion in market value.",
            entities=["NVIDIA"],
            role_affinity="spine",
        )
        atoms = [a1, a2]

        bad_block = SpineBlock(
            block_id="blk_bad01",
            prose="DeepSeek-R1-Zero climbed from 15.6% to 77.9% on AIME 2024. On January 27, 2025 NVIDIA shed $589 billion in market value.",
            bindings=[
                SentenceBinding(
                    sentence="DeepSeek-R1-Zero climbed from 15.6% to 77.9% on AIME 2024.",
                    atom_ids=["atm_20250120_004"],  # Hallucinated sequential ID!
                    grounded=True,
                ),
                SentenceBinding(
                    sentence="On January 27, 2025 NVIDIA shed $589 billion in market value.",
                    atom_ids=[],  # Ungrounded factual sentence!
                    grounded=False,
                ),
            ],
        )
        ast = ChapterAST(
            chapter_number=10,
            slug="when-reasoning-shed-its-human-scaffolding",
            stratum_id="stratum_3_canopy",
            stratum_roman="III",
            stratum_title="The Living Canopy",
            span="2024 – Early 2025",
            title="When Reasoning Shed Its Human Scaffolding",
            subtitle="Test-Time Compute",
            sections=[
                ChapterSection(
                    section_id="sec_10_1",
                    number_label="10.1",
                    title="Step 8,200",
                    blocks=[bad_block],
                )
            ],
        )

        # 1. Pure linter catches both the fake ID and the ungrounded factual sentence
        rep_bad = validate_chapter_citations(ast, atoms, auto_ground=False)
        self.assertFalse(rep_bad["ok"])
        self.assertIn("atm_20250120_004", rep_bad["invalid_atom_ids"])
        self.assertGreaterEqual(len(rep_bad["ungrounded_sentences"]), 2)

        # 2. Deterministic auto-grounding repairs both sentences accurately by numeric/entity overlap
        repaired_n = auto_ground_chapter_citations(ast, atoms)
        self.assertGreaterEqual(repaired_n, 2)

        rep_good = validate_chapter_citations(ast, atoms, auto_ground=False)
        self.assertTrue(rep_good["ok"], msg=f"Expected clean AST, got {rep_good}")
        self.assertEqual(ast.sections[0].blocks[0].bindings[0].atom_ids, [a1.atom_id])
        self.assertEqual(ast.sections[0].blocks[0].bindings[1].atom_ids, [a2.atom_id])

    def test_06_ffmpeg_16khz_wav_slicing_and_live_ember_audio_mining(self) -> None:
        self.assertTrue(self.real_settings.meta_api_key, "META_API_KEY must be configured for live audio test")
        self.assertEqual(format_chunk_window(0, 600), "[00:00-10:00]")
        self.assertEqual(format_chunk_window(1, 600), "[10:00-20:00]")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            src_wav = _write_synthetic_wav(tmp_root / "input_stereo_24k.wav", duration_s=2.4, sample_rate=24000)
            chunks_dir = tmp_root / "sliced"

            # Slice with 1-second segment_seconds to verify multi-chunk ffmpeg 16kHz mono PCM output
            chunks = slice_audio_to_16khz_wav_chunks(
                src_wav,
                chunks_dir,
                segment_seconds=1,
                min_free_gb=1.0,
            )
            self.assertGreaterEqual(len(chunks), 2)
            for _, _, wav_path in chunks:
                with wave.open(str(wav_path), "rb") as wf:
                    self.assertEqual(wf.getnchannels(), 1)
                    self.assertEqual(wf.getframerate(), 16000)
                    self.assertEqual(wf.getsampwidth(), 2)

            scratch_dir = tmp_root / "scratch"
            with EmberClient(
                self.real_settings.meta_api_key,
                self.real_settings.meta_base_url,
                self.real_settings.meta_model,
            ) as ember:
                art, atoms = ingest_podcast_audio(
                    ember,
                    audio_path=src_wav,
                    title="Synthetic Two-Tone Calibration Tape",
                    source_id="test_podcast",
                    published_at="2026-12-10",
                    scratch_dir=scratch_dir,
                    segment_seconds=600,
                    min_free_gb=1.0,
                )
            self.assertEqual(art.media_type, "audio")
            self.assertGreaterEqual(len(atoms), 1)
            self.assertTrue(all(a.atom_id.startswith("atm_") for a in atoms))
            self.assertTrue(any("[00:00-10:00]" in a.locator for a in atoms))
            # Verify temp job subdir under scratch_dir was cleaned up in finally:
            leftover = list(scratch_dir.glob("podcast_*")) if scratch_dir.exists() else []
            self.assertEqual(leftover, [], "Temporary podcast WAV scratch folder must be deleted in finally:")

    def test_07_live_4pass_editorial_engine_subq_snap_and_chapter_compiler(self) -> None:
        self.assertTrue(self.real_settings.meta_api_key, "META_API_KEY must be configured")
        self.assertTrue(self.real_settings.subq_api_key, "SUBQ_API_KEY must be configured")

        art = Artifact(
            artifact_id=make_short_id("art", "arxiv:2501.12948"),
            source_id="arxiv_ai_cl_lg",
            title="DeepSeek-R1: Incentivizing Reasoning Capability in LLMs via Reinforcement Learning",
            canonical_url="https://arxiv.org/abs/2501.12948",
            published_at="2025-01-20",
            media_type="pdf",
            content_sha256=hashlib.sha256(b"arxiv:2501.12948v2").hexdigest(),
            authors=["DeepSeek-AI"],
        )
        atoms = [
            Atom.create(
                art.artifact_id,
                "claim",
                "arXiv:2501.12948, p. 4, §2.3 & Fig. 1(a)",
                "The average pass@1 score on AIME 2024 shows a significant increase, jumping from an initial 15.6% to 77.9%.",
                "Trained purely via rule-based reinforcement learning (GRPO) on DeepSeek-V3-Base with zero preliminary SFT, DeepSeek-R1-Zero drove AIME 2024 pass@1 accuracy from 15.6% to 77.9% over 10,400 steps.",
                entities=["DeepSeek-R1-Zero", "GRPO", "AIME 2024"],
                role_affinity="spine",
            ),
            Atom.create(
                art.artifact_id,
                "metric",
                "arXiv:2501.12948, p. 1 & Jan 27, 2025 Market Close",
                "MIT-licensed DeepSeek-R1 scored 79.8% on AIME 2024 and reached #1 on the US Apple App Store on January 27, 2025 as NVIDIA shed ~$589B.",
                "MIT-licensed DeepSeek-R1 matched closed o1-1217 on AIME 2024 (79.8% vs 79.2%) and hit #1 on the US App Store on January 27, 2025 while NVIDIA lost ~$589 billion in market capitalization.",
                entities=["DeepSeek-R1", "NVIDIA"],
                role_affinity="spine",
            ),
            Atom.create(
                art.artifact_id,
                "claim",
                "arXiv:2501.12948, p. 3 & p. 15",
                "We set the learning rate to 3e-6, KL coefficient to 0.001, expanding rollout length from 32,768 to 65,536 tokens at step 8,200; neural PRMs suffered reward hacking.",
                "GRPO normalized rewards across 16 sampled rollouts without a separate critic network and doubled max rollout tokens from 32,768 to 65,536 at step 8,200, whereas neural PRMs failed via reward hacking.",
                entities=["GRPO", "PRM"],
                role_affinity="systems_builder",
            ),
            Atom.create(
                art.artifact_id,
                "verbatim_quote",
                "W.S. Jevons, The Coal Question (1865), Ch. VII",
                "It is wholly a confusion of ideas to suppose that the economical use of fuel is equivalent to a diminished consumption.",
                "Jevons showed in 1865 that more efficient steam engines multiplied aggregate coal demand—an economic dynamic echoed as cheaper open-weight inference expands total compute consumption.",
                entities=["William Stanley Jevons"],
                role_affinity="long_duree_historian",
            ),
            Atom.create(
                art.artifact_id,
                "cultural_signal",
                "arXiv:2501.12948, p. 5, Table 2",
                "Wait, wait. Wait. That's an aha moment I can flag here. Let's reevaluate this step-by-step...",
                "Streaming raw `<think>` self-corrections onto consumer phone screens turned machine hesitation into visible public drama.",
                entities=["DeepSeek-R1-Zero"],
                role_affinity="ethnographer",
            ),
            Atom.create(
                art.artifact_id,
                "claim",
                "arXiv:2501.12948, p. 7, §2.3.1",
                "DeepSeek-R1-Zero encounters poor readability and language mixing, combining English and Chinese within a single chain-of-thought.",
                "Pure zero-SFT RL produced bilingual Chinese-English traces, requiring cold-start SFT chains and two rejection-sampling SFT stages for production DeepSeek-R1.",
                entities=["DeepSeek-R1"],
                role_affinity="adversarial_auditor",
            ),
        ]

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            t_settings = _make_temp_settings(tmp_root, self.real_settings)

            with EmberClient(
                t_settings.meta_api_key,
                t_settings.meta_base_url,
                t_settings.meta_model,
            ) as ember, SubQClient(
                t_settings.subq_api_key,
                t_settings.subq_base_url,
                snap_model=t_settings.subq_snap_model,
                savant_model=t_settings.subq_savant_model,
            ) as subq:
                compiler = ChapterCompiler(ember=ember, subq=subq)
                ch_dir, ast = compiler.compile_chapter(
                    corpus_dir=t_settings.corpus_dir,
                    chapter_number=10,
                    slug="when-reasoning-shed-its-human-scaffolding",
                    stratum_id="stratum_3_canopy",
                    stratum_roman="III",
                    stratum_title="The Living Canopy",
                    span="2024 – Early 2025",
                    title="When Reasoning Shed Its Human Scaffolding",
                    subtitle="Test-Time Compute, Verifiable RL, and the $589 Billion Morning",
                    atoms=atoms,
                    artifacts=[art],
                    section_specs=[
                        {
                            "number_label": "10.1",
                            "title": "Zero Human Demonstrations at Step 8,200",
                            "brief": "Trace how DeepSeek-R1-Zero drove AIME 2024 pass@1 from 15.6% to 77.9% under pure rule-verified GRPO.",
                        },
                        {
                            "number_label": "10.2",
                            "title": "Exposed Chains of Doubt and the January Repricing",
                            "brief": "Document the MIT-licensed release, raw `<think>` consumer traces, cold-start SFT caveats, and the $589B January 27 market shock.",
                        },
                    ],
                    prior_consensus={
                        "edition": "2024.11",
                        "belief": "Frontier reasoning required proprietary human-labeled process reward models and closed clusters.",
                    },
                    with_frontispiece=False,
                    min_free_gb=1.0,
                )

                # Verify ZERO SQLite writes occurred during ChapterCompiler
                self.assertFalse(t_settings.state_db.exists())
                self.assertEqual(len(ast.sections), 2)
                self.assertGreaterEqual(len(ast.all_blocks), 2)
                self.assertGreaterEqual(len(ast.lexicon_terms), 1)

                # Verify SubQ Snap 1.3 quality_metrics on compiled blocks
                for blk in ast.all_blocks:
                    self.assertIn("synthetic_cadence", blk.quality_metrics)
                    self.assertIn("concrete_density", blk.quality_metrics)
                    self.assertNotIn("[atm_", blk.prose)

                # Verify SVG + rsvg-convert PNG fallback exist
                self.assertEqual(len(ast.figures), 1)
                svg_file = ch_dir / ast.figures[0].svg_path
                self.assertTrue(svg_file.exists())
                if ast.figures[0].png_fallback_path:
                    png_file = ch_dir / ast.figures[0].png_fallback_path
                    self.assertTrue(png_file.exists())
                    self.assertEqual(png_file.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

                # Verify deterministic citation linter passes 100%
                lint = validate_chapter_citations(ast, atoms)
                self.assertTrue(lint["ok"], msg=f"Citation lint errors: {lint['errors']}")

                # Verify corpus -> SQLite indexer + Savant whole-codex Molt
                idx_counts = index_corpus_to_sqlite(t_settings)
                self.assertEqual(idx_counts["chapters"], 1)
                self.assertEqual(idx_counts["atoms"], len(atoms))

                molt_report = run_molt(t_settings, subq=subq, ember=ember)
                self.assertTrue(Path(molt_report["output_path"]).exists())
                self.assertEqual(molt_report["chapters_analyzed"], 1)
                self.assertTrue(molt_report["codex_thesis"])


if __name__ == "__main__":
    unittest.main()
