# Design & Visual Philosophy — The Book of the Machines

> **Core Ethos:** *Pure class. Architectural restraint. Zero nostalgia cosplay, zero beige parchment, zero glowing neon brains.*

Think **1970s MIT Press cybernetics monographs** meets **Josef Müller-Brockmann's Swiss grid**, **Dieter Rams**, **Edward Tufte**, and **Stripe Press**.

---

## 1. Color Architecture (Strict Monochrome + One Signal Hue)

No oatmeal, no sepia, no warm parchment gradients, no soft purple/teal SaaS blurs, no drop-shadow cards.

| Token | Light Edition (Gallery Paper) | Dark Edition (Carbon Room) | Role |
|---|---|---|---|
| `--surface` | `#FAFAFA` | `#09090B` | Primary reading ground |
| `--surface-rail` | `#F4F4F5` | `#111113` | Marginalia / archive rail subtle contrast |
| `--ink` | `#0A0A0B` | `#F4F4F5` | Primary literary Spine text |
| `--ink-muted` | `#52525B` | `#A1A1AA` | Marginalia body, captions, colophon metadata |
| `--ink-fossil` | `#71717A` | `#71717A` | Superseded "Ghost Ink" / fossilized consensus strata |
| `--rule` | `#E4E4E7` (`1px`) | `#27272A` (`1px`) | Structural hairlines — *rules divide space, never boxes/shadows* |
| `--signal` | `#FF3B00` (International Vermilion) | `#FF440A` | **The sole chromatic accent:** active mutations, schism markers, critical data trajectories |

---

## 2. Typographic System & Asymmetric Talmudic Grid

Three voices, three typographic registers, zero decorative clutter:

1. **The Spine (Narrative Prose):** High-contrast editorial serif (`Newsreader`, `Source Serif 4`, or `Iowan Old Style` in `.epub`). `18.5px–20px`, line-height `1.68`, strict `62–66ch` measure.
2. **The Marginalia (Lens Glosses & Schisms):** Crisp neo-grotesque sans (`Geist` or `Inter`), `13.5px`, line-height `1.52`, flush-left ragged-right.
3. **The Apparatus (Coordinates, Timestamps, Citations, Metrics):** Tabular monospace (`JetBrains Mono` or `IBM Plex Mono`), `11.5px`, uppercase tracking `0.06em` for stratum headers (`STRATUM I · 1956.08`, `01:14:22`, `arXiv:2501.12948`).

### The 3-Column Swiss Talmudic Layout (Desktop Web)
- **Column 1 — Coordinate Rail (`14%`):** Temporal stratum, paragraph index, provenance dot/count, fossil generation indicator.
- **Column 2 — The Spine (`54%`):** Uninterrupted literary reading column. No inline `[atm_...]` clutter—provenance lives in quiet superscript hairlines (`¹`) linked to the sidecar apparatus.
- **Column 3 — The Chorus Rail (`32%`):** Lens annotations (*Systems Builder*, *Long-Durée Historian*, *Ethnographer*, *Adversarial Auditor*) anchored vertically to the exact paragraph they interrogate, separated only by a `1px` vertical hairline and a `2px` `--signal` tick when a **Schism** occurs.

---

## 3. Visual Hierarchy (Three Permitted Visual Classes Only)

### Class A — Authentic Primary Artifacts (50% of Visuals)
- High-DPI crops of actual paper figures, original patent/circuit schematics (e.g., Rosenblatt's 1958 Mark I Perceptron wiring, Shannon's 1950 Theseus relay diagram, original ArXiv loss curves), and archived UI screenshots.
- Treated like museum photography: clean `1px` `--rule` frame, exact monospaced archival plate caption (`PLATE 04.2 — SOURCE: ARXIV:2501.12948, P. 4`).

### Class B — Deterministic Programmatic Vector Diagrams (35% of Visuals)
- Generated directly as clean **SVG** (never raster AI-hallucinated charts!).
- Pure `#0A0A0B` ink hairlines (`1px–1.5px`), `#71717A` reference baselines, and `#FF3B00` focal trajectories on transparent/white ground.
- Used for: benchmark saturation curves, compute/token economics sparklines, lexicon semantic-drift timelines, idea genealogy DAGs, and Prophecy Scoreboard timelines.
- Identical crisp SVG embeds cleanly into both the static web site and the nightly `.epub`.

### Class C — Minimalist Constructivist Frontispieces via `muse-image-1.0` (15% of Visuals — Chapter Openers Only)
- **One plate per chapter maximum.**
- **Strict Visual Prompt Grammar:**
  - *Ground:* Stark pure white (`#FFFFFF`) or pure matte carbon black (`#0A0A0B`), **60%+ negative space**.
  - *Language:* Swiss geometric constructivism, architectural photogram, high-contrast black-ink technical stipple, or Bauhaus mechanical abstraction, with at most **one** razor-sharp `#FF3B00` vermilion geometric element.
  - *Categorically Forbidden:* Sepia/parchment textures, Victorian Steampunk gears, glowing blue neural brains, humanoid android faces, cinematic depth-of-field slop, or embedded text labels.
