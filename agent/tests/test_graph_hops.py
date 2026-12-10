"""Every hop GraphRAG reports must be a real KG edge (no model needed)."""

import csv
import re

import pytest

from agent.config import settings
from agent.engines.graphrag import GraphRAGEngine
from agent.kg import get_kg

QUESTIONS = [r["question"] for r in csv.DictReader(open(settings.eval_questions_csv, encoding="utf-8"))]


def edges_in(hop: str) -> list[tuple[str, str, str]]:
    """`a -r-> b <-q- c` -> [(a, r, b), (c, q, b)]"""
    toks = hop.split(" ")
    out = []
    for left, rel, right in zip(toks[0::2], toks[1::2], toks[2::2]):
        if m := re.fullmatch(r"-(\w+)->", rel):
            out.append((left, m[1], right))
        else:
            out.append((right, re.fullmatch(r"<-(\w+)-", rel)[1], left))
    return out


@pytest.mark.parametrize("question", QUESTIONS, ids=[f"Q{i + 1}" for i in range(len(QUESTIONS))])
def test_rendered_paths_are_real_edges(question):
    kg = get_kg()
    real = {(e.s, e.rel, e.o) for e in kg.edges}
    for hop in GraphRAGEngine(llm=object()).retrieve(question).paths:
        assert set(edges_in(hop)) <= real, hop
