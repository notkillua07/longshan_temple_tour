"""RAG and GraphRAG around a fake model: what they retrieve, cite and return."""

import pytest

from agent.engines.graphrag import GraphRAGEngine
from agent.engines.rag import RAGEngine
from agent.tests.conftest import FakeLLM


def test_rag_prompt_holds_the_passage_and_cites_only_retrieved_tags():
    llm = FakeLLM("Founded in 1738 [B] [N5].\nSources: [B], [N5]")
    r = RAGEngine(llm=llm).answer("In what year was Bangka Lungshan Temple founded?")
    assert "1738 (reign of Emperor Qianlong)" in llm.prompts[0]
    assert r.engine == "rag" and r.hops == []
    assert r.sources == ["B"]  # N5 is a real tag, but not of a retrieved passage
    assert r.answer.endswith("Sources: [B]")


def test_graphrag_recommendation_returns_the_kg_path():
    """Brief 1.4: exams -> learning -> Wenchang Dijun Hall."""
    llm = FakeLLM("Visit Wenchang Dijun Hall.")
    r = GraphRAGEngine(llm=llm).answer("I have exams next week, where should I pray?")
    assert "Wenchang Dijun Hall is recommended for prayers about learning." in llm.prompts[0]
    assert "wenchang_hall -recommendedFor-> dom_learning" in r.hops
    assert r.scenes == ["wenchang-huatuo-hall"] and r.sources == ["B"]


def test_graphrag_multi_hop_path():
    """Brief 1.3: attendants of the childbirth goddess and the other protector in her hall."""
    llm = FakeLLM("Shier Pozhe attend Zhusheng Niang Niang; Chitou Furen is there too.")
    hops = GraphRAGEngine(llm=llm).answer("Who attends the goddess of childbirth, and who else in that hall protects women?").hops
    assert "shier_pozhe -attendantOf-> zhusheng" in hops
    assert any("chitou -enshrinedIn-> tianshang_hall" in h for h in hops)


@pytest.mark.parametrize("question", ["Who is Mazu?", "When was Bangka Lungshan Temple founded?", "Which bodhisattvas are in the main hall?"])
def test_graph_context_is_capped(question):
    assert 0 < len(GraphRAGEngine(llm=object()).retrieve(question).facts) <= 60


def test_graph_never_expands_through_the_temple_node():
    """Everything is part of the temple; going through it would pull in the whole graph."""
    nodes = GraphRAGEngine(llm=object()).retrieve("Who is Yue Lao?").nodes
    assert "yuelao_hall" in nodes and "drum_tower" not in nodes


def test_an_unknown_answer_cites_nothing():
    r = RAGEngine(llm=FakeLLM("I don't know who painted the ceiling.\nSources: [B]")).answer("Who painted the ceiling of the main hall?")
    assert r.sources == [] and "Sources:" not in r.answer


ELSEWHERE = "tianshang-shengmu-hall-1"


@pytest.mark.parametrize("engine", [RAGEngine, GraphRAGEngine])
def test_the_visitors_place_is_left_out_of_unrelated_questions(engine):
    """Standing in one hall, a question about another got "I don't know" because the prompt
    described the wrong hall."""
    llm = FakeLLM()
    engine(llm=llm).answer("Which hall is Wenchang Dijun in?", scene=ELSEWHERE)
    assert "The visitor is looking at" not in llm.prompts[0]


@pytest.mark.parametrize("question", ["Who is this goddess?", "Is Wenchang Dijun here?", "What can I see?"])
@pytest.mark.parametrize("engine", [RAGEngine, GraphRAGEngine])
def test_the_visitors_place_is_used_when_the_question_needs_it(engine, question):
    llm = FakeLLM()
    engine(llm=llm).answer(question, scene=ELSEWHERE)
    assert "The visitor is looking at the tour panorama 'Tianshang Shengmu Hall 1'" in llm.prompts[0]
