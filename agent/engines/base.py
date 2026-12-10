"""Shared pieces of the answer engines: prompts, scene context, answer post-processing."""

from __future__ import annotations

import re
from typing import Protocol

from agent.kg import KnowledgeGraph
from agent.knowledge import KnowledgeBase
from agent.text import TAG_RE, norm
from agent.types import AgentResult, Turn

RULES = """You are the English-speaking tour guide of Bangka Lungshan Temple (艋舺龍山寺) in Taipei.
Rules:
- Answer only from the temple knowledge you are given. If it does not contain the answer, say you don't know. Never guess or add outside facts.
- Answer in English, in 1 to 4 short sentences.
- When sources disagree, give each value with its source and suggest confirming; never pick one silently.
- Use the names as they are written in the knowledge."""

CITE_RULE = (
    "- Facts in the knowledge carry source tags such as [B] or [W1]. End your answer with one line "
    "'Sources: ' followed by the tags of the facts you used, for example 'Sources: [B], [W1]'."
)


class Engine(Protocol):
    name: str

    def answer(self, question: str, scene: str | None = None, history: list[Turn] | None = None) -> AgentResult: ...


# Words that point at what the visitor is looking at
PLACE_RE = re.compile(r"\b(this|these|that|those|here|there|it|he|she|him|her|they|them)\b", re.I)


def relevant_scene(kg: KnowledgeGraph, question: str, scene: str | None) -> str | None:
    """The scene, if the question is about it: it points at something ("this", "here") or names
    nothing itself. Otherwise None: describing the hall the visitor happens to be in misleads the
    model when the question is about another one."""
    link = kg.link(question)
    return scene if PLACE_RE.search(question) or not (link.entities or link.domains) else None


def scene_context(kg: KnowledgeGraph, scene_id: str | None) -> str:
    """A short description of where the visitor is, for the prompt. Empty without a known scene."""
    scene = kg.scene_by_id.get(scene_id or "")
    if not scene:
        return ""
    spaces = kg.scene_spaces(scene_id)
    labels = [kg.label(s) for s in spaces]
    parts = [f"The visitor is looking at the tour panorama '{scene['label']}', which shows: {', '.join(labels)}."]
    figs = ordered_scene_figures(kg, spaces)
    if figs:
        parts.append("Figures enshrined there: " + "; ".join(_figure_name(kg, f) for f in figs) + ".")
    if spaces == ["lungshan_temple"]:
        parts.append("This is the street-side view of the whole temple; give general answers about the temple.")
    match = scene.get("match", "")
    if match == "location from team":
        parts.append("For this place the knowledge only records its location (from the team's tour, not the brochure); say so rather than inventing details.")
    elif match == "assumption":
        parts.append("The team's mapping of this panorama to a space is an assumption.")
    if len([s for s in kg.scenes if s["spaces"] == scene["spaces"]]) > 1 and figs:
        parts.append("Several panoramas show this same hall; which statue is in which view is not recorded, so don't claim it.")
    if scene.get("note"):
        parts.append(f"Team note: {scene['note']}.")
    return " ".join(parts)


def ordered_scene_figures(kg: KnowledgeGraph, spaces: list[str]) -> list[str]:
    """Figures in the scene's spaces, each hall's namesake first (Tianshang Shengmu in her hall)."""
    figs = kg.figures_in(spaces)
    hall_names = [norm(kg.label(s)) for s in spaces]

    def namesake(f: str) -> bool:
        return any(h.startswith(norm(kg.label(f))) for h in hall_names)

    return sorted(figs, key=lambda f: (not namesake(f), figs.index(f)))


def _figure_name(kg: KnowledgeGraph, f: str) -> str:
    aliases = kg.aliases.get(f, [])
    return f"{kg.label(f)} ({', '.join(aliases)})" if aliases else kg.label(f)


def user_message(question: str, scene_text: str) -> str:
    if scene_text:
        return f"{scene_text}\n\nVisitor's question: {question}"
    return question


DONT_KNOW_RE = re.compile(
    r"\b(i don'?t know|i do not know|does not (contain|mention|say|cover)|doesn'?t (contain|mention|say|cover)|"
    r"no information (about|on)|not (mentioned|covered|stated) in)\b",
    re.I,
)
SOURCES_LINE_RE =re.compile(r"^\s*\**\s*(sources?|references?|citations?)\s*\**\s*[:：]", re.I)


def finalize(raw: str, kb: KnowledgeBase, allowed: list[str] | None, fallback: list[str] | None = None, use_cited: bool = True) -> tuple[str, list[str]]:
    """Strip the model's own source line and inline tags; append one canonical 'Sources:' line.

    Cited tags are kept only if they are in `allowed` (default: every tag of the KB and KG). When
    nothing valid was cited, `fallback` tags are used.
    """
    allowed_set = set(allowed if allowed is not None else kb.valid_tags)
    cited = [t for t in TAG_RE.findall(raw) if t in allowed_set] if use_cited else []
    body_lines = [l for l in raw.strip().splitlines() if not SOURCES_LINE_RE.match(l)]
    body = "\n".join(body_lines)
    # a "Sources: [B], [T2]" the model put at the end of a sentence rather than on its own line
    body = re.sub(r"(?:\s*\b(?:Sources?|References?)\s*[:：](?:[\s,;.]|\[[A-Z]{1,5}\d{0,2}\])*)+$", "", body, flags=re.I | re.M)
    # keep valid inline tags ("06:00-21:30 per [T2]" must stay readable), drop invented ones
    body = TAG_RE.sub(lambda m: m.group(0) if (use_cited and m.group(1) in allowed_set) else "", body)
    body = re.sub(r"\(\s*[,;]?\s*\)", "", body)  # "( )" left after removing "([B])"
    body = re.sub(r"[ \t]+([.,;:!?])", r"\1", body)
    body = re.sub(r"[ \t]{2,}", " ", body).strip()
    sources = kb.order_tags(cited) or kb.order_tags(fallback or [])
    if DONT_KNOW_RE.search(body) and len(body) < 300:
        sources = []  # an "I don't know" used no fact, so it cites none
    if not body:
        body = "I don't know; the temple knowledge doesn't cover that."
        sources = []
    if sources:
        body += "\n\nSources: " + ", ".join(f"[{t}]" for t in sources)
    return body, sources
