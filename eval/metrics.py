"""Evaluation metrics. Everything here is a pure function except the two model-based similarities."""

from __future__ import annotations

import hashlib
import re

from agent.kg import KnowledgeGraph
from agent.text import strip_accents

REL_RE = re.compile(r"-(\w+)->|<-(\w+)-")
SOURCES_RE = re.compile(r"\n*\s*Sources:\s*(\[[A-Z0-9]+\][,\s]*)+$")


def body(answer: str) -> str:
    """The answer without its final 'Sources:' line (the gold answers have none)."""
    return SOURCES_RE.sub("", answer or "").strip()


def answer_sha(answer: str) -> str:
    return hashlib.sha256(body(answer).encode("utf-8")).hexdigest()[:12]


def entity_hit(kg: KnowledgeGraph, gold: str, answer: str) -> float | None:
    """Share of the gold answer's KG entities that also appear in the answer (None if it has none)."""
    key = set(kg.link(gold).ids)
    if not key:
        return None
    return len(key & set(kg.link(body(answer)).ids)) / len(key)


def relations_in(path: str) -> set[str]:
    return {a or b for a, b in REL_RE.findall(path or "")}


def hops_correct(kg_path: str, hops: list[str]) -> bool | None:
    """Do the returned hops contain every relation named in kg_path? None when kg_path is n/a."""
    need = relations_in(kg_path)
    if not need:
        return None
    return need <= relations_in(" ; ".join(hops))


def facts_given(facts: dict[str, list[str]], text: str) -> dict[str, bool]:
    plain = strip_accents(text or "")
    return {name: any(re.search(p, plain, re.I) for p in patterns) for name, patterns in facts.items()}


def bertscore_f1(answers: list[str], golds: list[str], model_type: str = "roberta-large") -> list[float]:
    """BERTScore F1 (Zhang et al., 2020) with bert-score's default English model."""
    import torch
    from bert_score import score

    device = "cuda" if torch.cuda.is_available() else "cpu"
    _, _, f1 = score([body(a) for a in answers], golds, model_type=model_type, device=device, batch_size=4)
    return [float(x) for x in f1]


def cag_repo_similarity(answers: list[str], golds: list[str]) -> list[float]:
    """What the CAG repository calls `--similarity bertscore` (cag/similarity.py): the cosine
    similarity of all-MiniLM-L6-v2 sentence embeddings. It is not BERTScore."""
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2", device="cpu")
    a = model.encode([body(x) for x in answers], normalize_embeddings=True)
    g = model.encode(golds, normalize_embeddings=True)
    return [float(x) for x in (a * g).sum(axis=1)]
