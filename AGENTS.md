# Workspace Constitution: The Book of the Machines

**The Book of the Machines** (named after Samuel Butler's 1863/1872 treatise in *Erewhon*) is an autonomous, continuously mutating historical monograph, archive, nightly `.epub`, and Documentary Radio feed chronicling the evolution of artificial intelligence from ancient automata and 19th-century logic to the unfolding daily canopy.

## Mandatory Context for Every Session

1. Read **[PROJECT_INTENT.md](./PROJECT_INTENT.md)** for the locked founding vision, the 4 Geological Strata, and the 3-tier intelligence hierarchy.
2. Read **[docs/DESIGN_SYSTEM.md](./docs/DESIGN_SYSTEM.md)** before touching any frontend, `.epub` stylesheet, SVG diagram, or image prompt. **Zero beige/parchment, zero AI-slop visuals, pure Swiss monochrome + Signal Vermilion minimalism.**
3. Read **[docs/EMBER_SUBQ_BENCHMARKS.md](./docs/EMBER_SUBQ_BENCHMARKS.md)** before modifying API clients or prompt structures.
4. Load the relevant workspace skills in `.agents/skills/`:
   - `botm-harness`: Driving `muse-ember-1.1` + `subq-savant-1.4` (4M context) + `subq-snap-1.3` (`/v1/systemone` calibrated rubric judge) from Gemini 4 Carbon.
   - `botm-prose-and-visuals`: The **4-Pass Unhobbled Literary Pipeline** (positive exemplars, zero negative-prompt straightjackets, separate provenance binder) and Swiss design rules.
   - `botm-lifecycle`: Backfilling Strata 0–III and running `forage`, `synthesize`, and `molt` within the 10 GB disk-space guardrail.

## Core Invariants

- **You (the frontier orchestrator, e.g., Gemini 4 Carbon) are the Showrunner & Editor-in-Chief.** You design chapter arcs, curate primary dossiers, supervise quality, and drive `Muse Ember 1.1` and `SubQ` workers at scale.
- **Never hobble writer prompts with negative word-ban lists or inline `[atm_...]` citation tags.** Keep drafting pure and literary (Pass 2), bind sentence provenance in a separate pass (Pass 3), and enforce prose taste externally via `subq-snap-1.3` calibrated scoring + surgical revision (Pass 4).
- **Every factual claim in published chapters must resolve to a verified primary `Atom` ID (`atm_<hash>`)** in `state/ledger.db` / `corpus/`.
