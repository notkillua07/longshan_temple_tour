# Applying CAG to the Longshan Temple Tour Agent

How this project applies the method of *"Don't Do RAG: When Cache-Augmented Generation is All You Need for Knowledge Tasks"* (Chan et al., WWW '25; reference code github.com/hhhuang/CAG), what we measured, and what we learned. Numbers come from runs on the team laptop (RTX 3060 Laptop GPU, 6 GB VRAM) on 2026-12-09. Section 6 is filled in by the evaluation stage.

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
| Model weights on GPU | 2.88 GB, loads in about 6 s |
| Knowledge preloaded | **9,110 tokens** (31,210 characters) |
| Cache file | **249 MB** |
| Building the cache (once) | **2.6 to 2.9 s** |
| Reloading the cache from disk (later runs) | **0.2 s** |
| Answer time for a short answer | about **1.3 to 1.8 s** (only ~30 new tokens are processed per question, not 9,110) |
| Cache length after every answer | back to exactly 9,110 (checked after each answer) |
| Same question asked twice | identical answer (greedy decoding, clean reset) |

Automated checks (`uv run pytest -m slow`, using a tiny test model): the cache returns to the knowledge length after each answer; a question asked after another one gets exactly the same output as when asked alone; the saved cache file reloads to the same answers. **3 of 3 pass.**

## 4. What it took to make the method work on a laptop

- **The cache API changed since the reference code.** In transformers 5.27 the CAG repo's way of truncating the cache no longer exists, and `DynamicCache.crop()` now takes a *negative* number of tokens to remove. We crop with `cache.crop(knowledge_len - current_len)`.
- **One pass over 9k tokens did not fit a 6 GB GPU.** The attention matrix alone needed 3.6 GB. We feed the knowledge in 1,024-token chunks into the same cache (chunked prefill): the same cache, about 8x smaller peak memory.
- **Windows-specific:** optional "hub kernels" in transformers 5 need `triton`, which doesn't exist on Windows; they are switched off.
- **No full-precision 3B model fits 6 GB**, so the team uses the 1.5B model locally (the 3B model needs 4-bit loading).

## 5. Early results (stage 4.2, local 1.5B model)

| Question | CAG | RAG | GraphRAG |
| --- | --- | --- | --- |
| Q1: founding year and origin | correct | correct | correct |
| Q2: attendants of the childbirth goddess and the other protector in that hall | **wrong hall** | correct | right path, names the wrong protector |
| Q4: hall for exams and the deity that is a horse | right hall, wrong horse | wrong hall | **fully correct** |

**Finding:** with a small (1.5B) model, reading 9,000 tokens at once is hard; it mixes up facts that sit far apart in the text. GraphRAG's short, focused context does better on multi-hop questions. CAG's strength is speed and simplicity: no retrieval step, and answers in about 1.5 s after a one-time 3 s preload.

### Larger model through Gemini (for answer quality)

The same CAG prompt (all 9,110 tokens of knowledge plus the question) was also run on Google's hosted Gemini model, `gemini-3.6-flash`. It answered Q1 and Q2 fully correctly, including the hall and Chitou Furen. On the second question Gemini reported **7,005 of 9,058 prompt tokens served from its own cache**: Google's *implicit* context caching applies the same idea as CAG on the server side. Gemini's *explicit* caching (upload the knowledge once, refer to it by name) returned "not found" for our API keys, so it could not be used. Because the hosted cache cannot be built, inspected, timed or truncated by us, **the local engine remains the faithful implementation of the paper**, and Gemini is used to compare answer quality.

## 6. Evaluation (to be filled in by `eval/run_eval.py`)

All 9 test questions through CAG, RAG and GraphRAG: entity hit rate, BERTScore F1 against the gold answers (as in the CAG repository), hop correctness for GraphRAG, latency.

## 7. Limitations

- The knowledge must fit the model's context window; ours (~9k tokens) fits easily, but a much larger knowledge base would not.
- A small local model reads long contexts poorly (section 5); quality depends strongly on model size.
- The cache is tied to one model and one knowledge text: any change to either means rebuilding it (cheap here: about 3 s).
