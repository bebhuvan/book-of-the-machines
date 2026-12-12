# Open-Source Historical Memory Vault (`vault/`)

Canonical, Git-tracked, frontend-agnostic memory of verified primary sources and extracted atomic facts.
`state/ledger.db` (SQLite + FTS5) is rebuilt deterministically from `vault/` + `corpus/` via `uv run machines index`.

## Directory Layout

- `vault/YYYY-MM/artifacts.jsonl` — one JSON object per fetched primary document, dataset, transcript, or audio clip.
- `vault/YYYY-MM/atoms.jsonl` — one JSON object per atomic fact, quote, metric, coinage, or prediction (`atm_<6hex>` ID).

## Invariants

1. **Append-Only Provenance:** Never silently overwrite historical records; supersede via new atoms or fracture/fossil links.
2. **Real Sources Only:** Every artifact must point to a real fetched URL/file with `content_sha256`. Wikipedia is discovery-only, never cited as primary authority.
3. **Strict Fair Use:** `verbatim_excerpt` is capped at 1–2 short paragraphs with exact locator and canonical URL.
4. **Epistemic Certainty:** Tag claims with `CONFIRMED | REPORTED | CONTESTED | INFERRED | UNKNOWN`.
5. **Zero Binary Bloat:** Keep raw copyrighted PDFs/media out of Git; store only JSONL metadata, links, and fair-use excerpts here.
