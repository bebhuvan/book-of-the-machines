# The Fracture Ledger (`corpus/fractures/`)

Living index of unresolved empirical contradictions where credible primary sources collide in real time (e.g., Pew US dread vs. World Bank/Ipsos Global South optimism; hyperscaler GW capex vs. NBER macro-GDP lag).

## Schema Contract (`corpus/fractures/<slug>.json`)

- `slug`, `title`, `status` (`OPEN | NARROWING | FOSSILIZED`), `opened_at`, `resolved_at`
- `thesis_a`: `{ "label": "...", "summary": "...", "certainty": "CONFIRMED|REPORTED|CONTESTED|INFERRED", "atom_ids": ["atm_..."] }`
- `thesis_b`: `{ "label": "...", "summary": "...", "certainty": "CONFIRMED|REPORTED|CONTESTED|INFERRED", "atom_ids": ["atm_..."] }`
- `what_would_settle_it`: falsifiable empirical evidence or upcoming release
- `fossil_resolution`: populated only when `status == "FOSSILIZED"`
- `updated_at`
