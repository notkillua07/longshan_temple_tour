"""Google's "high demand" errors (503) are short: try again instead of showing the visitor an error."""

from types import SimpleNamespace

import pytest

from agent import gemini
from agent.types import EngineUnavailable

BUSY = Exception("503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing high demand.', 'status': 'UNAVAILABLE'}}")


@pytest.fixture
def llm(monkeypatch):
    slept = []
    monkeypatch.setattr(gemini.time, "sleep", slept.append)
    llm = gemini.GeminiLLM("test-model", "test-key")
    llm.slept, llm.calls = slept, 0

    def answers(*results):
        results = list(results)

        def generate_content(**_):
            llm.calls += 1
            r = results.pop(0)
            if isinstance(r, Exception):
                raise r
            return r

        llm.client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))

    llm.answers = answers
    return llm


def test_busy_once_then_answered(llm):
    llm.answers(BUSY, "answer")
    assert llm._generate([], None) == "answer"
    assert llm.last_wait == sum(llm.slept) > 0


def test_busy_for_good_gives_a_readable_message(llm):
    llm.answers(*[BUSY] * 10)
    with pytest.raises(EngineUnavailable, match="very busy right now") as e:
        llm._generate([], None)
    assert "{" not in str(e.value)
    assert llm.calls == 4 and sum(llm.slept) <= 10


def test_other_errors_are_not_retried(llm):
    llm.answers(Exception("400 INVALID_ARGUMENT"), "answer")
    with pytest.raises(EngineUnavailable):
        llm._generate([], None)
    assert llm.calls == 1
