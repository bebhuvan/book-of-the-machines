# Empirical Meta Model API & `muse-ember-1.1` Benchmark Report

Tested live on **2026-12-10** against `https://api.meta.ai/v1` for the **Living History of AI** project.

---

## 1. Models Exposed on This Key & Critical Pricing Window

Verified via `GET /v1/models` (HTTP 200):
- **Reasoning / Text+Multimodal:** `muse-ember-1.1`, `muse-ember-1.0`, `muse-spark-1.3`, `muse-spark-1.3-contributor`, `muse-spark-1.2`, `muse-spark-1.2-contributor`, `muse-spark-1.1`, `muse-wonder-1.0`
- **Dedicated Speech-to-Text:** `muse-voice-transcribe-1.0` (`POST /v1/asr/transcribe` & `wss://api.meta.ai/v1/asr/realtime` — `\$0.18/hour`, 256 concurrent streams)
- **Dedicated Image Generation & Editing:** `muse-image-1.0` (`/v1/responses` & `/v1/images/generations` — `\$0.01/image`, built-in web/visual grounding included)
- **Segmentation:** `sam-3.1`

> **TIME-SENSITIVE OPPORTUNITY:** Per official `pricing-rate-limits.md`, **`muse-ember-1.1` is 100% FREE on Model API through December 15, 2026 (11:59 PM PT)** at `150 RPM` / `3,000,000 TPM`. After Dec 15, standard rates apply (`\$0.07/Mtok` input, `\$0.002/Mtok` cached input, `\$0.35/Mtok` output, flat across the entire `1,048,576`-token window).

---

## 2. Live Test Matrix & Measured Results

| Test | Endpoint & Model | Effort | Latency | Input / Cached Tok | Output (Reason) Tok | Empirical Verdict |
|---|---|---|---:|---:|---:|---|
| **1. Strict `json_schema` Atom Mining** | `/chat/completions` (`muse-ember-1.1`) | `minimal` | **1.44 s** | 3,213 / 0 | 219 (82) | **Pass.** Valid constrained JSON on 1st try; exact verbatim quote + locator. |
| **2. Multi-Atom Retcon/Prediction Mining** | `/chat/completions` (`muse-ember-1.1`) | `low` | **4.08 s** | 3,290 / 0 | 1,196 (785) | **Pass.** Cleanly split 1 transcript block into 4 typed atoms (`claim`, `retcon_alert`, `coinage`, `prediction`). |
| **3. Prefix Cache Probe (3 turns, fixed effort)** | `/responses` (`muse-ember-1.1`) | `minimal` | **2.10 s** | 6,428 / **6,388 (99.4%)** | 123 | **Pass — Critical Quirk Found:** Changing `reasoning_effort` or `response_format` schema invalidates prefix cache (`cached=0`) because Meta injects them in a hidden steering prefix before `messages[0]`. Keeping them identical yields **97.8%–99.4% cache hits**. |
| **4. Double-Blind Hallucination Trap (ArXiv p.1 & p.3)** | `/responses` & `/chat/completions` (`muse-ember-1.1`) | `high` / `medium` | **4.86 s** / **3.66 s** | 4,057 / 0 | 952 (795) | **Exceptional.** Asked to read "Figure 1 bar chart" on pages 1 & 3 where Figure 1 was absent; refused to confabulate from weights both times (`"Figure 1 absent — No chart is present to audit"`). |
| **5. Real ArXiv Training Curve Audit (DeepSeek-R1 p.4)** | `/chat/completions` (`muse-ember-1.1`) | `medium` | **12.11 s** | ~4,100 / 0 | ~1,450 | **Exceptional.** Extracted exact axis ticks (`0–10,000` steps, `0.2–0.9` accuracy), all 3 legend series (`pass@1`, `cons@16`, `human participants` dashed line at `~0.375–0.38`), cross-checked §2.3 (`15.6% → 77.9%`), and spotted the `8,200`-step inflection jump. |
| **6a. Live AI Podcast Audio (45s 16kHz WAV)** | `/asr/transcribe` (`muse-voice-transcribe-1.0`, `DIARIZATION`) | — | **19.17 s** | 45,040 ms audio | 3 diarized turns | **Strong timestamps/diarization.** Returned millisecond `startMs`/`endMs` + speaker labels; minor word error (`"buys is"` vs `"buys isn't"`). Max 10 min / 32 MB WAV per call (`\$0.18/hr`). |
| **6b. Live AI Podcast Audio — Native Multimodal** | `/chat/completions` (`muse-ember-1.1`, `input_audio`) | `low` | **5.82 s** | **592** (~13 tok/sec!) | 1,660 (1,396) | **Huge Surprise Winner.** 3.3× faster than ASR, got `"isn't a pair of shoes? What if it's an API call?"` *more* accurately than ASR, and uses only **~47,000 input tokens/hour (`\$0.0033/hr` = `\$0.01` for a 3-hour podcast!)**. |
| **7. Editorial Woodcut/Risograph Chapter Plate** | `/responses` (`muse-image-1.0`) | default | **19.48 s** | — | `1.53 MB` PNG | **Museum-grade.** Saved at [sample_chapter_plate.png](./benchmarks/outputs/sample_chapter_plate.png). Zero garbled text; rich archival cream/ink/amber cross-section (`\$0.01/image`). |
| **8. 5-Agent Talmudic Shootout + Citation Linter** | `/chat/completions` (`muse-ember-1.1` × 5) | `high` | **8.0–12.4 s** / agent | 6,413 / **6,260 (97.6%)** | 1,549–3,295 | **Strong literary & analytical voice** ([talmudic_page_sample.md](./benchmarks/outputs/talmudic_page_sample.md)): zero banned AI-slop phrases, sharp Linux/Jevons & reward-hacking notes. Caught **2 real small-model quirks** documented below. |

---

## 3. Small-Model Failure Modes Caught & Mandatory Pipeline Guardrails

Testing `muse-ember-1.1` empirically exposed **three subtle behaviors** we must design around from Day 1:

1. **Sequential Date-ID Pattern Completion (`atm_20250120_004` vs `atm_20250123_004`):**
   - When given `atm_20250120_001`, `_002`, `_003`, and `atm_20250123_004`, the Chronicler pattern-completed the date prefix inside prose as `[atm_20250120_004]`, which our deterministic Citation Linter immediately flagged.
   - **Mandatory Fix:**
     1. Use **short non-sequential hash IDs** (`atm_7f3k`, `atm_9b2m`) instead of sequential date strings.
     2. Inject `"enum": valid_atom_ids` dynamically into each request's `json_schema` `citation_atom_ids` field so constrained decoding *cannot* emit an invalid ID.
     3. Keep the deterministic Python Citation Linter + 1-shot auto-repair gate before every Git commit.

2. **Spine ↔ Marginalia Fact Echoing:**
   - When the Ethnographer received the exact same 2 cultural atoms already woven into Spine block `3b`, it echoed the App Store `#1` and `\$589B` figures instead of adding orthogonal detail.
   - **Mandatory Fix:**
     1. Partition primary atoms into **Spine Core Atoms** vs. **Lens Deep-Dive Atoms** (or require Lenses to query deeper uncut atoms from the ledger).
     2. Add an explicit schema field `"adds_new_evidence_beyond_spine": boolean` + rule: *"Never restate numbers, quotes, or events already present in the target Spine paragraph; if you have no orthogonal evidence or challenge, emit `skip: true`."*

3. **Hidden Steering Prefix Cache Invalidation:**
   - Meta injects `reasoning_effort` and `response_format` schema scaffolding *before* `messages[0]`.
   - **Mandatory Fix:** Group calls by identical `(reasoning_effort, response_format)` and pass a shared `prompt_cache_key` (plus `prompt_cache_retention: "24h"` on `/v1/responses`) so all 4 Lenses share a **97%–99% cached prefix (`\$0.002/Mtok`)**.

---

## 4. Recommended Hybrid Audio Strategy for 3-Hour Podcasts

Combine both discoveries:
- Slice 3-hour podcasts via `ffmpeg` into **10-minute mono 16kHz WAV/MP3 windows** with exact known wall-clock offsets (`[00:00–10:00]`, `[10:00–20:00]`, ...).
- Run **`muse-ember-1.1` (`input_audio`, `reasoning_effort="low"`)** across all 18 chunks in parallel (`~15 seconds` wall clock, **`\$0.01` total cost per 3-hour episode!**) to mine high-signal `Atoms` (admissions, predictions, new jargon, disagreements).
- Only run **`muse-voice-transcribe-1.0` (`DIARIZATION`)** on the 2–3 flagged high-value windows where exact sub-second turn boundaries (`startMs`/`endMs`) are needed to slice a 12-second primary audio clip for the Documentary Radio podcast!
