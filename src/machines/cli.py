"""CLI entrypoint for The Book of the Machines (`uv run machines ...`)."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import yaml

from machines.clients.ember import EmberClient
from machines.clients.mimo import MimoClient
from machines.clients.subq import SubQClient
from machines.config import Settings, assert_disk_headroom, free_disk_gb
from machines.exporters import build_documentary_radio, build_epub, validate_epub
from machines.pipeline.chapter_compiler import ChapterCompiler
from machines.pipeline.editorial import EditorialEngine
from machines.pipeline.indexer import index_corpus_to_sqlite
from machines.pipeline.lifecycle import run_forage, run_molt, run_synthesize
from machines.schema import Artifact, Atom, SpineBlock, discover_chapter_dirs, make_short_id
from machines.store import LedgerStore, utc_now_iso
from machines.svg import render_r1_dual_monograph_svg


LEXICON_PRIMERS: dict[str, tuple[str, str]] = {
    "pass@1": (
        "First-Attempt Solve Rate",
        "Percentage of problems solved correctly on the very first generated answer—no retries, voting, or cherry-picking.",
    ),
    "GRPO": (
        "Group Relative Policy Optimization",
        "Reinforcement learning recipe that scores a small batch of candidate answers against each other's average rather than training a separate second 'critic' model.",
    ),
    "supervised fine-tuning": (
        "Supervised Fine-Tuning (SFT)",
        "Teaching a base model by showing it thousands of human-written example answers to imitate before any trial-and-error learning begins.",
    ),
    "AIME 2024": (
        "American Invitational Mathematics Examination",
        "High-school olympiad qualifier of 30 multi-step integer-answer problems; average qualified human contestant scores ~38%.",
    ),
    "tokens": (
        "Sub-word Compute Units",
        "Roughly three-quarters of an English word per token; 12,000 tokens equals ~9,000 words, or a 30-page novella spent thinking through a single problem.",
    ),
}


def _annotate_lexicon_terms(html_text: str) -> str:
    """Wrap first occurrence of technical terms in quiet dotted-underline Lexicon Primer triggers."""
    for term, (title, body) in LEXICON_PRIMERS.items():
        pattern = re.compile(rf"\b({re.escape(term)})\b", re.IGNORECASE)
        if pattern.search(html_text):
            replacement = (
                rf'<span class="lex-term" tabindex="0">\1'
                rf'<span class="lex-card"><strong>{title}</strong>{body}</span></span>'
            )
            html_text = pattern.sub(replacement, html_text, count=1)
    return html_text


def cmd_status(settings: Settings) -> None:
    sources_cfg = yaml.safe_load((settings.root_dir / "config" / "sources.yaml").read_text())["sources"]
    strata_cfg = yaml.safe_load((settings.root_dir / "config" / "strata.yaml").read_text())["strata"]
    with LedgerStore(settings.state_db) as store:
        synced = store.sync_sources_config(sources_cfg)
        counts = store.counts()
    print("=== THE BOOK OF THE MACHINES — STATUS ===")
    print(f"Workspace      : {settings.root_dir}")
    print(f"Free disk      : {free_disk_gb(settings.root_dir):.2f} GiB (guardrail >= {settings.min_free_disk_gb:.1f} GiB)")
    print(f"Meta API key   : {'configured' if settings.meta_api_key else 'MISSING'} ({settings.meta_model})")
    print(f"SubQ API key   : {'configured' if settings.subq_api_key else 'not set (using Ember critic fallback)'}")
    print(f"Strata defined : {len(strata_cfg)} (Stratum 0 Antiquity-1942 -> Stratum III Living Canopy)")
    print(
        f"Watched sources: {synced} synced | Ledger: {counts.get('chapters', 0)} chapters, "
        f"{counts['artifacts']} artifacts, {counts['atoms']} atoms, "
        f"{counts.get('lexicon', 0)} lexicon terms, {counts['prophecies']} prophecies"
    )
    print(f"Corpus bundles : {len(discover_chapter_dirs(settings.corpus_dir))} compiled in {settings.corpus_dir / 'strata'}")


def cmd_syllabus(settings: Settings) -> None:
    strata_map = {
        s["id"]: s
        for s in yaml.safe_load((settings.root_dir / "config" / "strata.yaml").read_text())["strata"]
    }
    chapters = yaml.safe_load((settings.root_dir / "config" / "syllabus.yaml").read_text())["chapters"]
    current_stratum = None
    for ch in chapters:
        st_id = ch["stratum"]
        if st_id != current_stratum:
            current_stratum = st_id
            st = strata_map[st_id]
            print(f"\n=== STRATUM {st['roman']}: {st['title'].upper()} ({st['span']}) ===")
        compiled_dir = settings.corpus_dir / "strata" / f"ch{ch['number']:02d}_{ch['slug']}"
        status = "COMPILED" if compiled_dir.exists() else "PLANNED"
        print(f"  Ch.{ch['number']:02d} [{status:8s}] {ch['title']} ({ch['span']})")
        print(f"         Plate: {ch['planned_svg_plate']}")


def cmd_models(settings: Settings) -> None:
    with EmberClient(settings.meta_api_key, settings.meta_base_url, settings.meta_model) as ember:
        print("Meta Model API (/v1/models):")
        for mid in ember.list_models():
            print(f"  - {mid}")
    if settings.subq_api_key:
        with SubQClient(settings.subq_api_key, settings.subq_base_url) as subq:
            print("SubQ API (/v1/models):")
            for mid in subq.list_models():
                print(f"  - {mid}")


def cmd_drop(settings: Settings, item: str, note: str) -> None:
    settings.inbox_dir.mkdir(parents=True, exist_ok=True)
    drop_id = make_short_id("drp", item, utc_now_iso())
    payload = {"drop_id": drop_id, "item": item, "note": note, "dropped_at": utc_now_iso()}
    dest = settings.inbox_dir / f"{drop_id}.json"
    dest.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Queued in founder inbox: {dest}")


def _render_swiss_html_preview(
    blocks: list[SpineBlock],
    atoms: list[Atom],
    svg_markup: str,
    plate_rel_path: str | None,
) -> str:
    atom_lookup = {a.atom_id: a for a in atoms}
    rows_html: list[str] = []
    fn_counter = 1
    footnotes_html: list[str] = []

    for idx, blk in enumerate(blocks, 1):
        fossil_html = ""
        for f in blk.fossils:
            fossil_html += (
                f'<div class="fossil">'
                f'<div class="mono-tag">FOSSIL STRATUM · SUPERSEDED {f.superseded_edition}</div>'
                f'<p class="fossil-old">{f.former_belief}</p>'
                f'<p class="fossil-rupture">{f.rupture_note}</p>'
                f"</div>"
            )

        sent_parts: list[str] = []
        for b in blk.bindings:
            refs: list[str] = []
            for aid in b.atom_ids:
                a = atom_lookup.get(aid)
                if a:
                    refs.append(str(fn_counter))
                    footnotes_html.append(
                        f'<div class="fn-item"><span class="fn-num">{fn_counter}</span> '
                        f'<span class="mono-id">{aid}</span> ({a.locator}) — {a.verbatim_excerpt}</div>'
                    )
                    fn_counter += 1
            sup = f'<sup class="fn-ref">{",".join(refs)}</sup>' if refs else ""
            sent_parts.append(f"{b.sentence}{sup}")

        gloss_html = ""
        for g in blk.glosses:
            gloss_html += (
                f'<aside class="gloss">'
                f'<div class="gloss-head"><span class="gloss-label">{g.label}</span>'
                f'<span class="gloss-orth">ORTH {g.orthogonality_score:.2f}</span></div>'
                f"<h4>{g.headline}</h4>"
                f"<p>{g.body}</p>"
                f'<div class="gloss-cites">{", ".join(g.atom_ids)}</div>'
                f"</aside>"
            )

        prose_joined = _annotate_lexicon_terms(" ".join(sent_parts))
        rows_html.append(
            f'<section class="talmud-row">'
            f'<div class="coord-rail">'
            f'<div class="mono-coord">§ 03.{idx:02d}</div>'
            f'<div class="mono-sub">{blk.block_id}</div>'
            f'<div class="mono-sub">DENSITY {blk.quality_metrics.get("concrete_density", 0):.1f}/5</div>'
            f"</div>"
            f'<div class="spine-col">{fossil_html}<p class="spine-p">{prose_joined}</p></div>'
            f'<div class="chorus-rail">{gloss_html}</div>'
            f"</section>"
        )

    plate_html = (
        f'<figure class="frontispiece"><img src="{plate_rel_path}" alt="Chapter constructivist frontispiece"/>'
        f'<figcaption>FIG 00 — CONSTRUCTIVIST FRONTISPIECE (MUSE-IMAGE-1.0 · SWISS MONOCHROME SPEC)</figcaption></figure>'
        if plate_rel_path
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>The Book of the Machines — Swiss Monograph Specimen</title>
<style>
  :root {{
    --surface: #FAFAFA;
    --ink: #0A0A0B;
    --ink-muted: #52525B;
    --ink-fossil: #71717A;
    --rule: #E4E4E7;
    --signal: #FF3B00;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; background: var(--surface); color: var(--ink);
    font-family: "Newsreader", "Source Serif 4", "Iowan Old Style", Georgia, serif;
    -webkit-font-smoothing: antialiased;
  }}
  .page {{ max-width: 1240px; margin: 0 auto; padding: 56px 40px 96px; }}
  header {{ border-bottom: 1px solid var(--ink); padding-bottom: 28px; margin-bottom: 44px; }}
  .kicker {{
    font-family: "JetBrains Mono", ui-monospace, monospace;
    font-size: 11px; letter-spacing: 0.1em; text-transform: uppercase; color: var(--signal);
  }}
  h1 {{ font-size: 40px; font-weight: 500; letter-spacing: -0.02em; margin: 10px 0 8px; line-height: 1.12; }}
  .sub {{ font-family: "Inter", -apple-system, sans-serif; font-size: 15px; color: var(--ink-muted); margin: 0; }}
  .visual-grid {{ display: grid; grid-template-columns: 1fr 1.6fr; gap: 32px; align-items: start; padding-bottom: 40px; border-bottom: 1px solid var(--rule); margin-bottom: 40px; }}
  .frontispiece {{ margin: 0; }}
  .frontispiece img {{ width: 100%; display: block; border: 1px solid var(--rule); }}
  .frontispiece figcaption {{ font-family: "JetBrains Mono", ui-monospace, monospace; font-size: 10px; color: var(--ink-fossil); margin-top: 8px; letter-spacing: 0.05em; }}
  .svg-plate svg {{ width: 100%; height: auto; display: block; }}
  .talmud-row {{
    display: grid; grid-template-columns: 140px minmax(0, 630px) 1fr;
    gap: 36px; padding: 28px 0; border-bottom: 1px solid var(--rule);
  }}
  .coord-rail {{ font-family: "JetBrains Mono", ui-monospace, monospace; font-size: 11px; color: var(--ink-fossil); padding-top: 6px; }}
  .mono-coord {{ color: var(--ink); font-weight: 600; margin-bottom: 6px; }}
  .mono-sub {{ font-size: 10px; margin-bottom: 4px; }}
  .spine-p {{ font-size: 19px; line-height: 1.68; margin: 0; }}
  .fn-ref {{ font-family: "JetBrains Mono", ui-monospace, monospace; font-size: 10px; color: var(--signal); margin-left: 2px; }}
  .lex-term {{
    position: relative; border-bottom: 1px dotted var(--ink-fossil); cursor: help;
  }}
  .lex-card {{
    display: none; position: absolute; left: 0; bottom: calc(100% + 8px); width: 290px; z-index: 20;
    background: var(--ink); color: var(--surface); padding: 11px 13px;
    font-family: "Inter", -apple-system, sans-serif; font-size: 12px; line-height: 1.48;
    border-top: 2px solid var(--signal);
  }}
  .lex-card strong {{
    display: block; font-family: "JetBrains Mono", ui-monospace, monospace;
    font-size: 10px; letter-spacing: 0.06em; text-transform: uppercase; color: #FAFAFA; margin-bottom: 4px;
  }}
  .lex-term:hover .lex-card, .lex-term:focus .lex-card {{ display: block; }}
  .fossil {{
    border-left: 2px solid var(--ink-fossil); padding: 2px 0 4px 14px; margin-bottom: 18px;
  }}
  .mono-tag {{ font-family: "JetBrains Mono", ui-monospace, monospace; font-size: 10px; letter-spacing: 0.08em; color: var(--ink-fossil); margin-bottom: 4px; }}
  .fossil-old {{ font-size: 14.5px; color: var(--ink-fossil); text-decoration: line-through; margin: 0 0 6px; line-height: 1.5; }}
  .fossil-rupture {{ font-family: "Inter", sans-serif; font-size: 13px; color: var(--ink-muted); margin: 0; line-height: 1.5; }}
  .chorus-rail {{ border-left: 1px solid var(--rule); padding-left: 22px; display: flex; flex-direction: column; gap: 20px; }}
  .gloss {{ font-family: "Inter", -apple-system, sans-serif; }}
  .gloss-head {{ display: flex; justify-content: space-between; font-family: "JetBrains Mono", ui-monospace, monospace; font-size: 10px; letter-spacing: 0.08em; margin-bottom: 4px; }}
  .gloss-label {{ color: var(--signal); font-weight: 600; }}
  .gloss-orth {{ color: var(--ink-fossil); }}
  .gloss h4 {{ font-size: 13.5px; font-weight: 600; margin: 0 0 5px; color: var(--ink); }}
  .gloss p {{ font-size: 13px; line-height: 1.54; color: var(--ink-muted); margin: 0 0 6px; }}
  .gloss-cites {{ font-family: "JetBrains Mono", ui-monospace, monospace; font-size: 10px; color: var(--ink-fossil); }}
  footer {{ margin-top: 44px; padding-top: 20px; }}
  .fn-title {{ font-family: "JetBrains Mono", ui-monospace, monospace; font-size: 11px; letter-spacing: 0.08em; color: var(--ink); margin-bottom: 12px; }}
  .fn-item {{ font-family: "Inter", sans-serif; font-size: 12px; color: var(--ink-muted); margin-bottom: 6px; line-height: 1.5; }}
  .fn-num {{ font-family: "JetBrains Mono", ui-monospace, monospace; color: var(--signal); margin-right: 6px; }}
  .mono-id {{ font-family: "JetBrains Mono", ui-monospace, monospace; font-size: 11px; color: var(--ink); }}
</style>
</head>
<body>
<div class="page">
  <header>
    <div class="kicker">THE BOOK OF THE MACHINES · STRATUM III SPECIMEN · EDITION 2026.12</div>
    <h1>When Reasoning Shed Its Human Scaffolding</h1>
    <p class="sub">Unhobbled 4-pass literary synthesis, sidecar provenance apparatus, and Swiss three-column Talmudic layout.</p>
  </header>
  <div class="visual-grid">
    {plate_html}
    <div class="svg-plate">{svg_markup}</div>
  </div>
  {''.join(rows_html)}
  <footer>
    <div class="fn-title">PRIMARY PROVENANCE APPARATUS</div>
    {''.join(footnotes_html)}
  </footer>
</div>
</body>
</html>
"""


def cmd_demo_chapter(settings: Settings, with_plate: bool = True) -> None:
    assert_disk_headroom(settings.min_free_disk_gb, settings.root_dir)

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
    butler_art = Artifact(
        artifact_id=make_short_id("art", "butler-1863-press"),
        source_id="stratum_0_bedrock",
        title="Darwin Among the Machines (The Press, Christchurch, June 13, 1863) &Simon 1958",
        canonical_url="https://nzetc.victoria.ac.nz/tm/scholarly/tei-ButFir-t1-g1-t1-g1-t4-body.html",
        published_at="1863-06-13",
        media_type="paper",
        content_sha256=hashlib.sha256(b"butler-1863-darwin-among-the-machines").hexdigest(),
        authors=["Samuel Butler"],
    )

    atoms = [
        # Spine Core Atoms
        Atom.create(
            art.artifact_id,
            "claim",
            "arXiv:2501.12948, p. 4, §2.3 & Fig. 1(a)",
            "The average pass@1 score on AIME 2024 shows a significant increase, jumping from an initial 15.6% to 77.9%.",
            "Trained purely via rule-based reinforcement learning (GRPO) on DeepSeek-V3-Base with zero preliminary supervised fine-tuning, DeepSeek-R1-Zero drove AIME 2024 pass@1 accuracy from 15.6% to 77.9% over 10,400 steps while average response length climbed past 12,000 tokens.",
            role_affinity="spine",
        ),
        Atom.create(
            art.artifact_id,
            "metric",
            "arXiv:2501.12948, p. 1 & Jan 27, 2025 Market Close",
            "MIT-licensed DeepSeek-R1 scored 79.8% on AIME 2024 (vs OpenAI o1-1217 at 79.2%) and 97.3% on MATH-500; on January 27, 2025 it hit #1 on the US Apple App Store as NVIDIA lost roughly $589 billion in market value.",
            "Full MIT-licensed DeepSeek-R1 matched closed OpenAI o1-1217 on AIME 2024 (79.8% vs 79.2%) and MATH-500 (97.3% vs 96.4%), reaching #1 on the US App Store on January 27, 2025 while NVIDIA shed ~$589B in a single session.",
            role_affinity="spine",
        ),
        # Partitioned Orthogonal Lens Atoms (so Lenses never echo the Spine!)
        Atom.create(
            art.artifact_id,
            "claim",
            "arXiv:2501.12948, p. 3 & p. 15, §2.1 & §4.2",
            "We set the learning rate to 3e-6, the KL coefficient to 0.001... maximum length of 32,768 tokens before the 8.2k step and 65,536 tokens afterward... neural reward model may suffer from reward hacking in the large-scale reinforcement learning process.",
            "GRPO eliminated the separate critic/value network by normalizing rewards across 16 sampled rollouts per question, expanding context from 32,768 to 65,536 tokens at step 8,200; both neural Process Reward Models and MCTS failed in internal trials due to reward hacking and search explosion.",
            role_affinity="systems_builder",
        ),
        Atom.create(
            butler_art.artifact_id,
            "verbatim_quote",
            "W.S. Jevons, The Coal Question (1865), Ch. VII & Linux 0.01 (1991)",
            "It is wholly a confusion of ideas to suppose that the economical use of fuel is equivalent to a diminished consumption. The very contrary is the truth.",
            "William Stanley Jevons demonstrated in 1865 that Watt's vastly more efficient steam engine multiplied total British coal consumption rather than cutting it—a pattern echoed when open-source recipes expand total compute demand.",
            role_affinity="long_duree_historian",
        ),
        Atom.create(
            art.artifact_id,
            "cultural_signal",
            "arXiv:2501.12948, p. 5, Table 2 & Consumer UX Threads (Jan 25-28, 2025)",
            "Wait, wait. Wait. That's an aha moment I can flag here. Let's reevaluate this step-by-step to identify if the correct sum can be...",
            "Unlike closed chatbots that masked deliberation behind tidy progress spinners, DeepSeek streamed raw `<think>` self-corrections ('Wait, wait. Wait...') directly onto phone screens, turning machine hesitation into a mass intimacy and spectator sport.",
            role_affinity="ethnographer",
        ),
        Atom.create(
            art.artifact_id,
            "claim",
            "arXiv:2501.12948, p. 2 & p. 7, §2.3.1",
            "DeepSeek-R1-Zero encounters challenges such as poor readability, and language mixing, occasionally combining English and Chinese within a single chain-of-thought response. Furthermore, the rule-based RL training stage of DeepSeek-R1-Zero is narrowly focused on reasoning tasks.",
            "Pure zero-SFT RL produced unreadable bilingual Chinese-English traces and weak open-domain writing, forcing the production DeepSeek-R1 pipeline to reintroduce thousands of curated cold-start SFT chains, two SFT rejection-sampling stages, and preference RL.",
            role_affinity="adversarial_auditor",
        ),
    ]

    with LedgerStore(settings.state_db) as store:
        store.upsert_artifact(art)
        store.upsert_artifact(butler_art)
        store.upsert_atoms(atoms)

    subq = SubQClient(settings.subq_api_key, settings.subq_base_url) if settings.subq_api_key else None
    out_dir = settings.root_dir / "web" / "specimen"
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        with EmberClient(settings.meta_api_key, settings.meta_base_url, settings.meta_model) as ember:
            engine = EditorialEngine(ember=ember, subq=subq)
            blocks = engine.compile_section(
                section_slug="stratum3-verifiable-rl",
                section_brief="Document the January 2025 DeepSeek-R1-Zero and R1 rupture: how deterministic verifiable RL pushed AIME accuracy from 15.6% to 77.9% without prior SFT, and how an MIT-licensed release triggered a $589B single-day market repricing.",
                atoms=atoms,
                prior_consensus={
                    "edition": "2024.11",
                    "belief": "Throughout 2024, consensus inside frontier labs held that multi-step reasoning required proprietary human-labeled process reward models, tree search, and closed hundred-million-dollar clusters.",
                },
            )

            plate_path = out_dir / "frontispiece_rl.png"
            if with_plate:
                ember.generate_swiss_frontispiece(
                    "An austere geometric bifurcation: a rigid grid of parallel black hairlines fractures at step 8,200 into a single ascending vermilion trajectory across vast open white space",
                    plate_path,
                    dark_ground=False,
                )
            plate_rel: str | None = "frontispiece_rl.png" if plate_path.exists() else None

        svg_markup = render_r1_dual_monograph_svg(out_path=out_dir / "fig_03_1_trajectory.svg")

        (out_dir / "section_ast.json").write_text(
            json.dumps([b.to_dict() for b in blocks], indent=2), encoding="utf-8"
        )
        html = _render_swiss_html_preview(blocks, atoms, svg_markup, plate_rel)
        html_path = out_dir / "index.html"
        html_path.write_text(html, encoding="utf-8")
        print(f"Compiled Swiss specimen page : {html_path}")
        print(f"Compiled structured AST      : {out_dir / 'section_ast.json'}")
        for b in blocks:
            print(f"\n--- {b.block_id} (metrics={b.quality_metrics}, citations={b.all_atom_ids}) ---")
            print(b.prose)
            for g in b.glosses:
                print(f"  [{g.label} | orth={g.orthogonality_score}] {g.headline}: {g.body}")
    finally:
        if subq is not None:
            subq.close()


def _load_web_builder(settings: Settings):
    root_str = str(settings.root_dir)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)
    from web.compiler import build_web_monograph

    return build_web_monograph


def cmd_build_outputs(
    settings: Settings,
    *,
    web_out_dir: Path | None = None,
    epub_out: Path | None = None,
    radio_out_dir: Path | None = None,
    render_audio: bool = True,
    chapter_numbers: set[int] | None = None,
) -> dict[str, object]:
    dist_dir = settings.root_dir / "dist"
    dist_dir.mkdir(parents=True, exist_ok=True)
    target_epub = epub_out or (dist_dir / "book-of-the-machines.epub")
    readers_epub = dist_dir / "book-of-the-machines-readers.epub"
    target_radio = radio_out_dir or (dist_dir / "radio")
    target_web = web_out_dir or (settings.root_dir / "web" / "dist")

    epub_res = build_epub(settings.corpus_dir, target_epub, cut="talmudic")
    epub_val = validate_epub(target_epub)
    if not epub_val.get("valid", epub_val.get("ok", False)):
        raise RuntimeError(f"EPUB validation failed: {epub_val}")
    build_epub(settings.corpus_dir, readers_epub, cut="readers")

    mimo = (
        MimoClient(
            settings.mimo_api_key,
            settings.mimo_base_url,
            settings.mimo_tts_model,
            settings.mimo_tts_voicedesign_model,
            settings.mimo_chat_model,
        )
        if (render_audio and settings.mimo_api_key)
        else None
    )
    try:
        radio_res = build_documentary_radio(
            settings.corpus_dir,
            target_radio,
            render_audio=render_audio,
            mimo_client=mimo,
            chapter_numbers=chapter_numbers,
        )
    finally:
        if mimo is not None:
            mimo.close()
    build_web_monograph = _load_web_builder(settings)
    web_res = build_web_monograph(
        corpus_dir=settings.corpus_dir,
        out_dir=target_web,
        root_dir=settings.root_dir,
    )
    return {
        "epub": epub_res,
        "epub_validation": epub_val,
        "radio": radio_res,
        "web": web_res,
    }


def main() -> None:
    parser = argparse.ArgumentParser(prog="machines", description="The Book of the Machines CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="Show workspace, disk guardrail, provider keys, and SQLite ledger counts")
    sub.add_parser("syllabus", help="Show the 14-chapter Strata 0-III syllabus and compilation status")
    sub.add_parser("models", help="List live accessible models on Meta Model API (and SubQ if configured)")
    p_drop = sub.add_parser("drop", help="Drop a URL, paper, tweet, or note into the founder taste inbox")
    p_drop.add_argument("item", help="URL or short title")
    p_drop.add_argument("--note", default="", help="Why it matters")
    p_demo = sub.add_parser("demo-chapter", help="Compile a full 4-pass Swiss Talmudic specimen section")
    p_demo.add_argument("--no-plate", action="store_true", help="Skip Muse Image frontispiece call")

    p_forage = sub.add_parser("forage", help="Poll cursor-tracked primary sources + founder inbox and mine Atoms")
    p_forage.add_argument("--source", action="append", dest="sources", help="Filter specific source_id(s)")
    p_forage.add_argument("--max-items", type=int, default=5, help="Max items per source")
    p_forage.add_argument("--workers", type=int, default=6, help="Parallel worker threads for bulk/archive mining")
    p_forage.add_argument("--download-media", action="store_true", help="Download PDFs / 10-min podcast WAVs")

    p_synth = sub.add_parser("synthesize", help="Cluster unassigned Atoms into Spores/Chapters and build outputs")
    p_synth.add_argument("--chapter", type=int, default=None, help="Target syllabus chapter number")
    p_synth.add_argument("--max-atoms", type=int, default=24, help="Max unassigned atoms per tick")
    p_synth.add_argument("--with-frontispiece", action="store_true", help="Generate Muse Image chapter frontispiece")
    p_synth.add_argument("--no-build", action="store_true", help="Skip Web/ePub/Radio export step")

    p_molt = sub.add_parser("molt", help="Run Whole-Codex SubQ Savant 1.4 synthesis, prophecy evaluation, and fossil linking")
    p_molt.add_argument("--dry-run", action="store_true", help="Write codex_synthesis.json without modifying chapter ASTs")
    p_molt.add_argument("--no-reindex", action="store_true", help="Skip SQLite reindex after molt")

    sub.add_parser("index", help="Deterministically rebuild state/ledger.db from Git-tracked corpus/")

    p_comp = sub.add_parser("compile-chapter", help="Compile a syllabus chapter (1..14) into corpus/strata/")
    p_comp.add_argument("chapter_number", type=int, help="Syllabus chapter number (1..14)")
    p_comp.add_argument("--sections", type=int, default=2, help="Number of narrative sections (2 or 3)")
    p_comp.add_argument("--no-frontispiece", action="store_true", help="Skip Muse Image frontispiece generation")

    p_web = sub.add_parser("build-web", help="Compile static 3-column Swiss Talmudic Web Monograph")
    p_web.add_argument("--out-dir", type=Path, default=None, help="Output directory (default: web/dist)")

    p_epub = sub.add_parser("export-epub", help="Export nightly EPUB 3.0 monograph")
    p_epub.add_argument("--out", type=Path, default=None, help="Output .epub path (default: dist/book-of-the-machines.epub)")
    p_epub.add_argument("--cut", choices=["talmudic", "readers"], default="talmudic", help="Edition cut")

    p_radio = sub.add_parser("export-radio", help="Export Documentary Radio Podcast RSS feed, cue sheets, and MP3s")
    p_radio.add_argument("--out-dir", type=Path, default=None, help="Output directory (default: dist/radio)")
    p_radio.add_argument("--base-url", default="https://machines.press/radio", help="Public base URL for RSS enclosures")
    p_radio.add_argument("--no-audio", action="store_true", help="Skip MP3 audio synthesis")
    p_radio.add_argument("--chapter", type=int, action="append", dest="chapters", help="Render audio only for specific chapter number(s)")

    p_all = sub.add_parser("build-all", help="Index corpus/ into SQLite and compile ePub, Radio RSS, and Swiss Web Monograph")
    p_all.add_argument("--no-audio", action="store_true", help="Skip MP3 audio synthesis")

    args = parser.parse_args()
    settings = Settings.load()
    if args.cmd == "status":
        cmd_status(settings)
    elif args.cmd == "syllabus":
        cmd_syllabus(settings)
    elif args.cmd == "models":
        cmd_models(settings)
    elif args.cmd == "drop":
        cmd_drop(settings, args.item, args.note)
    elif args.cmd == "demo-chapter":
        cmd_demo_chapter(settings, with_plate=not args.no_plate)
    elif args.cmd == "forage":
        res = run_forage(
            settings,
            source_ids=args.sources,
            max_items_per_source=args.max_items,
            download_media=args.download_media,
            max_workers=args.workers,
        )
        print(json.dumps(res, indent=2))
    elif args.cmd == "synthesize":
        res = run_synthesize(
            settings,
            chapter_number=args.chapter,
            max_atoms=args.max_atoms,
            with_frontispiece=args.with_frontispiece,
        )
        if not args.no_build and discover_chapter_dirs(settings.corpus_dir):
            res["outputs"] = cmd_build_outputs(settings)
        print(json.dumps(res, indent=2, default=str))
    elif args.cmd == "molt":
        res = run_molt(
            settings,
            apply_to_chapters=not args.dry_run,
            reindex=not args.no_reindex,
        )
        print(json.dumps(res, indent=2, default=str))
    elif args.cmd == "index":
        res = index_corpus_to_sqlite(settings)
        print(json.dumps(res, indent=2))
    elif args.cmd == "compile-chapter":
        subq = SubQClient(settings.subq_api_key, settings.subq_base_url) if settings.subq_api_key else None
        try:
            with EmberClient(settings.meta_api_key, settings.meta_base_url, settings.meta_model) as ember:
                compiler = ChapterCompiler(ember=ember, subq=subq)
                ch_dir, ast = compiler.compile_syllabus_chapter(
                    args.chapter_number,
                    corpus_dir=settings.corpus_dir,
                    section_count=args.sections,
                    with_frontispiece=not args.no_frontispiece,
                )
                print(f"Compiled Ch.{ast.chapter_number:02d} ({ast.title}) -> {ch_dir}")
        finally:
            if subq is not None:
                subq.close()
    elif args.cmd == "build-web":
        build_web_monograph = _load_web_builder(settings)
        out_dir = args.out_dir or (settings.root_dir / "web" / "dist")
        res = build_web_monograph(corpus_dir=settings.corpus_dir, out_dir=out_dir, root_dir=settings.root_dir)
        print(json.dumps(res, indent=2, default=str))
    elif args.cmd == "export-epub":
        out_path = args.out or (settings.root_dir / "dist" / f"book-of-the-machines-{args.cut}.epub" if args.cut != "talmudic" else settings.root_dir / "dist" / "book-of-the-machines.epub")
        res = build_epub(settings.corpus_dir, out_path, cut=args.cut)
        val = validate_epub(out_path)
        print(json.dumps({"export": res, "validation": val}, indent=2, default=str))
        if not val.get("valid", val.get("ok", False)):
            raise SystemExit(1)
    elif args.cmd == "export-radio":
        out_dir = args.out_dir or (settings.root_dir / "dist" / "radio")
        mimo = (
            MimoClient(
                settings.mimo_api_key,
                settings.mimo_base_url,
                settings.mimo_tts_model,
                settings.mimo_tts_voicedesign_model,
                settings.mimo_chat_model,
            )
            if (not args.no_audio and settings.mimo_api_key)
            else None
        )
        try:
            res = build_documentary_radio(
                settings.corpus_dir,
                out_dir,
                base_url=args.base_url,
                render_audio=not args.no_audio,
                mimo_client=mimo,
                chapter_numbers=set(args.chapters) if args.chapters else None,
            )
        finally:
            if mimo is not None:
                mimo.close()
        print(json.dumps(res, indent=2, default=str))
    elif args.cmd == "build-all":
        idx_res = index_corpus_to_sqlite(settings)
        out_res = cmd_build_outputs(settings, render_audio=not args.no_audio)
        print(json.dumps({"index": idx_res, "outputs": out_res}, indent=2, default=str))


if __name__ == "__main__":
    main()
