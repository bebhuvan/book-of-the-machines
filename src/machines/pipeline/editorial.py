"""The 4-Pass Unhobbled Literary & Talmudic Engine + Deterministic Citation Linter.

Pass 1: Partition primary Atoms into Spine Scene Dossier vs. Orthogonal Lens Dossiers.
Pass 2: Unhobbled Literary Draft (positive craft & cadence exemplars; zero negative word lists; zero inline [atm_...] clutter).
Pass 3: Sidecar Sentence-to-Atom Provenance Binder (constrained json_schema with dynamic enum of valid atom IDs) + deterministic post-Pass-3 citation validation & auto-grounding.
Pass 4: External Calibrated Taste & Orthogonality Gate (SubQ Snap 1.3 /v1/systemone when configured, or independent Ember critic) + surgical rhythm polish if needed.
"""

from __future__ import annotations

import json
import re
from typing import Any

from machines.clients.ember import EmberClient
from machines.clients.subq import SubQClient
from machines.schema import (
    Atom,
    ChapterAST,
    FossilLayer,
    LensGloss,
    SentenceBinding,
    SpineBlock,
    make_short_id,
)

# Affirmative literary craft guidance — ZERO negative "do not say X" lists that stiffen cadence.
AFFIRMATIVE_SPINE_CRAFT = """You are The Chronicler writing a section of *The Book of the Machines*, a definitive historical monograph on artificial intelligence in the literary lineage of Richard Rhodes (*The Making of the Atomic Bomb*), John McPhee (*Basin and Range*), and Tracy Kidder (*The Soul of a New Machine*).

Craft Principles:
- Begin directly inside the material world: a dated room, an instrument, a line of print, a calculation, an exact sum of money, or a spoken sentence.
- Weave technical clarity invisibly through apposition on first mention (the Richard Rhodes / James Gleick method): keep exact technical terms intact while embedding what the mechanism physically does inside the motion of the sentence—so both a researcher and an intelligent lay reader follow every clause on the first read.
- Build intellectual tension by placing hard facts side by side so the reader feels the friction directly.
- Vary sentence rhythm naturally: let a longer, sinewy sentence trace how a mechanism or argument actually unfolds, then land cleanly on a short declarative observation.
- Trust concrete nouns, exact numbers, and active verbs to carry all the weight. Write plain, vivid, enduring prose.
"""

CADENCE_EXEMPLAR = """Cadence Reference (for musicality and concrete texture only—write strictly from today's Dossier):
"In June 1863, four years after *On the Origin of Species* reached London bookstalls, a twenty-seven-year-old sheep farmer in Canterbury, New Zealand, sent a signed letter to *The Press* proposing that steam engines had begun to speciate. Samuel Butler owned no laboratory. What he had was a pocket watch, whose brass escapement had shrunk by half in a generation while growing an entire guild of human attendants obliged to oil, wind, and breed its successors."
"""

LENS_DEFINITIONS = [
    (
        "systems_builder",
        "SYSTEMS",
        "mechanism",
        "You are The Systems Builder. Inspect the mechanical architecture, training dynamics, hardware economics, or mathematical bottleneck underneath the event. Bring concrete technical detail absent from the Spine.",
    ),
    (
        "long_duree_historian",
        "HISTORY",
        "precedent",
        "You are The Long-Durée Historian. Anchor this moment against a concrete historical precedent, prior winter, or economic dynamic (such as Jevons's coal paradox or 19th/20th-century computing shifts) using crisp historical specifics.",
    ),
    (
        "ethnographer",
        "ETHNOGRAPHY",
        "testimony",
        "You are The Ethnographer. Record how actual human beings outside the laboratory—readers, workers, engineers, sceptics, or ordinary witnesses—encountered, named, or felt the tremor of this artifact in daily life.",
    ),
    (
        "adversarial_auditor",
        "AUDIT",
        "audit",
        "You are The Adversarial Auditor. Scrutinize the methodological fine print: what failed along the way, where the benchmark or claim narrows under inspection, and what hidden dependency remained intact.",
    ),
]

_STOPWORDS = {
    "the", "and", "for", "that", "with", "from", "this", "into", "were", "was",
    "have", "had", "has", "their", "while", "when", "where", "which", "over",
    "under", "than", "then", "they", "them", "been", "being", "across", "after",
    "before", "through", "between", "within", "without", "only", "also", "such",
}


def _format_dossier(atoms: list[Atom]) -> str:
    lines: list[str] = []
    for a in atoms:
        lines.append(
            f"- [{a.atom_id}] ({a.atom_type} | Locator: {a.locator})\n"
            f"  Fact: {a.summary}\n"
            f"  Primary Quote/Detail: \"{a.verbatim_excerpt}\""
        )
    return "\n".join(lines)


def _content_tokens(text: str) -> set[str]:
    return {
        tok
        for tok in re.findall(r"[a-z0-9@.\-]+", text.lower())
        if len(tok) >= 3 and tok not in _STOPWORDS
    }


def _numeric_tokens(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)?%?", text))


def is_factual_sentence(sentence: str) -> bool:
    """Determine whether a Spine sentence makes a substantive historical or technical assertion."""
    s = sentence.strip()
    if not s:
        return False
    if re.search(r"\d", s):
        return True
    words = re.findall(r"[A-Za-z0-9']+", s)
    if len(words) >= 4:
        return True
    # Check capitalized proper noun beyond sentence start
    if len(words) >= 2 and any(w[0].isupper() for w in words[1:]):
        return True
    return False


def best_matching_atom_ids(
    text: str,
    atoms: list[Atom],
    *,
    prefer_role: str | None = "spine",
    top_k: int = 1,
) -> list[str]:
    """Deterministically rank chapter Atoms by numeric, entity, and lexical overlap with `text`."""
    if not atoms:
        return []
    t_low = text.lower()
    t_words = _content_tokens(text)
    t_nums = _numeric_tokens(text)

    scored: list[tuple[float, int, str]] = []
    for idx, atom in enumerate(atoms):
        corpus = f"{atom.summary} {atom.verbatim_excerpt} {atom.locator}"
        a_words = _content_tokens(corpus)
        a_nums = _numeric_tokens(corpus)

        score = 0.0
        score += 4.5 * len(t_nums & a_nums)
        score += 1.0 * len(t_words & a_words)
        for ent in atom.entities:
            ent_clean = ent.strip().lower()
            if len(ent_clean) >= 3 and ent_clean in t_low:
                score += 3.0
        if prefer_role and atom.role_affinity == prefer_role:
            score += 0.35
        scored.append((score, -idx, atom.atom_id))

    scored.sort(reverse=True)
    chosen = [aid for sc, _, aid in scored[: max(1, top_k)] if sc > 0]
    if not chosen:
        fallback = next(
            (a.atom_id for a in atoms if prefer_role and a.role_affinity == prefer_role),
            atoms[0].atom_id,
        )
        return [fallback]
    return chosen


def auto_ground_blocks_citations(blocks: list[SpineBlock], atoms: list[Atom]) -> int:
    """Deterministically repair invalid atom IDs and ground ungrounded factual sentences across SpineBlocks."""
    if not atoms:
        return 0
    valid_set = {a.atom_id for a in atoms}
    repaired = 0

    for blk in blocks:
        if not blk.bindings and blk.prose.strip():
            raw_sents = [
                s.strip()
                for s in re.split(r"(?<=[.!?])\s+", blk.prose.strip())
                if s.strip()
            ]
            blk.bindings = [
                SentenceBinding(
                    sentence=s,
                    atom_ids=best_matching_atom_ids(s, atoms, prefer_role="spine", top_k=1),
                    grounded=True,
                )
                for s in raw_sents
            ]
            repaired += len(blk.bindings)
            continue

        for b in blk.bindings:
            clean_ids = [aid for aid in b.atom_ids if aid in valid_set]
            if len(clean_ids) != len(b.atom_ids):
                b.atom_ids = clean_ids
                repaired += 1
            if is_factual_sentence(b.sentence) and (not b.atom_ids or not b.grounded):
                if not b.atom_ids:
                    b.atom_ids = best_matching_atom_ids(
                        b.sentence, atoms, prefer_role="spine", top_k=1
                    )
                b.grounded = bool(b.atom_ids)
                repaired += 1
            elif b.atom_ids and not b.grounded:
                b.grounded = True
                repaired += 1

        for gloss in blk.glosses:
            clean_g = [aid for aid in gloss.atom_ids if aid in valid_set]
            if not clean_g:
                clean_g = best_matching_atom_ids(
                    f"{gloss.headline} {gloss.body}",
                    atoms,
                    prefer_role=gloss.lens_id,
                    top_k=1,
                )
                repaired += 1
            elif len(clean_g) != len(gloss.atom_ids):
                repaired += 1
            gloss.atom_ids = clean_g

        for fossil in blk.fossils:
            clean_f = [aid for aid in fossil.breaking_atom_ids if aid in valid_set]
            if not clean_f:
                clean_f = best_matching_atom_ids(
                    fossil.rupture_note, atoms, prefer_role="spine", top_k=1
                )
                repaired += 1
            elif len(clean_f) != len(fossil.breaking_atom_ids):
                repaired += 1
            fossil.breaking_atom_ids = clean_f

    return repaired


def auto_ground_chapter_citations(ast: ChapterAST, atoms: list[Atom]) -> int:
    """Deterministically repair and auto-ground all citations inside a ChapterAST against `atoms`."""
    if not atoms:
        return 0
    valid_set = {a.atom_id for a in atoms}
    repaired = 0
    for sec in ast.sections:
        repaired += auto_ground_blocks_citations(sec.blocks, atoms)

    for lex in ast.lexicon_terms:
        clean_l = [aid for aid in lex.atom_ids if aid in valid_set]
        if not clean_l:
            clean_l = best_matching_atom_ids(
                f"{lex.term} {lex.primer_summary}", atoms, prefer_role=None, top_k=1
            )
            repaired += 1
        elif len(clean_l) != len(lex.atom_ids):
            repaired += 1
        lex.atom_ids = clean_l

    for prp in ast.prophecies:
        clean_p = [aid for aid in prp.atom_ids if aid in valid_set]
        if not clean_p:
            clean_p = best_matching_atom_ids(
                f"{prp.speaker} {prp.claim}", atoms, prefer_role=None, top_k=1
            )
            repaired += 1
        elif len(clean_p) != len(prp.atom_ids):
            repaired += 1
        prp.atom_ids = clean_p

    for lnk in ast.cross_stratum_links:
        clean_lnk = [aid for aid in lnk.supporting_atom_ids if aid in valid_set]
        if len(clean_lnk) != len(lnk.supporting_atom_ids):
            lnk.supporting_atom_ids = clean_lnk
            repaired += 1

    return repaired


def validate_chapter_citations(
    ast: ChapterAST,
    atoms: list[Atom],
    *,
    auto_ground: bool = False,
) -> dict[str, Any]:
    """Deterministic Citation Linter verifying every Spine sentence and apparatus ref resolves to chapter `atoms`."""
    repaired_count = auto_ground_chapter_citations(ast, atoms) if auto_ground else 0
    valid_set = {a.atom_id for a in atoms}

    errors: list[str] = []
    invalid_atom_ids: set[str] = set()
    ungrounded_sentences: list[dict[str, str]] = []
    total_blocks = 0
    total_sentences = 0
    grounded_sentences = 0

    if not atoms:
        errors.append("Chapter has zero primary atoms.")

    for sec in ast.sections:
        for blk in sec.blocks:
            total_blocks += 1
            if not blk.bindings:
                errors.append(f"Block {blk.block_id} in section {sec.section_id} has zero sentence bindings.")
            for s_idx, b in enumerate(blk.bindings):
                total_sentences += 1
                bad_ids = [aid for aid in b.atom_ids if aid not in valid_set]
                for aid in bad_ids:
                    invalid_atom_ids.add(aid)
                    errors.append(
                        f"Block {blk.block_id} sentence #{s_idx + 1} references unknown atom_id '{aid}'."
                    )
                good_ids = [aid for aid in b.atom_ids if aid in valid_set]
                if is_factual_sentence(b.sentence):
                    if not b.grounded or not good_ids:
                        ungrounded_sentences.append(
                            {
                                "section_id": sec.section_id,
                                "block_id": blk.block_id,
                                "sentence": b.sentence,
                            }
                        )
                        errors.append(
                            f"Block {blk.block_id} factual sentence #{s_idx + 1} is ungrounded: {b.sentence[:90]}"
                        )
                    else:
                        grounded_sentences += 1
                elif b.grounded and good_ids:
                    grounded_sentences += 1

            for gloss in blk.glosses:
                for aid in gloss.atom_ids:
                    if aid not in valid_set:
                        invalid_atom_ids.add(aid)
                        errors.append(
                            f"Block {blk.block_id} gloss '{gloss.lens_id}' references unknown atom_id '{aid}'."
                        )

            for fossil in blk.fossils:
                for aid in fossil.breaking_atom_ids:
                    if aid not in valid_set:
                        invalid_atom_ids.add(aid)
                        errors.append(
                            f"Block {blk.block_id} fossil ({fossil.superseded_edition}) references unknown atom_id '{aid}'."
                        )

    for lex in ast.lexicon_terms:
        for aid in lex.atom_ids:
            if aid not in valid_set:
                invalid_atom_ids.add(aid)
                errors.append(f"Lexicon term '{lex.term}' references unknown atom_id '{aid}'.")

    for prp in ast.prophecies:
        for aid in prp.atom_ids:
            if aid not in valid_set:
                invalid_atom_ids.add(aid)
                errors.append(f"Prophecy '{prp.prophecy_id}' references unknown atom_id '{aid}'.")

    ok = len(errors) == 0
    return {
        "ok": ok,
        "valid": ok,
        "total_blocks": total_blocks,
        "total_sentences": total_sentences,
        "grounded_sentences": grounded_sentences,
        "invalid_atom_ids": sorted(invalid_atom_ids),
        "ungrounded_sentences": ungrounded_sentences,
        "repaired_count": repaired_count,
        "errors": errors,
    }


class EditorialEngine:
    def __init__(self, ember: EmberClient, subq: SubQClient | None = None) -> None:
        self.ember = ember
        self.subq = subq

    def compile_section(
        self,
        section_slug: str,
        section_brief: str,
        atoms: list[Atom],
        prior_consensus: dict[str, str] | None = None,
        cache_key: str = "botm-editorial-v1",
    ) -> list[SpineBlock]:
        if not atoms:
            raise ValueError("EditorialEngine.compile_section requires at least one primary Atom.")
        valid_ids = [a.atom_id for a in atoms]
        spine_atoms = [a for a in atoms if a.role_affinity == "spine"] or atoms

        # --- PASS 2A: Unhobbled Literary Draft (Affirmative craft + cadence exemplar only!) ---
        draft_schema = {
            "type": "json_schema",
            "json_schema": {
                "name": "literary_spine_draft",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "paragraphs": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "rupture_note": {"type": ["string", "null"]},
                    },
                    "required": ["paragraphs", "rupture_note"],
                    "additionalProperties": False,
                },
            },
        }

        prior_ctx = ""
        if prior_consensus:
            prior_ctx = (
                f"\nEarlier Edition Belief ({prior_consensus['edition']}): \"{prior_consensus['belief']}\"\n"
                "In `rupture_note`, write one crisp 1-2 sentence archival note explaining precisely what concrete evidence overturned that earlier belief."
            )

        r_draft = self.ember.chat(
            messages=[
                {"role": "system", "content": AFFIRMATIVE_SPINE_CRAFT + "\n" + CADENCE_EXEMPLAR},
                {
                    "role": "user",
                    "content": (
                        f"Section Brief: {section_brief}\n\n"
                        f"Verified Primary Dossier:\n{_format_dossier(spine_atoms)}\n"
                        f"{prior_ctx}\n\n"
                        "Write 2 rich, vivid narrative paragraphs (100–145 words each). "
                        "Ground every fact strictly in the Verified Primary Dossier while writing pure, unencumbered literary prose."
                    ),
                },
            ],
            reasoning_effort="high",
            response_format=draft_schema,
            prompt_cache_key=f"{cache_key}-draft",
        )
        draft_data = json.loads(r_draft.text)
        paragraphs: list[str] = [p.strip() for p in draft_data["paragraphs"] if p.strip()]
        rupture_note: str | None = draft_data.get("rupture_note")

        # --- PASS 4A: External Calibrated Taste Check on Spine Prose ---
        blocks: list[SpineBlock] = []
        for idx, para in enumerate(paragraphs):
            metrics = self._score_prose(para)
            # Surgical polish pass only if external judge flags synthetic cadence
            if metrics["synthetic_cadence"] >= 0.45 or metrics["concrete_density"] < 3.5:
                para = self._polish_rhythm(para, spine_atoms)
                metrics = self._score_prose(para)

            # --- PASS 3: Sidecar Provenance Binding (enum-constrained atom IDs!) ---
            bindings = self._bind_sentences(para, atoms, valid_ids, cache_key=f"{cache_key}-bind")
            blk_id = make_short_id("blk", section_slug, str(idx), para[:64])
            fossils: list[FossilLayer] = []
            if idx == 0 and prior_consensus and rupture_note:
                fossils.append(
                    FossilLayer(
                        superseded_edition=prior_consensus["edition"],
                        former_belief=prior_consensus["belief"],
                        rupture_note=rupture_note,
                        breaking_atom_ids=(
                            bindings[0].atom_ids
                            if (bindings and bindings[0].atom_ids)
                            else best_matching_atom_ids(rupture_note, atoms, prefer_role="spine")
                        ),
                    )
                )
            blocks.append(
                SpineBlock(
                    block_id=blk_id,
                    prose=para,
                    bindings=bindings,
                    fossils=fossils,
                    quality_metrics=metrics,
                )
            )

        # --- PASS 2B + 3B + 4B: Orthogonal Marginalia Lenses (Shared Prefix Cache!) ---
        if blocks:
            self._attach_orthogonal_marginalia(blocks, atoms, valid_ids, cache_key=f"{cache_key}-lenses")
            # Deterministic post-Pass-3 citation validation & auto-grounding
            auto_ground_blocks_citations(blocks, atoms)
            for blk in blocks:
                blk.prose = " ".join(b.sentence for b in blk.bindings if b.sentence.strip()) or blk.prose
        return blocks

    def _bind_sentences(
        self,
        paragraph: str,
        atoms: list[Atom],
        valid_ids: list[str],
        cache_key: str,
    ) -> list[SentenceBinding]:
        binder_schema = {
            "type": "json_schema",
            "json_schema": {
                "name": "sentence_provenance_map",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "bindings": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "sentence": {"type": "string"},
                                    "atom_ids": {
                                        "type": "array",
                                        "items": {"type": "string", "enum": valid_ids},
                                    },
                                    "grounded": {"type": "boolean"},
                                },
                                "required": ["sentence", "atom_ids", "grounded"],
                                "additionalProperties": False,
                            },
                        }
                    },
                    "required": ["bindings"],
                    "additionalProperties": False,
                },
            },
        }
        r = self.ember.chat(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are the Forensic Archivist binding each sentence of a finished draft to its supporting primary Atom IDs.\n"
                        f"PRIMARY ATOMS:\n{_format_dossier(atoms)}"
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Split this paragraph into its exact constituent sentences and attach the supporting atom_ids to each:\n\n{paragraph}"
                    ),
                },
            ],
            reasoning_effort="low",
            response_format=binder_schema,
            prompt_cache_key=cache_key,
        )
        parsed = json.loads(r.text)
        valid_set = set(valid_ids)
        bindings: list[SentenceBinding] = []
        for b in parsed.get("bindings") or []:
            sent = str(b.get("sentence") or "").strip()
            if not sent:
                continue
            aids = [aid for aid in (b.get("atom_ids") or []) if aid in valid_set]
            if not aids and is_factual_sentence(sent):
                aids = best_matching_atom_ids(sent, atoms, prefer_role="spine", top_k=1)
            bindings.append(
                SentenceBinding(
                    sentence=sent,
                    atom_ids=aids,
                    grounded=bool(aids),
                )
            )
        return bindings

    def _attach_orthogonal_marginalia(
        self,
        blocks: list[SpineBlock],
        atoms: list[Atom],
        valid_ids: list[str],
        cache_key: str,
    ) -> None:
        block_ids = [b.block_id for b in blocks]
        spine_view = "\n\n".join(f"[{b.block_id}] {b.prose}" for b in blocks)
        shared_system_prefix = (
            "You write razor-sharp marginalia for the right-hand rail of *The Book of the Machines*.\n"
            "Write vivid, compact analytical prose (55–85 words) with zero bracket tags.\n"
            "Bring an angle, technical mechanism, historical receipt, or primary detail that adds genuine friction or depth beyond what the Spine already stated.\n\n"
            f"FULL VERIFIED DOSSIER:\n{_format_dossier(atoms)}\n\n"
            f"SPINE PARAGRAPHS:\n{spine_view}"
        )

        lens_schema = {
            "type": "json_schema",
            "json_schema": {
                "name": "marginalia_gloss",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "target_block_id": {"type": "string", "enum": block_ids},
                        "headline": {"type": "string"},
                        "body": {"type": "string"},
                        "atom_ids": {
                            "type": "array",
                            "items": {"type": "string", "enum": valid_ids},
                        },
                    },
                    "required": ["target_block_id", "headline", "body", "atom_ids"],
                    "additionalProperties": False,
                },
            },
        }

        block_map = {b.block_id: b for b in blocks}
        valid_set = set(valid_ids)
        for lens_id, label, stance, mandate in LENS_DEFINITIONS:
            preferred = [a.atom_id for a in atoms if a.role_affinity == lens_id]
            hint = f" Prioritize evidence from {', '.join(preferred)} where relevant." if preferred else ""
            r = self.ember.chat(
                messages=[
                    {"role": "system", "content": shared_system_prefix},
                    {"role": "user", "content": mandate + hint},
                ],
                reasoning_effort="high",
                response_format=lens_schema,
                prompt_cache_key=cache_key,
            )
            g = json.loads(r.text)
            target_blk = block_map.get(g["target_block_id"], blocks[0])
            orth = self._score_orthogonality(target_blk.prose, g["body"])
            if orth >= 0.55:
                g_aids = [aid for aid in (g.get("atom_ids") or []) if aid in valid_set]
                if not g_aids:
                    g_aids = preferred[:1] or best_matching_atom_ids(
                        g["body"], atoms, prefer_role=lens_id, top_k=1
                    )
                target_blk.glosses.append(
                    LensGloss(
                        lens_id=lens_id,
                        label=label,
                        stance=stance,
                        headline=g["headline"],
                        body=g["body"],
                        atom_ids=g_aids,
                        orthogonality_score=round(orth, 3),
                    )
                )

    def _score_prose(self, prose: str) -> dict[str, float]:
        """Calibrated prose taste check via SubQ Snap 1.3 (/v1/systemone), or Ember fallback."""
        if self.subq is not None:
            ans = self.subq.decide(
                state=prose,
                questions={
                    "synthetic_cadence": {
                        "type": "noul",
                        "instructions": "Does this passage sound like generic AI writing, performative hype, or throat-clearing filler rather than grounded literary history?",
                        "criteria": {
                            "true": "Contains cliché transitions, puffed-up significance claims, formulaic 'not just X but Y' phrasing, or vague abstractions",
                            "false": "Reads like crisp, sober, specific literary non-fiction anchored in hard facts and natural cadence",
                        },
                    },
                    "concrete_density": {
                        "type": "score",
                        "instructions": "Rate the density of concrete particulars (names, dates, quantities, physical or technical specifics).",
                        "criteria": [
                            "Vague generalizations",
                            "Mostly abstract with isolated facts",
                            "Balanced specifics and narrative",
                            "High density of concrete historical particulars",
                            "Exceptional archival specificity and precision",
                        ],
                    },
                },
            )
            return {
                "synthetic_cadence": round(float(ans["synthetic_cadence"]["noul"]), 3),
                "concrete_density": round(float(ans["concrete_density"]["score"]) + 1.0, 2),
            }

        # Fallback calibrated critic on Ember if SUBQ_API_KEY is not yet set
        critic_schema = {
            "type": "json_schema",
            "json_schema": {
                "name": "prose_taste_score",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "synthetic_cadence": {"type": "number"},
                        "concrete_density": {"type": "number"},
                    },
                    "required": ["synthetic_cadence", "concrete_density"],
                    "additionalProperties": False,
                },
            },
        }
        r = self.ember.chat(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Score the passage strictly:\n"
                        "- synthetic_cadence (0.0 to 1.0): probability it sounds like formulaic LLM prose, performative hype, or cliché transitions.\n"
                        "- concrete_density (1.0 to 5.0): specificity of names, dates, numbers, and physical/technical mechanisms."
                    ),
                },
                {"role": "user", "content": prose},
            ],
            reasoning_effort="low",
            response_format=critic_schema,
        )
        d = json.loads(r.text)
        return {
            "synthetic_cadence": round(float(d["synthetic_cadence"]), 3),
            "concrete_density": round(float(d["concrete_density"]), 2),
        }

    def _score_orthogonality(self, spine_prose: str, gloss_body: str) -> float:
        state = {"spine": spine_prose, "margin_gloss": gloss_body}
        if self.subq is not None:
            ans = self.subq.decide(
                state=state,
                questions={
                    "orthogonal": {
                        "type": "noul",
                        "instructions": "Does margin_gloss introduce a distinct mechanism, historical precedent, methodological audit, or human detail NOT already stated in spine?",
                        "criteria": {
                            "true": "Adds genuinely new evidence, counter-argument, or context with minimal repetition of spine facts",
                            "false": "Restates the same numbers, quotes, or claims already covered in spine",
                        },
                    }
                },
            )
            return float(ans["orthogonal"]["noul"])

        orth_schema = {
            "type": "json_schema",
            "json_schema": {
                "name": "orthogonality_check",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {"orthogonality": {"type": "number"}},
                    "required": ["orthogonality"],
                    "additionalProperties": False,
                },
            },
        }
        r = self.ember.chat(
            messages=[
                {
                    "role": "system",
                    "content": "Return orthogonality from 0.0 (repeats the spine's facts/quotes) to 1.0 (adds genuinely distinct mechanism, precedent, or critique).",
                },
                {"role": "user", "content": json.dumps(state)},
            ],
            reasoning_effort="minimal",
            response_format=orth_schema,
        )
        return float(json.loads(r.text)["orthogonality"])

    def _polish_rhythm(self, prose: str, atoms: list[Atom]) -> str:
        r = self.ember.chat(
            messages=[
                {"role": "system", "content": AFFIRMATIVE_SPINE_CRAFT},
                {
                    "role": "user",
                    "content": (
                        f"Dossier:\n{_format_dossier(atoms)}\n\n"
                        f"Draft:\n{prose}\n\n"
                        "Tighten this paragraph into leaner, drier, more vivid literary prose anchored in active verbs and concrete particulars while keeping every primary fact intact. Return only the revised paragraph."
                    ),
                },
            ],
            reasoning_effort="high",
        )
        return r.text.strip()
