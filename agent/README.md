# The agent, for developers

How the agent picks an answer, and how to extend it. To install and run it, see the [main README](../README.md).

## A question's way through the code

`POST /ask` ([app.py](app.py)) → `Router.ask()` ([router.py](router.py)) → an engine's `answer()` → `finalize()` ([engines/base.py](engines/base.py)), which makes sure the answer ends with one line of valid source tags.

| Module | Job |
| --- | --- |
| `config.py` | Settings from `.env`, and the word list that maps "exam" to the learning domain |
| `kg.py` | Knowledge graph: entity linking, scenes, claims, neighbourhoods, paths |
| `knowledge.py` | Knowledge base: passages with their source tags, search, the text CAG preloads |
| `llm.py`, `gemini.py` | The local model and the optional Gemini model; both have `chat(messages)` |
| `engines/` | `cag.py`, `rag.py`, `graphrag.py` |
| `cli.py` | Ask from the terminal; `--context-only` shows what RAG or GraphRAG would read, without a model |

## How the router decides

`Router.decide()` applies these rules in order; the first match wins. No model is involved.

| # | If | Then | Example |
| --- | --- | --- | --- |
| 1 | the request sets `mode` | that engine | Compare view |
| 2 | nothing in the question links to the temple, and it names another Longshan temple or shares too few words with the knowledge base | refusal | "What is the weather tomorrow?" |
| 3 | "she", "the other one", "this goddess" and neither the scene nor the conversation says who | clarifying question; the reply completes the original question | "What about the other one?" |
| 4 | opening hours, incense, or when bell and drum are struck | every claim with its source, no model | "What are the opening hours?" |
| 5 | a wish the graph knows (exams, marriage, health, ...) or "where should I pray" | GraphRAG | "I have exams next week, where should I pray?" |
| 6 | two or more entities, or words like "attend", "same", "which hall" | GraphRAG | "Who are the servants of Mazu?" |
| 7 | anything else | CAG | "When was the temple founded?" |

Two additions are built in code so that they don't depend on the model:

- "Where is ...?" answers get a line with the hall, the side of the temple and the tour scene to open.
- "This goddess" in a scene is completed with the hall's namesake before the question reaches the engine. "She" or "the other one" means whoever the previous question named, and only otherwise the scene. "Outside the temple", where the page starts, never decides who is meant.

To see why a question went where it did:

```
uv run python -c "from agent.router import Router; print(Router(engines={}).decide('Who is Mazu?'))"
```

**The off-topic score** is the share of the question's words, weighted by rarity, that occur in the knowledge base or graph. We don't use the plain BM25 maximum, because a single rare word decides it: "Is it going to rain today?" (there is a rain god) scored higher than "How should I worship?". Known misses: "What should I wear?" is refused, and "Is it going to rain today?" gets through to the model.

## Add a router rule

1. Add the condition in `Router.decide()` at the right place in the order, and return a `Decision` with its number and route.
2. If it answers without an engine, handle the new route in `Router.ask()`, and add its name to the `engine` values in `AskResponse` (`app.py`) and to `EngineName` (`types.py`).
3. Add it to the list at the top of `router.py`, the table above, and `tests/test_router.py`: one test that it fires, and one in `test_earlier_rule_wins` against its neighbours.

## Add an engine

1. Create `engines/my_engine.py` with a class that has a `name` and this method:

   ```python
   def answer(self, question, scene=None, history=None) -> AgentResult:
   ```

   Pass the model's text through `finalize()`. `rag.py` is the shortest example.
2. Register it in `get_engine()` ([engines/\_\_init\_\_.py](engines/__init__.py)).
3. Allow its name as a `mode` in rule 1 of the router and in `AskRequest`, and as an `engine` in `AskResponse` and `EngineName`.
4. To include it in comparisons, add it to `ENGINES` in `eval/run_eval.py` and `MODES` in `web/app.js`.

## Use a rebuilt knowledge graph

Point `KG_DIR` at a folder laid out like `longshan_ontology_kg/`. The pipeline writes all its output into one flat folder, so copy the files into place:

| File | Used for |
| --- | --- |
| `kg/longshan_full.ttl`, `kg/longshan_kg_inferred.ttl` | GraphRAG, linking, claims |
| `kg/neo4j_nodes.csv`, `kg/neo4j_edges.csv` | the relations CAG preloads |
| `kg/longshan_kg.graphml` | graph analysis |
| `tour/scenes.json` | scene picker and scene answers |
| `data/longshan_knowledge.md`, `data/eval_questions.csv` | CAG and RAG text, evaluation |
| `reports/multihop_queries.json` | the data check |

Then:

1. Run `uv run python -m agent.kg`. Every query should say `[OK]`.
2. Restart the API. The CAG cache rebuilds itself, because its file name contains a hash of the knowledge text. Old files in `cache/` can be deleted.
3. Run `uv run pytest`. Some tests check facts of the current graph, such as 1,423 triples and 18 scenes; update them if the change is intended.
4. Run the evaluation again. Verdicts in `eval/review_notes.json` belong to exact answers, so changed answers need a new review.

The code knows a few node ids by name: `lungshan_temple` and `lungshan_jinan` (`kg.py`), the incense, bell and drum nodes (`CLAIM_SCENE_NODES` in `router.py`), and the blessing domains (`DOMAIN_KEYWORDS` in `config.py`). If a rebuilt graph renames them, change them there. A new relation needs an entry in `REVERSED_PHRASES` in `kg.py`, and gets a nicer sentence if you also add it to `RELATION_PHRASES`.

## Worth knowing

- **Sort anything read from the graph before it reaches a prompt.** rdflib returns triples in a different order in every run, which once made answers change between restarts. `tests/test_reproducible_prompts.py` guards this.
- **Cropping the cache:** in transformers 5, `DynamicCache.crop(n)` takes a *negative* number of tokens to remove. The CAG repository's older code no longer works.
- **Blessing domains link only through the word list**, so "weather" in an off-topic question doesn't reach the graph's weather domain.
- **The prompt mentions the visitor's scene only when the question needs it** ("this", "here", or nothing named; `relevant_scene()` in `engines/base.py`). Describing the wrong hall made CAG answer "I don't know" about another one.
- **The page shows paths in words** from `GET /labels`. A new relation also needs an entry in `REVERSED_PHRASES` in `kg.py`, for steps read against the arrow; a test reminds you.
- **The tour runs in an iframe and can't report where the visitor is.** The page can only open it at a panorama (`web/tour_map.json`), which reloads it. A visitor who walks around inside the tour has to pick the scene in the guide, or use an "Ask the guide" tag with `?scene=`.
- **GraphRAG looks two steps from the entities in the question.** Facts further away (evaluation question Q5) are out of its reach, and it doesn't read claims; the router covers those with rule 4.
