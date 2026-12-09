"""Ask the engines from the command line.

    uv run python -m agent.cli --mode cag "When was the temple founded?"
    uv run python -m agent.cli --mode graphrag --scene tianshang-shengmu-hall-1 "Who is this goddess?"
    uv run python -m agent.cli --mode cag "Q one" "Q two"      # several questions, one model load
    uv run python -m agent.cli --mode graphrag --context-only "..."   # show retrieval, no LLM
"""

from __future__ import annotations

import argparse
import logging
import sys
import time


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="agent.cli", description="Ask the Longshan Temple Tour Agent")
    p.add_argument("questions", nargs="+", help="one or more questions (asked in order)")
    p.add_argument("--mode", choices=["cag", "rag", "graphrag"], default="cag")
    p.add_argument("--scene", default=None, help="scene id from tour/scenes.json, e.g. guansheng-yuelao-hall")
    p.add_argument("--context-only", action="store_true", help="print what RAG/GraphRAG retrieve, without the LLM")
    p.add_argument("--llm", choices=["local", "gemini"], default="local", help="answer with the local model (default) or the optional Gemini backend")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    if args.context_only:
        return _context_only(args)

    t0 = time.perf_counter()
    from agent.engines import get_engine
    from agent.llm import get_llm

    if args.llm == "local":
        get_llm()  # prints device, dtype and memory
    engine = get_engine(args.mode, args.llm)
    print(f"Engine '{args.mode}' on {args.llm} ready in {time.perf_counter() - t0:.1f} s (model load included)")
    if args.mode == "cag" and args.llm == "local":
        print(
            f"CAG: knowledge {engine.knowledge_len} tokens; cache file {engine.cache_path} "
            f"({engine.cache_bytes / 1024**2:.1f} MB, {'loaded from disk' if engine.cache_from_disk else 'built now'} "
            f"in {engine.cache_seconds:.1f} s)"
        )

    for i, q in enumerate(args.questions, 1):
        r = engine.answer(q, args.scene, [])
        print(f"\n=== #{i} [{r.engine}] {q}")
        print(r.answer)
        if r.hops:
            print("hops:")
            for h in r.hops:
                print(f"  {h}")
        print(f"scenes: {r.scenes}")
        print(f"sources: {r.sources}")
        print(f"latency: {r.latency_ms} ms")
        if args.llm == "gemini":
            print(f"gemini usage: {engine.llm.last_usage}")
        if args.mode == "cag" and args.llm == "local":
            print(f"cache length after answer: {engine.cache_length} (knowledge length {engine.knowledge_len})")
    return 0


def _context_only(args) -> int:
    from agent.kg import get_kg

    kg = get_kg()
    for q in args.questions:
        print(f"\n=== {q}")
        link = kg.link(q)
        print(f"linked: {[(e.id, e.text, round(e.score)) for e in link.entities]} domains={link.domains} other_temple={link.other_temple}")
        if args.mode == "graphrag":
            from agent.engines.graphrag import GraphRAGEngine

            ctx = GraphRAGEngine().retrieve(q, args.scene)
            print(f"seeds: {ctx.seeds}")
            print("paths:", *ctx.paths, sep="\n  ")
            print(f"facts ({len(ctx.facts)}):", *ctx.facts, sep="\n  ")
        else:
            from agent.engines.rag import RAGEngine
            from agent.knowledge import get_kb

            for c in RAGEngine(llm=object()).retrieve(q, args.scene):
                print(f"  [chunk {c.id}] {c.tags} {c.section}: {c.text[:120]!r}")
            print(f"KB similarity: {get_kb().similarity(q):.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
