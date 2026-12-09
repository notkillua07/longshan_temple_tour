"""Draw the ontology (classes, subclass links, object properties) with Graphviz.

Usage: python3 -I draw_ontology.py <ontology.ttl> <out_prefix>
Writes <out_prefix>.dot, .svg and .png.
"""
import subprocess
import sys

from rdflib import RDF, RDFS, Graph, URIRef
from rdflib.namespace import OWL

ont = Graph().parse(sys.argv[1])
out = sys.argv[2]
LST = "http://example.org/longshan/ontology#"


def short(u):
    s = str(u)
    for pre, rep in [(LST, ""), ("https://schema.org/", "schema:"), ("http://xmlns.com/foaf/0.1/", "foaf:"),
                     ("http://www.w3.org/2004/02/skos/core#", "skos:"), ("http://www.w3.org/ns/prov#", "prov:")]:
        if s.startswith(pre):
            return s.replace(pre, rep)
    return s


classes = {c for c in ont.subjects(RDF.type, OWL.Class) if isinstance(c, URIRef)}
GROUPS = {
    "Spaces": ["Space", "Temple", "Hall", "Gate", "Tower", "Area", "Facility", "GeographicPlace", "TourScene"],
    "Sacred figures": ["SacredFigure", "Deity", "Bodhisattva", "Buddha", "GuardianDeity", "CelestialDeity",
                       "DeifiedHuman", "AttendantDeity", "DeityGroup", "BlessingDomain"],
    "Works": ["Artwork", "Statue", "ArchitecturalElement", "RitualObject", "LiteraryWork"],
    "Agents and time": ["Person", "Artisan", "Organization", "HistoricalEvent", "Festival"],
    "Provenance": ["SourceDocument", "Claim"],
}
COLORS = {"Spaces": "#E8F1FB", "Sacred figures": "#FBEFE3", "Works": "#EEF6E8",
          "Agents and time": "#F3ECF8", "Provenance": "#F2F2F2"}

lines = ['digraph LST {', 'graph [rankdir=LR, fontname="Helvetica", fontsize=12, nodesep=0.25, ranksep=0.6, '
         'label="Longshan Temple Ontology: classes (boxes), subclass links (hollow arrows), object properties (labelled arrows)", labelloc=t];',
         'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11, color="#7a7a7a"];',
         'edge [fontname="Helvetica", fontsize=9, color="#555555"];']
for gi, (g, members) in enumerate(GROUPS.items()):
    lines.append(f'subgraph cluster_{gi} {{ label="{g}"; style="rounded"; color="#bbbbbb"; fontsize=11;')
    for m in members:
        lines.append(f'"{m}" [fillcolor="{COLORS[g]}"];')
    lines.append("}")

# external superclasses (reused vocabularies)
for c in sorted(classes, key=str):
    for sup in ont.objects(c, RDFS.subClassOf):
        if isinstance(sup, URIRef):
            s, o = short(c), short(sup)
            if ":" in o:
                lines.append(f'"{o}" [shape=note, fillcolor="#ffffff", fontsize=9];')
                lines.append(f'"{s}" -> "{o}" [arrowhead=onormal, style=dashed, color="#999999"];')
            else:
                lines.append(f'"{s}" -> "{o}" [arrowhead=onormal];')

SKIP = {"hasPart", "hasAttendant", "hasClaim", "claimSource", "recommendedFor"}
for p in sorted(ont.subjects(RDF.type, OWL.ObjectProperty), key=str):
    name = short(p)
    d, r = ont.value(p, RDFS.domain), ont.value(p, RDFS.range)
    if name in SKIP or d is None or r is None:
        continue
    lines.append(f'"{short(d)}" -> "{short(r)}" [label="{name}", color="#2f6fb3", fontcolor="#2f6fb3"];')
lines.append('"Hall" -> "BlessingDomain" [label="recommendedFor (rule R2)", style=dotted, color="#c0392b", fontcolor="#c0392b"];')
lines.append('"Space" -> "Claim" [label="hasClaim", color="#2f6fb3", fontcolor="#2f6fb3"];')
lines.append('"Claim" -> "SourceDocument" [label="claimSource", color="#2f6fb3", fontcolor="#2f6fb3"];')
lines.append("}")

open(out + ".dot", "w").write("\n".join(lines))
subprocess.run(["dot", "-Tsvg", out + ".dot", "-o", out + ".svg"], check=True)
subprocess.run(["dot", "-Tpng", "-Gdpi=160", out + ".dot", "-o", out + ".png"], check=True)
print("wrote", out + ".svg", out + ".png")
