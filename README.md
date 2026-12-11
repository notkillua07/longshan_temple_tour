# Longshan Temple Tour Agent

A virtual tour guide for Bangka Lungshan Temple in Taipei. The 360° tour fills the page, and a round robot button opens an AI guide on top of it; visitors ask questions in English and get short answers with their sources. The guide answers only from the temple's knowledge base and knowledge graph, and says so when it doesn't know.

The project compares three ways of giving a language model that knowledge:

- **CAG** (cache-augmented generation): the model reads all the knowledge once and keeps it in a reusable cache. This follows the paper [*Don't Do RAG*](https://github.com/hhhuang/CAG) (WWW '25).
- **RAG**: the best-matching passages are looked up for each question.
- **GraphRAG**: facts are followed through the knowledge graph, and the path is shown with the answer.

![Compare view: the three engines side by side](docs/screenshots/02-compare.png)

## How it works

```mermaid
flowchart LR
    P["Web page<br>(web/)"] -->|"POST /ask"| R{"Router<br>(rules in code)"}
    R -->|"off-topic"| X["Polite refusal"]
    R -->|"unclear who is meant"| Q["Clarifying question"]
    R -->|"sources disagree"| C["Claims:<br>every value with its source"]
    R -->|"where to pray, several entities"| G["GraphRAG<br>(knowledge graph)"]
    R -->|"everything else"| A["CAG<br>(knowledge in the KV cache)"]
    R -.->|"only in Compare"| B["RAG<br>(top passages)"]
    G & A & B --> M["Language model<br>local, or Gemini if chosen"]
    M --> O["Answer + sources<br>+ KG path + tour scenes"]
    C & X & Q --> O
    O --> P
```

Refusals, clarifying questions and claims need no language model. How the router decides: [agent/README.md](agent/README.md).

## Run it on your laptop

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git. uv installs Python 3.12 and everything else.

1. **Get the code and install** (several GB, mostly PyTorch):

   ```
   git clone https://github.com/notkillua07/longshan_temple_tour.git
   cd longshan_temple_tour
   uv sync
   ```

2. **Create your settings file** by copying `.env.example` to `.env`, then choose a model for your machine (next section).

3. **Check the data.** You should see `Triples loaded from longshan_full.ttl: 1423` and nine lines marked `[OK]`:

   ```
   uv run python -m agent.kg
   ```

4. **Start the API.** The first start downloads the model:

   ```
   uv run uvicorn agent.app:app --port 8000
   ```

   When http://localhost:8000/health shows `"warmup":"ready"`, it is ready.

5. **Start the page** in a second terminal, then open http://localhost:5500:

   ```
   uv run python -m http.server 5500 --directory web
   ```

Useful addresses: `http://localhost:5500/?scene=tianshang-shengmu-hall-1` opens the guide at one scene (for the "Ask the guide" tags inside the tour), and `?tour=off` leaves out the 360° tour. Without a `LIVETOUR_URL` the page says the tour is coming soon; the guide works either way.

**When the tour changes in iStaging** (panoramas added, replaced or renamed), run this once so that the guide can still open the right panorama. It matches them to the scenes by name and prints the result for you to check:

```
uv run python -m agent.tour_map
```

To ask without the page:

```
uv run python -m agent.cli --mode cag "When was the temple founded?"
```

In PowerShell you can call the API like this:

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:8000/ask -ContentType "application/json" -Body '{"question":"Where is Yue Lao?"}' | ConvertTo-Json
```

## Choosing a model

Set these in `.env`:

| Your machine | Settings | Memory for the model |
| --- | --- | --- |
| NVIDIA GPU, 8 GB or more | `AGENT_MODEL=Qwen/Qwen2.5-3B-Instruct` (the default) | about 6 GB, plus 0.3 GB for the CAG cache ¹ |
| NVIDIA GPU, 6 GB, best answers | `AGENT_MODEL=meta-llama/Llama-3.2-3B-Instruct`, `AGENT_LOAD_4BIT=true`, `HF_TOKEN=...` ² | 2.1 GB, plus 1 GB for the cache |
| NVIDIA GPU, 6 GB, simplest setup | `AGENT_MODEL=Qwen/Qwen2.5-1.5B-Instruct` | 2.9 GB, plus 0.3 GB for the cache |
| Mac with Apple silicon | either Qwen model | 3B: about 6 GB of shared memory ¹ |
| No GPU | `AGENT_MODEL=Qwen/Qwen2.5-1.5B-Instruct` | 1.5B: about 6 GB of RAM; 3B: about 12 GB. Slow. ¹ |
| Any, with internet | `ANSWER_LLM=gemini`, `AGENT_PRELOAD=false`, `GEMINI_API_KEY=...` | none on the GPU |

¹ Calculated from the model's size, not tested; we only have a 6 GB NVIDIA laptop. The other rows were measured on it.
² Llama needs a Hugging Face account with [access approved](https://huggingface.co/meta-llama/Llama-3.2-3B-Instruct).

4-bit loading works on NVIDIA GPUs only. Gemini is an optional extra for better wording: questions then go to Google, and the free tier allows only a few requests per minute and, for 3.6 Flash, 20 per day. Keys come from [Google AI Studio](https://aistudio.google.com/apikey).

## Settings

All in `.env` (never commit it). Everything has a default except the keys and the tour address.

| Variable | Default | Meaning |
| --- | --- | --- |
| `KG_DIR` | `longshan_ontology_kg` | Folder with the knowledge base and knowledge graph |
| `AGENT_MODEL` | `Qwen/Qwen2.5-3B-Instruct` | Local Hugging Face instruct model |
| `AGENT_LOAD_4BIT` | `false` | Load it in 4-bit (NVIDIA only) |
| `AGENT_PRELOAD` | `true` | Load the local model when the API starts, not at the first question |
| `HF_TOKEN` | – | Needed for Llama |
| `EMBED_MODEL` | – | Adds embedding search to RAG, e.g. `sentence-transformers/all-MiniLM-L6-v2` |
| `LIVETOUR_URL` | – | iStaging tour, `https://livetour.istaging.com/<tour-id>` |
| `WEB_ORIGIN` | `http://localhost:5500,http://127.0.0.1:5500` | Pages allowed to call the API |
| `OFFTOPIC_THRESHOLD` | `0.6` | Below this share of known words, a question that names nothing from the temple is refused |
| `OFFTOPIC_EMBED_THRESHOLD` | `0.35` | The same, when `EMBED_MODEL` is set |
| `ANSWER_LLM` | `local` | `local` or `gemini` when a request doesn't say |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | –, `gemini-3.6-flash` | Optional hosted model |
| `GEMINI_MAX_WAIT` | `0` | Seconds to wait when Gemini's per-minute limit is hit |
| `API_URL` | `http://localhost:8000` | For scripts that call the API |

The page has its own settings in [web/config.js](web/config.js): the API address, and the scene where the tour and the guide start.

**Example questions** for visitors to click are in [web/hints.json](web/hints.json): `general` ones, and extra ones for each scene, which are shown first when the visitor is there. After changing them, run `uv run pytest agent/tests/test_hints.py` (it checks that none would be refused), and ask each new question once to see whether the answer is good.

## Tests and evaluation

```
uv run pytest                             # about 20 s, no GPU or model needed
uv run pytest -m slow                     # CAG cache reset, with a tiny model
uv run python -m eval.run_eval            # 9 questions x 3 engines; downloads a 1.4 GB scoring model once
uv run python -m eval.run_eval --no-bertscore     # without that download
uv run python -m eval.graph_ml            # PageRank and communities on the knowledge graph
```

Correct answers out of 9, by engine and model:

| Local model | CAG | RAG | GraphRAG |
| --- | --- | --- | --- |
| Qwen2.5-1.5B | 4 | 5 | 1 |
| Llama-3.2-3B, 4-bit | 2 | **8** | 4 |

On the five questions used in the slides, Gemini 3.5 Flash-Lite got 5 (CAG), 5 (RAG) and 4 (GraphRAG). Every answer with its verdict: [Qwen](eval/results/comparison.md), [Llama](eval/results/comparison_Llama-3.2-3B-Instruct.md), [Gemini](eval/results/comparison_gemini.md). What it means: [docs/cag_progress.md](docs/cag_progress.md). Graph analysis: [eval/results/graph_ml.md](eval/results/graph_ml.md).

## If something goes wrong

| You see | Do this |
| --- | --- |
| `invalid peer certificate` or another certificate error from uv | Add `--system-certs`: `uv sync --system-certs`, `uv run --system-certs ...` |
| `The paging file is too small` (Windows) | GPU memory also counts against Windows' own memory. Close other programs, or enlarge the page file: Advanced system settings → Performance → Virtual memory, maximum 16 GB. On our laptop (16 GB RAM, 8 GB page file) the local model in the API and a browser did not fit together |
| `CUDA out of memory` | Choose a smaller model or 4-bit (table above) |
| The page says it can't reach the API | Is step 4 still running? Is the page opened from an address listed in `WEB_ORIGIN`? |
| `The language model ... is not available` | `http://localhost:8000/health` shows the reason. Opening hours, incense, and bell and drum questions still work |
| `daily free quota ... is used up` | Use the local model, or another `GEMINI_MODEL` |

## What is where

| Folder | Contents |
| --- | --- |
| `agent/` | Router, engines, API and tests ([guide for developers](agent/README.md)) |
| `web/` | The tour page (plain HTML, CSS and JavaScript) |
| `eval/` | Evaluation, graph analysis and their results |
| `docs/` | [Demo script](docs/demo_script.md), [CAG write-up](docs/cag_progress.md), [report figures and brochure checks](docs/report/README.md), [Neo4j setup](docs/neo4j/README.md), screenshots |
| `longshan_ontology_kg/` | Knowledge base, ontology, knowledge graph and tour scenes (read-only input) |

Temple facts come from the temple's English brochure and the public sources listed in [longshan_knowledge.md](longshan_ontology_kg/data/longshan_knowledge.md).
