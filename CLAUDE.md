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
- `kg/longshan_full.ttl` loads as **1266 triples** with rdflib.
- `neo4j_edges.csv`: 314 edges. Inferred edges are dominated by `locatedIn` (85) and `hasPart` (46).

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

### Next: Stage 4.2, engines one by one (CAG, RAG, GraphRAG + CLI)

## Open questions for the user

1. With 6 GB VRAM, Qwen2.5-3B in fp16 (~6.2 GB of weights) does not fit with its KV cache. Plan: default to 4-bit on this laptop (`AGENT_LOAD_4BIT=true` in `.env`).
2. `LIVETOUR_URL`: not provided yet.
3. Llama-3.2-3B: does the user have `HF_TOKEN` with access approved?
