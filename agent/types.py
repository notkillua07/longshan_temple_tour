"""Result and conversation types shared by engines, router and API."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

EngineName = Literal["cag", "rag", "graphrag", "claims", "refusal", "clarify"]


@dataclass
class Turn:
    """One exchange in a session's history."""

    question: str
    answer: str
    engine: str = ""
    clarify: bool = False


@dataclass
class AgentResult:
    answer: str
    engine: str
    hops: list[str] = field(default_factory=list)
    scenes: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    refused: bool = False
    clarify: bool = False
    latency_ms: int = 0
    llm: str = "local"  # local | gemini | none (claims, refusal, clarify need no LLM)

    def to_dict(self) -> dict:
        return asdict(self)


class EngineUnavailable(RuntimeError):
    """The language model could not be loaded, so an LLM engine cannot answer."""
