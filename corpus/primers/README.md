# Accessible Technical Primers (`corpus/primers/`)

"Simple, never dumbed down" architectural and conceptual plates explaining foundational mechanisms (GANs, Transformers, Attention, MoE, RLHF vs. GRPO, Diffusion, World Models, Agentic Loops).

## Schema Contract (`corpus/primers/<slug>.json`)

- `slug`, `term`, `category` (`architecture | training | evaluation | systems | theory`)
- `epistemic_status`: `SPORE | FRACTURE | CORE | FOSSIL`
- `plain_intuition`: crisp 1–2 paragraph mental model for any curious reader
- `exact_mechanism`: technical breakdown with equations/dimensions and primary paper locators
- `limitations_and_failure_modes`: honest constraints (`AUDIT` perspective)
- `svg_plate`: optional Swiss vector schematic path (`figures/<slug>.svg`)
- `atom_ids`, `foundational_artifacts`, `updated_at`
