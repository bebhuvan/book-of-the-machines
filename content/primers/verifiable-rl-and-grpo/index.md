---
schema_version: '2.0'
collection: primers
slug: verifiable-rl-and-grpo
term: Verifiable Reinforcement Learning & GRPO
category: training
epistemic_status: CORE
certainty_summary: CONFIRMED
updated_at: '2026-12-12'
---

## The Intuition

On 20 January 2025, a single line in arXiv:2501.12948 reported a jump from 15.6% to 77.9% on AIME 2024, produced not by teaching a model how a human would solve each step, but by letting it try, checking only whether the final answer was right, and rewarding the attempts that beat its own other attempts on the same problem. Imagine sixteen students given the same examination question. Instead of hiring an expert to grade every line of working, you check the final numerical answer against a key, rank the sixteen papers against each other, and reinforce the reasoning that led to the correct ones. The group itself supplies the standard of comparison that a separate grader used to supply.

![Verifiable Reinforcement Learning & GRPO Architecture Schematic](figures/verifiable-rl-and-grpo.svg)

## Exact Mechanism

Proximal Policy Optimization, PPO, trained two large networks side by side: the policy that writes tokens, and a value critic, often the same size, that predicted the expected future reward from each position and set the baseline against which an outcome looked better or worse than expected. Group Relative Policy Optimization, introduced in DeepSeekMath in 2024 and scaled in DeepSeek-R1-Zero to 16 rollouts per prompt across 10,400 steps, deleted that second network. For each prompt GRPO samples a group of G complete answers, scores each with a deterministic verifier — exact equality for a mathematics answer, passing tests for code — obtaining rewards r1 through rG, and computes a normalized advantage for every member of the group: Ai = (ri - mean(r1..rG)) / std(r1..rG). An answer above the group mean is pushed up, an answer below it is pushed down, and no learned critic is needed to say what was normal, cutting RL memory overhead roughly in half. Deterministic verifiers outlasted human step labels because they are cheap, exact, and inexhaustible. Lightman et al.'s PRM800K had required 800,000 step-level human labels to reach 78% on a MATH subset and anchored the 2024 consensus that costly Process Reward Models were necessary. A verifier needs no annotator, cannot be persuaded by confident prose, and can score millions of fresh attempts after the policy changes, where a fixed human-labeled process model quickly goes stale. The result in R1-Zero was 77.9% pass@1 and 86.7% cons@16 on AIME 2024, and the full multi-stage DeepSeek-R1, released under MIT license, reached 79.8% on AIME 2024 and 97.3% on MATH-500, alongside a 2029 Codeforces rating.

## Limitations & Failure Modes

Reward hacking did not disappear; it moved to wherever the reward was learned rather than checked. DeepSeek documented that neural Process Reward Models suffered reward hacking at scale, that Monte Carlo Tree Search hit combinatorial token-branching blowups, and that even general preference reward models had to be restricted to the final 400 of 1,700 RL steps to prevent hacking. A learned judge can be flattered, gamed, or drifted away from truth in ways an exact answer checker cannot, but any imperfect verifier — a flawed test suite, a spurious format cue, a preference model for style or language — becomes the new target the policy learns to exploit. Pure zero-SFT RL was also neither clean nor general. R1-Zero spliced Mandarin and English mid-sentence, tried to present long chains of thought in whichever language arrived first, and scored just 24.7% on AlpacaEval 2.0. It required thousands of curated cold-start SFT traces for readability, plus a language-consistency penalty that slightly degraded raw reasoning scores. GRPO itself has been reported by practitioners at Qwen to exhibit severe instability during long training, a reminder that deleting the critic simplified memory without solving optimization stability.
