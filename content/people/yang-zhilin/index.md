---
schema_version: '2.0'
collection: people
slug: yang-zhilin
name: Yang Zhilin
native_name: 杨植麟
region: Beijing, China
affiliation_history:
- Tsinghua University
- CMU
- Recurrent AI
- Moonshot AI (Kimi)
epistemic_status: CORE
certainty_summary: REPORTED
updated_at: '2026-12-12'
---

**Yang Zhilin is identified in the brief with Tsinghua University, CMU, Recurrent AI, and Moonshot AI, the Beijing lab behind Kimi. The verified dossier contains no primary biographical source documenting his education, titles, or dates. Its only direct trace of his work is architectural: by October 2026, Chinese large-model designs were reported to mix Kimi's linear attention in some layers with DeepSeek's sparse attention in others. Around that trace sits a dense, datable record of the rival Alibaba/Qwen ecosystem and the constraints—chips, venture fragility, overseas cloud dependence, and U.S.-China misperception—within which a Beijing builder operated.**

## Trajectory & Technical Record

On 22 July 2025, the Qwen blog announced Qwen3-Coder as its most agentic code model to date, presenting the flagship first. The flagship, Qwen3-Coder-480B-A35B-Instruct, was a 480-billion-parameter Mixture-of-Experts model—only 35 billion parameters active for any given token, the rest held in reserve—with 256,000 tokens of native context, the stretch of text it could hold in working memory at once, and 1 million tokens with extrapolation methods. Two days later, on 24 July 2025, Qwen-MT appeared via the Qwen API as qwen-mt-turbo, built on Qwen3 and trained on trillions of multilingual and translation tokens to make translation faster without making it dumber.

The material world around Yang Zhilin's Kimi was therefore not empty. On 18 August 2025, Qwen-Image-Edit, built on the 20B Qwen-Image model, fed an input image simultaneously into Qwen2.5-VL for visual semantic control, Qwen2.5-VL being the vision-language model that reads what is in the picture, and into a VAE Encoder for visual appearance control, the encoder that preserves how the picture looks, extending Qwen-Image's text rendering from generation into precise editing. On 22 September 2025, Qwen3Guard arrived, the Qwen family's first safety guardrail model, built on Qwen3 foundation models and fine-tuned for safety classification to screen both prompts and responses, returning risk levels and categorized classifications on the token stream.

Against that crowded bench, Kimi's presence in the dossier is spare and physical: a choice of layer. A ChinAI report dated 5 October 2026 states that some layers follow Kimi's linear attention approach while others mix in DeepSeek's sparse attention. Linear attention is the architectural bet Kimi is identified with in that sentence—attention computed in a form that scales linearly rather than quadratically with sequence length—and its adoption by other Chinese architectures is the one place where Yang's named affiliation leaves a verified fingerprint in the material provided. No founding date, training budget, cluster size, or internal Moonshot decision is documented in the dossier. The fingerprint matters because it is not a press claim. It is a component, lifted into other people's machines.

## Underappreciated & Indirect Influences

Jeffrey Ding, in ChinAI #379 dated 26 October 2026, reframed the 'Chinese AI only makes trash TV' narrative through his earlier misperception spiral thesis from ChinAI #292: Chinese researchers overestimate how coherent and coordinated U.S. technology strategy is, while U.S. researchers overestimate how coherent and coordinated Chinese AI policy is. That mutual inflation shaped the pressure under which Beijing labs were read abroad. At home, Liu Xiaoqing of IT Juzi framed 2026 Chinese venture capital around embodied AI and practices counter to common sense, arguing the ecosystem was far too fragile. Hardware imposed a harder limit: ChinAI #384, dated 7 December 2026, reported insufficient evidence that domestic Chinese chips could yet compete with Nvidia for training, where raw performance, interconnect, and cluster stability are stringent, even after Alibaba's CEO said on a November earnings call that next Qwen models would train on T-Head/Pingtouge chips; Enflame derived 84% of 2025 revenues from Tencent, and Illuvatar CoreX saw revenue rise while overall gross margin fell as its lower-margin inference segment grew fastest. Overseas, companies such as NetEase Games and Bilibili relied heavily on Amazon, which commanded nearly 80% of the market share for data processing services supporting Chinese companies' international expansion. A November 2026 controversy over an Indian model promoted as 'Made in India' while depending on Qwen 3.5 showed the opposite failure: provenance collapsing under a wrapper.

## What the Public Record Does Not Show

- **UNKNOWN:** Yang Zhilin's birth date, birthplace, and biographical details
- **UNKNOWN:** Dates, degrees, and advisors for his time at Tsinghua University and CMU
- **UNKNOWN:** His founding role, title, and dates at Recurrent AI
- **UNKNOWN:** His founding role, title, and dates at Moonshot AI
- **UNKNOWN:** The specific authorship of Kimi's linear attention approach within Moonshot AI
- **UNKNOWN:** Kimi model training budgets, compute budgets, cluster sizes, and undisclosed lab internals
- **UNKNOWN:** Moonshot AI founding date, funding history, and internal decision-making
- **UNKNOWN:** Any primary-source confirmation of Yang Zhilin's current title or responsibilities
