"""PageRank and Louvain communities on the asserted knowledge graph (brief 2.9).

    uv run python -m eval.graph_ml      -> eval/results/graph_ml.md
"""

from __future__ import annotations

import sys
from collections import Counter, defaultdict

import networkx as nx

from agent.config import PROJECT_ROOT, settings

DROP_TYPES = {"TourScene", "SourceDocument"}  # they describe the tour and the sources, not the temple
SEED = 42


def load() -> tuple[nx.DiGraph, nx.DiGraph]:
    """(asserted graph without tour and source nodes, the full graph as exported)."""
    full = nx.read_graphml(settings.graphml)
    G = nx.DiGraph()
    for n, d in full.nodes(data=True):
        if d.get("type") not in DROP_TYPES:
            G.add_node(n, **d)
    for a, b, d in full.edges(data=True):
        if d.get("kind") == "asserted" and a in G and b in G:
            G.add_edge(a, b, relation=d.get("relation"))
    return G, full


def recommended(full) -> dict[str, list[str]]:
    """hall -> blessing domains, from the inferred recommendedFor edges."""
    out = defaultdict(list)
    for a, b, d in full.edges(data=True):
        if d.get("relation") == "recommendedFor":
            out[a].append(full.nodes[b].get("label", b))
    return {h: sorted(v) for h, v in out.items()}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    G, full = load()
    label = lambda n: full.nodes[n].get("label", n)
    kind = lambda n: full.nodes[n].get("type", "?")
    isolated = sorted(nx.isolates(G))
    G.remove_nodes_from(isolated)

    rank = nx.pagerank(G)
    top = sorted(rank, key=lambda n: (-rank[n], n))[:10]
    U = G.to_undirected()
    parts = sorted(nx.community.louvain_communities(U, seed=SEED), key=lambda c: (-len(c), min(c)))
    modularity = nx.community.modularity(U, parts)
    stable = Counter(len(nx.community.louvain_communities(U, seed=s)) for s in range(20))

    L = ["# Graph ML on the temple knowledge graph", "",
         f"From `{settings.graphml.name}`: asserted edges only, without `TourScene` and `SourceDocument` nodes. "
         f"**{G.number_of_nodes()} nodes, {G.number_of_edges()} edges**; {len(isolated)} without any asserted edge left out"
         + (f" ({', '.join(label(n) for n in isolated)})." if isolated else "."), "",
         "## Top 10 nodes by PageRank (directed)", "", "| # | Node | Type | PageRank | Edges in |", "| --- | --- | --- | --- | --- |"]
    L += [f"| {i} | {label(n)} | {kind(n)} | {rank[n]:.4f} | {G.in_degree(n)} |" for i, n in enumerate(top, 1)]
    L += ["", f"## Communities (Louvain, seed {SEED}, undirected)", "",
          f"{len(parts)} communities, modularity {modularity:.2f}. Over 20 other seeds the number of communities ranges from {min(stable)} to {max(stable)}.", "",
          "| # | Size | Best-connected members | All members |", "| --- | --- | --- | --- |"]
    for i, c in enumerate(parts, 1):
        hubs = sorted(c, key=lambda n: (-U.degree(n), n))
        L.append(f"| {i} | {len(c)} | {', '.join(label(n) for n in hubs[:3])} | {', '.join(label(n) for n in sorted(hubs[3:], key=label)) or '–'} |")
    rec = sorted(recommended(full).items(), key=lambda x: (-len(x[1]), x[0]))
    domains = {n for n, d in full.nodes(data=True) if d.get("type") == "BlessingDomain"}
    covered = Counter(d for _, ds in rec for d in ds)
    L += ["", "## Which halls serve the most blessing domains (inferred `recommendedFor`)", "", "| Hall | Domains | Which |", "| --- | --- | --- |"]
    L += [f"| {label(h)} | {len(ds)} | {', '.join(ds)} |" for h, ds in rec]
    L += ["", f"{len(covered)} of {len(domains)} domains have a recommended hall; served by more than one hall: {', '.join(sorted(d for d, k in covered.items() if k > 1)) or 'none'}.", ""]
    out = PROJECT_ROOT / "eval" / "results" / "graph_ml.md"
    notes = PROJECT_ROOT / "eval" / "graph_ml_notes.md"
    if notes.exists():
        stamp, _, text = notes.read_text(encoding="utf-8").partition("\n")
        if f"nodes={G.number_of_nodes()} edges={G.number_of_edges()} " in stamp:
            L.append(text)
        else:  # the interpretation describes one specific graph; don't attach it to another
            print(f"WARNING: {notes.name} was written for a different graph; rewrite it. Left out.")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L), f"\n\nSaved {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
