"""GraphRAG: link question entities to KG nodes, retrieve their 2-hop neighbourhood (never expanding
through hubs: the temple node, blessing domains, inferred hasPart/locatedIn), add the paths between
linked nodes, turn the triples into sentences (capped at ~60), generate. Returns the KG paths used
as `hops` in the `id -relation-> id` format of eval_questions.csv."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
from rank_bm25 import BM25Okapi

from agent.config import GRAPH_MAX_TRIPLES
from agent.engines.base import RULES, finalize, relevant_scene, scene_context
from agent.kg import STRUCTURAL_RELATIONS, Edge, KnowledgeGraph, get_kg
from agent.knowledge import KnowledgeBase, get_kb
from agent.llm import LLM, get_llm
from agent.text import bm25_tokens, words
from agent.types import AgentResult, Turn

GRAPH_SYSTEM = RULES + "\n- The facts below come from the temple's knowledge graph. Answer only from them."
DEICTIC = {"this", "here", "these", "that", "she", "he", "her", "him", "they", "them", "it"}
MAX_HOPS = 12
# Question words naming an ontology class whose members become seeds
CLASS_WORDS = {
    "bodhisattva": "Bodhisattva",
    "buddha": "Buddha",
    "artisan": "Artisan",
    "festival": "Festival",
    "tower": "Tower",
    "gate": "Gate",
    "statue": "Statue",
}


@dataclass
class GraphContext:
    seeds: list[str] = field(default_factory=list)
    facts: list[str] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)  # rendered hop chains
    path_edges: list[list[Edge]] = field(default_factory=list)
    nodes: list[str] = field(default_factory=list)  # every node mentioned in the facts
    domains: list[str] = field(default_factory=list)  # blessing domains the visitor asked about


class GraphRAGEngine:
    name = "graphrag"

    def __init__(self, llm: LLM | None = None, kb: KnowledgeBase | None = None, kg: KnowledgeGraph | None = None, max_triples: int = GRAPH_MAX_TRIPLES):
        self._llm = llm
        self.kb = kb or get_kb()
        self.kg = kg or get_kg()
        self.max_triples = max_triples
        # Fallback seeding when nothing links: BM25 over node labels, aliases and descriptions
        self._node_ids = [n for n in sorted(self.kg.labels) if not (self.kg.types.get(n, set()) & {"TourScene", "SourceDocument", "BlessingDomain"})]
        docs = []
        for n in self._node_ids:
            desc = " ".join(v for r, v in self.kg.literals.get(n, []) if r == "description")
            docs.append(bm25_tokens(" ".join([self.kg.label(n), *self.kg.aliases.get(n, []), desc])))
        self._node_bm25 = BM25Okapi(docs)

    @property
    def llm(self) -> LLM:
        if self._llm is None:
            self._llm = get_llm()
        return self._llm

    # ------------------------------------------------------------------ retrieval
    def seeds_for(self, question: str, scene: str | None) -> tuple[list[str], list[list[Edge]]]:
        """Seed nodes for the question, plus recommendation chains (domain <- figure -> hall)."""
        kg = self.kg
        link = kg.link(question)
        seeds = list(link.ids)
        rec_chains: list[list[Edge]] = []
        for d, hall, figs in kg.recommendations(link.domains):
            for f in figs:
                seeds += [f, hall]
                rec_chains.append([Edge(f, "blessesFor", d), Edge(f, "enshrinedIn", hall)])
            rec_chains.append([Edge(hall, "recommendedFor", d, inferred=True)])
        # domains with no recommended hall: the figures that bless for them
        recommended = {d for d, _, _ in kg.recommendations(link.domains)}
        for d in link.domains:
            if d in recommended:
                continue
            for e in kg.in_edges.get(d, []):
                if e.rel == "blessesFor":
                    seeds.append(e.s)
                    rec_chains.append([e])
        qwords = set(words(question))
        # a class named in the question ("which bodhisattvas ...") seeds all its members
        for w in sorted(qwords):
            cls = CLASS_WORDS.get(w) or CLASS_WORDS.get(w[:-1] if w.endswith("s") else w)
            if cls:
                seeds += sorted(n for n, t in kg.types.items() if cls in t)
        if scene in kg.scene_by_id and (not seeds or qwords & DEICTIC):
            seeds += [s for s in kg.scene_spaces(scene) if s != "lungshan_temple"] or kg.scene_spaces(scene)
        if not seeds:
            seeds = self._fallback_seeds(question)
        return list(dict.fromkeys(seeds)), rec_chains

    def _fallback_seeds(self, question: str) -> list[str]:
        """Nothing linked ("the sea goddess"): take the entities named in the best-matching KB passage
        (the KB says who the sea goddess is), else the nodes whose label/description match best."""
        hits = self.kb.retrieve(question, 1)
        if hits:
            chunk = hits[0][0]
            ids = [e.id for e in self.kg.link(chunk.text).entities if e.id not in self.kg.hubs]
            # keep the order of first appearance in the passage, at most 3 seeds
            ids.sort(key=lambda n: chunk.text.lower().find(self.kg.label(n).lower().split()[0]))
            if ids:
                return ids[:3]
        toks = bm25_tokens(question)
        scores = np.asarray(self._node_bm25.get_scores(toks)) if toks else np.zeros(1)
        if scores.max(initial=0) > 0:
            return [self._node_ids[i] for i in np.argsort(-scores)[:2] if scores[i] > 0]
        return []

    def retrieve(self, question: str, scene: str | None = None) -> GraphContext:
        kg = self.kg
        seeds, rec_chains = self.seeds_for(question, scene)
        ctx = GraphContext(seeds=seeds, domains=kg.link(question).domains)
        if not seeds:
            return ctx

        facts: list[str] = []
        used: list[Edge] = []

        def add_edge(e: Edge) -> None:
            if e in used or len(facts) >= self.max_triples:
                return
            used.append(e)
            facts.append(kg.edge_sentence(e))

        def add_literals(n: str, limit: int | None = None) -> None:
            for s in kg.literal_sentences(n)[:limit]:
                if s not in facts and len(facts) < self.max_triples:
                    facts.append(s)

        # 1. paths between seeds and recommendation chains (the multi-hop evidence)
        paths = kg.paths_between(seeds) if len(seeds) >= 2 else []
        paths = [p for p in paths if not any(set(p) < set(q) for q in paths)]  # drop sub-paths
        for p in paths:
            ctx.paths.append(kg.path_hop(p))
            ctx.path_edges.append(p)
        for chain in rec_chains:
            first = chain[0]
            hop = first.hop() if len(chain) == 1 else f"{first.o} <-{first.rel}- {first.s} -{chain[1].rel}-> {chain[1].o}"
            if hop not in ctx.paths:
                ctx.paths.append(hop)
                ctx.path_edges.append(chain)
        for p in ctx.path_edges:
            for e in p:
                add_edge(e)
        # 2. what the seeds are (labels, aliases, descriptions, years, ...)
        for n in seeds:
            add_literals(n)
        # 3. the 2-hop neighbourhood: level-1 facts, what those neighbours are, level-1 structure
        #    (partOf/locatedIn), then level 2
        hood = kg.neighbourhood(seeds, depth=2)
        level1 = [e for lvl, e in hood if lvl == 1]
        level2 = [e for lvl, e in hood if lvl == 2]
        for e in level1:
            if e.rel not in STRUCTURAL_RELATIONS:
                add_edge(e)
        for e in level1:
            other = e.o if e.s in seeds else e.s
            if other not in kg.hubs and e.rel not in STRUCTURAL_RELATIONS:
                add_literals(other, limit=3)
        for e in level1:
            add_edge(e)
        for e in level2:
            add_edge(e)

        ctx.facts = facts
        ctx.edges = used
        ctx.nodes = list(dict.fromkeys([*seeds, *(n for e in used for n in (e.s, e.o))]))
        return ctx

    # ------------------------------------------------------------------ answer
    def hops_for(self, ctx: GraphContext, answer: str) -> list[str]:
        """Paths between seeds, recommendation chains, and context edges that link a seed (or an
        entity named in the answer) to an entity named in the answer."""
        hops = list(ctx.paths)
        mentioned = set(self.kg.link(answer).ids)
        anchor = set(ctx.seeds) | mentioned
        for e in ctx.edges:
            if len(hops) >= MAX_HOPS:
                break
            if e.rel in STRUCTURAL_RELATIONS and (e.s in self.kg.hubs or e.o in self.kg.hubs):
                continue  # "X is part of the temple" says nothing about the answer
            if e.s in anchor and e.o in anchor and (e.s in mentioned or e.o in mentioned) and e.hop() not in hops:
                if not any(e in p for p in ctx.path_edges):
                    hops.append(e.hop())
        return hops[:MAX_HOPS]

    def answer(self, question: str, scene: str | None = None, history: list[Turn] | None = None) -> AgentResult:
        t0 = time.perf_counter()
        scene = relevant_scene(self.kg, question, scene)
        ctx = self.retrieve(question, scene)
        if not ctx.facts:
            text = "I don't know: I found nothing about that in the temple's knowledge graph."
            return AgentResult(answer=text, engine="graphrag", latency_ms=int((time.perf_counter() - t0) * 1000))
        facts = "\n".join(f"- {f}" for f in ctx.facts)
        where = scene_context(self.kg, scene)
        where = f"\n\nWhere the visitor is: {where}" if where else ""
        if ctx.domains:
            wish = ", ".join(self.kg.label(d) for d in ctx.domains)
            where += f"\n\nThe visitor's wish matches the blessing domain: {wish}. Recommend the hall recommended for {wish} and its deity."
        messages = [
            {"role": "system", "content": GRAPH_SYSTEM},
            {"role": "user", "content": f"Facts from the temple's knowledge graph:\n{facts}{where}\n\nVisitor's question: {question}"},
        ]
        raw = self.llm.chat(messages)
        hops = self.hops_for(ctx, raw)
        hop_nodes = [n for h in hops for n in h.split() if n in self.kg.labels]
        used_nodes = list(dict.fromkeys([*ctx.seeds, *hop_nodes]))
        tags = self.kg.sources_for(used_nodes)
        text, sources = finalize(raw, self.kb, allowed=tags, fallback=tags, use_cited=False)
        mentioned = self.kg.link(raw).ids
        scene_nodes = [n for n in mentioned if n in ctx.nodes] + ctx.seeds
        return AgentResult(
            answer=text,
            engine="graphrag",
            hops=hops,
            scenes=self.kg.scenes_for(list(dict.fromkeys(scene_nodes))),
            sources=sources,
            latency_ms=int((time.perf_counter() - t0) * 1000),
        )
