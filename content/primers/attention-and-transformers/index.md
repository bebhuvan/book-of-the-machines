---
schema_version: '2.0'
collection: primers
slug: attention-and-transformers
term: Attention & The Transformer Architecture
category: architecture
epistemic_status: CORE
certainty_summary: CONFIRMED
updated_at: '2026-12-12'
---

## The Intuition

On 12 June 2017, in Mountain View, eight Google researchers posted arXiv:1706.03762v7 and removed the loop that had defined sequence learning. An RNN, and its gated descendant the LSTM, read a sentence the way a man reads a ledger, one token at a time, carrying a hidden state forward and hoping the ink from page one had not faded by page fifty. Self-attention abolished the march. Every token was allowed, in a single layer, to look at every other token at once and decide, by measured compatibility, how much of each to take in. The Query is the question a token asks, the Key is the label it advertises to others, and the Value is the substance it hands over when it is chosen. At a table, that is conversation reduced to arithmetic: ask, match, fetch.

![Attention & The Transformer Architecture Architecture Schematic](figures/attention-and-transformers.svg)

## Exact Mechanism

Physically, no token is handed a Query directly. Each input vector x, of dimension d_model = 512, is multiplied by three learned projection matrices, W_Q, W_K and W_V, to produce Q = x W_Q, K = x W_K and V = x W_V. For token i, its Query vector is dotted against the Key vector of every token j; the dot product is a literal similarity score accumulated over 64 dimensions. Noam Shazeer's normalization divides by 1/sqrt(d_k), because for large d_k dot products grow large in magnitude and push softmax into regions where it has extremely small gradients. The scores become weights through Attention(Q, K, V) = softmax(Q K^T / sqrt(d_k)) V, a weighted sum of Values, with -infinity masking where causality forbids looking ahead. Eight heads run in parallel in this work, h = 8, each with d_k = d_v = d_model/h = 64, so different heads can track syntax, coreference and position by different matches, then concatenate and reproject. Position, lost when recurrence was discarded, is injected by parameter-free sinusoidal encodings, sines and cosines of different wavelengths added to each embedding. Because there is no step-to-step dependency, the whole n by n score matrix is a single GPU matrix multiplication, and a token pair separated by a thousand words is one operation apart, not a thousand recurrent steps through which an LSTM gradient must survive. The paper states the result plainly: based solely on attention mechanisms, dispensing with recurrence and convolutions entirely, the model achieved 28.4 BLEU on WMT 2014 English-to-German, over 2 BLEU above prior ensembles, and 41.8 BLEU on English-to-French, after 3.5 days on eight NVIDIA P100 GPUs.

## Limitations & Failure Modes

The price is written in Table 1: Self-Attention Complexity per Layer: O(n^2 d). Double the context length n and the pairwise matrix quadruples in entries before dimension is even counted. That trade was a triumph at sentence length, where parallel matrix multiplication saturated GPU warps and shortened the computational path between distant tokens from O(n) to O(1). At document length it becomes the wall: for n = 100,000, one head forms 10 billion scores, and memory for the matrix, and later the KV cache of Keys and Values retained for generation, grows until long context breaks on cost, latency and memory rather than on intelligence. The ablations in Table 3 expose further cliffs baked into the design. Single-head attention was 0.9 BLEU worse than the best setting, while 32 heads shrank d_k to 16 and degraded compatibility scoring. Removing dropout, P_drop = 0.0, crashed dev BLEU from 25.8 to 24.6. Learned positional embeddings tied sinusoids at 25.7 versus 25.8 BLEU, and neither delivered true unbounded length extrapolation, because position had to be supplied artificially once the recurrent clock was removed.
