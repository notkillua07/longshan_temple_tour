"""Run the tests on the documented defaults, not on whatever the developer's .env says.

This must happen before agent.config is imported; load_dotenv() never overrides a variable that is
already set, and an empty value falls back to the default in load_settings().
"""

import os

for name in (
    "AGENT_MODEL", "AGENT_LOAD_4BIT", "EMBED_MODEL", "HF_TOKEN", "WEB_ORIGIN", "OFFTOPIC_THRESHOLD",
    "OFFTOPIC_EMBED_THRESHOLD", "API_URL", "GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_MAX_WAIT", "ANSWER_LLM",
):
    os.environ[name] = ""
os.environ["AGENT_PRELOAD"] = "false"
os.environ["LIVETOUR_URL"] = "https://livetour.istaging.com/test-tour"

import pytest  # noqa: E402

from agent.types import AgentResult  # noqa: E402


class FakeLLM:
    """Stands in for the language model: returns a fixed reply and records the prompts."""

    def __init__(self, reply: str = "Yes. [B]\nSources: [B]"):
        self.reply = reply
        self.prompts: list[str] = []

    def chat(self, messages, max_new_tokens=None):
        self.prompts.append("\n".join(m["content"] for m in messages))
        return self.reply


class FakeEngine:
    """Stands in for a whole engine: records what the router asked it."""

    def __init__(self, name: str):
        self.name = name
        self.questions: list[str] = []

    def answer(self, question, scene=None, history=None):
        self.questions.append(question)
        return AgentResult(answer=f"answer from {self.name}\n\nSources: [B]", engine=self.name, sources=["B"])


@pytest.fixture
def engines():
    return {name: FakeEngine(name) for name in ("cag", "rag", "graphrag")}


@pytest.fixture
def router(engines):
    from agent.router import Router

    return Router(engines=engines)
