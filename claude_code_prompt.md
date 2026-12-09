If this folder is not a Git repository yet, run `git init` and make a first commit with the files already here. Then create a branch named `feature/longshan-tour-agent` and build the "Longshan Temple Tour Agent" in this project. Before writing code against any library, use the Context7 MCP (if it is installed) to check its current API: transformers (especially `DynamicCache`), rdflib, FastAPI, rank-bm25, sentence-transformers, bert-score. Also check which skills and MCP tools you have that can help, for example Playwright MCP or chrome-devtools-mcp for testing the web page.

## 0. Already provided: do not rebuild

The project already contains the following. Use them as they are and do not rewrite them.

- **Ontology and knowledge graph**: the folder `longshan_ontology_kg/` (unzipped from `longshan_ontology_kg.zip`). Code must read it through the environment variable `KG_DIR` (default `longshan_ontology_kg`); every path below is relative to `KG_DIR`.
  - `ontology/longshan_ontology.ttl`: OWL 2 ontology, prefix `lst:` = `http://example.org/longshan/ontology#`.
  - `kg/longshan_kg.ttl`: asserted triples only (811).
  - `kg/longshan_full.ttl`: ontology + asserted + inferred triples in one file (prefix `res:` = `http://example.org/longshan/resource/`). Load this one for GraphRAG.
  - `kg/neo4j_nodes.csv`, `kg/neo4j_edges.csv`, `kg/longshan_kg.graphml`: the same graph in other formats. Each edge has `kind` = `asserted` or `inferred`.
  - `data/longshan_knowledge.md`: the knowledge base (about 20,700 characters, roughly 5k tokens). Facts carry source tags such as `[B]` (temple brochure) or `[W1]` (Wikipedia), either at the end of the line or once for a whole section (the deity section says "[B] unless tagged otherwise"). The tag meanings are listed under `## Sources` at the end of the file.
  - `data/eval_questions.csv`: 9 test questions with gold answers and KG paths (2 single-hop, 6 multi-hop, 1 source conflict). `kg_path` uses KG ids and relation names, e.g. `shier_pozhe -attendantOf-> zhusheng`; it is `n/a` for Q8.
  - `reports/multihop_queries.json`: SPARQL queries with their expected result rows. The queries are stored **without** PREFIX lines; prepend `lst:`, `res:` and `rdfs:` prefixes before running them.
  - Useful KG facts for the agent: figures are linked to halls with `lst:enshrinedIn`; names and aliases are `rdfs:label` and `skos:altLabel`; each entity's sources are `dcterms:source` → a node with `lst:sourceTag` ("B", "W1", ...). Conflicting values are `lst:Claim` nodes on `res:lungshan_temple` (via `lst:hasClaim`) with `lst:claimProperty` (`openingHours`, `incense`, `bellDrumTiming`), `lst:claimValue` and `lst:claimSource`. Halls have inferred `lst:recommendedFor` → `lst:BlessingDomain` (e.g. `res:dom_learning`, `res:dom_marriage`, `res:dom_childbirth`, `res:dom_medicine`).
  - `tour/scenes.json`: the 18 iStaging panoramas: `[{"id", "label", "spaces": ["res:..."], "note", "match"}]`. `label` is the team's name for the panorama, `spaces` lists the KG spaces it shows (one or more), and `match` says how sure the mapping is (e.g. "confirmed by team map", "assumption"). The same scenes are in the KG as `lst:TourScene` nodes with `lst:sceneId` and `lst:depictsSpace`. Left and right in the names follow the team's visitor map: left = Drum Tower / Tiger Gate side, right = Bell Tower / Dragon Gate side, as seen from the street.
  - `scripts/pipeline.py`: rebuilds the KG. It is a script, not an importable module. Do not change it; if the KG must change, stop and ask me first.
- **CAG reference**: https://github.com/hhhuang/CAG (paper: "Don't Do RAG: When Cache-Augmented Generation is All You Need for Knowledge Tasks", WWW '25). Clone it into `third_party/CAG/` as a read-only reference. Follow the paper's method: preload the whole knowledge into a KV cache once, answer by appending only the question, and truncate the cache back to the knowledge length after each answer. Reuse its BERTScore evaluation idea (`--similarity bertscore`). Do not copy its dataset code, and don't pin its old library versions if newer ones work.
- **iStaging LiveTour**: the team's tour URL will be provided as `LIVETOUR_URL` (format `https://livetour.istaging.com/<tour-id>`). The tour has 18 panoramas, listed in `tour/scenes.json`. Each will get one "Ask the guide" tag (iStaging allows 20 tags per tour).

Your only job: build the agent backend in `agent/`, the tour web page in `web/`, and the evaluation in `eval/`, all wired to the files above.

## 1. Agent behaviour and scenarios

A visitor asks questions in English through the web page. The agent answers from the temple knowledge only.

1.1. Fact question: "When was the temple founded?" → 1738, when Guanyin's spirit was divided from the Lungshan Temple in Jinan, Fujian, and brought to Taiwan.

1.2. Location question: "Where is Yue Lao?" → Yuelao Hall, on the Tiger Gate / Drum Tower side of the rear hall, plus the scene to go to (`guansheng-yuelao-hall`, "Guan sheng dijun - Yue lao hall").

1.3. Multi-hop question: "Who attends the goddess of childbirth, and who else in that hall protects women in childbirth?" → Shier Pozhe attend Zhusheng Niang Niang in the Tianshang Shengmu Hall; Chitou Furen is also there. The response must include the KG path used (the `hops` field, section 2.5).

1.4. Recommendation question: "I have exams next week, where should I pray?" → Wenchang Dijun Hall, through the inferred `lst:recommendedFor res:dom_learning`. The KG has no "exam" concept, so keep a small keyword map from everyday words to blessing domains in config (exam, study, school → learning; wedding, partner, love → marriage; pregnant, baby → childbirth; sick, doctor → medicine and health; job, promotion → career and promotion; business → business). Answer only with what the KG supports.

1.5. Scene-aware question: when the page sends `scene=tianshang-shengmu-hall-1`, "Who is this goddess?" is resolved through the scene's `spaces` to the figures enshrined in that hall. The answer names Tianshang Shengmu (Mazu), the hall's namesake, first and mentions the other goddesses there. The three Tianshang Shengmu Hall scenes all point to the whole hall, so the answer must not claim which statue is in which view. Scenes that only show `res:lungshan_temple` ("Outside the temple") get general answers. For the souvenir shop, the side gates and the restroom, the KG knows only their location (from the team, not the brochure); say so rather than inventing details.

1.6. Conflicting sources: "What are the opening hours?" → give both values with their sources (brochure: 06:00–22:00; Taipei Travel: 06:00–21:30) and suggest confirming. Never pick one silently. Do the same for incense and for bell and drum timing.

1.7. Every answer ends with the source tags it used, for example `Sources: [B], [W1]`. They come from the knowledge-base chunk tags (RAG), the `dcterms:source` of the KG entities used (GraphRAG), or the claim sources (1.6). For CAG, ask the model to cite tags that appear in the knowledge text and keep only tags that exist in the knowledge base.

1.8. Missing information: if the question is ambiguous and neither the scene nor the history resolves it ("What about the other one?" at the start of a conversation), ask one short clarifying question. When the visitor answers in the next turn, finish the original question. Keep the history per `session_id` (in memory is fine).

1.9. Off-topic requests (weather, coding help, small talk, other temples) are politely refused, with a one-line explanation that the agent only answers questions about Bangka Lungshan Temple in Taipei. **The refusal must be decided by program logic, not only by the prompt**: no entity linked to the KG AND a low similarity between the question and the knowledge base (BM25 maximum score, or embedding similarity when `EMBED_MODEL` is set; the threshold lives in config and is tested). Other temples named Longshan or Lungshan (for example "Lugang Longshan Temple") are off-topic: entity linking must not match them to this temple just because the names are similar.

1.10. The agent never invents facts. If neither the KG nor the knowledge base contains the answer, it says it doesn't know.

## 2. Technical requirements

2.1. **Python 3.12, uv.** Manage the environment with `uv` (`uv sync`) and commit `uv.lock`. No training or fine-tuning: every model is used pre-trained, as it is.

2.2. **Runs on my laptop.** The LLM is a Hugging Face open-weight instruct model loaded with `transformers`, chosen by the environment variable `AGENT_MODEL` (default `Qwen/Qwen2.5-3B-Instruct`; also test `meta-llama/Llama-3.2-3B-Instruct`, which needs `HF_TOKEN` and access approval). Pick the device automatically: CUDA, then Apple MPS, then CPU. Support optional 4-bit loading (`AGENT_LOAD_4BIT=true`, bitsandbytes) on CUDA only. Use greedy decoding (`do_sample=False`) so answers are reproducible. Print the device, the dtype and the model's memory use at start-up. Don't use any hosted LLM API.

2.3. **Three answer engines**, each in its own module with the same interface `answer(question, scene, history) -> AgentResult`:

- **CAG** (`agent/engines/cag.py`): the knowledge text is `data/longshan_knowledge.md` plus the asserted object edges from `kg/neo4j_edges.csv` (`kind = asserted`) written as short sentences using the node labels ("Shier Pozhe is attendant of Zhusheng Niang Niang."). Put it in the system message of the model's chat template. Run one forward pass to build a `DynamicCache` and save it to `cache/kv_<model>_<hash>.pt`, where the hash covers the model name and the knowledge text, so a changed knowledge base never reuses an old cache. For each question, append only the question and the assistant-turn tokens, generate, then crop the cache back to the knowledge length so questions never leak into each other. Log the knowledge token count.
- **RAG baseline** (`agent/engines/rag.py`): split the knowledge base into chunks by heading and paragraph; each chunk keeps its own source tags plus its section's tag. Retrieve the top-k with BM25 (`rank-bm25`), and optionally with dense embeddings (`sentence-transformers`, model set by `EMBED_MODEL`). Put the retrieved chunks in the prompt and generate.
- **GraphRAG** (`agent/engines/graphrag.py`): load `kg/longshan_full.ttl` with `rdflib` and keep only triples whose subject is in the `res:` namespace. Link question entities to KG nodes with `rdfs:label` and `skos:altLabel`, matching over the question's word n-grams with the same normalisation as the KG pipeline (lowercase, accents and punctuation removed, then fuzzy match ≥ 82). Retrieve the 2-hop neighbourhood of the linked nodes, plus the paths between them when there are two or more. Don't expand through hub nodes (`res:lungshan_temple`, `lst:BlessingDomain` nodes, and inferred `hasPart`/`locatedIn` edges), and cap the context at about 60 triples. Turn the triples into sentences using labels, put them in the prompt, and generate. Return the paths as `hops`, in the same `id -relation-> id` format as `kg_path` in `eval_questions.csv`.

2.4. **Router** (`agent/router.py`), decided in code, not by the LLM. Apply the rules in this order:

1. The request field `mode` is `cag`, `rag` or `graphrag` → use that engine (for the side-by-side comparison).
2. No entity linked and the question is far from the knowledge base → off-topic refusal (1.9).
3. Ambiguous reference that neither the scene nor the history resolves → clarifying question (1.8).
4. Opening hours, incense, bell and drum → return the `lst:Claim` values directly (1.6), with no LLM call.
5. Recommendation questions (keyword map in 1.4, or "where should I pray") → GraphRAG with `lst:recommendedFor`.
6. Two or more linked entities, or relation words ("attend", "same", "both", "who else", "which hall", "related", "servant") → GraphRAG.
7. Everything else → CAG.

2.5. **API**: FastAPI app in `agent/app.py`, run with `uv run uvicorn agent.app:app --port 8000`.

- `POST /ask` request: `{"question": str, "scene": str | null, "mode": "auto"|"cag"|"rag"|"graphrag", "session_id": str | null}`.
- Response: `{"answer": str, "engine": str, "hops": [str], "scenes": [str], "sources": [str], "refused": bool, "clarify": bool, "latency_ms": int}`. `engine` is one of `cag`, `rag`, `graphrag`, `claims`, `refusal`, `clarify`.
- `GET /health` returns model name, device, knowledge token count and KG triple count.
- `GET /config` returns `{"livetour_url": LIVETOUR_URL}` so the web page doesn't need its own copy of the URL.
- `GET /scenes` returns the scene list (section 2.7).
- Enable CORS for the web page origin (`WEB_ORIGIN`, default `http://localhost:5500`).
- If the model fails to load, the server must still start; `/health` reports the error, and `/ask` returns a clear error message instead of crashing (the claims route still works).

2.6. **Configuration**: read everything from environment variables loaded from `.env`, with a committed `.env.example` (`KG_DIR`, `AGENT_MODEL`, `AGENT_LOAD_4BIT`, `EMBED_MODEL`, `HF_TOKEN`, `LIVETOUR_URL`, `WEB_ORIGIN`, `OFFTOPIC_THRESHOLD`, `API_URL`). Add `.env` and `cache/` to `.gitignore`. Never commit `.env` or any token.

2.7. **Web page** (`web/index.html`, plain HTML + JavaScript, no build step; serve it with `python -m http.server 5500 --directory web`):

- Left: the LiveTour in an `<iframe>` whose URL comes from `GET /config`, with the iStaging URL variables `ui=true&hideLTName=true&hideComment=true` and `allow="autoplay; gyroscope; accelerometer"` plus `allowfullscreen`, as in iStaging's own embed code.
- Right (desktop) or a floating button (mobile): a chat panel that calls `POST /ask`. The API base URL is set in `web/config.js` (default `http://localhost:8000`).
- Scenes: the backend serves `GET /scenes`, which returns `KG_DIR/tour/scenes.json` as it is, so there is one source of truth. The page fills a scene picker from it (label = the team's name) and the backend uses the same file to turn a scene id into KG spaces. Don't copy or edit the list by hand.
- Read `?scene=<id>` from the page URL, so that an "Ask the guide" tag inside each iStaging panorama can open the page at the right scene.
- Show the answer, the engine used, the sources, and, for GraphRAG, the hops as a small list. Show related scenes as buttons that switch the picker.
- A "Compare" toggle sends the same question in `cag`, `rag` and `graphrag` modes and shows the three answers side by side.

2.8. **Evaluation** (`eval/run_eval.py`):

- Run all 9 questions in `data/eval_questions.csv` through all three engines (`mode` forced).
- Metrics per answer:
  - `entity_hit`: link the gold answer to KG entities (labels and aliases) to get its key entities, then count the share of them that appear in the engine's answer.
  - `bertscore_f1`: BERTScore against the gold answer, as in the CAG repo. Its scoring model is a large download, so add `--no-bertscore` to skip it.
  - `hops_correct`: for GraphRAG only, whether the returned hops contain every relation named in the question's `kg_path` (skip when `kg_path` is `n/a`).
  - `latency_ms`.
- Save the results to `eval/results/<timestamp>.csv` and to `eval/results/comparison.md`, a side-by-side table for the 5 questions picked for the slides (Q1, Q2, Q3, Q4, Q8; Q2 to Q4 are multi-hop), with a one-line explanation per row of why each engine did or didn't get it right.
- Put 3 off-topic cases (one of them a different Longshan temple) and 1 clarify-then-complete case in `eval/guardrails.json`, run them through `mode=auto`, and check `refused` and `clarify`.

2.9. **Graph ML** (`eval/graph_ml.py`): load `kg/longshan_kg.graphml` and keep only `kind = asserted` edges, so the inferred `hasPart`/`locatedIn` edges don't dominate. Drop `TourScene` and `SourceDocument` nodes, which describe the tour and the sources rather than the temple. Run PageRank on the directed graph and Louvain community detection (`networkx.community.louvain_communities`, seed fixed) on its undirected version. Write `eval/results/graph_ml.md` with the top 10 nodes, the communities, one insight in plain words (for example which halls serve the most blessing domains, using the inferred `recommendedFor` edges), and limitations.

2.10. **Tests** (`agent/tests/`, `pytest`):

- Unit tests with the LLM mocked, so they run without a GPU: entity linking (aliases such as "Mazu" → Tianshang Shengmu; "Lugang Longshan Temple" must NOT link), every router rule in 2.4 in order, the claim lookup for opening hours, scene resolution (all 18 scene ids resolve; `guansheng-yuelao-hall` resolves to both Guan Sheng Di Jun Hall and Yuelao Hall), and the API schema.
- An integration test marked `@pytest.mark.slow`, skipped by default, for the CAG cache reset: with a tiny model (e.g. `hf-internal-testing/tiny-random-LlamaForCausalLM`), the cache length goes back to the knowledge length after each answer, and with greedy decoding the second of two questions gets the same output as when asked alone.

2.11. Do not modify anything in `longshan_ontology_kg/` or `third_party/CAG/`. If you believe a change is needed, stop and explain why first.

## 3. Documentation

3.1. `README.md`: what the project is, an architecture diagram (Mermaid: web page → `/ask` → router → CAG / RAG / GraphRAG / claims → answer), environment variables, how to run on a laptop (with the memory a 3B model needs on CUDA, MPS and CPU), how to run tests and the evaluation.

3.2. `agent/README.md`: how the router decides, how to add a new engine or a new router rule, and how to point the agent at a rebuilt KG (`KG_DIR`).

3.3. `docs/demo_script.md`: a 3-minute demo script for the presentation (which questions to ask in which scene, and what the audience should see).

## 4. Order of work and acceptance checks

Work in this order. After each stage, stop and let me verify before moving on. For each check, tell me **what to do and what I should see**, not only the command.

4.1. **Environment and data.** `uv sync`, load `kg/longshan_full.ttl`, and run the Q2 query from `reports/multihop_queries.json` (with the prefixes added). Check: show me the result row (Shier Pozhe, Zhusheng Niang Niang, Tianshang Shengmu Hall, Chitou Furen) and the number of triples loaded.

4.2. **Engines one by one.** A CLI: `uv run python -m agent.cli --mode cag "When was the temple founded?"`, and the same for `rag` and `graphrag`. Check: tell me in advance what each engine should answer for Q1, Q2 and Q4; then show the knowledge token count, the cache file size, and the time for the first and second CAG answers (the second should be much faster, because the cache is reused).

4.3. **Router and API.** Start the server and send the questions from section 1 with `curl`, including one off-topic question, the Lugang Longshan Temple question, and a two-turn clarify-then-complete pair. Check: tell me in advance which `engine`, `refused` and `clarify` value each request should return, then show me the actual JSON.

4.4. **Web page.** Serve `web/` and open it. Use Playwright MCP to click through: pick a scene, ask a question, use "Compare". Check: screenshots of an answer showing sources and hops, and of the compare view; the page also works when opened with `?scene=tianshang-shengmu-hall-1`, and the picker shows all 18 scenes with the team's names. (Without a real `LIVETOUR_URL` the iframe may be empty; that is fine for this check.)

4.5. **Evaluation and graph ML.** Run `eval/run_eval.py` and `eval/graph_ml.py`. Check: paste the comparison table and the graph-ML insight, and point out any question where all three engines fail.

4.6. **Tests and docs.** `uv run pytest` passes (and `uv run pytest -m slow` if I ask). README, agent README and demo script are written. Check: the test summary, and the README's run instructions work from a fresh clone.
