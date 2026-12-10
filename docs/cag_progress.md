# Applying CAG to the Longshan Temple Tour Agent

How this project applies the method of *"Don't Do RAG: When Cache-Augmented Generation is All You Need for Knowledge Tasks"* (Chan et al., WWW '25; reference code github.com/hhhuang/CAG), what we measured, and what we learned. Numbers come from runs on the team laptop (RTX 3060 Laptop GPU, 6 GB VRAM) on 2026-12-09. Evaluation results (sections 5 and 6) are from 2026-12-10.

## 1. The method in one paragraph

Instead of retrieving passages for each question (RAG), CAG puts **all** the knowledge in the model's context **once**, runs the model over it, and keeps the resulting key/value cache (the model's internal memory of that text). For each question it appends only the question, generates the answer on top of the cached knowledge, then **truncates the cache back** to the knowledge length so the next question starts clean. No retriever, no retrieval errors; the cost is a one-time preload and a context that must fit the model.

## 2. How the paper's steps map to our code

| Paper step | Our implementation (`agent/engines/cag.py`) |
| --- | --- |
| Collect the knowledge | The temple knowledge base (`longshan_knowledge.md`, source-tagged), plus the knowledge graph's 167 asserted relations written as sentences ("Shier Pozhe is an attendant of Zhusheng Niang Niang. [B]"), plus a short orientation note. |
| Preload into the KV cache | The knowledge goes in the system message of the model's chat template; one pass over it builds a `DynamicCache`. |
| Store the cache | Saved to `cache/kv_<model>_<hash>.pt`. The hash covers the model, its precision and the exact knowledge text, so a changed knowledge base never reuses an old cache. |
| Answer by appending the question | Only the question (plus the visitor's current tour scene) and the assistant-turn tokens are fed after the cache; greedy decoding. |
| Reset the cache | After every answer the cache is cropped back to the knowledge length, so questions never leak into each other. |
| Evaluate with BERTScore | Reused in the evaluation stage (`--similarity bertscore` idea). |

## 3. Measurements (Qwen2.5-1.5B-Instruct, bf16, local GPU)

| What | Value |
| --- | --- |
| Model weights on GPU | 2.88 GB |
| Knowledge preloaded | **9,110 tokens** (31,210 characters) |
| Cache file | **249 MB** |
| Building the cache (once) | **about 3 s** (2.6 to 3.4 s) |
| Reloading the cache from disk (later runs) | **0.2 to 0.5 s** |
| Cache length after every answer | back to exactly 9,110 |
| Same question, separate runs of the program | identical answers (27 of 27 in the evaluation) |

What the cache saves is the reading: without it, every question would first spend those 3 seconds re-reading the knowledge. It does not make CAG the fastest engine here. Every generated word still looks back over 9,110 cached tokens, so in the evaluation CAG's median answer took 6.1 s, against 4.5 s for RAG and 3.2 s for GraphRAG, whose prompts are much shorter. (Answer lengths differ too, so this is not a pure speed test.)

Automated checks (`uv run pytest -m slow`, using a tiny test model): the cache returns to the knowledge length after each answer; a question asked after another one gets exactly the same output as when asked alone; the saved cache file reloads to the same answers. **3 of 3 pass.**

## 4. What it took to make the method work on a laptop

- **The cache API changed since the reference code.** In transformers 5.27 the CAG repo's way of truncating the cache no longer exists, and `DynamicCache.crop()` now takes a *negative* number of tokens to remove. We crop with `cache.crop(knowledge_len - current_len)`.
- **One pass over 9k tokens did not fit a 6 GB GPU.** The attention matrix alone needed 3.6 GB. We feed the knowledge in 1,024-token chunks into the same cache (chunked prefill): the same cache, about 8x smaller peak memory.
- **Windows-specific:** optional "hub kernels" in transformers 5 need `triton`, which doesn't exist on Windows; they are switched off.
- **No full-precision 3B model fits 6 GB**, so the team uses the 1.5B model locally (the 3B model needs 4-bit loading).
- **Reproducible answers need reproducible input.** The evaluation showed answers changing between runs although decoding is greedy. The knowledge-graph library returns facts in a different order each time the program starts, so the preloaded text differed and the cache was rebuilt. The facts are now sorted, and a test compares four separate runs.

## 5. Evaluation (2026-12-10)

Nine test questions with gold answers, each sent to all three engines. Every answer was read and judged, because automatic scores can't see a false claim next to a correct name. The judging was done by the AI assistant that built the agent; **a team member should confirm it before presenting** (all answers and reasons: `eval/results/comparison.md`).

### Small local model (Qwen2.5-1.5B), all 9 questions

| | CAG | RAG | GraphRAG |
| --- | --- | --- | --- |
| **Correct** | 4 | **5** | 1 |
| Partly correct | 2 | 2 | 4 |
| Wrong or no answer | 3 | 2 | 4 |
| BERTScore F1 | 0.886 | 0.896 | 0.886 |
| Median answer time | 6.1 s | 4.5 s | 3.2 s |

### Larger hosted model (Gemini 3.5 Flash-Lite), the 5 slide questions

| | CAG | RAG | GraphRAG |
| --- | --- | --- | --- |
| **Correct** | **5 of 5** | **5 of 5** | 4 of 5 (the fifth: "I don't know") |
| The local model on the same 5 | 1 of 5 | 2 of 5 | 1 of 5 |

### What we learned

1. **The reader matters more than the method.** With the same knowledge and the same prompts, the larger model got almost everything right whichever engine it used. The small model usually *had* the fact in front of it and misread it.
2. **CAG never misses a fact, but a small model can get lost in 9,000 tokens.** All of CAG's mistakes were reading errors. It did well when the answer sits in one line of the text (Q1, Q5, Q6, Q7) and badly when facts from different places must be combined (Q2, Q3, Q9).
3. **GraphRAG did worst with the small model**, for two different reasons. Sometimes the fact was out of reach: it lies 3 steps away (Q5), isn't in the graph (Q6), or is stored as a source conflict the engine doesn't read (Q8). Twice the model then invented an answer. At other times the right path was found but the sentence written from it was wrong (Q2, Q3, Q9). Its advantage is that the path can be shown and checked.
4. **BERTScore hardly separates good from bad here**: all averages are within 0.01 of each other, and a made-up answer still scored 0.865. (The CAG repository's `bertscore` option is in fact a sentence-embedding similarity, so we report both.)

An earlier version of this page said GraphRAG does better on multi-hop questions. That came from three questions and did not hold up on the full set.

## 6. CAG on the hosted model

The same CAG prompt also ran on Gemini. In an early test, 7,005 of 9,058 prompt tokens were served from Google's own cache: *implicit* context caching applies the same idea as CAG on the server. Its *explicit* caching (upload the knowledge once, refer to it by name) was not available to our API keys. A hosted cache can't be built, inspected, timed or truncated by us, so **the local engine remains the faithful implementation of the paper**, and Gemini shows what the same method does with a stronger reader.

## 7. Limitations

- The knowledge must fit the model's context window; ours (~9k tokens) fits easily, but a much larger knowledge base would not.
- A small local model reads long contexts poorly (section 5); quality depends strongly on the model.
- The test set is small: 9 questions, so one answer moves a score by 11 points, and the hosted model ran on only 5. Two GraphRAG features were added after looking at Q6 and Q9, so those two are not an independent test of it.
- The cache is tied to one model and one knowledge text: any change to either means rebuilding it (cheap here: about 3 s).
