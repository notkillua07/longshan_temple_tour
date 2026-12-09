"""Integration test for the CAG cache reset (brief 2.10). Loads a tiny random model, so it is slow-ish
and needs the Hugging Face download once: run with `uv run pytest -m slow`."""

from __future__ import annotations

import pytest

TINY = "hf-internal-testing/tiny-random-LlamaForCausalLM"
# Minimal chat template for a model that ships without one
TEMPLATE = (
    "{% for m in messages %}<|{{ m['role'] }}|>\n{{ m['content'] }}\n{% endfor %}"
    "{% if add_generation_prompt %}<|assistant|>\n{% endif %}"
)


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    from agent.engines.cag import CAGEngine
    from agent.llm import LLM

    llm = LLM(TINY, device="cpu")
    # Its own Llama-2 style template folds the system message into the first user turn, so a
    # system-only prefix would render empty; use a plain template that renders it on its own.
    llm.tokenizer.chat_template = TEMPLATE
    return CAGEngine(llm=llm, cache_dir=tmp_path_factory.mktemp("cache"))


@pytest.mark.slow
def test_cache_returns_to_knowledge_length(engine):
    assert engine.cache_length == engine.knowledge_len > 1000
    for q in ["When was the temple founded?", "Where is Yue Lao?"]:
        engine.generate_raw(q, max_new_tokens=8)
        assert engine.cache_length == engine.knowledge_len


@pytest.mark.slow
def test_second_question_same_as_alone(engine):
    q1, q2 = "When was the temple founded?", "Who attends the goddess of childbirth?"
    alone = engine.generate_raw(q2, max_new_tokens=12)
    engine.generate_raw(q1, max_new_tokens=12)
    after_other = engine.generate_raw(q2, max_new_tokens=12)
    assert after_other == alone


@pytest.mark.slow
def test_cache_file_reloads(engine):
    from agent.engines.cag import CAGEngine

    assert engine.cache_path.exists() and engine.cache_bytes > 0
    again = CAGEngine(llm=engine.llm, cache_dir=engine.cache_dir)
    assert again.cache_from_disk
    assert again.cache_length == engine.knowledge_len
    q = "Where is Yue Lao?"
    assert again.generate_raw(q, max_new_tokens=10) == engine.generate_raw(q, max_new_tokens=10)
