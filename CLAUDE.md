# CLAUDE.md — Longshan Temple Tour Agent

Working notes for Claude Code on this project. The full brief is [claude_code_prompt.md](claude_code_prompt.md); this file records what has been done, decisions taken, and gotchas found.

## Ground rules (from the brief)

- Do **not** modify `longshan_ontology_kg/` or `third_party/CAG/`. If the KG must change, stop and ask first. `scripts/pipeline.py` is a script, not a module; never import or edit it.
- Code reads the KG only through `KG_DIR` (default `longshan_ontology_kg`).
- Work in stages (brief section 4). **After each stage, stop and let the user verify**, telling them what to do and what they should see.
- No hosted LLM APIs, no training/fine-tuning. Greedy decoding everywhere.
- Never commit `.env` or tokens.

## Environment

- Windows 11, Python 3.12, uv 0.13. GPU: RTX 3060 Laptop, **6 GB VRAM**; 15.7 GB RAM.
- `uv sync` installs torch 2.11.0+cu128 (from the PyTorch cu128 index, see `pyproject.toml`), transformers 5.27.0.
- **TLS gotcha:** on this machine OpenSSL can't verify GitHub/PyPI certificates. Use `uv ... --system-certs` and `git -c http.sslBackend=schannel clone ...`.
- Context7 MCP is not authorized in this environment, so library APIs were checked against the installed package source instead.

## Data notes

- The zip `data/longshan_ontology_kg.zip` was extracted to `longshan_ontology_kg/` at the project root (committed, minus `__pycache__`).
- `data/eval_questions.csv` (loose copy at the root) is **older** than `longshan_ontology_kg/data/eval_questions.csv`: Q5 says `depictsFrom` instead of the KG's real relation `depictsCharactersFrom`, and Q7's path differs. Code uses the `KG_DIR` copy. `data/longshan_knowledge.md` is identical in both places.
- **KG update (2026-12-09, from `new_update/`)**: the zip, folder and brief were replaced with the team's new versions. `longshan_knowledge.md` and `eval_questions.csv` did not change.
  - `kg/longshan_full.ttl` loads as **1423 triples**; `kg/longshan_kg.ttl` has **811** asserted triples.
  - New `tour/scenes.json`: 18 panoramas `{id, label, spaces[], note, match}`. They are also in the KG as `lst:TourScene` (`res:scene_<id>`) with `lst:sceneId` and `lst:depictsSpace`. Verified: every `spaces` entry is a KG node with a label, and the KG scene ids equal the file's. This file is the single source of truth: the backend serves it via `GET /scenes`, and the web page must not copy it.
  - Scene ids referenced in the brief: `tianshang-shengmu-hall-1/-2/-3` (all → whole `res:tianshang_hall`, so never claim which statue is in which view), `guansheng-yuelao-hall` (→ `guansheng_hall` + `yuelao_hall`), `outside-temple` (→ `lungshan_temple`, general answers only).
  - New nodes `souvenir_shop`, `side_gate`, `restroom` come from the team (source tags `TOUR`, `MAP2`), not the brochure. The KG knows only their location; say so.
  - **Source tags:** the KG's `lst:sourceTag` values are B, W1, T1, T2, N4, TOUR, MAP2. `TOUR` and `MAP2` are **not** in the knowledge base's `## Sources` list. Valid citation tags = KB tags ∪ KG source tags.
  - `neo4j_edges.csv`: 354 edges (29 are `depictsSpace`). Graph ML must drop `TourScene` and `SourceDocument` nodes.
  - `reports/multihop_queries.json` now has 9 queries, including "figures visible in panorama 'Guan sheng dijun - Yue lao hall'". All 9 return their expected rows.

## API gotchas found

- **transformers 5.27 `DynamicCache.crop(n)`**: `n` must be **≤ 0** and means "remove |n| tokens"; a positive value raises `ValueError`. To reset to the knowledge length use `cache.crop(knowledge_len - cache.get_seq_length())`. The CAG repo's `clean_up()` (slicing `kv.key_cache[i]`) no longer works: caches are now `cache.layers[i].keys/values`.
- `DynamicCache(ddp_cache_data=[(k, v), ...])` rebuilds a cache from tensors; that is safer to save/load than pickling the cache object.

## Progress log

### Stage 0: setup (done)
- `git init` existed with no commits → first commit of the files already here on `main`; branch `feature/longshan-tour-agent` created.
- Cloned https://github.com/hhhuang/CAG into `third_party/CAG/` (commit 5c0d8ed), read-only reference, git-ignored (not vendored).
- `pyproject.toml` (uv, `package = false`), `.python-version`, `uv.lock`, `.gitignore` (`.env`, `cache/`, `.venv/`, `third_party/`, ...), `.env.example`.

### Stage 4.1: environment and data (done, awaiting user verification)
- `agent/config.py`: `Settings` from env / `.env`, with paths inside `KG_DIR`.
- `agent/kg.py`: `load_full_graph()`, `run_query()` (adds `lst:`, `res:`, `rdfs:`, `skos:`, `dcterms:` prefixes). Running `uv run python -m agent.kg` prints the triple count and runs every query in `reports/multihop_queries.json` against its expected rows: all 8 OK.

- User verified stage 4.1 (`uv` OK).

### KG / brief update applied (done)
- Replaced `longshan_ontology_kg/`, `data/longshan_ontology_kg.zip` and `claude_code_prompt.md` with the versions from `new_update/`, then removed `new_update/` (its `scenes.json` is identical to `tour/scenes.json`). Re-ran `python -m agent.kg`: 1423 triples, 9/9 queries OK.
- Brief changes to apply in later stages: 18 scenes from `KG_DIR/tour/scenes.json` (no `web/scenes.example.json` any more), `GET /scenes` endpoint, scene tests (all 18 resolve; `guansheng-yuelao-hall` → two halls), Yue Lao answer names the Tiger Gate / Drum Tower side and scene `guansheng-yuelao-hall`, and graph ML drops `TourScene`/`SourceDocument`.

### Stage 4.2: engines (code written, model runs blocked by low memory)
- User committed the first half of this work as `0deaf61 "Update 1.1 Fix scenes"` (config, kg, knowledge, llm, text, types, engines/base, engines/cag) after a session crash.
- Modules: `agent/text.py` (pipeline `norm`/`words`, tags, BM25 tokens), `agent/types.py` (`AgentResult`, `Turn`, `EngineUnavailable`), `agent/kg.py` (`KnowledgeGraph`: res:-only triples, entity linking, scenes, claims, sentences, 2-hop neighbourhood without hubs, paths, recommendations), `agent/knowledge.py` (chunks with tag inheritance, BM25 / optional dense retrieval, similarity, CAG text), `agent/llm.py` (device/dtype pick, optional 4-bit, chat templates, greedy generate, lazy `get_llm()` that keeps load errors), `agent/engines/{base,cag,rag,graphrag}.py`, `agent/cli.py` (`--context-only` shows retrieval without the LLM), `agent/tests/test_cag_cache.py` (slow).
- Entity linking decisions: exact pass before fuzzy pass (fuzzy n-grams swallowed qualifiers: "Lugang Longshan Temple" linked to this temple); short forms of figure names without titles ("Guanyin", "Huatuo"); KG ids as exact-only aliases ("guan_yu" → "Guan Yu"); "the/this temple" → `lungshan_temple`; another place before/after "Longshan Temple" → `other_temple` (not linked); Jinan/Fujian qualifiers → `lungshan_jinan`. Blessing domains are linked only through `DOMAIN_KEYWORDS` (so "weather" in an off-topic question doesn't link `dom_weather`).
- CAG edge sentences carry tags (shared `dcterms:source` of both ends), so CAG can cite KG facts.
- GraphRAG context order: seed paths + recommendation chains → seed literals → level-1 facts → neighbours' literals → level-1 structure (partOf/locatedIn) → level 2; cap 60.
- Gotcha: the tiny test model's Llama-2 chat template folds the system message into the first user turn, so a system-only prefix renders empty; the test sets its own template, and `CAGEngine` raises if the knowledge isn't in the rendered prefix.
- Gotcha: transformers 5.27 warns `past_key_values` is deprecated in `forward` (renamed `cache`, removal in 5.40); still works.
- **Blocker (2026-12-09 ~22:30), resolved by a restart:** after the crash the machine had only ~2.5 GB of commit memory free, and the weight download and pytest died out of memory. After the restart: 6 GB RAM free; the Qwen2.5-1.5B download (3.6 GB) took 4 min. Model loading streams weights straight to CUDA (`device_map="cuda"`) to keep the RAM peak low.
- **Gotcha: hub kernels.** transformers 5 swaps in Liger "hub kernels" on CUDA, which import `triton` (not available on Windows) → model load failed. `agent/config.py` sets `USE_HUB_KERNELS=NO` by default (before transformers is imported).
- **Gotcha: CAG prefill OOM.** One forward pass over 9014 tokens needs a ~3.6 GB attention matrix → CUDA OOM on 6 GB. `CAGEngine._build` now does chunked prefill (1024 tokens per chunk into the same cache).
- `finalize()` keeps valid inline tags ("per [T2]" stays readable), drops invented ones, strips the model's own "Sources:" (also mid-line), appends one canonical `Sources:` line.

#### Stage 4.2 results (Qwen2.5-1.5B-Instruct, bf16, RTX 3060 6 GB)
- Model: weights 2.88 GB on CUDA, loads in ~6 s. CAG knowledge = **9014 tokens** (30,869 chars: KB + 167 asserted-edge sentences). Cache file `cache/kv_Qwen--Qwen2.5-1.5B-Instruct_03ef7f44d652a6c4.pt` = **246.5 MB**; built in 2.9 s, reloaded from disk in 0.2 s. Cache length is back at 9014 after every answer; the same question gives the same answer twice.
- CAG latency ~1.3-1.8 s for short answers (≈30 new tokens processed per question instead of 9k), up to ~10 s for long ones.
- Q1: all three engines correct. Q2: RAG correct; GraphRAG has the right hops (`shier_pozhe -attendantOf-> zhusheng`, `chitou -enshrinedIn-> tianshang_hall <-enshrinedIn- zhusheng`) but names Zhusheng instead of Chitou as the protector (the KG has no "protects women" description for Chitou); CAG wrong (says Wenchang Dijun Hall). Q4: GraphRAG fully correct (Wenchang Dijun Hall, Ma Ye `mountOf` Wenchang); RAG says "front hall"; CAG calls Wenchang Dijun the horse. The 1.5B model struggles to read a 9k-token context: a finding for the evaluation.
- Slow tests (`uv run pytest -m slow`): 3 passed (tiny model: cache back to knowledge length, second question = asked alone, cache file reloads).
- Still to do for 1.2: the Yue Lao answer doesn't say "Tiger Gate / Drum Tower side" yet (the KB says "west"; the left/right convention lives in the scenes notes). Plan for 4.3.

### Stage 4.3: router and API (in progress)
- `agent/router.py` (rules 1-7 in order, sessions with pending clarify), `agent/app.py` (FastAPI: `/ask`, `/health`, `/config`, `/scenes`; model + CAG cache warm up in a background thread; `EngineUnavailable` → HTTP 503 with a clear message).
- **Off-topic similarity changed from raw BM25 max to BM25-weighted word coverage (0..1)**: raw BM25 max separated badly (on-topic "How should I worship?" 1.78 vs off-topic "rain today" 5.18, "debug JavaScript code" 4.05). Coverage = idf-weighted share of the question's content words found in the KB/KG vocabulary (prefix stems 4-6 letters). `OFFTOPIC_THRESHOLD=0.6`; with `EMBED_MODEL`, cosine vs `OFFTOPIC_EMBED_THRESHOLD=0.35`. On a 30-question probe: 12/14 on-topic kept (misses: "What should I wear?", "Which festivals are celebrated?"), 13/16 off-topic refused (leaks: translate, New York time, rain today, movie → go to CAG, which says it doesn't know).
- Router details: claim topics count as linked (they are `lst:Claim` nodes); "they/them/it/there" are not ambiguous; another temple named and nothing else linked → refusal; scene-resolved deictic questions are rewritten to name the hall's namesake ("(Here that means Tianshang Shengmu (Mazu, Tianhou), the namesake of Tianshang Shengmu Hall.) Briefly: who is..."); without it the 1.5B model named Shunfenger or answered nothing.
- "Where is X?" answers get a code-built line from the KG: place, side (west → Tiger Gate / Drum Tower side, from the descriptions along enshrinedIn/partOf) and the best tour scene, plus [TOUR].
- CAG knowledge gained an "Orientation" section (west/left = Drum Tower / Tiger Gate side), so the cache was rebuilt (new hash, 9110 tokens).
- curl results so far: 1.1 cag ✓, 1.2 cag ✓ (with location line), 1.3 graphrag (right hops, answer partly muddled by the 1.5B model), 1.4 graphrag ✓, 1.5 cag ✓ after the rewrite, 1.6 claims ✓ ×3, 1.8 clarify → completed by graphrag ✓, 1.9 refusal ✓ ×3 (weather, coding, Lugang), 1.10 cag says it can't identify the painter.
- **User asked (2026-12-09) about switching to a hosted Gemini model** to save the GPU; this conflicts with brief 2.2 ("Don't use any hosted LLM API") and the KV-cache CAG method, so the decision was put back to the user.

#### User decision: Gemini as quality backend, local CAG kept for the paper (2026-12-09)
- User: keep the local CAG (the paper method they present) and record its progress for the presentation; also make Gemini available for quality; "if Gemini has CAG capability, scrap the local model"; then "just use the 3.6 model"; then "wait for the 5 requests per minute".
- **Not scrapped:** Gemini's *explicit* context caching (`caches.create` / `caches.list`) returns **404 for both API keys the user gave** (keys start `AQ.`, not the usual AI Studio `AIza`), for every model, although `models.list` says the models support `createCachedContent`. Only *implicit* caching works (observed 7005 of 9058 prompt tokens cached). The hosted cache can't be built, timed, inspected or cropped, so the local `CAGEngine` stays as the reference implementation. The user was told; a different (AI Studio `AIza...`) key might unlock explicit caching.
- `agent/gemini.py`: `GeminiLLM` (same `chat()` as the local LLM; temperature 0, seed 0, thinking LOW, thought parts dropped, 429 → wait up to `GEMINI_MAX_WAIT` s then a clear 503), `GeminiKnowledgeCache` (explicit cache by display name with TTL, falls back to implicit and records why). `GeminiCAGEngine` in `engines/cag.py`. `get_engine(name, llm)`; `/ask` accepts `llm: "local" | "gemini"` (extension; response has `llm`: local / gemini / none); `/health` shows `gemini_available`, `gemini_model`, `gemini_cache`. CLI `--llm gemini`.
- Settings: `GEMINI_API_KEY`, `GEMINI_MODEL` (default `gemini-3.6-flash`; 3.5 was being routed to 3.6 anyway), `GEMINI_MAX_WAIT`, `ANSWER_LLM` (default `local` in code; **the user's `.env` has `ANSWER_LLM=gemini`, `AGENT_PRELOAD=false`, `GEMINI_MAX_WAIT=60`**). Only the first key is stored in `.env`; the second key (same behaviour) was not stored. Key rotation to get around the free-tier limit was deliberately not built.
- Free tier: **5 requests per minute per model**; the eval must pace Gemini calls.
- **Memory:** with the API server holding torch + Gemini, loading the local model inside the server fails with "paging file is too small" (page file ~6-8 GB, commit limit ~21.8 GB, other apps). The local model works from the CLI on its own. Advise a larger page file (16 GB) if the local model must run inside the server.
- GraphRAG: when nothing links ("the sea goddess"), seeds = entities named in the best KB passage (Q6 → mazu, qianliyan, shunfenger); a class word in the question seeds its members ("bodhisattvas" → Q9 finds Ksitigarbha in Guan Sheng Di Jun Hall with Daoming and Mingong).
- `finalize()`: "I don't know" answers cite no sources.
- Final stage 4.3 curl run (Gemini 3.6 default): 1.1 cag ✓, 1.2 cag ✓ + location line, 1.3 graphrag (hops ✓, answer ✓ mostly), 1.4 graphrag ✓, 1.5 cag ✓ (Mazu first + Taiyin, Zhusheng, Chitou), 1.6 claims ✓, 1.8 clarify → graphrag Shunfenger ✓, 1.9 refusal ✓ ×2 (weather, Lugang), 1.10 cag "I do not know" with no sources ✓. `/health` ok.
- `docs/cag_progress.md`: write-up of the CAG method, its mapping to the code, measurements and findings, for the presentation (section 6 to be filled after the evaluation).
- User verified stage 4.3 with `/health` and two `/ask` requests (2026-12-09). Their PowerShell is 7.3+: `curl.exe -d '{\"...\"}'` breaks there; use `Invoke-RestMethod -Method Post -Uri http://localhost:8000/ask -ContentType "application/json" -Body '{"question":"..."}' | ConvertTo-Json` (works in every PowerShell) in README and the demo script.
- Start-up notice for Gemini caching reduced to one line ("Gemini CAG ready: ..., automatic (implicit) context caching; ...").

### Stage 4.4: web page (done 2026-12-09, awaiting user verification)
Resumed after the pause. User: **the team's LiveTour isn't ready yet.** The page doesn't depend on it: with `LIVETOUR_URL` empty the left side shows "The 360° virtual tour is coming soon. You can already ask the guide..."; with the URL set it loads whatever the tour currently is.
Final checks with Playwright (all with `?tour=off`), screenshots in `docs/screenshots/`:
- `01-answer-sources-hops.png`: scene "Tianshang Shengmu Hall 1", childbirth question → GraphRAG card with Gemini chip, [B], 8 hops, scene buttons.
- `02-compare.png`: Compare on, Q3 (five Wenchang deities) → CAG, RAG, GraphRAG all correct (Guan Sheng Di Jun, Guan Sheng Di Jun Hall); GraphRAG hops = the gold path (`wenchang -memberOf-> wu_wenchang`, `guan_yu -memberOf-> wu_wenchang`, `guan_yu -enshrinedIn-> guansheng_hall`).
- `03-scene-from-url.png`: `?scene=tianshang-shengmu-hall-1` preselects the picker; "Who is this goddess?" → Tianshang Shengmu (Mazu, Tianhou) first, then Taiyin Xingjun, Zhusheng Niang Niang, Chitou Furen, Shier Pozhe.
- `04-mobile-closed.png`, `05-mobile-open.png`: 390 × 844 → floating "Ask the guide" button, full-screen guide with ×.
- Layout fixes: suggestions in one horizontally scrolling row (they took a third of the panel); hop tokens never break inside "-relation->".
- **Gemini free tier is 20 requests per DAY per model** (`GenerateRequestsPerDayPerProjectPerModel-FreeTier`, value 20) on top of 5 per minute; `gemini-3.5-flash` is routed to 3.6 and shares its quota. It ran out during this stage (resets ~16 h later). `gemini-3.5-flash-lite` has its own quota and still worked, so the UI checks ran with `GEMINI_MODEL=gemini-3.5-flash-lite` set only on the test server process (the user's `.env` still says 3.6). `GeminiLLM` now raises a clear "daily free quota used up ... resets in about N h" message instead of "try again in 58177 s".
- **Consequence for 4.5:** the eval needs 27 Gemini calls (9 questions × 3 engines) per model; that doesn't fit one free day on one model. Options to put to the user: run the eval on the local model (the paper method, no quota), split Gemini runs across days/models, or a key with billing.

Done before the pause:
- `web/index.html`, `web/styles.css`, `web/app.js`, `web/config.js` (`apiBase`, default `http://localhost:8000`). Plain HTML/JS, no build; serve with `uv run python -m http.server 5500 --directory web`.
- Left: LiveTour iframe from `GET /config` + `ui=true&hideLTName=true&hideComment=true`, `allow="autoplay; gyroscope; accelerometer"`, `allowfullscreen`. Right: chat panel (mobile ≤ 900 px: full-screen overlay opened by a floating "Ask the guide" button). Scene picker filled from `GET /scenes` (all 18 team names verified in the browser); `?scene=<id>` preselects the scene and opens the guide; picking a scene updates the URL. Answer cards: text (Sources line stripped, shown as chips), engine badge, Gemini/local chip, latency, hops list (GraphRAG), related scenes as "Go to:" buttons that switch the picker. Compare toggle: same question in cag/rag/graphrag side by side (no session). "Answer model" select: server default / Gemini / local. Session id in `sessionStorage`. Suggestion chips. Inline SVG favicon.
- `?tour=off` skips the iframe (tests, screenshots, slow machines).
- CORS default now allows `http://localhost:5500,http://127.0.0.1:5500` (config, `.env`, `.env.example`).
- Checked with Playwright: page loads with no errors from our code (only iStaging's own CSP notices inside the iframe); the real LiveTour loads in the iframe; CORS preflight OK; the picker shows all 18 scenes.
- Gotcha: Playwright screenshots time out (5 s) while the WebGL panorama renders, even element screenshots; use `?tour=off` for screenshots.
- Gotcha: the user's own API server was already on port 8000, so mine failed to bind (exit 3); the page used theirs.

Stage 4.4 check list (all done, see above):
1. With `?tour=off`: pick a scene, ask a question (GraphRAG one, to show hops), screenshot the answer with sources and hops → `docs/screenshots/`.
2. Turn on Compare, ask, screenshot the three answers side by side (Gemini free tier: 3 calls at once fits the 5/min limit).
3. Open `?scene=tianshang-shengmu-hall-1&tour=off`, check the picker is preselected and "Who is this goddess?" answers with Mazu first.
4. Mobile width check (≤ 900 px) of the floating button and overlay.
5. Commit, then tell the user what to do and what they should see.

Next stages after 4.4: 4.5 evaluation + graph ML (pace Gemini calls: 5/min), 4.6 unit tests + README + agent README + demo script.

### Stage 4.5: evaluation and graph ML (done 2026-12-10, awaiting user verification)
- Plan used: main eval on the **local** model (all 9 questions), small Gemini reference on the 5 slide questions. The user's `.env` now has `GEMINI_MODEL=gemini-3.5-flash-lite`.
- Files: `eval/run_eval.py` (answers saved one by one, LLM released before the scoring models load; `--no-bertscore`, `--resume`, `--score-only`, `--llm gemini` paced at 13 s), `eval/metrics.py`, `eval/key_facts.json` (what each question asks for, written before the first run; **don't loosen it to fit results**), `eval/guardrails.json`, `eval/review_notes.json` (verdict + why per answer, keyed by model|question|engine|answer hash, so a changed answer drops its note), `eval/graph_ml.py` + `eval/graph_ml_notes.md` (interpretation, stamped with the graph's node/edge counts). Outputs in `eval/results/`: `comparison.md` (local), `comparison_gemini.md`, `graph_ml.md`, the CSVs.
- **Local result (read and judged by Claude; a team member should confirm):** CAG 4 correct / 2 partial / 3 wrong; RAG 5 / 2 / 2; GraphRAG 1 / 4 / 3 + 1 no answer. Nobody fully right on Q3 and Q8. **Gemini flash-lite on Q1-Q4, Q8:** CAG 5/5, RAG 5/5, GraphRAG 4/5. Guardrails 5/5 turns pass on both. So the reader model matters more than the method; my earlier "GraphRAG is better on multi-hop" (3 questions) did not hold and was removed from `docs/cag_progress.md`.
- **Bug fixed: answers were not reproducible across processes.** rdflib iterates in hash order (per-process seed), so the CAG text, its cache hash and GraphRAG's fact order varied; caches were rebuilt and 1.3 GB of duplicates piled up (deleted). `KnowledgeGraph` now iterates `sorted(g)`; `agent/tests/test_reproducible_prompts.py` compares 4 processes. After the fix 27/27 answers are identical across two runs. Always sort anything read from an rdflib graph or a set before it reaches a prompt.
- **Bug fixed: impossible hop paths.** `path_hop` could start at the wrong end when both ends of the first edge were seeds (Q9). Start is now derived from the path; `agent/tests/test_graph_hops.py` checks every rendered hop is a real KG edge.
- Bug fixed: two "Sources:" lists in a row were not fully stripped (`agent/tests/test_finalize.py`).
- The CAG repo's `--similarity bertscore` is MiniLM sentence-embedding cosine, not BERTScore; both are reported (`bertscore_f1` with roberta-large, `cag_repo_similarity`).
- Known engine gaps, **not fixed on purpose** (fixing them against these 9 questions would be tuning on the test set): GraphRAG depth 2 misses Q5 (3 hops); it ignores `lst:Claim` nodes (Q8; the router's claims route covers it in `mode=auto`); the half-moon axe (Q6) is not in the KG; GraphRAG's prompt doesn't stop the 1.5B model from inventing an answer when the fact is missing.
- **Memory root cause:** the page file is set by hand to 1361 MB initial / 8192 MB maximum, so it grows too slowly for a sudden model load ("paging file is too small"). Fix for the user: initial size 8192 MB or more. The eval ran fine with ~2.4 GB commit free.

### Stage 4.6: tests and docs (done 2026-12-10, awaiting user verification)
- Tests: 142 fast (`uv run pytest`, ~20 s, no model) + 3 slow. `agent/tests/conftest.py` pins every setting to its default so the developer's `.env` can't leak in. 15 deliberate code breakages were all caught.
- Docs: `README.md`, `agent/README.md`, `docs/demo_script.md` (6 Gemini calls). Verified by following the README in a fresh clone (install, data check, tests, API with the local model, page, questions).
- **Windows load failure, real cause and fix:** every byte on the GPU also costs a byte of commit. transformers' `caching_allocator_warmup` reserves the whole model in one block, leaving nothing for the next request before the page file can grow → os error 1455. `agent/llm.py: gradual_gpu_allocation()` skips it on Windows; same peak, loads fine. (A retry loop did not help and was removed; `HF_DEACTIVATE_ASYNC_LOAD` makes no difference; safetensors already uses `pread` on Windows.) This replaces the earlier page-file explanation.
- `CAGEngine._save/_load` go GPU <-> disk layer by layer; the old full CPU copy crashed the process with Llama's 1 GB cache.
- **Llama-3.2-3B-Instruct runs in 4-bit** (brief 2.2): 2.05 GB weights, 8913 knowledge tokens, 975 MB cache built in 6.3 s. Its template trims the system message, so the prefix check compares `knowledge.strip()`. Eval: CAG 2/9, **RAG 8/9**, GraphRAG 4/9 correct (`comparison_Llama-3.2-3B-Instruct.md`); guardrail G4.2 fails because Llama answers "I don't know" (routing is right). `run_eval` no longer overwrites another model's report.
- Router: history resolves "she / the other one" only if the previous question names a figure or place other than the temple; `claim_property` looks at the visitor's own words, not at added context.
- **Memory limit of this laptop:** the local model inside the API plus a browser exhausts commit memory; Chrome crashed and PowerShell couldn't start. Demo with Gemini and `AGENT_PRELOAD=false`.

### Stage 4.7: UI/UX (done 2026-12-10, awaiting user verification)
- **iStaging vrviewer-sdk (link from the user): not used.** A separate viewer from 2018 for building a tour from raw photos; needs a paid krpano licence and an SDK account; it can't control a LiveTour.
- **The tour can be opened at a scene:** LiveTour accepts `index=N` (documented by iStaging, 1-based) and `panorama=<objectId>` (found in its page code; used because it survives reordering). `uv run python -m agent.tour_map` reads the tour's public data, matches panoramas to `scenes.json` by name and writes `web/tour_map.json` (18/18). Only used when its tour id is in `LIVETOUR_URL`. Every move reloads the iframe (`location.replace`, so Back still works); the tour can't report its position (cross-origin, no messages).
- **Layout by the user's wish:** tour full-window; a floating robot button (bottom right, desktop and phone) opens and closes the guide card. Closed by default with a greeting, open with `?scene=` or without a tour. Esc closes, focus returns to the button, a gold dot marks an answer that arrived while closed. Settings icon holds the model menu and Compare. `panobar=false` keeps LiveTour's thumbnail strip folded, otherwise it sits under the button.
- Waiting card with seconds and a reason (Gemini limit / local model loading); Compare fills card by card; paths in words (`GET /labels`, ids on hover, sub-steps hidden, 4 shown); real model names (`GET /config` now also has `default_llm`, `models`).
- **Bug fixed (since 4.4): the hidden "coming soon" text covered the real tour** and caught all clicks, because `display: grid` beat the `hidden` attribute. Missed because every screenshot used `?tour=off`. Now `[hidden] { display: none !important }`. Check UI with the tour on as well.
- **Bug fixed: the visitor's scene misled the engines.** It was in every prompt; with Gemini, CAG said "I don't know" to Q3 every time the scene was another hall. `relevant_scene()` now includes it only when needed. Eval runs had no scene, so the results stand.
- Note for the team: the iStaging name "SIide Gate 2" has a typo; LiveTour shows a cookie banner on first load; the tour's public data includes the owner's e-mail address.

### Report material (2026-12-11)
- User verified stage 4.7 and pushed; `main` and `feature/longshan-tour-agent` were both at `34bd779` on GitHub. Pushing from this session fails (no valid GitHub login in the shell): the user pushes with GitHub Desktop.
- `docs/report/README.md`: figures and text for the report. Neo4j data model and full graph (`scripts/neo4j_figures.py`, drawn from the live database with Graphviz), two Neo4j Browser screenshots. `docs/neo4j/`: `load.cypher` (5.26+, dynamic labels) and instructions; 140 nodes / 354 relationships verified. Claims and fact-to-source links are not in the CSV export, so not in Neo4j.
- **The brochure was not OCRed as far as this project shows.** The original extraction happened in the user's claude.ai chat, which is not available here; never report numbers for it. The PDF (`Downloads/4DB0DA...英文.pdf`, the temple's, not committed) is born-digital with a text layer (2,772 words), so "OCR accuracy" doesn't apply. Five hall names and the deity-to-hall assignment exist only in the map picture. Checked: 16/16 numbers, 27/27 hall assignments; cross-check OCR (`scripts/brochure_ocr.py`, RapidOCR) CER 0.45% at 150 dpi.

### Hints, default scene, button fix (2026-12-12, awaiting user verification)
- The professor asked for **example questions that are always there to click**. `web/hints.json` (team-editable: `general` + per scene). The welcome text lists them all; from the first question on, a "Try asking" row sits above the input (desktop and phone). The row scrolls by touch, mouse wheel, dragging, scrollbar and arrows (`scrollWithMouse()` in `web/app.js`; letting go after a drag doesn't ask the question). Order: hints of the current scene, general ones, already asked ones last. `agent/tests/test_hints.py`: every hint in every scene is never refused or answered with a question. All were also asked to Gemini flash-lite and read; weak ones were replaced (dragon pillars: the answer mixed the bronze pair with the copper pillar; "five Wenchang": the brochure names only four "and others").
- **Default scene** `outside-temple` (`startScene` in `web/config.js`), because the tour starts there; "(choose a scene)" is gone. Consequence: a scene is now always selected, so the router had to change: the street view doesn't resolve "this goddess", and "she / the other one" goes to the conversation first, "this/these" to the scene first.
- **Button bug (reported by the user):** text of the "Go to: ..." buttons touched the edge when it wrapped, because `border-radius: 999px` grows with the height. Fixed radius 18px. Use a fixed radius on every button whose text can wrap.
- Gemini 503 "high demand" is retried after 1, 3 and 6 s (`BUSY_DELAYS`), then a readable message; two hints had failed that way.
- "Where is X?" no longer adds "X is here" when X is itself a place.

## User decisions (2026-12-09)

1. **Model:** use `Qwen/Qwen2.5-1.5B-Instruct` on this laptop (set in local `.env` as `AGENT_MODEL`; the code default stays the brief's `Qwen/Qwen2.5-3B-Instruct`). In fp16 it needs ~3.1 GB, which fits the 6 GB GPU without 4-bit.
2. **LiveTour:** `LIVETOUR_URL=https://livetour.istaging.com/cfd55da3-fcc0-412a-9f1c-93eebf409abd` (in `.env`; also fine to mention in docs since it is the public tour link).
3. **HF token:** the user's read-only token is in `.env` only (git-ignored, verified with `git check-ignore`). Access checked: `meta-llama/Llama-3.2-3B-Instruct` OK. Llama 3B in fp16 won't fit 6 GB VRAM, so test it with `AGENT_LOAD_4BIT=true`.
- Hugging Face Hub downloads work here without extra TLS setup (huggingface-hub uses truststore itself).
