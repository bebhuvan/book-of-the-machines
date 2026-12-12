# Evolution v2: Living Stratigraphy, Core Samples & Multi-Model Voices

> **Recorded:** 2026-12-12 · **Branch Context:** `feat/strata-0-iii-codex`  
> **Purpose:** Continuity and architectural blueprint so any future orchestrator session picks up the evolved v2 vision, v1 audit findings, global source registry, fair-use rules, and execution roadmap without losing context.

---

## 1. v1 Audit Snapshot (What Exists as of Dec 12, 2026)

v1 proved the underlying provenance engine, Swiss visual grammar, and 4-pass unhobbled drafting pipeline:
- **Compiled Bedrock & Seed Corpus:** 13 chapters across Strata 0–III (`Ch. 01–13`), `9,088` Spine words, `39` sections, `78` Spine blocks, `156` marginalia glosses, `16` fossil layers, `71` lexicon terms, `52` prophecies, `70` artifacts, and `219` verified `atm_<6hex>` atoms (`0` ungrounded sentences, `0` citation linter errors).
- **Visuals:** `13` bespoke deterministic Swiss SVG data plates (`FIG 01.1`–`FIG 13.1`) and `13` constructivist PNG frontispieces (`Ch. 10`'s fractured-grid trajectory is the visual benchmark; weaker plates like `Ch. 01` should be audited/regenerated).
- **Whole-Codex Molt & Blind Audit:** `corpus/molt/codex_synthesis.json` and `corpus/molt/blind_audit_report.json` (`PASS_WITH_MINOR_NOTES`, `0` major defects remaining after commit `d7f9f11`).

### Concrete Gaps Found in v1 Execution
1. **Placeholder Documentary Radio Audio:** `dist/radio/episodes/*.mp3` are `~61 KB` / `3.83s` `ffmpeg` sine-wave cue triads because real TTS (`Xiaomi MiMo`) was never wired and `espeak-ng` is absent.
2. **Synthetic/Composite `artifacts.jsonl` Entries:** `archive_uri` is `null` across chapters; recent chapters (`Ch. 11–13`) bundle multiple 2025–2026 events into composite entries without hard primary locators (causing the blind audit to dock `Ch. 11` to `3/5` historical accuracy).
3. **Rigid Chapter Template:** Every chapter `01–13` uses an identical `3 sections × 2 blocks = 6 blocks` / `12 glosses` / `~615–751 words` skeleton, reading like an exhibition catalog rather than a deep authored monograph.
4. **Unexercised Living Features & Missing Vision Elements:** `spores = 0`, `inbox/` empty, `Ch. 14` (`The Open Edge of the Canopy`) still `PLANNED`, `0` Class A authentic primary artifact crops (v1 used only Class B SVGs and Class C frontispieces), no Git-backed Time-Machine slider in `web/scripts/monograph.js`, and `pytest` missing from `.venv`.

---

## 2. Editorial Pivot — "Frames First, Sources in Service of Frames"

To build a truly AI-first artifact rather than a glorified timeline or an unreadable hypertext maze, v2 rejects two traps:
- **Reject dry chronological chronicle:** For `1843–2021`, chronology works because time was sparse. For `2022–present`, pure sequential chapters flatten ten simultaneous weather systems (global-South adoption, US/EU cultural backlash, NBER firm productivity, gigawatt capex, semantic drift, verifier-driven RL) into one artificial line.
- **Reject uncurated choose-your-own-adventure hypertext:** Raw messiness belongs in the **ingestion layer**, never dumped raw onto the reader. Readers want strong interpretive selection, pacing, and violent juxtaposition.

### Core Architectural Form: Living Stratigraphy
1. **The Bedrock Archive (Strata 0–II, `Ch. 01–08`):** Retain the deep-time chapters (`1843–2022`) as hyperlinked geological bedrock—readable linearly, and surfaced inline as surgical historical echoes when modern developments rhyme with Babbage, Butler, Dartmouth, Lighthill, or Jevons.
2. **Deep Core Samples (2,500–4,000 word vertical cross-sections):** Instead of uniform 700-word chronological chapters for the present, each Core Sample slices vertically through **one undeniable live phenomenon** from top to bottom—weaving mechanism, economics, global lived reality, language/philosophy, oral history, and one sharp deep-time echo into a single gripping narrative.
   - *Representative Frames / Inversions:*
     - **Superhistory, Not Superintelligence** *(Venkatesh Rao / Artificial Time)*: reframing AI not as an alien mind waking up, but as compressed collective human history ("Artificial Time") hitting every institutional layer at once.
     - **The Great Divergence** *(Global South Ladder vs. Western Cliff)*: World Bank + Ipsos Global AI Monitor + *Rest of World* dispatches juxtaposed against Pew US anxiety and cultural/labor litigation.
     - **The Cost of Thinking** *(Verification Over Taste)*: DeepSeek-R1, test-time compute, the `$589B` morning, GRPO deleting the critic, and Jevons rebound economics.
     - **The Productivity Mirage vs. Firm Dispersion** *(NBER + METR)*: why macro GDP lags while task horizons double every ~7 months and CEO automation timelines collide with engineering telemetry.
     - **Artificial Time & The Epistemic Flood** *(Language, Intimacy, Law)*: semantic half-lives (*"prompt engineer"* → *"harness engineering"*, *"slop"*), blue-book retreats in classrooms, synthetic companionship, and copyright filings.
     - **Physical Chokepoints** *(Gigawatts, CoWoS & Sovereign Silicon)*: nuclear restarts, ASML/HBM concentration, export controls, and capex-vs-dark-fiber schisms.
3. **Two Genuinely AI-Native Instruments:**
   - **The Fracture Ledger:** A living index of unresolved empirical contradictions happening *right now* (e.g., *Pew US dread vs. Ipsos/World Bank emerging-market optimism*; *hyperscaler GW capex vs. modest NBER macro productivity*). When evidence settles a fracture, it **fossilizes** in Ghost Ink.
   - **The Molt Diff (Anti-Hindsight Time Machine):** Unlike Wikipedia, which silently overwrites prior consensus, every update preserves what the sharpest evidence and observers believed 6, 12, or 24 months earlier so readers can scrub backward through the diff.

### Quality & Craft Rules
- **Unmistakable Human-Grade Prose & Pass 2.5 Developmental Editor:** Rich, vivid, fluent, parsable prose—never sounding AI-written and never resorting to corporate Axios bullets. Enforced via:
  1. Per-section exclusive atom partitioning (zero cross-section stat recycling).
  2. Varied section opening modes (`paradox_question`, `concrete_scene`, `human_voice`, `analytical_inversion`)—never repeating a formulaic `"On [Date], a paper..."` cadence.
  3. Clean prose/apparatus separation: zero raw catalog codes (`arXiv:...`, `w31788`) inside narrative prose, and natural first-mention orientation for every non-obvious term, lab, or thinker.
  4. **Pass 2.5 Whole-Essay Developmental Editor (`subq-savant-1.4`):** Edits the full assembled essay holistically for 80–130 word breathable paragraphs, reflective beats, smooth transitions, and 100% preserved empirical caveats before Pass 3 binds citations.
- **Selective Marginalia Only:** Drop forced 12-gloss quotas. Emit a margin note only when a lens genuinely undercuts, reframes, or adds orthogonal primary evidence; otherwise leave Swiss whitespace.
- **True 3-Class Visual Mix:** Pair Class B deterministic Swiss SVGs and curated Class C conceptual plates (`muse-image-1.0`, Gemini Nano Banana, or free image models) with **Class A authentic primary crops** (real paper figures, NBER/Pew/World Bank/Epoch charts, archived UI screenshots).
- **Real Documentary Radio:** Replace 3.8s sine-wave placeholders with 5–8 minute dispatches voiced via **Xiaomi MiMo** (`MIMO_API_KEY`) interleaved with `ffmpeg`-sliced 10–15s primary podcast/interview audio clips.

---

## 3. Signed Multi-Model "Guest Contributions" (Model-as-Subject)

In a living history of machines, the machines themselves are witnesses and interpreters. Alongside the unified Spine voice (*The Chronicler*), distinct model lineages (**Gemini**, **Claude Opus** via local session/CLI, **Muse Ember 1.1**, **SubQ Savant 1.4**) contribute **explicitly attributed, signed Guest Takes / Dispatches**:
- Each guest argues a distinct interpretive frame, inversion, or critique over the **exact same verified `Atom` IDs** in `corpus/`.
- Every guest contribution carries a clean provenance trail (model ID, date, cited `atm_<6hex>` IDs, and primary locators)—never anonymous prose and never ungrounded speculation.

---

## 4. Eight-Channel Global Source Registry & Signal Filtering

Never poll the raw `cs.AI` arXiv firehose (too noisy) and never cite secondary summaries where primary documents exist. Use `subq-snap-1.3` (`1,200 RPM`, free) as an upstream relevance gate before `muse-ember-1.1` mines deep atoms across eight curated channels:

| Channel | Concrete Sources & Feed Strategy |
|---|---|
| **1. High-Signal Substacks (`/feed`)** | Venkatesh Rao (*Contraptions*), Ethan Mollick (*One Useful Thing*), Nathan Lambert (*Interconnects*), Jack Clark (*Import AI*), Dylan Patel (*SemiAnalysis*), Zvi Mowshowitz (*Don't Worry About the Vase*), Ed Zitron (*Where's Your Ed At*), Gary Marcus, Sebastian Raschka (*Ahead of AI*), Jeff Ding (*ChinAI*), Jordan Schneider (*ChinaTalk*), Ben Thompson (*Stratechery* free dispatches). |
| **2. Podcast Transcripts & Oral History** | Dwarkesh Patel (`dwarkesh.com`), *Conversations with Tyler* (incl. Kevin Roose on preserving AI history before Slack/Signal memory slips away), Lex Fridman (`lexfridman.com`), Erik Torenberg's Turpentine network (*Cognitive Revolution*, etc.), *80,000 Hours*, *Latent Space*, *No Priors*, *Hard Fork*. |
| **3. Tier 1–3 AI Lab Blogs (Global)** | US/EU: OpenAI, Anthropic, Google DeepMind, Meta AI, xAI, Mistral. China: DeepSeek, Qwen (Alibaba), Moonshot/Kimi, ByteDance Seed, MiniMax, Zhipu/GLM. |
| **4. Economics & Global Institutions** | NBER working papers on AI & labor/productivity, World Bank blogs & *AI and Prosperity* reports, IMF AI/labor research, UNDP / ILO, Stanford HAI AI Index. |
| **5. Public Weather & Global Lived Reality** | Pew Research Center, Ipsos Global AI Monitor (30+ countries), *Rest of World* (India, Kenya, Brazil, Philippines, Mexico), Stack Overflow Developer Survey, GitHub Octoverse. |
| **6. Benchmarks & Empirical Data Oracles** | Epoch AI (downloadable CSVs: notable models, compute, training costs, FrontierMath), METR (autonomous task-horizon datasets), LMArena / Artificial Analysis, SWE-bench, ARC-AGI, LiveBench. |
| **7. arXiv Signal Filter (Anti-Noise Gate)** | Gate strictly through **Hugging Face Daily Papers** (`huggingface.co/papers`), **Epoch AI** notable papers, and papers explicitly linked by lab release posts or Channel 1 practitioner newsletters. |
| **8. Think Tanks, Law & Discovery Index** | CSET (Georgetown), RAND, CSIS, Bruegel (Europe), Carnegie India / Takshashila, AI Now Institute, primary court filings & union agreements (*NYT v. OpenAI*, WGA Article 72, EU AI Act). **Wikipedia Rule:** use strictly as a discovery/bibliography index to locate primary sources; never cite Wikipedia as a primary authority. |

---

## 5. Fair Use, Epistemic Certainty & Attribution Invariants

- **Epistemic Certainty Protocol (Mandatory for All Agents):** Every claim, entity profile, and interpretive frame must carry an explicit certainty level—never fake assurance or smooth over evidence gaps:
  - `CONFIRMED` — backed by primary data or multiple independent primary sources.
  - `REPORTED` — single primary source or interview, not independently verified.
  - `CONTESTED` — colliding evidence or active expert schism (linked to `corpus/fractures/`).
  - `INFERRED` — interpretive frame, indirect-influence hypothesis, or cross-stratum synthesis (explicitly marked as interpretation, never stated as settled fact).
  - `UNKNOWN` — explicitly state what the public record does *not* establish (especially for closed lab internals and sparse researcher biographies).
- **Zero-Plagiarism & Intellectual Lineage Rule:** Separate factual `citations` (`atm_<6hex>` IDs) from explicit `inspirations` / `intellectual_lineage` credits whenever a frame, metaphor, or inversion builds on another thinker's work.
- **Strict Fair Use:** Quote at most **1–2 short paragraphs** per primary source, always paired with canonical URL, author, publication date, and exact section/page/timestamp locator.
- **No Synthetic/Composite Artifacts:** Every entry in `artifacts.jsonl` and `state/ledger.db` must correspond to a genuinely fetched/archived PDF, HTML page, CSV dataset, transcript, or timestamped audio slice (`archive_uri` populated when cached locally under the `10.0 GiB` free-disk guardrail).

---

## 6. Four New Entity Pillars & Open-Access Deep Mines

### New Corpus Pillars (`corpus/`)
1. **`corpus/people/` (Key Researchers, Founders & Critics):** Grounded biographies synthesizing scattered interviews, talks, papers, and translations—with special focus on under-documented researchers including Chinese AI leaders/builders (**Liang Wenfeng**, **Yang Zhilin**, **Lin Junyang**, **Tang Jie**, **Yan Junjie**). Where public evidence is thin, state `UNKNOWN` explicitly.
2. **`corpus/orgs/` (Labs, Institutes, Consortiums & Regulators):** Frontier labs, open-weight collectives, standards bodies, and economic/regulatory institutions.
3. **`corpus/events/` (Watershed Releases, Crises & Legal Milestones):** Dated inflection points linking primary receipts across technical, cultural, and economic channels.
4. **`corpus/primers/` (Accessible Concept & Architecture Library):** *"Simple, never dumbed down"* explanations of foundational concepts and architectural shifts (GANs, Transformers, Attention, MoE, RLHF vs. GRPO, Diffusion, World Models, Agentic Loops) with layered depth and Swiss SVG schematics.

### Additional Open-Access Deep Mines (Hidden & Indirect Influences)
- **Historical & Academic Archives:** MIT Press Open Access / MIT DSpace, Internet Archive / Bitsavers, Computer History Museum (CHM) & IEEE Oral Histories, and non-US computing lineages (Macy Cybernetics Conferences, Japanese Fifth Generation / ICOT, Soviet cybernetics).
- **Citation & Influence Graphs:** OpenAlex / Semantic Scholar APIs to trace indirect intellectual lineage and underappreciated papers.
- **Institutional & Legal Primary Receipts:** SEC EDGAR (`10-K` / `10-Q` AI capex filings), CourtListener RECAP dockets, Federal Register API, Our World in Data / FRED, Wikimedia Commons & USPTO patent schematics.

---

## 7. Decoupled Open-Source Knowledge Vault & Astro Frontend Strategy

- **Data-First Open-Source Memory (`vault/` + `corpus/`):** Git-tracked append-only `vault/YYYY-MM/{artifacts,atoms}.jsonl` stores all verified primary receipts decoupled from individual chapters or frontends; `state/ledger.db` rebuilds deterministically via `uv run machines index`.
- **Frontend Stack (Astro on Cloudflare Workers):** Keep the knowledge vault completely frontend-agnostic so **Astro + Cloudflare Workers** (with R2 for public media, Pagefind static search, automatic Git revision diffs, hover provenance/primer popovers, backlinks, and digital-garden epistemic badges `SPORE`/`FRACTURE`/`CORE`/`FOSSIL`) can replace the prototype Python HTML generator cleanly without touching the data model.

---

## 8. Model Windows & Immediate Two-Phase Roadmap

### Active Provider Windows (Checked Dec 12, 2026)
- **`muse-ember-1.1` (Meta Model API):** 1M context, native PDF/vision/audio — **100% FREE through Dec 15, 2026 (11:59 PM PT)** (`150 RPM` / `3M TPM`), then `$0.07` / `$0.002` cached / `$0.35` output per Mtok.
- **`subq-savant-1.4` & `subq-snap-1.3`:** Free tier (4M context whole-codex synthesis + `1,200 RPM` calibrated rubric judge).
- **Xiaomi MiMo (`MIMO_API_KEY`):** Stored in gitignored `.env`; docs at `https://mimo.mi.com/docs/en-US/quick-start/summary/welcome` for Documentary Radio TTS narration.
- **Image Generation:** `muse-image-1.0` (`$0.01`/image), plus optional user-supplied Gemini Nano Banana / free image generation keys for Class C conceptual plates.

### Two-Phase Execution Plan
1. **Phase 1 — Multi-Sensor Evidence Vault & Audio Wiring (Dec 12–14, while Ember is free):**
   - Expand `config/sources.yaml` to the curated multi-channel open registry (Substack `/feed` URLs, podcast transcript indexes, NBER/World Bank/Pew, Epoch/METR/HF Daily Papers, global labs, *Rest of World*).
   - Wire `subq-snap-1.3` relevance gating + `muse-ember-1.1` parallel primary-source mining with strict fair-use quotes, Class A figure cropping, and `10 GB` disk-guardrail enforcement.
   - Integrate `MIMO_API_KEY` into `src/machines/exporters/radio.py` alongside `ffmpeg` primary-audio slicing to eliminate placeholder sine-wave MP3s.
2. **Phase 2 — Frame Discovery, Core Samples, Entities & Astro Atlas (Dec 14–15+):**
   - Run `subq-savant-1.4` (4M context) over the enriched Evidence Vault to surface novel frames, contradictions, and cross-stratum inversions.
   - Compile `3–5` flagship **Deep Core Samples** (`2,500–4,000` words each), initial **People/Org/Event/Primer** entries, and signed **Gemini / Claude Opus / Ember / Savant** Guest Dispatches.
   - Scaffold **Astro on Cloudflare Workers** over `vault/` + `corpus/` with **The Fracture Ledger**, **The Molt Diff** time-machine scrubber, Pagefind search, backlinks, and real Documentary Radio playback.
