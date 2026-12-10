"""RAG baseline: retrieve top-k knowledge-base chunks (BM25, plus dense embeddings when EMBED_MODEL is
set), put them in the prompt, generate. Sources = tags the model cited among the retrieved chunks'
tags, else the top chunk's tags."""

from __future__ import annotations

import time

from agent.config import RAG_TOP_K
from agent.engines.base import CITE_RULE, RULES, finalize, relevant_scene, scene_context
from agent.kg import KnowledgeGraph, get_kg
from agent.knowledge import Chunk, KnowledgeBase, get_kb
from agent.llm import LLM, get_llm
from agent.types import AgentResult, Turn

RAG_SYSTEM = RULES + "\n" + CITE_RULE


def rag_user_message(question: str, chunks: list[Chunk], scene_text: str) -> str:
    ctx = "\n\n".join(f"[Passage {i + 1}] {c.as_context()}" for i, c in enumerate(chunks))
    if not chunks:
        ctx = "(no passage found)"
    where = f"\n\nWhere the visitor is: {scene_text}" if scene_text else ""
    return f"Temple knowledge passages:\n\n{ctx}{where}\n\nVisitor's question: {question}"


class RAGEngine:
    name = "rag"

    def __init__(self, llm: LLM | None = None, kb: KnowledgeBase | None = None, kg: KnowledgeGraph | None = None, top_k: int = RAG_TOP_K):
        self.llm = llm or get_llm()
        self.kb = kb or get_kb()
        self.kg = kg or get_kg()
        self.top_k = top_k

    def retrieve(self, question: str, scene: str | None = None) -> list[Chunk]:
        query = question
        scene_obj = self.kg.scene_by_id.get(scene or "")
        if scene_obj:  # let the scene's spaces steer retrieval ("who is this goddess?")
            query += " " + " ".join(self.kg.label(s) for s in self.kg.scene_spaces(scene))
        return [c for c, _ in self.kb.retrieve(query, self.top_k)]

    def answer(self, question: str, scene: str | None = None, history: list[Turn] | None = None) -> AgentResult:
        t0 = time.perf_counter()
        scene = relevant_scene(self.kg, question, scene)
        chunks = self.retrieve(question, scene)
        messages = [
            {"role": "system", "content": RAG_SYSTEM},
            {"role": "user", "content": rag_user_message(question, chunks, scene_context(self.kg, scene))},
        ]
        raw = self.llm.chat(messages)
        retrieved_tags = list(dict.fromkeys(t for c in chunks for t in c.tags))
        text, sources = finalize(raw, self.kb, allowed=retrieved_tags, fallback=chunks[0].tags if chunks else [])
        linked = self.kg.link(question).ids + self.kg.link(raw).ids
        return AgentResult(
            answer=text,
            engine="rag",
            scenes=self.kg.scenes_for(list(dict.fromkeys(linked))),
            sources=sources,
            latency_ms=int((time.perf_counter() - t0) * 1000),
        )
