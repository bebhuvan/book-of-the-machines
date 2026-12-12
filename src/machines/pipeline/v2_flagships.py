"""Runner to synthesize the flagship v2 Living Stratigraphy bundles into `content/`."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
from typing import Any

from machines.clients.ember import EmberClient
from machines.clients.mimo import MimoClient
from machines.clients.subq import SubQClient
from machines.config import Settings, assert_disk_headroom
from machines.pipeline.v2_compiler import (
    _select_relevant_atoms,
    compile_core_sample,
    compile_fracture_entry,
    compile_person_profile,
    compile_technical_primer,
)
from machines.schema import Artifact, Atom, discover_chapter_dirs, load_chapter_bundle
from machines.svg import (
    render_attention_transformer_svg,
    render_divergence_svg,
    render_verifiable_rl_grpo_svg,
)
from machines.vault import load_vault


def load_all_verified_evidence(settings: Settings) -> tuple[dict[str, Artifact], list[Atom]]:
    """Load deduplicated primary Artifacts and Atoms from `vault/` and compiled `corpus/strata/`."""
    art_map: dict[str, Artifact] = {}
    atom_map: dict[str, Atom] = {}

    v_arts, v_atoms = load_vault(settings.root_dir / "vault")
    for art in v_arts:
        art_map[art.artifact_id] = art
    for atm in v_atoms:
        atom_map[atm.atom_id] = atm

    for ch_dir in discover_chapter_dirs(settings.corpus_dir):
        _, c_atoms, c_arts = load_chapter_bundle(ch_dir)
        for art in c_arts:
            art_map.setdefault(art.artifact_id, art)
        for atm in c_atoms:
            atom_map.setdefault(atm.atom_id, atm)

    return art_map, list(atom_map.values())


def _disjoint_slice(
    terms: list[str],
    all_atoms: list[Atom],
    art_map: dict[str, Artifact],
    used_ids: set[str],
    *,
    limit: int = 9,
) -> list[Atom]:
    pool = [a for a in all_atoms if a.atom_id not in used_ids]
    picked = _select_relevant_atoms(terms, pool, art_map, limit=limit)
    for a in picked:
        used_ids.add(a.atom_id)
    return picked


def build_flagship_v2_bundles(
    settings: Settings,
    *,
    only_slugs: set[str] | None = None,
    editor_model: str = "ember",
) -> dict[str, Any]:
    assert_disk_headroom(settings.min_free_disk_gb, settings.root_dir)
    art_map, all_atoms = load_all_verified_evidence(settings)
    content_dir = settings.root_dir / "content"
    created: list[str] = []

    def _want(slug: str) -> bool:
        return only_slugs is None or slug in only_slugs

    with ExitStack() as stack:
        ember = stack.enter_context(
            EmberClient(settings.meta_api_key, settings.meta_base_url, settings.meta_model)
        )
        subq = (
            stack.enter_context(
                SubQClient(
                    settings.subq_api_key,
                    settings.subq_base_url,
                    settings.subq_snap_model,
                    settings.subq_savant_model,
                )
            )
            if settings.subq_api_key
            else None
        )
        mimo = (
            stack.enter_context(
                MimoClient(
                    settings.mimo_api_key,
                    settings.mimo_base_url,
                    settings.mimo_tts_model,
                    settings.mimo_tts_voicedesign_model,
                    settings.mimo_chat_model,
                )
            )
            if settings.mimo_api_key
            else None
        )

        # 1. Flagship Core Sample: The Great Divergence (disjoint per-section slices + 4 opening modes)
        if _want("the-great-divergence"):
            used_div: set[str] = set()
            sec1_atoms = _disjoint_slice(
                ["superhistory", "artificial time", "contraptions", "pew", "global attitudes", "adoption", "w32966", "mass-market"],
                all_atoms,
                art_map,
                used_div,
                limit=8,
            )
            sec2_atoms = _disjoint_slice(
                ["world bank", "developing", "low-income", "rest of world", "india", "kenya", "ghana", "rwanda", "5,179", "novice"],
                all_atoms,
                art_map,
                used_div,
                limit=9,
            )
            sec3_atoms = _disjoint_slice(
                ["radiology", "hinton", "conway", "ooze", "annual business survey", "11.4%", "labor share", "superstar", "displacement", "strike"],
                all_atoms,
                art_map,
                used_div,
                limit=9,
            )
            sec4_atoms = _disjoint_slice(
                ["deepseek", "qwen", "open weight", "mit license", "dhs", "chinai", "col group", "facade", "gaokao", "misperception"],
                all_atoms,
                art_map,
                used_div,
                limit=9,
            )
            div_atoms_all = sec1_atoms + sec2_atoms + sec3_atoms + sec4_atoms

            cs_dir = compile_core_sample(
                out_dir=content_dir / "core-samples" / "the-great-divergence",
                slug="the-great-divergence",
                title="The Great Divergence: One Shock, Two Incompatible Horizons",
                subtitle="Why the same falling cost of machine intelligence looks like an opportunity ladder in emerging markets and an institutional fracture in the West.",
                frame_thesis=(
                    "Artificial intelligence is not arriving as one uniform wave; viewed through Venkatesh Rao's 'Artificial Time' "
                    "and global empirical receipts, identical model weights and falling inference prices produce asymmetric social reactions—scarcity "
                    "compression and mobile leapfrogging where expertise was scarce, versus status anxiety, litigation, and sluggish firm reorganization "
                    "where legacy credentials and high-wage institutions dominate."
                ),
                section_plans=[
                    {
                        "title": "I. Artificial Time Hits the World Unevenly",
                        "opening_mode": "question",
                        "brief": "Frame the central empirical question using Venkatesh Rao's Artificial Time / Superhistory lens alongside global public-opinion concerns and early adoption speed.",
                        "atoms": sec1_atoms,
                    },
                    {
                        "title": "II. The Ladder in the Global South",
                        "opening_mode": "reported_detail",
                        "brief": "Examine World Bank emerging-market studies, India diaspora circulation, and how AI compresses tacit expertise for novices where human specialists are scarce.",
                        "atoms": sec2_atoms,
                    },
                    {
                        "title": "III. Institutional Friction and the Incumbent Cliff",
                        "opening_mode": "quote",
                        "brief": "Explore anticipatory career shocks (diagnostic radiology applicants), firm-level productivity dispersion, labor share pressure, and Conway's Mush inside legacy hierarchies.",
                        "atoms": sec3_atoms,
                    },
                    {
                        "title": "IV. Open Weights and the Compression of Geography",
                        "opening_mode": "plain_claim",
                        "brief": "Analyze how MIT-licensed weights, DHS/sovereign provenance disputes, US-China misperception spirals, and physical deployment gaps reshape the map.",
                        "atoms": sec4_atoms,
                    },
                ],
                inspirations=[
                    {
                        "thinker": "Venkatesh Rao",
                        "work": "Superhistory, Not Superintelligence (Contraptions)",
                        "url": "https://contraptions.venkateshrao.com/",
                        "note": "Framing modern AI as compressed 'Artificial Time' rather than sci-fi superintelligence.",
                    },
                    {
                        "thinker": "Rich Sutton",
                        "work": "The Bitter Lesson (2019)",
                        "url": "http://www.incompleteideas.net/IncIdeas/BitterLesson.html",
                        "note": "General scalable compute/search overtaking domain-bound human scaffolding.",
                    },
                ],
                atoms=div_atoms_all,
                art_map=art_map,
                ember=ember,
                subq=subq,
                mimo=mimo,
                svg_filename="fig_divergence.svg",
                svg_markup=render_divergence_svg(),
                editor_model=editor_model,
            )
            created.append(str(cs_dir))

        # 2. Under-Documented Researcher Profiles (strictly primary-grounded + explicit UNKNOWN)
        if _want("liang-wenfeng"):
            lw_atoms = _select_relevant_atoms(
                ["liang wenfeng", "deepseek", "high-flyer", "grpo", "r1", "v3", "hangzhou", "chinai"],
                all_atoms,
                art_map,
                limit=18,
            )
            created.append(
                str(
                    compile_person_profile(
                        out_dir=content_dir / "people" / "liang-wenfeng",
                        slug="liang-wenfeng",
                        name="Liang Wenfeng",
                        native_name="梁文锋",
                        region="Hangzhou, China",
                        affiliation_history=["High-Flyer Quant", "DeepSeek"],
                        atoms=lw_atoms,
                        art_map=art_map,
                        ember=ember,
                        subq=subq,
                    )
                )
            )

        if _want("yang-zhilin"):
            yz_atoms = _select_relevant_atoms(
                ["yang zhilin", "moonshot", "kimi", "chinai", "chinatalk", "qwen", "chinese", "long context"],
                all_atoms,
                art_map,
                limit=18,
            )
            created.append(
                str(
                    compile_person_profile(
                        out_dir=content_dir / "people" / "yang-zhilin",
                        slug="yang-zhilin",
                        name="Yang Zhilin",
                        native_name="杨植麟",
                        region="Beijing, China",
                        affiliation_history=["Tsinghua University", "CMU", "Recurrent AI", "Moonshot AI (Kimi)"],
                        atoms=yz_atoms,
                        art_map=art_map,
                        ember=ember,
                        subq=subq,
                    )
                )
            )

        # 3. Accessible Technical Primers (simple, never dumbed down + Swiss SVGs)
        if _want("attention-and-transformers"):
            attn_atoms = _select_relevant_atoms(
                ["attention", "transformer", "vaswani", "recurrence", "bleu", "1706.03762", "q", "k", "v", "head"],
                all_atoms,
                art_map,
                limit=16,
            )
            created.append(
                str(
                    compile_technical_primer(
                        out_dir=content_dir / "primers" / "attention-and-transformers",
                        slug="attention-and-transformers",
                        term="Attention & The Transformer Architecture",
                        category="architecture",
                        brief="Explain why self-attention replaced sequential RNNs/LSTMs in 2017, what Queries/Keys/Values physically compute, and what quadratic context cost still breaks.",
                        atoms=attn_atoms,
                        art_map=art_map,
                        ember=ember,
                        svg_filename="attention-and-transformers.svg",
                        svg_markup=render_attention_transformer_svg(),
                    )
                )
            )

        if _want("verifiable-rl-and-grpo"):
            grpo_atoms = _select_relevant_atoms(
                ["grpo", "deepseek-r1", "prm800k", "critic", "verifiable", "aime", "reward hacking", "2501.12948", "rl"],
                all_atoms,
                art_map,
                limit=16,
            )
            created.append(
                str(
                    compile_technical_primer(
                        out_dir=content_dir / "primers" / "verifiable-rl-and-grpo",
                        slug="verifiable-rl-and-grpo",
                        term="Verifiable Reinforcement Learning & GRPO",
                        category="training",
                        brief="Explain how Group Relative Policy Optimization deleted PPO's value critic network, why deterministic verifiers outlasted human step labels, and where reward hacking remains.",
                        atoms=grpo_atoms,
                        art_map=art_map,
                        ember=ember,
                        svg_filename="verifiable-rl-and-grpo.svg",
                        svg_markup=render_verifiable_rl_grpo_svg(),
                    )
                )
            )

        # 4. Three Live Fracture Ledger Entries
        if _want("global-south-ladder-vs-western-cliff"):
            f1_a = _select_relevant_atoms(["pew", "anxiety", "concern", "strike", "copyright", "slop", "lawsuit"], all_atoms, art_map, limit=6)
            f1_b = _select_relevant_atoms(["world bank", "rest of world", "emerging", "developing", "leapfrog", "adoption"], all_atoms, art_map, limit=6)
            created.append(
                str(
                    compile_fracture_entry(
                        out_dir=content_dir / "fractures" / "global-south-ladder-vs-western-cliff",
                        slug="global-south-ladder-vs-western-cliff",
                        title="Global South Opportunity Ladder vs. Western Displacement Dread",
                        thesis_a_label="Western Institutional Anxiety & Displacement",
                        thesis_b_label="Emerging-Market Access & Scarcity Compression",
                        what_would_settle_it="Multi-year household income, wage-dispersion, and cross-country public opinion panels across 2027–2029.",
                        atoms_a=f1_a,
                        atoms_b=f1_b,
                        art_map=art_map,
                        ember=ember,
                    )
                )
            )

        if _want("hyperscaler-capex-vs-macro-productivity"):
            f2_a = _select_relevant_atoms(["capex", "gigawatt", "cluster", "nuclear", "semianalysis", "nvidia", "data center"], all_atoms, art_map, limit=6)
            f2_b = _select_relevant_atoms(["nber", "productivity", "gdp", "solow", "conway", "organization", "90%"], all_atoms, art_map, limit=6)
            created.append(
                str(
                    compile_fracture_entry(
                        out_dir=content_dir / "fractures" / "hyperscaler-capex-vs-macro-productivity",
                        slug="hyperscaler-capex-vs-macro-productivity",
                        title="Gigawatt Hyperscaler Capex vs. Modest Macro-GDP Productivity Signal",
                        thesis_a_label="Jevons Inference Demand Absorbs Every Gigawatt",
                        thesis_b_label="Organizational Bottlenecks & Overbuild Bubble",
                        what_would_settle_it="Audited cloud AI revenue margins vs. depreciated GPU lifespans and economy-wide TFP growth through 2028.",
                        atoms_a=f2_a,
                        atoms_b=f2_b,
                        art_map=art_map,
                        ember=ember,
                    )
                )
            )

        if _want("open-weight-diffusion-vs-sovereign-chokepoints"):
            f3_a = _select_relevant_atoms(["open weight", "open-weight", "deepseek", "qwen", "llama", "mit-licensed", "huggingface"], all_atoms, art_map, limit=6)
            f3_b = _select_relevant_atoms(["bis", "export control", "asml", "cowos", "chokepoint", "federal register", "eccn"], all_atoms, art_map, limit=6)
            created.append(
                str(
                    compile_fracture_entry(
                        out_dir=content_dir / "fractures" / "open-weight-diffusion-vs-sovereign-chokepoints",
                        slug="open-weight-diffusion-vs-sovereign-chokepoints",
                        title="Frictionless Open-Weight Diffusion vs. Physical Silicon Chokepoints",
                        thesis_a_label="Algorithmic Efficiency Neutralizes Hardware Moats",
                        thesis_b_label="Physical Fabrication & Export Controls Govern Frontier Scale",
                        what_would_settle_it="Measured frontier parity gap between export-constrained open weights and unrestricted GW clusters in 2027–2028.",
                        atoms_a=f3_a,
                        atoms_b=f3_b,
                        art_map=art_map,
                        ember=ember,
                    )
                )
            )

    return {
        "total_artifacts_indexed": len(art_map),
        "total_atoms_indexed": len(all_atoms),
        "bundles_created": created,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", action="append", dest="only_slugs", help="Only build specific bundle slug(s)")
    parser.add_argument("--editor", choices=["ember", "savant"], default="ember", help="Model for Pass 2.5 Dev Editor")
    args = parser.parse_args()
    res = build_flagship_v2_bundles(
        Settings.load(),
        only_slugs=set(args.only_slugs) if args.only_slugs else None,
        editor_model=args.editor,
    )
    print(json.dumps(res, indent=2))
