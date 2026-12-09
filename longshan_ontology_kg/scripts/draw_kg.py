"""Draw the instance-level KG core: spaces (partOf), figures (enshrinedIn), attendants.

Usage: python3 -I draw_kg.py <neo4j_nodes.csv> <neo4j_edges.csv> <out_prefix>
"""
import csv
import subprocess
import sys

nodes = {r["id"]: r for r in csv.DictReader(open(sys.argv[1], encoding="utf-8"))}
edges = [r for r in csv.DictReader(open(sys.argv[2], encoding="utf-8")) if r["kind"] == "asserted"]
out = sys.argv[3]
KEEP = {"partOf", "enshrinedIn", "attendantOf", "servantOf", "mountOf"}
SPACE = {"Temple", "Hall", "Gate", "Tower", "Area", "Facility"}
FIG = {"Deity", "Bodhisattva", "Buddha", "GuardianDeity", "CelestialDeity", "DeifiedHuman", "DeityGroup"}

used = set()
lines = ['digraph KG {', 'graph [rankdir=LR, fontname="Helvetica", ranksep=0.5, nodesep=0.12, '
         'label="Longshan Temple KG (asserted core): spaces, enshrined figures, attendants", labelloc=t];',
         'node [fontname="Helvetica", fontsize=10, style="rounded,filled", shape=box, color="#888888"];',
         'edge [fontname="Helvetica", fontsize=8, color="#777777"];']
for r in edges:
    if r["relation"] not in KEEP:
        continue
    s, t = nodes.get(r["source"]), nodes.get(r["target"])
    if not s or not t:
        continue
    if r["relation"] == "partOf" and (s["type"] not in SPACE or t["type"] not in SPACE or s["type"] == "Facility"):
        continue
    used |= {r["source"], r["target"]}
    style = {"partOf": 'color="#2f6fb3"', "enshrinedIn": 'color="#b5651d"',
             "attendantOf": 'color="#7d3c98", style=dashed', "servantOf": 'color="#7d3c98", style=dashed',
             "mountOf": 'color="#7d3c98", style=dashed'}[r["relation"]]
    lbl = "" if r["relation"] in ("partOf", "enshrinedIn") else f', label="{r["relation"]}"'
    lines.append(f'"{r["source"]}" -> "{r["target"]}" [{style}{lbl}];')
for u in used:
    n = nodes[u]
    fill = "#E8F1FB" if n["type"] in SPACE else "#FBEFE3"
    num = f' ({n["mapNumber"]})' if n["mapNumber"] else ""
    lines.append(f'"{u}" [label="{n["label"]}{num}", fillcolor="{fill}"];')
lines.append('legend [shape=plaintext, style="", label="blue: partOf   brown: enshrinedIn   purple dashed: attendant/servant/mount   (n) = brochure map number"];')
lines.append("}")
open(out + ".dot", "w").write("\n".join(lines))
subprocess.run(["dot", "-Tsvg", out + ".dot", "-o", out + ".svg"], check=True)
subprocess.run(["dot", "-Tpng", "-Gdpi=150", out + ".dot", "-o", out + ".png"], check=True)
print("wrote", out + ".png")
