"""Router: picks how to answer, in code (not by the LLM). Rules, in order (brief 2.4):

1. `mode` is cag / rag / graphrag -> that engine (side-by-side comparison).
2. No entity linked and the question is far from the knowledge base -> off-topic refusal.
   A question that names another Longshan temple ("Lugang Longshan Temple") and nothing of this
   temple counts as off-topic too, whatever its similarity.
3. An ambiguous reference ("the other one", "she", "this goddess") that neither the scene nor the
   history resolves -> one short clarifying question; the next turn completes the original question.
4. Opening hours, incense policy, bell and drum timing -> the conflicting lst:Claim values, no LLM.
5. Recommendation questions (DOMAIN_KEYWORDS, "where should I pray") -> GraphRAG (lst:recommendedFor).
6. Two or more linked entities, or relation words -> GraphRAG.
7. Everything else -> CAG.
"""

from __future__ import annotations

import re
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field

from agent.config import RECOMMEND_PHRASES, settings
from agent.kg import TEMPLE_ID, Claim, KnowledgeGraph, LinkResult, get_kg
from agent.knowledge import KnowledgeBase, get_kb
from agent.text import norm
from agent.types import AgentResult, Turn

RELATION_WORDS = ("attend", "same", "both", "who else", "which hall", "related", "servant")

# Ambiguous references. Plain "it"/"there" are left out on purpose: with one temple in scope they
# almost always mean the temple and would make the guide ask needless questions; "they"/"them" are
# usually generic people ("when do they strike the bell?").
AMBIGUOUS_RE = re.compile(
    r"\b(the other one|the other ones|other one|that one|this one|the others?|"
    r"he|she|him|her|hers|"
    r"(?:this|that|these|those) (?:goddess|god|deity|deities|statue|statues|figure|figures|one|ones|hall|lady|man|guy))\b",
    re.I,
)

# "This goddess" points at what the visitor is looking at; "she" is whoever was just talked about.
POINTING_RE = re.compile(r"\b(this|these)\b", re.I)

CLAIM_TOPICS = {
    "openingHours": "the opening hours",
    "incense": "incense",
    "bellDrumTiming": "when the bell and the drum are struck",
}
CLAIM_ADVICE = {
    "openingHours": "Please confirm the hours before you go.",
    "incense": "Please check on site whether incense can be bought or burned today.",
    "bellDrumTiming": "The sources disagree, so I can't say which is right.",
}
CLAIM_SCENE_NODES = {
    "openingHours": [],
    "incense": ["incense_vendor", "guanyin_burner"],
    "bellDrumTiming": ["bell_tower", "drum_tower"],
}

REFUSAL = "Sorry, I can only answer questions about Bangka Lungshan Temple in Taipei."
CLARIFY = "Which one do you mean? Please tell me the name of the deity or hall, or pick a scene in the tour."


def claim_property(question: str) -> str | None:
    q = question.lower()
    if re.search(r"\b(opening hours?|open(ing)?|close[sd]?|closing|hours)\b", q) and not re.search(r"\bopen(ed)? in \d", q):
        return "openingHours"
    if "incense" in q and not re.search(r"\bwhere\b", q):
        return "incense"
    if re.search(r"\b(bell|drum)s?\b", q) and re.search(r"\b(when|time|times|dawn|dusk|morning|evening|night|ring|rung|strike|struck|hit|beat|sound)\b", q):
        return "bellDrumTiming"
    return None


def claims_answer(kg: KnowledgeGraph, prop: str, claims: list[Claim]) -> str:
    lines = [f"The sources disagree on {CLAIM_TOPICS[prop]}:"]
    for c in claims:
        who = "The temple brochure" if c.tag == "B" else c.source_label.split(":")[0].strip()
        value = c.value.rstrip(".")
        lines.append(f"- {who} [{c.tag}]: {value}.")
    lines.append(CLAIM_ADVICE[prop])
    return "\n".join(lines)


LOCATION_RE = re.compile(r"\bwhere\b|\bhow (do|can) i (get|find)\b|\bfind\b", re.I)
SIDE_NAMES = {
    "west": "on the Tiger Gate / Drum Tower (west) side",
    "east": "on the Dragon Gate / Bell Tower (east) side",
    "centre": "in the centre",
}


PLURALS = {"goddess": "goddesses", "god": "gods", "deity": "deities", "lady": "goddesses", "statue": "deities", "figure": "deities"}


def scene_resolution(kg: KnowledgeGraph, scene: str | None, question: str = "") -> str:
    """Text appended to a deictic question ("Who is this goddess?") in a scene, saying who is meant.

    Small models pick a random figure from a long list, so the question is completed the way a
    visitor would ask it: "...(Here that means Tianshang Shengmu (Mazu), the namesake of Tianshang
    Shengmu Hall.) Briefly: who is Tianshang Shengmu, and which other goddesses are in that hall?"
    """
    from agent.engines.base import ordered_scene_figures

    spaces = kg.scene_spaces(scene)
    figs = ordered_scene_figures(kg, spaces)
    halls = " and ".join(kg.label(s) for s in spaces)
    if not figs:
        return f" (The visitor is looking at {halls}.)"
    m = re.search(r"\b(goddess|god|deity|lady|statue|figure)", question, re.I)
    plural = PLURALS.get(m.group(1).lower(), "deities") if m else "deities"

    first = figs[0]
    aliases = kg.aliases.get(first, [])
    full = f"{kg.label(first)} ({', '.join(aliases)})" if aliases else kg.label(first)
    home = next((s for s in spaces if norm(kg.label(s)).startswith(norm(kg.label(first)))), None)
    if home:
        return f" (Here that means {full}, the namesake of {kg.label(home)}.) Briefly: who is {kg.label(first)}, and which other {plural} are in {halls}?"
    names = ", ".join(kg.label(f) for f in figs)
    return f" (The visitor is looking at {halls}, where the figures are {names}.) Briefly: which {plural} are there?"


def add_location(kg: KnowledgeGraph, kb: KnowledgeBase, result: AgentResult, link: LinkResult) -> None:
    """For 'where is X?': add one line from the KG: the place, the side of the temple, and the tour scene."""
    target = next((e.id for e in link.entities if e.id != TEMPLE_ID), None)
    if not target:
        return
    place = kg.place_of(target)
    side = kg.side_of(target)
    scenes = kg.scenes_for([target], limit=1)
    bits = []
    if place and place != target:
        bits.append(f"{kg.label(target)} is in {kg.label(place)}" + (f", {SIDE_NAMES[side]}" if side in SIDE_NAMES else ""))
    elif place and side in SIDE_NAMES:
        bits.append(f"{kg.label(target)} is {SIDE_NAMES[side]}")
    if scenes:
        bits.append(f"in the tour, open the panorama '{kg.scene_by_id[scenes[0]]['label']}'")
    if not bits:
        return
    line = "Where to find it: " + "; ".join(bits) + "."
    body, _, _ = result.answer.partition("\n\nSources:")
    tags = kb.order_tags([*result.sources, *kg.sources_for([target, place] if place else [target]), *(["TOUR"] if scenes else [])])
    result.answer = f"{body}\n{line}\n\nSources: " + ", ".join(f"[{t}]" for t in tags)
    result.sources = tags
    if scenes and scenes[0] in result.scenes:
        result.scenes.remove(scenes[0])
    result.scenes = [*scenes, *result.scenes][:3]


def is_short_reply(text: str) -> bool:
    """A reply to a clarifying question ("Mazu's servants"), not a new full question."""
    return len(text.split()) <= 8 or not text.rstrip().endswith("?")


def core(question: str) -> str:
    """A stored question without the context the router added to it."""
    return re.sub(r'\s*\(Context: the previous question was ".*"\)$', "", question)


@dataclass
class Session:
    turns: list[Turn] = field(default_factory=list)
    pending: str | None = None  # the question that got a clarifying question


@dataclass
class Decision:
    """Why the router chose a route (useful for tests and logs)."""

    rule: int
    route: str
    question: str  # the question passed to the engine (may be completed / resolved)
    link: LinkResult
    similarity: float = 0.0
    note: str = ""


class Router:
    def __init__(self, kg: KnowledgeGraph | None = None, kb: KnowledgeBase | None = None, engines=None, threshold: float | None = None):
        self.kg = kg or get_kg()
        self.kb = kb or get_kb()
        self._engines = engines  # optional dict name -> engine (tests); else get_engine()
        default = settings.offtopic_embed_threshold if self.kb.embed_model_name else settings.offtopic_threshold
        self.threshold = default if threshold is None else threshold
        self.sessions: dict[str, Session] = defaultdict(Session)
        self._lock = threading.Lock()

    def engine(self, name: str, llm: str = "local"):
        if self._engines is not None:
            return self._engines.get((name, llm)) or self._engines[name]
        from agent.engines import get_engine

        return get_engine(name, llm)

    def _names_something(self, question: str) -> bool:
        """Does it name a figure or place that "she" or "the other one" could refer to?"""
        return any(i != TEMPLE_ID for i in self.kg.link(question).ids)

    # ------------------------------------------------------------------ decide
    def decide(self, question: str, scene: str | None = None, mode: str = "auto", history: list[Turn] | None = None, pending: str | None = None) -> Decision:
        q = question.strip()
        if pending and is_short_reply(q):  # the visitor answers our clarifying question: finish the original one
            q = f"{pending} (I mean: {q})"
        link = self.kg.link(q)

        # Rule 1: forced engine
        if mode in ("cag", "rag", "graphrag"):
            return Decision(1, mode, q, link)

        ambiguous = bool(AMBIGUOUS_RE.search(q)) and not link.entities and not link.domains
        # the street view shows the whole temple, which doesn't tell who "this goddess" is
        scene_ok = self.kg.scene_spaces(scene) not in ([], [TEMPLE_ID])
        prev = next((t for t in reversed(history or []) if not t.clarify and t.engine != "refusal"), None)
        resolved_by = None
        prop = claim_property(q)  # from the visitor's own words, before any context is added
        history_ok = prev is not None and self._names_something(core(prev.question))
        if ambiguous and scene_ok and (POINTING_RE.search(q) or not history_ok):
            resolved_by = "scene"
        elif ambiguous and history_ok:
            resolved_by = "history"
            q = f'{q} (Context: the previous question was "{core(prev.question)}")'
            link = self.kg.link(q)

        # Rule 2: off-topic. A claim topic (opening hours, incense, bell and drum) links to the
        # temple's lst:Claim nodes, so it counts as linked.
        sim = self.kb.similarity(q)
        linked = bool(link.entities or link.domains or prop)
        if not linked and not ambiguous:
            if link.other_temple:
                return Decision(2, "refusal", q, link, sim, f"other temple: {link.other_temple}")
            if sim < self.threshold:
                return Decision(2, "refusal", q, link, sim, "no entity, low similarity")

        # Rule 3: ambiguous and unresolved
        if ambiguous and resolved_by is None:
            return Decision(3, "clarify", q, link, sim)

        # Rule 4: conflicting sources
        if prop:
            return Decision(4, "claims", q, link, sim, prop)

        # Rule 5: recommendations
        ql = q.lower()
        if link.domains or any(p in ql for p in RECOMMEND_PHRASES):
            return Decision(5, "graphrag", q, link, sim, "recommendation")

        # Scene resolution: say in the question who "this goddess" is (the hall's namesake first), so
        # even a small model can't pick the wrong figure. Routing still uses the original links.
        engine_q = q + scene_resolution(self.kg, scene, q) if resolved_by == "scene" else q

        # Rule 6: multi-entity / relational
        if len(link.entities) >= 2 or any(w in ql for w in RELATION_WORDS):
            return Decision(6, "graphrag", engine_q, link, sim, "multi-hop")

        # Rule 7
        return Decision(7, "cag", engine_q, link, sim, f"resolved by {resolved_by}" if resolved_by else "")

    # ------------------------------------------------------------------ answer
    def ask(self, question: str, scene: str | None = None, mode: str = "auto", session_id: str | None = None, llm: str | None = None) -> AgentResult:
        t0 = time.perf_counter()
        llm = (llm or settings.answer_llm or "local").lower()
        session = self.sessions[session_id] if session_id else Session()
        pending = session.pending if mode == "auto" else None
        d = self.decide(question, scene, mode, session.turns, pending)

        if d.route == "refusal":
            extra = f" {d.link.other_temple} is a different temple." if d.link.other_temple else ""
            result = AgentResult(answer=REFUSAL + extra, engine="refusal", refused=True)
        elif d.route == "clarify":
            result = AgentResult(answer=CLARIFY, engine="clarify", clarify=True)
        elif d.route == "claims":
            prop = d.note
            claims = self.kg.claims(prop)
            tags = self.kb.order_tags(c.tag for c in claims)
            text = claims_answer(self.kg, prop, claims) + "\n\nSources: " + ", ".join(f"[{t}]" for t in tags)
            result = AgentResult(answer=text, engine="claims", sources=tags, scenes=self.kg.scenes_for(CLAIM_SCENE_NODES[prop]))
        else:
            result = self.engine(d.route, llm).answer(d.question, scene, session.turns)
            result.llm = llm
            if mode == "auto" and LOCATION_RE.search(question):
                add_location(self.kg, self.kb, result, d.link)

        if d.route in ("refusal", "clarify", "claims"):
            result.llm = "none"
        result.latency_ms = int((time.perf_counter() - t0) * 1000)
        if session_id:
            with self._lock:
                session.pending = question if result.clarify else None
                session.turns.append(Turn(question=d.question, answer=result.answer, engine=result.engine, clarify=result.clarify))
                del session.turns[:-20]
        return result
