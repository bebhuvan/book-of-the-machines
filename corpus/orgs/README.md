# Organizations & Institutions (`corpus/orgs/`)

Profiles of AI labs, research collectives, standards bodies, think tanks, and economic/regulatory institutions.

## Schema Contract (`corpus/orgs/<slug>.json`)

- `slug`, `name`, `kind` (`lab | institute | standards | regulator | collective`), `headquarters`, `founded`
- `epistemic_status`: `SPORE | FRACTURE | CORE | FOSSIL`
- `summary`, `key_releases_or_reports`, `governance_and_funding`
- `claims`: `[{ "statement": "...", "certainty": "CONFIRMED|REPORTED|CONTESTED|INFERRED|UNKNOWN", "atom_ids": ["atm_..."] }]`
- `unknowns`: explicit gaps in public disclosure (e.g., undisclosed training compute, revenue, or weights)
- `updated_at`
