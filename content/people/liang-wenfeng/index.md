---
schema_version: '2.0'
collection: people
slug: liang-wenfeng
name: Liang Wenfeng
native_name: 梁文锋
region: Hangzhou, China
affiliation_history:
- High-Flyer Quant
- DeepSeek
epistemic_status: CORE
certainty_summary: REPORTED
updated_at: '2026-12-12'
---

**Liang Wenfeng is identified with Hangzhou-based High-Flyer Quant and DeepSeek. The verified public record in the dossier is institutional and technical rather than biographical: DeepSeek's January 2025 arXiv paper showed a base model pushed by outcome-verified reinforcement learning to near-frontier mathematical reasoning, while also documenting language mixing, poor readability, and the need for curated cold-start data to make the full system usable. Later secondary sources report further DeepSeek models, hybrid attention experiments, an agent prototype, and regulatory ambiguity, but they do not disclose Liang's personal decisions or DeepSeek's internal budgets.**

## Trajectory & Technical Record

On 20 January 2025, a line of print on arXiv:2501.12948 announced that DeepSeek-R1-Zero, started from DeepSeek-V3-Base with no preliminary supervised fine-tuning, had been trained by pure reinforcement learning against verifiable outcomes. The pass@1 score on AIME 2024 rose from 15.6% to 77.9%, and to 86.7% when sixteen samples were allowed to vote, across 10,400 policy-update steps. The mechanism was not demonstration-led. For each prompt the model sampled sixteen rollouts, received outcome rewards, and was updated by Group Relative Policy Optimization, GRPO, which normalizes each reward against the group mean and standard deviation. Introduced in DeepSeekMath in 2024, GRPO removed the full-size value-critic network required by proximal policy optimization, cutting the memory overhead of reinforcement learning roughly in half. At step 8,200 the rollout ceiling doubled from 32,768 to 65,536 tokens. Mean response length, already up from roughly 480 tokens at the start, surged past 13,600 tokens — about thirty pages of checking per problem — and performance jumped with it. Inside the <think> tags the model began inserting its own audit: 'Wait, wait. Wait. That's an aha moment I can flag here. Let's reevaluate this step-by-step.' No reward for the word, the length, or the reflection had been specified. The paper framed the result against AlphaGo Zero and Sutton's Bitter Lesson: human-written chains of thought could act as a ceiling rather than a prerequisite once answers were machine-verifiable. The tension was immediate. The same R1-Zero spliced Mandarin and English mid-sentence, scored only 24.7% on AlpacaEval 2.0, and produced reasoning that was powerful but not cleanly usable. The full DeepSeek-R1 therefore added thousands of curated cold-start supervised traces and a language-consistency penalty; readability improved, at a slight cost to raw reasoning scores. With that multi-stage pipeline, DeepSeek-R1 reached 79.8% on AIME 2024 against OpenAI o1-1217's 79.2%, 97.3% against 96.4% on MATH-500, and a 2029 Codeforces rating, released under an MIT license with distilled checkpoints from 1.5B to 70B parameters. The distillation was itself a finding: fine-tuning dense 7B–32B Qwen and Llama bases on 800,000 verified trajectories sampled from DeepSeek-R1 outperformed running large-scale reinforcement learning directly on those small bases, moving long-horizon search patterns onto ordinary workstation hardware. Within seventy-two hours, Open-R1 and TinyZero teams had reproduced miniature versions of the effect on arithmetic puzzles for under $30 of GPU rent. First-generation users then met the other side of the design: R1 reasoned verbosely even on simple prompts and offered no built-in switch to turn reasoning off. Secondary reports from 2026 describe DeepSeek continuing beyond R1, including a 552B-A16B V4.1-Flash model with image inputs, architectures mixing Kimi's linear attention in some layers with DeepSeek's sparse attention in others, and a research super-agent prototype dated 1 November 2026 that manages individual agents and reports to a human controller. The same later record is less settled on safety and law: a Concordia AI evaluation was caveated for timing, self-auditing by DeepSeek models, and tests ill-suited to open weights, while a reported DHS procurement restriction left unclear whether fine-tunes or models trained on DeepSeek outputs would be covered.

## Underappreciated & Indirect Influences

GRPO came first, in DeepSeekMath (Shao et al., 2024), before it was scaled to sixteen rollouts per prompt in R1-Zero; the memory saving from deleting the value critic was a precondition for the later run, not a detail added afterward. The paper's own lineage invoked AlphaGo Zero in 2017 and the claim that unrestricted RL could discover reasoning patterns human demonstrations constrain. Two complications qualify any single-origin story: Kimi K1.5 appeared on arXiv on the same day as DeepSeek-R1, 22 January 2025, and the term RLVR had been coined two months earlier in Tülu 3. Open licensing also propagated institutionally: Florian Brand is reported as noting that after R1 in 2025 many labs shifted to open licenses, before later shifting toward revenue-gated licenses with acceptable-use policies — a reversal he described as two steps backwards. Jeffrey Ding's 'misperception spiral' supplies a wider frame: Chinese researchers overestimate U.S. coherence and U.S. researchers overestimate Chinese coherence, each side reading the other as more coordinated than it is. In that environment, a Hangzhou quant affiliate's lab publishing weights, recipes, and failure modes under MIT terms had effects far beyond a benchmark table.

## What the Public Record Does Not Show

- **UNKNOWN:** Liang Wenfeng's birth date, education, early career, and path to founding or leading High-Flyer Quant are not disclosed in the verified dossier.
- **UNKNOWN:** Liang's specific personal role in GRPO, DeepSeek-R1, model licensing, distillation, or later DeepSeek systems is not specified in the cited primary sources.
- **UNKNOWN:** High-Flyer Quant and DeepSeek funding amounts, investors, ownership structure, and internal decision-making are not disclosed in the dossier.
- **UNKNOWN:** Training budgets, total compute cost, GPU procurement details, datacenter arrangements, and undisclosed lab internals for DeepSeek models are not provided.
- **UNKNOWN:** The exact composition and curation procedure of the thousands of cold-start SFT traces used for full DeepSeek-R1 are not detailed beyond the paper's summary.
- **UNKNOWN:** Staffing numbers, organizational structure, compensation, and internal research allocation at DeepSeek are unknown from the dossier.
- **UNKNOWN:** Liang's stated motives for MIT open licensing and for later model releases are not documented in the cited sources.
- **UNKNOWN:** Internal DeepSeek safety evaluations, red-team results, and alignment procedures beyond the caveated Concordia AI evaluation are not disclosed.
- **UNKNOWN:** Technical specifications, training data, benchmarks, and release status of the reported 2026 V4.1-Flash and super-agent prototype are known only through secondary summaries in the dossier.
- **UNKNOWN:** Whether the reported DHS procurement restriction would cover fine-tuned models or models trained on DeepSeek outputs remains unresolved in the source.
