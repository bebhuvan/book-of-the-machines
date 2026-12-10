---
name: botm-prose-and-visuals
description: >-
  Literary craft guide (4-pass unhobbled drafting without negative prompt checklists)
  and Swiss minimalist visual/SVG rules for The Book of the Machines.
  Read before drafting or editing any book prose, marginalia, SVG diagram, or chapter plate.
---

# Unhobbled Literary Craft & Swiss Minimalist Visuals

## 1. How We Achieve Great Prose Without Hobbling the Model

Adding long lists of `"DO NOT use word X, DO NOT write structure Y"` degrades LLM attention, induces stiff defensive phrasing, and kills cadence. Instead:

1. **Separate Research, Writing, Citation, and Critique into 4 Passes:**
   - **Pass 1 (Dossier):** Assemble concrete facts, sensory anchors (rooms, machines, hardware specs, dates, dollar figures), verbatim quotes, and intellectual stakes.
   - **Pass 2 (Unhobbled Literary Draft):** Feed *only* the Dossier + **affirmative craft direction** + a short rhythmic exemplar. **No inline `[atm_...]` citation brackets in the writer prompt.** Let the prose breathe.
   - **Pass 3 (Sidecar Provenance Binder):** A separate structured call maps each sentence of the finished prose to its exact `atm_<hash>` IDs (`enum`-constrained). Any ungrounded factual assertion is surgically rewritten or trimmed.
   - **Pass 4 (External Taste Judge):** `subq-snap-1.3` (`/v1/systemone`) or a separate Critic call grades `synthetic_cadence`, `concrete_density`, and `marginalia_orthogonality`. Only paragraphs that miss the bar get a targeted rhythm pass; redundant margin notes are dropped silently.

2. **Affirmative Literary North Star (What TO Do in Pass 2):**
   - **Lineage:** Richard Rhodes (*The Making of the Atomic Bomb*), John McPhee (*Basin and Range*), Tracy Kidder (*The Soul of a New Machine*), Stanisław Lem (*Golem XIV*).
   - **Lead with the artifact:** Start scenes and sections on a physical detail, an exact measurement, a line of terminal output, or a dated spoken sentence—let abstraction emerge from particulars.
   - **Earn drama through juxtaposition:** Put the 1956 summer proposal next to the 1973 funding freeze; put the math equation next to the App Store download chart. Let the reader feel the voltage without theatrical adjectives.
   - **Musical sentence architecture:** Alternate longer, propulsive clauses that trace a mechanism end-to-end with short, dry declarative landings.
   - **Marginalia rule:** A Lens speaks in the right rail *only* when it brings a mechanism, historical receipt, human testimony, or methodological audit absent from the Spine.

## 2. Swiss Minimalist Visual Rules (Zero Beige, Zero Slop)

- Follow `docs/DESIGN_SYSTEM.md` strictly:
  - **Surfaces:** `#FAFAFA` (light) / `#09090B` (dark). **No sepia, no parchment, no oatmeal.**
  - **Ink & Rules:** `#0A0A0B` ink, `1px` `#E4E4E7` hairlines, **one** signal accent: `#FF3B00` (International Vermilion).
  - **Charts & Timelines:** Always render deterministically as clean vector **SVG** (`1px–1.5px` strokes, tabular monospace labels, direct series labeling instead of cluttered legends).
  - **`muse-image-1.0` Chapter Frontispieces:** Pure white (`#FFFFFF`) or matte carbon (`#0A0A0B`) ground, 60%+ negative space, Bauhaus / Swiss geometric constructivism or razor-sharp technical line/photogram abstraction with a single `#FF3B00` focal accent, zero text inside raster images.
