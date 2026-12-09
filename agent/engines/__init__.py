"""Answer engines. Each has `answer(question, scene, history) -> AgentResult`."""

from __future__ import annotations

from functools import lru_cache


@lru_cache(maxsize=None)
def get_engine(name: str):
    """The shared engine instance for `cag`, `rag` or `graphrag` (created on first use)."""
    if name == "cag":
        from agent.engines.cag import CAGEngine

        return CAGEngine()
    if name == "rag":
        from agent.engines.rag import RAGEngine

        return RAGEngine()
    if name == "graphrag":
        from agent.engines.graphrag import GraphRAGEngine

        return GraphRAGEngine()
    raise ValueError(f"Unknown engine {name!r}")
