"""Draw the report figures from the running Neo4j database (docs/neo4j/README.md), with Graphviz.

    uv run python scripts/neo4j_figures.py     -> docs/report/neo4j_data_model.*, neo4j_full_graph.*
"""

import json
import subprocess
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "docs" / "report"
URL = "http://localhost:7474/db/neo4j/tx/commit"
GROUPS = {  # label: (name in the figures, colour)
    "SacredFigure": ("Sacred figure", "#F9A875"), "Space": ("Space", "#7FC8E8"), "BlessingDomain": ("Blessing domain", "#9AD49F"),
    "Artwork": ("Artwork", "#F2C75C"), "HistoricalEvent": ("Historical event", "#D7A9E3"), "Festival": ("Festival", "#F4A6B7"),
    "Person": ("Person", "#C9B79C"), "Organization": ("Organization", "#B8BFC6"), "GeographicPlace": ("Place", "#A9C0E8"),
    "LiteraryWork": ("Literary work", "#E3DB8C"), "TourScene": ("Tour scene", "#C4E3DE"), "SourceDocument": ("Source", "#E2E2E2"),
}
INK, LINE, RULE = "#2B2B2B", "#8A8F98", "#B3261E"


def cypher(query: str) -> list[list]:
    body = json.dumps({"statements": [{"statement": query}]}).encode()
    req = urllib.request.Request(URL, body, {"Content-Type": "application/json", "Accept": "application/json"})
    res = json.load(urllib.request.urlopen(req))
    if res["errors"]:
        raise RuntimeError(res["errors"])
    return [row["row"] for row in res["results"][0]["data"]]


def q(s) -> str:
    return '"' + str(s).replace('"', '\\"') + '"'


def render(name: str, dot: str, engine: str) -> None:
    for fmt in ("svg", "png"):
        subprocess.run([engine, {"png": "-Tpng:cairo", "svg": "-Tsvg"}[fmt], "-Gdpi=200" if fmt == "png" else "-Gdpi=72", "-o", str(OUT / f"{name}.{fmt}")], input=dot.encode("utf-8"), check=True)
    print("saved", OUT / f"{name}.png")


def data_model() -> None:
    """One circle per group of labels, one arrow per relationship type, with counts from the database."""
    groups = list(GROUPS)
    nodes = cypher(f"MATCH (n) WITH [l IN labels(n) WHERE l IN {groups}][0] AS g, n.type AS t, count(*) AS c ORDER BY c DESC, t RETURN g, sum(c), collect(t + ' ' + c)")
    edges = cypher(f"""MATCH (a)-[r]->(b) WHERE r.kind = 'asserted' OR type(r) = 'recommendedFor'
        WITH [l IN labels(a) WHERE l IN {groups}][0] AS a, type(r) AS t, r.kind AS k, [l IN labels(b) WHERE l IN {groups}][0] AS b, count(*) AS c
        RETURN a, b, k, collect(t + ' (' + c + ')') ORDER BY a, b""")
    pos = {  # laid out by hand, in inches
        "SacredFigure": (1.8, 7.6), "BlessingDomain": (7.4, 9.2), "SourceDocument": (12.9, 9.3), "TourScene": (12.9, 7.1), "Space": (7.4, 5.0),
        "Festival": (12.9, 5.0), "HistoricalEvent": (12.9, 2.6), "Artwork": (1.8, 2.6), "LiteraryWork": (0.2, -0.6), "GeographicPlace": (4.6, -1.5),
        "Person": (9.4, -0.2), "Organization": (13.6, -0.4),
    }
    L = [f'digraph G {{ bgcolor=white; splines=curved; outputorder=edgesfirst; pad=0.2; node [shape=circle, style=filled, fixedsize=true, fontname="Arial", fontcolor="{INK}", penwidth=0]; edge [fontname="Arial", fontsize=13, color="{LINE}", fontcolor="{INK}", arrowsize=.9, penwidth=1.6];']
    for g, n, types in nodes:
        name, colour = GROUPS[g]
        rows = [f'<b>{name}</b>', f'<font point-size="13">{n} node{"s" if n != 1 else ""}</font>']
        if len(types) > 1:
            rows += ['<font point-size="5"> </font>'] + [f'<font point-size="11">{t}</font>' for t in (", ".join(types[k:k + 2]) for k in range(0, len(types), 2))]
        x, y = pos[g]
        size = {"SacredFigure": 2.9, "Space": 2.7, "Artwork": 2.7}.get(g, 1.95)
        L.append(f'{g} [label=<{"<br/>".join(rows)}>, width={size}, fillcolor="{colour}", fontsize=16, pos="{x},{y}!"];')
    L.append('SourceDocument_note [shape=plain, style="", fixedsize=false, fontsize=11, label=<<font color="#5B6068">linked to the facts in the RDF version only</font>>, pos="12.9,8.2!"];')
    loops = {"SacredFigure": ("w", "nw", (-2.45, 0.75)), "Space": ("sw", "s", (-0.15, -2.0))}  # where a loop leaves, enters, and its label
    for a, b, kind, rels in edges:
        style = f', color="{RULE}", fontcolor="{RULE}", style=dashed' if kind == "inferred" else ""
        lab = "<br/>".join(rels)
        if a == b:
            out, into, (dx, dy) = loops[a]
            L.append(f'{a} -> {a} [tailport={out}, headport={into}];')
            L.append(f'{a}_loop [shape=plain, style="", fixedsize=false, fontsize=13, label=<{lab}>, pos="{pos[a][0] + dx},{pos[a][1] + dy}!"];')
        else:
            L.append(f'{a} -> {b} [label=<<table border="0" cellborder="0" cellpadding="3" bgcolor="white"><tr><td>{lab}</td></tr></table>>{style}];')
    L.append(f'key [shape=plain, style="", fixedsize=false, fontsize=12, label=<<font color="{RULE}">dashed red: inferred by rule R2</font><br align="left"/>numbers: nodes and relationships in the database<br align="left"/>>, pos="2.2,10.2!"];')
    L.append("}")
    render("neo4j_data_model", "\n".join(L), "neato")


def full_graph() -> None:
    """Every node and asserted relationship that describes the temple (no tour scenes, no sources)."""
    skip = "['TourScene', 'SourceDocument']"
    nodes = cypher(f"MATCH (n) WHERE NOT n.type IN {skip} AND EXISTS {{ (n)-[r]-(m) WHERE r.kind = 'asserted' AND NOT m.type IN {skip} }} RETURN n.id, n.name, [l IN labels(n) WHERE l IN {list(GROUPS)}][0], COUNT {{ (n)-[r]-(m) WHERE r.kind = 'asserted' AND NOT m.type IN {skip} }} ORDER BY n.id")
    edges = cypher(f"MATCH (a)-[r]->(b) WHERE r.kind = 'asserted' AND NOT a.type IN {skip} AND NOT b.type IN {skip} RETURN a.id, type(r), b.id ORDER BY a.id, type(r), b.id")
    L = [f'digraph G {{ bgcolor=white; layout=sfdp; K=1.35; repulsiveforce=1.9; overlap=prism; overlap_scaling=5; sep="+18"; esep="+7"; splines=true; outputorder=edgesfirst; ratio=0.68; start=7; node [shape=circle, style=filled, fixedsize=true, fontname="Arial", fontcolor="{INK}", penwidth=0]; edge [fontname="Arial", fontsize=11, color="#A9AFB7", fontcolor="#555B64", arrowsize=.55];']
    for i, name, g, degree in nodes:
        size = min(1.05 + degree * 0.05, 2.1)
        words, rows = name.split(), [""]
        for w in words:
            if len(rows[-1]) + len(w) > 11 and rows[-1]:
                rows.append("")
            rows[-1] = (rows[-1] + " " + w).strip()
        size = max(size, 0.55 + 0.21 * len(rows), 0.3 + 0.107 * max(map(len, rows)))
        L.append(f'{q(i)} [label={q(chr(10).join(rows))}, width={size:.2f}, fillcolor="{GROUPS[g][1]}", fontsize={13 if degree < 10 else 17}];')
    L += [f"{q(a)} -> {q(b)} [label={q(t)}];" for a, t, b in edges]
    used = [g for g in GROUPS if any(n[2] == g for n in nodes)]
    legend = "".join(f'<td bgcolor="{GROUPS[g][1]}" width="26" height="26"></td><td align="left"><font point-size="22">{GROUPS[g][0]}   </font></td>' for g in used)
    L.append(f'fontname="Arial"; labelloc=b; label=<<table border="0" cellspacing="10"><tr>{legend}</tr></table>>; }}')
    print(len(nodes), "nodes,", len(edges), "relationships in the full graph")
    render("neo4j_full_graph", "\n".join(L), "sfdp")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    data_model()
    full_graph()
