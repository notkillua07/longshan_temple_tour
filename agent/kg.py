"""Loading the Longshan knowledge graph (read-only; the KG itself lives in KG_DIR)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from rdflib import Graph, Namespace
from rdflib.namespace import RDFS, SKOS, DCTERMS

from agent.config import settings

LST = Namespace("http://example.org/longshan/ontology#")
RES = Namespace("http://example.org/longshan/resource/")

SPARQL_PREFIXES = (
    f"PREFIX lst: <{LST}>\n"
    f"PREFIX res: <{RES}>\n"
    f"PREFIX rdfs: <{RDFS}>\n"
    f"PREFIX skos: <{SKOS}>\n"
    f"PREFIX dcterms: <{DCTERMS}>\n"
)


@lru_cache(maxsize=4)
def load_full_graph(path: Path | None = None) -> Graph:
    """Load kg/longshan_full.ttl (ontology + asserted + inferred triples)."""
    g = Graph()
    g.parse(str(path or settings.full_ttl), format="turtle")
    return g


def run_query(graph: Graph, query: str) -> list[list[str]]:
    """Run a SPARQL query stored without PREFIX lines; return rows as strings."""
    return [[str(v) for v in row] for row in graph.query(SPARQL_PREFIXES + query)]


def load_multihop_queries(path: Path | None = None) -> dict[str, dict]:
    with open(path or settings.multihop_queries_json, encoding="utf-8") as f:
        return json.load(f)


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
