# Key People Profiles (`corpus/people/`)

Primary-source dossiers of researchers, engineers, founders, critics, and thinkers shaping AI—with dedicated coverage of under-documented global and Chinese builders.

## Schema Contract (`corpus/people/<slug>.json`)

- `slug`, `name`, `native_name` (optional), `affiliation_history`, `region`
- `epistemic_status`: `SPORE | FRACTURE | CORE | FOSSIL`
- `summary`, `key_contributions`, `lesser_known_influences`
- `claims`: `[{ "statement": "...", "certainty": "CONFIRMED|REPORTED|CONTESTED|INFERRED|UNKNOWN", "atom_ids": ["atm_..."] }]`
- `unknowns`: explicit list of biographical or technical facts *not* established in public primary records
- `backlinks`: referenced `core_samples`, `events`, `primers`
- `updated_at`
