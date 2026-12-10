# The Book of the Machines

> *A continuously mutating historical monograph, primary-source archive, nightly `.epub`, and Documentary Radio feed chronicling artificial intelligence from ancient automata and 19th-century logic to the daily living canopy.*

## Architecture at a Glance

- **Showrunner & Architect:** Frontier orchestrator (**Gemini 4 Carbon**) driving chapter arcs, primary-source syllabi, editorial taste, and verification.
- **Multimodal Worker Fleet:** **Meta Muse Ember 1.1** (`muse-ember-1.1`, 1M context) + `muse-image-1.0` + `muse-voice-transcribe-1.0`.
- **Whole-Codex Reader & Calibrated Critic:** **SubQ Savant 1.4** (4M context) + **SubQ Snap 1.3** (`/v1/systemone` calibrated rubric decisions).
- **4-Pass Unhobbled Prose Engine:**
  1. *Pass 1 (Dossier):* Multimodal mining into immutable short-hash `Atoms` (`atm_a7f39c`).
  2. *Pass 2 (Draft):* Unhobbled literary drafting from positive exemplars—zero negative word-ban lists, zero inline citation tags interrupting cadence.
  3. *Pass 3 (Provenance Binder):* Sidecar sentence-to-atom binding (`enum`-constrained JSON schema) + deterministic citation check.
  4. *Pass 4 (External Taste Gate):* Calibrated scoring (`subq-snap-1.3` / independent critic) pruning redundant marginalia and polishing synthetic rhythm.
- **Visual System:** Pure Swiss monochrome minimalism (`#FAFAFA` / `#09090B`, `#0A0A0B` ink, `1px` hairlines, single `#FF3B00` Signal Vermilion accent). Primary artifacts + deterministic vector SVGs + stark constructivist chapter frontispieces.

## Repository Layout

```text
book-of-the-machines/
├── AGENTS.md                        # Auto-loaded session constitution
├── PROJECT_INTENT.md                # Founding vision, 4 Geological Strata, 3-tier engine
├── pyproject.toml                   # uv-managed Python package (`uv run machines ...`)
├── .agents/skills/                  # Auto-discovered workspace skills (harness, prose/visuals, lifecycle)
├── config/                          # strata.yaml, lenses.yaml, sources.yaml
├── docs/                            # DESIGN_SYSTEM.md, EMBER_SUBQ_BENCHMARKS.md
├── src/machines/                    # Schema, SQLite cursor ledger, Ember+SubQ clients, 4-pass editorial engine, SVG compiler
├── corpus/                          # Git-versioned book strata, lexicon, and prophecies
├── inbox/                           # Human taste dropbox for URLs, PDFs, tweets, and notes
└── web/                             # Static 3-column Swiss Talmudic monograph reader
```

## Quickstart

```bash
cd ~/Documents/book-of-the-machines
uv sync
uv run machines status
uv run machines models
uv run machines demo-chapter
```
