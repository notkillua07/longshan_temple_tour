"""Answer engines. Each has `answer(question, scene, history) -> AgentResult`."""

from __future__ import annotations

from functools import lru_cache

LLM_BACKENDS = ("local", "gemini")


@lru_cache(maxsize=None)
def get_engine(name: str, llm: str = "local"):
    """The shared engine `cag`, `rag` or `graphrag` on the `local` model (default) or on `gemini`."""
    if llm not in LLM_BACKENDS:
        raise ValueError(f"Unknown LLM backend {llm!r}")
    if llm == "gemini":
        from agent.gemini import get_gemini

        gem = get_gemini()
        if name == "cag":
            from agent.engines.cag import GeminiCAGEngine

            return GeminiCAGEngine(llm=gem)
        if name == "rag":
            from agent.engines.rag import RAGEngine

            return RAGEngine(llm=gem)
        if name == "graphrag":
            from agent.engines.graphrag import GraphRAGEngine

            return GraphRAGEngine(llm=gem)
    else:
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
