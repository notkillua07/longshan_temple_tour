"""The Longshan knowledge graph, read-only, from KG_DIR.

Provides: loading, entity linking (labels + aliases, pipeline normalisation, fuzzy >= 82), tour
scenes, conflicting-source claims, triple-to-sentence rendering, and the neighbourhood / path
retrieval used by GraphRAG.
"""

from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import networkx as nx
from rapidfuzz import fuzz, process
from rdflib import RDF, Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, RDFS, SKOS

from agent.config import DOMAIN_KEYWORDS, FUZZY_THRESHOLD, settings
from agent.text import STOPWORDS, has_cjk, norm, tokens_with_case

LST = Namespace("http://example.org/longshan/ontology#")
RES = Namespace("http://example.org/longshan/resource/")

SPARQL_PREFIXES = (
    f"PREFIX lst: <{LST}>\n"
    f"PREFIX res: <{RES}>\n"
    f"PREFIX rdfs: <{RDFS}>\n"
    f"PREFIX skos: <{SKOS}>\n"
    f"PREFIX dcterms: <{DCTERMS}>\n"
)

TEMPLE_ID = "lungshan_temple"
# Node types never linked from a question (scenes and sources describe the tour and the
# documents; blessing domains are reached through DOMAIN_KEYWORDS instead, so "weather" in an
# off-topic question doesn't link to dom_weather).
NO_LINK_TYPES = {"TourScene", "SourceDocument", "BlessingDomain", "Claim"}
# Relations that are bookkeeping, not facts about the temple
SKIP_RELATIONS = {"type", "source", "hasClaim", "claimSource", "wasDerivedFrom", "depictsSpace"}
# Inferred structural edges that would make every node 2 hops from every other
HUB_INFERRED_RELATIONS = {"hasPart", "locatedIn"}
# Low-information structural relations, ranked last when the context is capped
STRUCTURAL_RELATIONS = {"partOf", "hasPart", "locatedIn"}
# Aliases made only of these words must match exactly (no fuzzy), e.g. "main hall", "rear hall"
GENERIC_WORDS = {"main", "rear", "back", "front", "east", "west", "hall", "wing", "chamber", "side", "gate", "the", "of"}
# Words around "Longshan/Lungshan Temple" that still mean this temple
OWN_QUALIFIERS = {"bangka", "banka", "banga", "mengjia", "manka", "monga", "wanhua", "taipei", "taipeis"}
# Qualifiers that mean the ancestral temple in Fujian, which is in the KG as its own node
ANCESTRAL_QUALIFIERS = {"jinan", "chinchiang", "jinjiang", "fujian", "quanzhou"}
# Other Longshan temples in Taiwan; any other capitalised qualifier is also treated as foreign
KNOWN_OTHER_TEMPLE_PLACES = {"lugang", "lukang", "tainan", "tamsui", "danshui", "hsinchu", "fengshan", "kaohsiung", "yilan"}
DEICTIC_TEMPLE_WORDS = {"the", "this", "your"}
# Titles stripped to make short forms of figure names (normalised, so "Di Jun" is "dijun")
FIGURE_TITLES = ("bodhisattva", "buddha", "dijun", "shenjun", "xianshi", "xingjun", "zunwang", "dadi", "fuzi", "furen", "niangniang")
SENTENCE_START_WORDS ={"is", "was", "when", "where", "what", "who", "how", "why", "does", "did", "do", "tell", "the", "can", "which", "are"}

LITERAL_FACTS = {
    "description": "{label}: {value}.",
    "year": "{label} happened in {value}.",
    "reignPeriod": "{label} was in the reign of Emperor {value}.",
    "mapNumber": "{label} is number {value} on the brochure map.",
    "address": "The address of {label} is {value}.",
    "telephone": "The phone number of {label} is {value}.",
    "heritageStatus": "{label} heritage status: {value}.",
    "facing": "{label} faces {value}.",
    "areaPing": "{label} covers about {value} ping.",
    "pillarCount": "{label} has {value} pillars.",
    "groupSize": "{label} has {value} members.",
    "donationAmount": "{label}: donation of {value}.",
    "lunarMonth": "{label} is in lunar month {value}.",
}

RELATION_PHRASES = {
    "attendantOf": "is an attendant of",
    "hasAttendant": "has the attendant",
    "enshrinedIn": "is enshrined in",
    "blessesFor": "is prayed to for",
    "recommendedFor": "is recommended for prayers about",
    "memberOf": "is a member of",
    "locatedIn": "is located in",
    "partOf": "is part of",
    "hasPart": "includes",
    "affected": "affected",
    "leadsTo": "leads to",
    "adjacentTo": "is next to",
    "hosts": "hosts",
    "depictsCharactersFrom": "depicts characters from",
    "servantOf": "is a servant of",
    "originatedFrom": "originated from",
    "materialFrom": "uses material from",
    "madeBy": "was made by",
    "castBy": "was cast by",
    "moldMadeBy": "had its mold made by",
    "mountOf": "is the horse (mount) of",
    "depictsDeity": "depicts",
    "survived": "survived",
    "spiritDividedFrom": "had its spirit divided from",
    "participant": "had as participant",
    "ledBy": "was led by",
    "creator": "was created by",
    "attendee": "was attended by",
    "depictsSpace": "shows",
}

# The same relations read from the other end: object, phrase, subject (for showing paths)
REVERSED_PHRASES = {
    "attendantOf": "has the attendant",
    "hasAttendant": "is an attendant of",
    "enshrinedIn": "houses",
    "blessesFor": "is a blessing given by",
    "recommendedFor": "is best prayed for in",
    "memberOf": "has the member",
    "locatedIn": "contains",
    "partOf": "includes",
    "hasPart": "is part of",
    "affected": "was affected by",
    "leadsTo": "is reached from",
    "adjacentTo": "is next to",
    "hosts": "is held at",
    "depictsCharactersFrom": "gives the characters for",
    "servantOf": "has the servant",
    "originatedFrom": "is the origin of",
    "materialFrom": "supplied material for",
    "madeBy": "made",
    "castBy": "cast",
    "moldMadeBy": "made the mold for",
    "mountOf": "has the horse (mount)",
    "depictsDeity": "is depicted by",
    "survived": "was survived by",
    "spiritDividedFrom": "gave part of its spirit to",
    "participant": "took part in",
    "ledBy": "led",
    "creator": "created",
    "attendee": "attended",
    "depictsSpace": "is shown in",
}


def local(uri: object) -> str:
    s = str(uri)
    return s.rsplit("#", 1)[-1].rsplit("/", 1)[-1]


def relation_phrase(rel: str) -> str:
    if rel in RELATION_PHRASES:
        return RELATION_PHRASES[rel]
    return re.sub(r"(?<!^)([A-Z])", r" \1", rel).lower()


@dataclass(frozen=True)
class Edge:
    s: str
    rel: str
    o: str
    inferred: bool = False

    def hop(self) -> str:
        return f"{self.s} -{self.rel}-> {self.o}"


@dataclass
class Link:
    id: str
    label: str
    text: str  # the question words that matched
    score: float
    how: str  # exact | fuzzy | cjk


@dataclass
class LinkResult:
    entities: list[Link] = field(default_factory=list)
    domains: list[str] = field(default_factory=list)  # BlessingDomain ids from DOMAIN_KEYWORDS
    other_temple: str | None = None  # e.g. "Lugang Longshan Temple"

    @property
    def ids(self) -> list[str]:
        return [e.id for e in self.entities]

    @property
    def linked(self) -> bool:
        return bool(self.entities or self.domains)


@dataclass
class Claim:
    prop: str
    value: str
    tag: str
    source_label: str


class KnowledgeGraph:
    def __init__(self, kg_dir: Path | None = None):
        kg_dir = Path(kg_dir or settings.kg_dir)
        self.kg_dir = kg_dir
        full = load_full_graph(kg_dir / "kg" / "longshan_full.ttl")
        inferred = Graph().parse(str(kg_dir / "kg" / "longshan_kg_inferred.ttl"), format="turtle")
        self.full_triple_count = len(full)

        # Keep only triples whose subject is in the res: namespace (the brief, 2.3)
        self.graph = Graph()
        for t in full:
            if str(t[0]).startswith(str(RES)):
                self.graph.add(t)
        g = self.graph

        self.labels: dict[str, str] = {}
        self.aliases: dict[str, list[str]] = defaultdict(list)
        self.types: dict[str, set[str]] = defaultdict(set)
        self.literals: dict[str, list[tuple[str, str]]] = defaultdict(list)
        self.source_tags: dict[str, list[str]] = defaultdict(list)
        tag_of_source: dict[str, str] = {}
        for s, o in sorted(g.subject_objects(LST.sourceTag)):
            tag_of_source[local(s)] = str(o)
        self.tag_labels = {tag: str(g.value(RES[sid], RDFS.label)) for sid, tag in tag_of_source.items()}

        inferred_set = {(local(s), local(p), local(o)) for s, p, o in inferred}
        self.edges: list[Edge] = []
        # sorted: rdflib iterates in hash order, which changes per process and would change the prompts
        for s, p, o in sorted(g):
            sid, rel = local(s), local(p)
            if p == RDFS.label:
                self.labels[sid] = str(o)
            elif p == SKOS.altLabel:
                self.aliases[sid].append(str(o))
            elif p == RDF.type:
                if str(o).startswith(str(LST)):
                    self.types[sid].add(local(o))
            elif p == DCTERMS.source:
                tag = tag_of_source.get(local(o))
                if tag:
                    self.source_tags[sid].append(tag)
            elif isinstance(o, Literal):
                if rel in LITERAL_FACTS:
                    self.literals[sid].append((rel, str(o)))
            elif isinstance(o, URIRef) and str(o).startswith(str(RES)) and rel not in SKIP_RELATIONS:
                oid = local(o)
                self.edges.append(Edge(sid, rel, oid, (sid, rel, oid) in inferred_set))
        self.edges.sort(key=lambda e: (e.s, e.rel, e.o))
        for v in self.aliases.values():
            v.sort()

        self.out_edges: dict[str, list[Edge]] = defaultdict(list)
        self.in_edges: dict[str, list[Edge]] = defaultdict(list)
        for e in self.edges:
            self.out_edges[e.s].append(e)
            self.in_edges[e.o].append(e)

        self.hubs = {TEMPLE_ID} | {n for n, t in self.types.items() if "BlessingDomain" in t}
        self.domain_ids = {n for n, t in self.types.items() if "BlessingDomain" in t}
        self._build_alias_index()
        self.scenes = load_scenes(kg_dir / "tour" / "scenes.json")
        self.scene_by_id = {s["id"]: s for s in self.scenes}
        self._expansion_graph = self._build_expansion_graph()

    # ------------------------------------------------------------------ basics
    def label(self, node_id: str) -> str:
        return self.labels.get(node_id, node_id.replace("_", " "))

    def is_type(self, node_id: str, type_name: str) -> bool:
        return type_name in self.types.get(node_id, set())

    def sources_for(self, node_ids) -> list[str]:
        tags: list[str] = []
        for n in node_ids:
            for t in self.source_tags.get(n, []):
                if t not in tags:
                    tags.append(t)
        return tags

    # ------------------------------------------------------------------ linking
    def _build_alias_index(self) -> None:
        self.alias_index: dict[str, str] = {}
        self.exact_only: set[str] = set()
        self.cjk_aliases: dict[str, str] = {}
        max_words = 1
        linkable = [nid for nid in sorted(self.labels) if not (self.types.get(nid, set()) & NO_LINK_TYPES)]
        for nid in linkable:
            for name in [self.labels[nid], *self.aliases.get(nid, [])]:
                if has_cjk(name):
                    self.cjk_aliases[name] = nid
                    continue
                key = norm(name)
                if not key:
                    continue
                self.alias_index.setdefault(key, nid)
                name_words = re.findall(r"[a-z0-9]+", name.lower())
                max_words = max(max_words, len(name_words))
                if len(key) < 6 or set(name_words) <= GENERIC_WORDS:
                    self.exact_only.add(key)
        # Short forms of figure names without their title ("Guanyin Bodhisattva" -> "Guanyin",
        # "Huatuo Xianshi" -> "Huatuo"), added after the real labels so they never override one.
        for nid in linkable:
            if not (self.types.get(nid, set()) & {"SacredFigure", "Deity"}):
                continue
            for name in [self.labels[nid], *self.aliases.get(nid, [])]:
                key = norm(name)
                for title in FIGURE_TITLES:
                    if key.endswith(title) and len(key) - len(title) >= 5:
                        self.alias_index.setdefault(key[: -len(title)], nid)
        # KG ids are readable names too ("guan_yu" -> "Guan Yu"); exact match only, lowest priority
        for nid in linkable:
            key = norm(nid)
            if len(key) >= 5 and not key.startswith(("dom", "ev", "fest", "scene", "source", "claim")):
                if key not in self.alias_index:
                    self.alias_index[key] = nid
                    self.exact_only.add(key)
        self._fuzzy_keys = [k for k in self.alias_index if k not in self.exact_only]
        self._max_ngram = max_words + 1

    def _fuzzy(self, key: str) -> tuple[str, float] | None:
        if len(key) < 6:
            return None
        hit = process.extractOne(key, self._fuzzy_keys, scorer=fuzz.ratio, score_cutoff=FUZZY_THRESHOLD)
        return (self.alias_index[hit[0]], float(hit[1])) if hit else None

    def link(self, text: str) -> LinkResult:
        """Link question words to KG nodes over word n-grams.

        Two passes, longest n-gram first in each: exact alias matches, then fuzzy matches
        (ratio >= 82) on the words left over. Exact first, so a fuzzy n-gram can't swallow a
        neighbouring qualifier ("Lugang Longshan Temple" must not become this temple).
        """
        result = LinkResult()
        toks = tokens_with_case(text)
        lowers = [t[0] for t in toks]
        used = [False] * len(toks)
        found: dict[str, Link] = {}

        for nid_alias, nid in self.cjk_aliases.items():
            if nid_alias in text and nid not in found:
                found[nid] = Link(nid, self.label(nid), nid_alias, 100.0, "cjk")

        for fuzzy_pass in (False, True):
            self._link_pass(toks, lowers, used, found, result, fuzzy_pass)

        # "the temple" / "this temple" means Bangka Lungshan Temple, unless another temple was named
        if TEMPLE_ID not in found and not result.other_temple:
            for i in range(1, len(toks)):
                if lowers[i] == "temple" and not used[i] and lowers[i - 1] in DEICTIC_TEMPLE_WORDS:
                    found[TEMPLE_ID] = Link(TEMPLE_ID, self.label(TEMPLE_ID), f"{toks[i-1][1]} {toks[i][1]}", 90.0, "context")
                    break

        result.entities = sorted(found.values(), key=lambda l: (-l.score, l.id))
        result.domains = self.domains_in(text)
        return result

    def _link_pass(self, toks, lowers, used, found, result: LinkResult, fuzzy_pass: bool) -> None:
        for n in range(min(self._max_ngram, len(toks)), 0, -1):
            for i in range(0, len(toks) - n + 1):
                if any(used[i : i + n]):
                    continue
                gram = lowers[i : i + n]
                if gram[0] in STOPWORDS or gram[-1] in STOPWORDS:
                    continue
                key = "".join(gram)
                if fuzzy_pass:
                    m = self._fuzzy(key)
                    if not m:
                        continue
                    nid, score, how = m[0], m[1], "fuzzy"
                else:
                    if key not in self.alias_index:
                        continue
                    nid, score, how = self.alias_index[key], 100.0, "exact"
                if nid == TEMPLE_ID:
                    verdict = self._temple_qualifier(toks, i, n)
                    if verdict == "ancestral":
                        nid = "lungshan_jinan"
                    elif verdict is not None:
                        result.other_temple = verdict
                        for j in range(i, i + n):
                            used[j] = True
                        continue
                for j in range(i, i + n):
                    used[j] = True
                if nid not in found or found[nid].score < score:
                    found[nid] = Link(nid, self.label(nid), " ".join(t[1] for t in toks[i : i + n]), score, how)

    def _temple_qualifier(self, toks, i: int, n: int) -> str | None:
        """Decide whether 'Longshan Temple' at toks[i:i+n] is this temple.

        Returns None (this temple), "ancestral" (the Fujian temple in the KG), or the name of another
        temple ("Lugang Longshan Temple"), which must not link to this temple.
        """
        matched = " ".join(t[1] for t in toks[i : i + n])
        lowers = [t[0] for t in toks[i : i + n]]
        if any(w in OWN_QUALIFIERS for w in lowers):
            return None
        # word(s) before: skip a possessive "s" ("Lugang's Longshan Temple")
        j = i - 1
        if j >= 0 and toks[j][0] == "s":
            j -= 1
        if j >= 0:
            low, orig = toks[j]
            if low in OWN_QUALIFIERS:
                return None
            if low in ANCESTRAL_QUALIFIERS:
                return "ancestral"
            if low in KNOWN_OTHER_TEMPLE_PLACES or (orig[:1].isupper() and j > 0 and low not in SENTENCE_START_WORDS and low not in STOPWORDS):
                return f"{orig} {matched}"
        # "Longshan Temple in/of/at <Place>"
        k = i + n
        if k + 1 < len(toks) and toks[k][0] in {"in", "of", "at"}:
            low, orig = toks[k + 1]
            if low in OWN_QUALIFIERS:
                return None
            if low in ANCESTRAL_QUALIFIERS:
                return "ancestral"
            if low in KNOWN_OTHER_TEMPLE_PLACES or orig[:1].isupper():
                return f"{matched} in {orig}"
        return None

    def domains_in(self, text: str) -> list[str]:
        doms: list[str] = []
        for w, _ in tokens_with_case(text):
            keys = [w]
            if w.endswith("s"):
                keys.append(w[:-1])
            for k in keys:
                for d in DOMAIN_KEYWORDS.get(k, []):
                    if d in self.domain_ids and d not in doms:
                        doms.append(d)
        return doms

    # ------------------------------------------------------------------ claims
    def claims(self, prop: str) -> list[Claim]:
        out = []
        temple = RES[TEMPLE_ID]
        for c in self.graph.objects(temple, LST.hasClaim):
            if str(self.graph.value(c, LST.claimProperty)) != prop:
                continue
            src = self.graph.value(c, LST.claimSource)
            tag = str(self.graph.value(src, LST.sourceTag)) if src is not None else "?"
            out.append(Claim(prop, str(self.graph.value(c, LST.claimValue)), tag, str(self.graph.value(src, RDFS.label))))
        order = {"B": 0}
        return sorted(out, key=lambda c: (order.get(c.tag, 1), c.tag))

    # ------------------------------------------------------------------ scenes
    def scene_spaces(self, scene_id: str | None) -> list[str]:
        scene = self.scene_by_id.get(scene_id or "")
        if not scene:
            return []
        return [s.split(":", 1)[1] if ":" in s else s for s in scene["spaces"]]

    def figures_in(self, space_ids) -> list[str]:
        """Figures enshrined in the given spaces, in map-number order."""
        figs = []
        for sp in space_ids:
            for e in self.in_edges.get(sp, []):
                if e.rel == "enshrinedIn" and e.s not in figs:
                    figs.append(e.s)

        def key(f):
            nums = [int(v) for r, v in self.literals.get(f, []) if r == "mapNumber" and v.isdigit()]
            return (nums[0] if nums else 999, f)

        return sorted(figs, key=key)

    def spaces_of(self, node_id: str) -> list[str]:
        """The node itself if it is a space, plus the spaces it is directly enshrined or located in."""
        out = [node_id]
        for e in self.out_edges.get(node_id, []):
            if e.rel in {"enshrinedIn", "locatedIn", "partOf"} and not e.inferred and e.o != TEMPLE_ID:
                out.append(e.o)
        return out

    def scenes_for(self, node_ids, limit: int = 3) -> list[str]:
        """Tour scenes showing the given nodes, best match first (scene name similar to the space)."""
        scored: dict[str, tuple[float, int]] = {}
        order = {s["id"]: i for i, s in enumerate(self.scenes)}
        for rank, nid in enumerate(node_ids):
            for depth, sp in enumerate(self.spaces_of(nid)):
                for scene in self.scenes:
                    if sp not in self.scene_spaces(scene["id"]):
                        continue
                    name_sim = fuzz.partial_ratio(norm(self.label(sp)), norm(scene["label"]))
                    score = name_sim - 10 * rank - 5 * depth
                    best = scored.get(scene["id"])
                    if best is None or score > best[0]:
                        scored[scene["id"]] = (score, order[scene["id"]])
        ranked = sorted(scored, key=lambda sid: (-scored[sid][0], scored[sid][1]))
        return ranked[:limit]

    def place_of(self, node_id: str) -> str | None:
        """The space a figure or object is in (itself if it is a space)."""
        if self.is_type(node_id, "Space") or self.is_type(node_id, "Hall"):
            return node_id
        for e in self.out_edges.get(node_id, []):
            if e.rel in {"enshrinedIn", "locatedIn"} and not e.inferred and e.o != TEMPLE_ID:
                return e.o
        return None

    def side_of(self, node_id: str) -> str | None:
        """'west' / 'east' / 'centre', from the descriptions along enshrinedIn/partOf (brochure [B])."""
        cur, seen = node_id, set()
        while cur and cur not in seen and cur != TEMPLE_ID:
            seen.add(cur)
            text = " ".join([cur, *(v for r, v in self.literals.get(cur, []) if r == "description")]).lower()
            for side in ("west", "east", "centre", "center"):
                if re.search(rf"\b{side}", text):
                    return "centre" if side == "center" else side
            nxt = [e.o for e in self.out_edges.get(cur, []) if e.rel in {"enshrinedIn", "partOf", "locatedIn"} and not e.inferred and e.o != TEMPLE_ID]
            cur = nxt[0] if nxt else None
        return None

    # ------------------------------------------------------------------ sentences
    def edge_sentence(self, e: Edge) -> str:
        s_label = self.label(e.s)
        if self.is_type(e.s, "TourScene"):
            s_label = f"The tour panorama '{s_label}'"
        return f"{s_label} {relation_phrase(e.rel)} {self.label(e.o)}."

    def literal_sentences(self, node_id: str) -> list[str]:
        lab = self.label(node_id)
        out = []
        aliases = self.aliases.get(node_id, [])
        if aliases:
            out.append(f"{lab} is also called {', '.join(aliases)}.")
        for rel, value in self.literals.get(node_id, []):
            out.append(LITERAL_FACTS[rel].format(label=lab, value=value.strip()))
        return out

    # ------------------------------------------------------------------ retrieval
    def _expandable(self, e: Edge) -> bool:
        if e.inferred and e.rel in HUB_INFERRED_RELATIONS:
            return False
        return not (self.is_type(e.s, "TourScene") or self.is_type(e.o, "TourScene"))

    def _build_expansion_graph(self) -> nx.Graph:
        G = nx.Graph()
        for e in self.edges:
            if self._expandable(e):
                G.add_edge(e.s, e.o)
        return G

    def neighbourhood(self, seeds: list[str], depth: int = 2) -> list[tuple[int, Edge]]:
        """Edges within `depth` hops of the seeds, never expanding through hub nodes."""
        seen_edges: dict[Edge, int] = {}
        frontier = list(dict.fromkeys(seeds))
        visited = set(frontier)
        for level in range(1, depth + 1):
            nxt = []
            for node in frontier:
                if node in self.hubs and node not in seeds:
                    continue
                for e in self.out_edges.get(node, []) + self.in_edges.get(node, []):
                    if not self._expandable(e):
                        continue
                    seen_edges.setdefault(e, level)
                    other = e.o if e.s == node else e.s
                    if other not in visited:
                        visited.add(other)
                        nxt.append(other)
            frontier = nxt
        return sorted(((lvl, e) for e, lvl in seen_edges.items()), key=lambda x: (x[0], x[1].rel in STRUCTURAL_RELATIONS, x[1].s, x[1].rel, x[1].o))

    def edge_between(self, a: str, b: str) -> Edge | None:
        for e in self.out_edges.get(a, []):
            if e.o == b and self._expandable(e):
                return e
        for e in self.in_edges.get(a, []):
            if e.s == b and self._expandable(e):
                return e
        return None

    def paths_between(self, seeds: list[str], max_len: int = 4) -> list[list[Edge]]:
        """Shortest paths between each pair of seeds, not passing through hubs."""
        paths = []
        seeds = [s for s in dict.fromkeys(seeds) if s in self._expansion_graph]
        for i, a in enumerate(seeds):
            for b in seeds[i + 1 :]:
                allowed = {n for n in self._expansion_graph if n not in self.hubs} | {a, b}
                sub = self._expansion_graph.subgraph(allowed)
                try:
                    nodes = nx.shortest_path(sub, a, b)
                except (nx.NetworkXNoPath, nx.NodeNotFound):
                    continue
                if len(nodes) - 1 > max_len:
                    continue
                path = [self.edge_between(x, y) for x, y in zip(nodes, nodes[1:])]
                if all(path):
                    paths.append(path)
        return paths

    def path_hop(self, path: list[Edge]) -> str:
        """Render a path as `a -rel-> b <-rel- c`, the eval_questions.csv kg_path format."""
        start = path[0].s
        if len(path) > 1 and start in (path[1].s, path[1].o):
            start = path[0].o  # the first edge's other end is where the path begins
        out = start
        cur = start
        for e in path:
            if e.s == cur:
                out += f" -{e.rel}-> {e.o}"
                cur = e.o
            else:
                out += f" <-{e.rel}- {e.s}"
                cur = e.s
        return out

    def recommendations(self, domains: list[str]) -> list[tuple[str, str, list[str]]]:
        """(domain, hall, figures there that bless for the domain) via inferred lst:recommendedFor."""
        out = []
        for d in domains:
            for e in self.in_edges.get(d, []):
                if e.rel != "recommendedFor":
                    continue
                hall = e.s
                figs = [
                    f.s
                    for f in self.in_edges.get(d, [])
                    if f.rel == "blessesFor" and any(x.rel == "enshrinedIn" and x.o == hall for x in self.out_edges.get(f.s, []))
                ]
                out.append((d, hall, sorted(figs)))
        return out


def load_scenes(path: Path | None = None) -> list[dict]:
    with open(path or settings.scenes_json, encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=4)
def load_full_graph(path: Path | None = None) -> Graph:
    """Load kg/longshan_full.ttl (ontology + asserted + inferred triples)."""
    g = Graph()
    g.parse(str(path or settings.full_ttl), format="turtle")
    return g


@lru_cache(maxsize=2)
def get_kg(kg_dir: Path | None = None) -> KnowledgeGraph:
    return KnowledgeGraph(kg_dir)


def run_query(graph: Graph, query: str) -> list[list[str]]:
    """Run a SPARQL query stored without PREFIX lines; return rows as strings."""
    return [[str(v) for v in row] for row in graph.query(SPARQL_PREFIXES + query)]


def load_multihop_queries(path: Path | None = None) -> dict[str, dict]:
    with open(path or settings.multihop_queries_json, encoding="utf-8") as f:
        return json.load(f)


def asserted_edge_sentences(kg_dir: Path | None = None) -> list[str]:
    """Asserted object edges from neo4j_edges.csv as short sentences using node labels (for CAG).

    Each sentence ends with source tags: the tags both endpoints share in the KG (dcterms:source),
    else the subject's tags; so CAG can cite KG facts like any other knowledge line.
    """
    kg_dir = Path(kg_dir or settings.kg_dir)
    kg = get_kg(kg_dir)
    with open(kg_dir / "kg" / "neo4j_nodes.csv", encoding="utf-8") as f:
        nodes = {r["id"]: r for r in csv.DictReader(f)}
    sentences = []
    with open(kg_dir / "kg" / "neo4j_edges.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["kind"] != "asserted":
                continue
            s, o = nodes.get(r["source"], {}), nodes.get(r["target"], {})
            s_label = s.get("label") or r["source"]
            if s.get("type") == "TourScene":
                s_label = f"The tour panorama '{s_label}'"
            s_tags = kg.source_tags.get(r["source"], [])
            o_tags = kg.source_tags.get(r["target"], [])
            tags = [t for t in s_tags if t in o_tags] or s_tags
            tag_txt = "".join(f" [{t}]" for t in tags)
            sentences.append(f"{s_label} {relation_phrase(r['relation'])} {o.get('label') or r['target']}.{tag_txt}")
    return sentences


if __name__ == "__main__":  # Stage 4.1 check
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    g = load_full_graph()
    print(f"KG_DIR: {settings.kg_dir}")
    print(f"Triples loaded from {settings.full_ttl.name}: {len(g)}")
    for name, spec in load_multihop_queries().items():
        rows = run_query(g, spec["query"])
        ok = sorted(rows) == sorted(spec["rows"])
        print(f"\n[{'OK' if ok else 'MISMATCH'}] {name}")
        for row in rows:
            print("   ", " | ".join(row))
