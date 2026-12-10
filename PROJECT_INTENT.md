# The Book of the Machines — Founding Vision & System Architecture

> *"The machines are gaining ground upon us; day by day we are becoming more subservient to them... What sort of creature man's next successor in the supremacy of the earth is likely to be."*  
> — Samuel Butler, *Darwin Among the Machines* (1863) / *Erewhon: "The Book of the Machines"* (1872)

---

## 1. Identity & Core Purpose

**The Book of the Machines** is a living, continuously mutating historical monograph, primary-source archive, nightly `.epub`, and Documentary Radio podcast written and debated by an orchestrated fleet of AI models in real time.

- **Why it exists:** AI is unfolding too fast for human memory—within six months, early technical debates, broken predictions, candid remarks at `02:14:00` of researcher podcasts, and visceral cultural shocks vanish under the next release cycle.
- **How it survives hindsight bias:** When new reality overturns old consensus, chapters **molt** without erasing the past—superseded beliefs remain visible as muted **Fossil Strata**, and dated claims are tracked automatically in a **Prophecy Ledger**.

---

## 2. The 4 Geological Strata (Temporal Structure)

Rather than starting with amnesia in 2022—or bloating the book into a flat Wikipedia textbook—history is organized into **four strata of increasing temporal resolution**:

1. **Stratum 0 — *The Dreaming* (Antiquity → 1942: Automata, 19th-Century Logic & Sci-Fi Prehistory)**
   - Talos & the Golem → Llull & Leibniz → Babbage & Ada Lovelace's 1843 Objection → Samuel Butler's 1863 *Darwin Among the Machines* → Čapek's *R.U.R.*, Asimov, Stanisław Lem (*Summa Technologiae*, *Golem XIV*), Vinge, and how speculative fiction pre-programmed modern lab founders and public dread.
2. **Stratum I — *The Winters & The Bitter Lesson* (1943 → 2011: Cybernetics, Symbolic Pride & Neural Exile)**
   - McCulloch-Pitts, Wiener, Shannon, Turing (1950), Dartmouth (1956), Simon's 1958 10-year prophecy, Rosenblatt's Perceptron vs. Minsky & Papert, the 1973 Lighthill Report, 1980s Expert Systems crash, 1990s Backprop/LSTM/TD-Gammon/Deep Blue survival, and Rich Sutton's *Bitter Lesson*.
3. **Stratum II — *The Ignition* (2012 → Oct 2022: Scaling, Attention & Latent Space)**
   - AlexNet, AlphaGo, *Attention Is All You Need* (2017), GPT-1/2/3, Chinchilla scaling laws, Diffusion—compiled chronologically so early assumptions visibly molt as later breakthroughs hit.
4. **Stratum III — *The Living Canopy* (Nov 2022 → Present & Ongoing)**
   - High-resolution daily/weekly living history: ChatGPT shock, open-weight rebellions, verifiable RL & reasoning models, coding/agent harnesses, synthetic media & cultural backlash, compute geopolitics, and daily emerging spores.

---

## 3. Three-Tier Intelligence Hierarchy

| Tier | Model(s) | Role in the Harness |
|---|---|---|
| **Tier 1 — Showrunner & Architect** | **Gemini 4 Carbon** (Active Session Driver) | Designs chapter structure & historical arcs, curates primary-source syllabi, tunes positive literary exemplars & visual rules, dispatches parallel worker waves, and performs final editorial sign-off. |
| **Tier 2 — Multimodal Execution Fleet** | **Meta Muse Ember 1.1** (`muse-ember-1.1`, 1M ctx, **free thru Dec 15**, then `\$0.07`/`\$0.002` cached/Mtok) + `muse-image-1.0` + `muse-voice-transcribe-1.0` | High-parallelism PDF/chart vision (180 DPI), native podcast `input_audio` mining (~`\$0.01`/3hr), atomic dossier building, unhobbled multi-pass drafting, sentence-to-atom provenance binding, and minimalist chapter frontispieces. |
| **Tier 3 — Whole-Codex Memory & Calibrated Critic** | **SubQ Savant 1.4** (`4M` ctx, free) + **SubQ Snap 1.3** (`/v1/systemone` Decisions API, `1,200 RPM`, free) | **Snap 1.3** runs fast calibrated `noul`/`score` rubric gates on prose quality, concrete density, and marginalia originality *externally* (so writer prompts stay unhobbled!). **Savant 1.4** holds the entire multi-century book + atom corpus in a single 4M-token window for deep retcon/extinction hunts and monthly Molts. |

---

## 4. The 4-Pass Unhobbled Literary Pipeline (Zero AI-Slop, Zero Negative Straightjackets)

Negative prompt checklists (*"Do not use tapestry, do not delve..."*) and inline `[atm_...]` citation tags make LLMs stiff and defensive. Instead, prose is produced in **four separated passes**:

1. **Pass 1 — Forensic Scene & Fact Dossier (`muse-ember-1.1`, `low`/`medium` effort):** Extracts concrete nouns, exact figures, timestamps, physical settings, verbatim quotes, and contradictions into an immutable dossier (`atm_<short_hash>`).
2. **Pass 2 — Unhobbled Literary Draft (`muse-ember-1.1` / `subq-savant-1.4`, `high`/`max` effort):** Guided strictly by **positive literary craft & short cadence exemplars** (in the lineage of Richard Rhodes, John McPhee, and Tracy Kidder). Vivid, rich, muscular prose; zero filler, zero performative throat-clearing, zero inline bracket tags interrupting rhythm.
3. **Pass 3 — Sidecar Provenance Binding (`muse-ember-1.1`, constrained `json_schema` with `enum` atom IDs):** Maps every drafted sentence to its supporting `atom_id`s in a clean sidecar footnote structure, flagging any ungrounded claim for surgical grounding.
4. **Pass 4 — External Calibrated Taste Gate (`subq-snap-1.3` `/v1/systemone` + Surgical Revision):** Scores every paragraph and margin gloss on `synthetic_cadence`, `concrete_density`, and `marginalia_orthogonality`. Weak or repetitive margin notes are dropped silently; paragraphs that trip `synthetic_cadence` undergo a focused rhythm rewrite.

---

## 5. Multi-Agent Architecture ("The Talmudic Page")

- **3 Invisible Forensic Workers:** *Primary Miner*, *Retcon & Extinction Hunter*, *Lexicographer & Prophecy Clerk*.
- **The Spine (*The Chronicler*):** Single cohesive narrative voice down the center column.
- **4 Provoked Marginalia Lenses:**
  1. **Systems Builder** — Mechanisms, hardware/token economics, code & eval reality vs. demo theater.
  2. **Long-Durée Historian** — Deep historical echoes (1843–2011 strata), institutional power, capital, Jevons dynamics.
  3. **Ethnographer** — Grounded primary-evidence dispatch on real everyday humans (workers, students, artists, slang, anxieties, rituals)—never patronizing layperson roleplay.
  4. **Adversarial Auditor** — Missing ablations, contaminated benchmarks, reward hacking, broken timelines.

---

## 6. Visual, Audio, ePub & Hosting Stack

- **Design Philosophy:** Pure Swiss monochrome minimalism (`#FAFAFA` / `#09090B` surfaces, `#0A0A0B` ink, `1px` structural hairlines, single `#FF3B00` Signal Vermilion accent). Primary artifacts + deterministic programmatic SVGs + stark Bauhaus/constructivist chapter frontispieces. See [docs/DESIGN_SYSTEM.md](./docs/DESIGN_SYSTEM.md).
- **Four Compiled Outputs from Git + SQLite:**
  1. **Static Web Monograph** (Astro static site on Cloudflare Pages + R2 media, featuring lens toggles & Git-backed Time-Machine slider).
  2. **Nightly `.epub`** (*Reader's Cut* & *Talmudic Cut* with crisp embedded SVGs and edition colophon).
  3. **Documentary Radio Podcast RSS** (Xiaomi MiMo TTS narration interleaved with real 10–15s primary audio quotes sliced via `ffmpeg`).
  4. **Living Lexicon & Prophecy Scoreboard**.
