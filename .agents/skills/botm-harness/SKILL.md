---
name: botm-harness
description: >-
  How Gemini Carbon orchestrates Meta Muse Ember 1.1, SubQ Savant 1.4 (4M context),
  and SubQ Snap 1.3 (/v1/systemone calibrated judge) for The Book of the Machines.
  Read before running ingestion, multi-pass writing, prefix-cached debates, or API batches.
---

# Orchestrating the 3-Tier Engine (`Gemini Carbon` → `Ember 1.1` + `SubQ`)

## 1. Empirically Verified API Rules (`Muse Ember 1.1`)

- **Base URL:** `https://api.meta.ai/v1` (`META_API_KEY`).
- **Prefix Caching Trap (CRITICAL):** Meta injects `reasoning_effort` and `response_format` schema scaffolding into a hidden steering prefix *before* `messages[0]`.
  - To get **97%–99% `cached_tokens` hits (`$0.002/Mtok`, free thru Dec 15, 2026)** across parallel agents, keep `(model, reasoning_effort, response_format)` **identical** across the batch and pass a stable `prompt_cache_key` (plus `prompt_cache_retention: "24h"` on `/v1/responses`).
  - Never pass `reasoning_effort="none"` (returns HTTP 400); use `"minimal"` or `"low"` for extraction and `"high"` or `"max"` for synthesis/writing.
- **Atom IDs:** Never use sequential date-prefixed IDs (`atm_20250120_001..004`), which cause pattern-completion typos. Always use **short non-sequential content hashes** (`atm_7f3k9a`) and inject `"enum": valid_atom_ids` into `json_schema` provenance arrays.
- **PDF Vision:** Render pages in **3–5 page batches at 180 DPI PNG** via `pdftoppm` and send as `image_url` / `input_image` rather than raw monolithic PDFs.
- **Podcast Audio:** Slice long audio via `ffmpeg` into **10-minute mono 16kHz PCM WAV** windows (`-ac 1 -ar 16000 -c:a pcm_s16le`). Mine directly with `muse-ember-1.1` (`input_audio`, `effort="low"` — ~13.2 tok/sec, ~$0.01 per 3-hour episode!). Only invoke `muse-voice-transcribe-1.0` (`POST /v1/asr/transcribe`, `mode="DIARIZATION"`) on selected 1–10 min windows when sub-second `startMs`/`endMs` turn cuts are needed for Documentary Radio audio clips.

## 2. SubQ Integration (`SubQ Snap 1.3` & `SubQ Savant 1.4`)

- **Base URL:** `https://api.subq.ai/v1` (`SUBQ_API_KEY`).
- **`subq-snap-1.3` (`POST /v1/systemone`, 1,200 RPM, Free):**
  - Not OpenAI-compatible; takes `{ "model": "subq-snap-1.3", "state": ..., "questions": { ... } }` and returns calibrated `noul` (`0..1`), `choice`, and `score` answers with probabilities.
  - Use as our **external editorial & routing gate** (scoring prose quality, concrete density, spore newsworthiness, and marginalia orthogonality) so writer models are never hobbled by defensive prompt rules.
  - Fallback gracefully to a dedicated `muse-ember-1.1` structured critic pass if `SUBQ_API_KEY` is not yet configured in `.env`.
- **`subq-savant-1.4` (`/v1/chat/completions` & `/v1/responses`, 4M context, 250 RPM, Free):**
  - Always omit `temperature` (or pass `1`) and use `reasoning_effort` in `{"low", "high", "max"}` (`"none"` or `temperature != 1` returns HTTP 400).
  - Use when holding **the entire multi-stratum book + thousands of historical atoms (>500K–4M tokens)** in a single context window for cross-century synthesis, retcon hunts, and monthly Molts.
