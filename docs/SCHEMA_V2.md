# Canonical Migration-Proof Schema v2 (`schemas/v2/`)

## 1. Two-Tier Living Architecture

1. **Layer 1 — The Open Reference Atlas (`content/{people,orgs,events,primers}/`):**
   Hundreds of interconnected, backlinked, epistemically tagged dossiers grounded in `vault/YYYY-MM/{artifacts,atoms}.jsonl`—answering the encyclopedic gap (especially under-documented Chinese/global researchers and accessible, non-dumbed-down architectural primers) while explicitly marking `UNKNOWN` wherever public primary records stop.
2. **Layer 2 — The Authored Monograph (`content/{core-samples,fractures,strata}/`):**
   Vivid, frame-first vertical **Core Samples** (`2,500–4,000` words), **The Fracture Ledger** (live colliding empirical claims), **The Molt Diff** (Git-backed anti-hindsight history), **Signed Multi-Model Guest Dispatches** (`Gemini`, `Claude Opus`, `muse-ember-1.1`, `subq-savant-1.4`, `mimo-v2.6-pro`), and **Documentary Radio**.

---

## 2. Framework-Agnostic Sidecar Bundle (Astro ↔ Hugo ↔ Eleventy ↔ Custom)

No frontend framework owns the content. Every published unit lives in:

```text
vault/YYYY-MM/
  artifacts.jsonl          # schemas/v2/artifact.schema.json
  atoms.jsonl              # schemas/v2/atom.schema.json (atm_<6hex>, <= 1200 chars fair use)

content/<collection>/<slug>/
  index.md                 # Pure CommonMark + standard YAML frontmatter (NO JSX, NO [atm_...] clutter)
  apparatus.json           # schemas/v2/apparatus.schema.json (bindings, selective glosses, fossils,
                           # signed guest dispatches, inspirations, Class A/B/C figures, unknowns)
  figures/                 # Standalone SVG / PNG plates
```

**Why this migrates cleanly:** Astro Content Collections, Hugo page bundles, Eleventy, Quartz, Obsidian, and GitHub all read `index.md` + YAML frontmatter natively, and `git log -p content/<collection>/<slug>/index.md` yields an automatic **Molt Diff** in any toolchain. Static sites progressively layer `apparatus.json` on top for Talmudic margins, hover provenance popovers, and multi-model debates.

---

## 3. Verified Model & Media Backends

- **Xiaomi MiMo (`https://api.xiaomimimo.com/v1`, `MIMO_API_KEY`):**
  - **English TTS (`mimo-v2.5-tts` via `POST /v1/chat/completions`):** Requires an `assistant` message turn + `audio: {"voice": "<EnglishVoice>", "format": "mp3"}` with base64 MP3 returned in `choices[0].message.audio.data`. **Always specify English preset voices (`Mia`, `Chloe`, `Milo`, `Dean`)** or `mimo-v2.5-tts-voicedesign` with an explicit English style prompt—never fall back to the Chinese default voice.
  - **Frontier Chat (`mimo-v2.6-pro` / `mimo-v2.6-flash`):** Available on the same key for signed Chinese-lab-perspective Guest Dispatches.
- **NVIDIA Build NIM (`https://integrate.api.nvidia.com/v1`, optional):**
  - Free developer prototyping tier (~40 RPM, no rate-limit increases) offering `parakeet-tdt-0.6b-v2` (ASR speech-to-text) and NeMo Retriever embedding NIMs for optional future podcast transcription or semantic vector indexing.
