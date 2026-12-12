# Watershed Events (`corpus/events/`)

Dated inflection points (model releases, legal rulings, labor agreements, infrastructure deals, market shocks) linking receipts across technical, economic, and cultural channels.

## Schema Contract (`corpus/events/<YYYY-MM-DD>_<slug>.json`)

- `slug`, `date`, `title`, `stratum_id`
- `epistemic_status`: `SPORE | FRACTURE | CORE | FOSSIL`
- `summary`, `immediate_aftermath`, `long_duree_echoes`
- `claims`: `[{ "statement": "...", "certainty": "CONFIRMED|REPORTED|CONTESTED|INFERRED|UNKNOWN", "atom_ids": ["atm_..."] }]`
- `related_people`, `related_orgs`, `related_fractures`
- `updated_at`
