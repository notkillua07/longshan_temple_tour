"""Text helpers shared by entity linking, retrieval and source handling."""

from __future__ import annotations

import re
import unicodedata

# Source tags look like [B], [W1], [T2], [TOUR], [MAP2]
TAG_RE = re.compile(r"\[([A-Z]{1,5}\d{0,2})\]")
CJK_RE = re.compile(r"[㐀-鿿]")

STOPWORDS = frozenset(
    """a an the of in on at to for from by with and or but is are was were be been being am do does did
    what which who whom whose when where why how this that these those it its i me my we our you your he she
    they them his her their there here can could should would will shall may might must about as into than
    then so if not no yes any some all also just only very too s""".split()
)


def strip_accents(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


def norm(s: str) -> str:
    """Same normalisation as the KG pipeline: lowercase, accents and punctuation removed."""
    return re.sub(r"[^a-z0-9]", "", strip_accents(s).lower())


def words(s: str) -> list[str]:
    """Lowercase alphanumeric words with accents removed (the pipeline's `words`)."""
    return re.findall(r"[a-z0-9]+", strip_accents(s).lower())


def tokens_with_case(s: str) -> list[tuple[str, str]]:
    """(lowercase, original) word pairs, accents removed, in order."""
    return [(m.group(0).lower(), m.group(0)) for m in re.finditer(r"[A-Za-z0-9]+", strip_accents(s))]


def bm25_tokens(s: str) -> list[str]:
    """Tokens for BM25: words without stopwords, with a light plural strip."""
    out = []
    for w in words(s):
        if w in STOPWORDS:
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def find_tags(s: str) -> list[str]:
    """Source tags in order of first appearance, without duplicates."""
    seen: dict[str, None] = {}
    for t in TAG_RE.findall(s):
        seen.setdefault(t, None)
    return list(seen)


def has_cjk(s: str) -> bool:
    return bool(CJK_RE.search(s))
