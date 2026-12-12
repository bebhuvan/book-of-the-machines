# Core Samples (`corpus/core-samples/`)

Deep, authored vertical cross-sections (`2,500–4,000` words) slicing through one live AI phenomenon across mechanism, economics, global lived reality, language/philosophy, oral history, and deep-time echoes.

## File Layout & Astro-Compatible Contract

`corpus/core-samples/<slug>/sample.json` (plus optional `figures/` and `dispatches/`):

- `slug`, `title`, `subtitle`, `frame_thesis`
- `epistemic_status`: `SPORE | FRACTURE | CORE | FOSSIL`
- `certainty_summary`: `CONFIRMED | REPORTED | CONTESTED | INFERRED | UNKNOWN`
- `inspirations`: `[{ "thinker": "...", "work": "...", "url": "...", "note": "..." }]`
- `sections`: Spine blocks with sentence-level `atom_ids` (`atm_<6hex>`), selective `glosses` (no forced quota), and `fossils`
- `guest_dispatches`: signed multi-model takes (`model_id`, `authored_at`, `stance`, `body`, `atom_ids`)
- `updated_at`, `git_history_note` (Git commit diffs power the Molt Diff scrubber)
