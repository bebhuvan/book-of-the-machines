---
name: botm-lifecycle
description: >-
  Operational runbook for backfilling Geological Strata 0-III, polling sources with cursors,
  maintaining the 10 GB disk guardrail, and compiling Web, ePub, and Documentary Radio outputs.
---

# Lifecycle & Operations Runbook (`uv run machines ...`)

## 1. Disk-Space & Parallel Swarm Guardrails (Mandatory)

This machine operates with tight local disk headroom (~40–100 GB free). Every media worker MUST:
1. Check `assert_disk_headroom(min_free_gb=10.0)` before downloading any PDF, audio, or video file into `scratch/`.
2. Process in bounded chunks (`10-min` WAV slices or `3–5 page` 180 DPI PNGs), persist extracted `Atom` JSON + small cropped primary figures/15s quote clips, and **delete temporary media immediately** in a `finally:` block.
3. **Swarm / Multi-Worktree Safety:** Never write concurrently to binary `state/ledger.db` across parallel `workspace="share"` workers. Parallel chapter workers write strictly to disjoint chapter folders (`corpus/strata/chXX_<slug>/{atoms.jsonl,chapter_ast.json,figures/*.svg}`), and the single coordinator rebuilds `state/ledger.db` deterministically from `corpus/`. Run local headless renders (`rsvg-convert`, `chromium`, `ffmpeg`) lightly (`OMP_NUM_THREADS=2 nice -n 10`).

## 2. Bootstrap vs. Continuous Ticks

1. **Historical Strata Backfill (`config/strata.yaml`):**
   - Run strata chronologically (**Stratum 0 → Stratum I → Stratum II → Stratum III**) so the Prophecy Ledger and Fossil Strata accumulate real historical reversals (e.g., 1958 Simon prophecy → 1973 Lighthill fossil → 1997 Deep Blue partial vindication; 2024 closed-cluster PRM orthodoxy → Jan 2025 R1 molt).
   - Once caught up to the present timestamp, persist high-water `cursor_state` per live source in `state/ledger.db`.

2. **Continuous Scheduled Ticks (Idempotent):**
   - `uv run machines forage` *(every 6–12h)*: Reads `config/sources.yaml` + `inbox/`, fetches items strictly newer than each source's `cursor_state`, deduplicates by `content_sha256`, mines `Atoms`, advances cursors.
   - `uv run machines synthesize` *(daily)*: Clusters unassigned `Atoms` into `Spores`/`Threads`, runs the 4-pass literary & Talmudic update on affected sections, compiles static web + `.epub` + audio RSS.
   - `uv run machines molt` *(monthly or major rupture)*: Evaluates due `Prophecies`, runs whole-codex Retcon & Topic Extinction analysis (`subq-savant-1.4` / `muse-ember-1.1` cached ledger), promotes mature `Threads` to `Chapters`, and moves superseded claims into `Fossil` strata.
