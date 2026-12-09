"""The knowledge base (data/longshan_knowledge.md): source tags, chunks for RAG, similarity for the
off-topic check, and the full knowledge text preloaded by CAG."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from agent.config import settings
from agent.kg import asserted_edge_sentences, get_kg
from agent.text import bm25_tokens, find_tags

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
LIST_ITEM_RE = re.compile(r"^\s*(?:[-*]|\d+\.)\s+")
MAX_CHUNK_CHARS = 700
# Left/right as visitors and the team's tour name them. Derived from the brochure map ([B]: Humen exit at the
# west (left) end, Longmen entrance at the east (right) end, Drum Tower in the west wing, Bell Tower in
# the east wing, Yuelao Hall on the west, Huatuo Hall on the east) and the team's visitor map [MAP2].
ORIENTATION = (
    "- Seen from the street, the west (left) side of the temple is the Drum Tower / Tiger Gate (Humen) side, "
    "and the east (right) side is the Bell Tower / Dragon Gate (Longmen) side. [B] [MAP2]\n"
    "- So Yuelao Hall is on the Tiger Gate / Drum Tower side of the rear hall, and Huatuo Hall is on the "
    "Dragon Gate / Bell Tower side. [B]"
)
# Conversational filler that says nothing about the topic (ignored by the off-topic coverage score)
COVERAGE_FILLER = frozenset(
    "tell know please like get go going much many want need way find see give make thing things kind sort "
    "could would let ask question answer explain describe show".split()
)


@dataclass
class Chunk:
    id: int
    section: str  # heading path, e.g. "Deities > Yuelao Hall (west side hall), deity 24"
    text: str
    tags: list[str] = field(default_factory=list)

    def as_context(self) -> str:
        tags = " ".join(f"[{t}]" for t in self.tags)
        return f"(Section: {self.section}; sources: {tags})\n{self.text}"


def kb_sources(text: str) -> dict[str, str]:
    """Tag -> description from the '## Sources' section."""
    part = text.split("\n## Sources", 1)[-1] if "\n## Sources" in text else ""
    out = {}
    for line in part.splitlines():
        m = re.match(r"^\s*-\s*\[([A-Z]+\d*)\]\s*(.*)$", line)
        if m:
            out[m.group(1)] = m.group(2).strip()
    return out


def _section_default_tags(lines: list[str]) -> list[str]:
    """Tags that apply to a whole section: tags in its heading, or a '[B] unless tagged otherwise' line."""
    tags: list[str] = []
    for line in lines:
        if "unless tagged otherwise" in line:
            tags += find_tags(line)
    return tags


def chunk_knowledge(text: str) -> list[Chunk]:
    """Split by heading, then by paragraph; long list blocks are split into groups of items.

    Each chunk keeps its own source tags plus its section's tag (inherited by sub-sections). A
    tagless block that follows a lead-in line ending in ':' inherits the lead-in's tags.
    """
    body = text.split("\n## Sources", 1)[0]
    lines = body.splitlines()

    # Collect sections: (level, title, lines)
    sections: list[tuple[int, str, list[str]]] = []
    cur: tuple[int, str, list[str]] = (1, "Introduction", [])
    for line in lines:
        m = HEADING_RE.match(line)
        if m:
            sections.append(cur)
            cur = (len(m.group(1)), m.group(2).strip(), [])
        else:
            cur[2].append(line)
    sections.append(cur)

    chunks: list[Chunk] = []
    stack: list[tuple[int, str, list[str]]] = []  # (level, title, default tags)
    for level, title, sec_lines in sections:
        while stack and stack[-1][0] >= level:
            stack.pop()
        own_default = find_tags(title) + _section_default_tags(sec_lines)
        inherited = [t for _, _, tags in stack for t in tags]
        stack.append((level, title, own_default))
        clean_title = re.sub(r"\s*\[[A-Z]+\d*\]", "", title)
        path = " > ".join(re.sub(r"\s*\[[A-Z]+\d*\]", "", t) for lvl, t, _ in stack if lvl > 1 or len(stack) == 1)
        section_tags = list(dict.fromkeys(inherited + own_default))

        # paragraphs
        paragraphs, buf = [], []
        for line in sec_lines:
            if line.strip():
                buf.append(line)
            elif buf:
                paragraphs.append(buf)
                buf = []
        if buf:
            paragraphs.append(buf)

        prev_tags: list[str] = []
        prev_leadin = False
        for para in paragraphs:
            for group in _split_long(para):
                text_block = "\n".join(group).strip()
                own = find_tags(text_block)
                if not own and prev_leadin:
                    own = prev_tags
                tags = list(dict.fromkeys(own + section_tags))
                chunks.append(Chunk(len(chunks), path or clean_title, text_block, tags))
            joined = "\n".join(para).strip()
            prev_leadin = joined.endswith(":")
            prev_tags = find_tags(joined)
    return chunks


def _split_long(para: list[str]) -> list[list[str]]:
    if sum(len(l) for l in para) <= MAX_CHUNK_CHARS:
        return [para]
    items: list[list[str]] = []
    for line in para:
        if LIST_ITEM_RE.match(line) or not items:
            items.append([line])
        else:
            items[-1].append(line)
    groups: list[list[str]] = [[]]
    for item in items:
        if groups[-1] and sum(len(l) for l in groups[-1]) + sum(len(l) for l in item) > MAX_CHUNK_CHARS:
            groups.append([])
        groups[-1].extend(item)
    return [g for g in groups if g]


class KnowledgeBase:
    def __init__(self, path: Path | None = None, embed_model: str | None = None):
        self.path = Path(path or settings.knowledge_md)
        self.text = self.path.read_text(encoding="utf-8")
        self.source_list = kb_sources(self.text)
        self.chunks = chunk_knowledge(self.text)
        self._bm25 = BM25Okapi([bm25_tokens(c.section + " " + c.text) for c in self.chunks])
        self.embed_model_name = embed_model
        self._embedder = None
        self._chunk_vecs = None

    # ------------------------------------------------------------- source tags
    @property
    def valid_tags(self) -> list[str]:
        """KB source tags, then KG source tags (e.g. TOUR, MAP2) that the KB doesn't list."""
        tags = list(self.source_list)
        for t in get_kg().tag_labels:
            if t not in tags:
                tags.append(t)
        return tags

    def order_tags(self, tags) -> list[str]:
        order = {t: i for i, t in enumerate(self.valid_tags)}
        return sorted({t for t in tags if t in order}, key=lambda t: order[t])

    # ------------------------------------------------------------- retrieval
    def bm25_scores(self, question: str) -> np.ndarray:
        q = bm25_tokens(question)
        if not q:
            return np.zeros(len(self.chunks))
        return np.asarray(self._bm25.get_scores(q))

    def _embed(self):
        if self._embedder is None:
            from sentence_transformers import SentenceTransformer

            self._embedder = SentenceTransformer(self.embed_model_name)
            self._chunk_vecs = self._embedder.encode(
                [c.section + "\n" + c.text for c in self.chunks], normalize_embeddings=True
            )
        return self._embedder

    def dense_scores(self, question: str) -> np.ndarray:
        model = self._embed()
        q = model.encode([question], normalize_embeddings=True)[0]
        return self._chunk_vecs @ q

    def retrieve(self, question: str, k: int) -> list[tuple[Chunk, float]]:
        """Top-k chunks by BM25, fused with dense similarity (reciprocal rank) when EMBED_MODEL is set."""
        bm = self.bm25_scores(question)
        if self.embed_model_name:
            dn = self.dense_scores(question)
            rrf = np.zeros(len(self.chunks))
            for scores in (bm, dn):
                for rank, idx in enumerate(np.argsort(-scores)):
                    rrf[idx] += 1.0 / (60 + rank)
            order = np.argsort(-rrf)
            return [(self.chunks[i], float(rrf[i])) for i in order[:k]]
        order = np.argsort(-bm)
        return [(self.chunks[i], float(bm[i])) for i in order[:k] if bm[i] > 0]

    def similarity(self, question: str) -> float:
        """How close the question is to the KB, for the off-topic check (0..1 without EMBED_MODEL).

        Without EMBED_MODEL: BM25-weighted coverage, i.e. the share of the question's content words
        found in the KB or KG vocabulary, each word weighted by its BM25 idf (a word the KB never uses
        gets the highest idf). Raw BM25 maximum scores turned out to separate badly: a single rare KB
        word in an off-topic question ("rain" from the rain god, "code" from "dress code") outscores
        on-topic questions made of common KB words ("How should I worship?"). With EMBED_MODEL: the
        maximum cosine similarity to a chunk.
        """
        if self.embed_model_name:
            return float(self.dense_scores(question).max())
        return self.coverage(question)

    def bm25_max(self, question: str) -> float:
        return float(self.bm25_scores(question).max(initial=0.0))

    def coverage(self, question: str) -> float:
        toks = [w for w in bm25_tokens(question) if w not in COVERAGE_FILLER]
        if not toks:
            return 0.0
        vocab, prefixes, idf = self._vocabulary()
        max_idf = max(idf.values())
        hit = total = 0.0
        for w in toks:
            # same word, or the same stem: "burn" ~ "burning", "photography" ~ "photograph"
            known = w in vocab or (len(w) >= 4 and w[:6] in prefixes)
            weight = idf.get(w, max_idf) if known else max_idf
            weight = max(weight, 0.1)
            total += weight
            hit += weight if known else 0.0
        return hit / total

    def _vocabulary(self):
        if getattr(self, "_vocab", None) is None:
            kg = get_kg()
            vocab: set[str] = set()
            for c in self.chunks:
                vocab |= set(bm25_tokens(c.section + " " + c.text))
            for n, label in kg.labels.items():
                vocab |= set(bm25_tokens(" ".join([label, *kg.aliases.get(n, [])])))
            for lits in kg.literals.values():
                vocab |= set(bm25_tokens(" ".join(v for _, v in lits)))
            prefixes = {w[:n] for w in vocab for n in (4, 5, 6) if len(w) >= n}
            self._vocab = (vocab, prefixes, dict(self._bm25.idf))
        return self._vocab

    def best_chunk_tags(self, text: str) -> list[str]:
        """Tags of the chunk most similar to `text` (fallback citation when a model cites nothing)."""
        scores = self.bm25_scores(text)
        if not len(scores) or scores.max() <= 0:
            return []
        return self.chunks[int(scores.argmax())].tags

    # ------------------------------------------------------------- CAG text
    def cag_knowledge(self) -> str:
        """The KB plus the KG's asserted object edges as sentences: the text CAG preloads."""
        facts = "\n".join(f"- {s}" for s in asserted_edge_sentences())
        return (
            self.text.rstrip()
            + "\n\n## Orientation\n\n"
            + ORIENTATION
            + "\n\n## Knowledge graph facts (relations between the entities above)\n\n"
            + facts
            + "\n"
        )


@lru_cache(maxsize=2)
def get_kb() -> KnowledgeBase:
    return KnowledgeBase(embed_model=settings.embed_model)
