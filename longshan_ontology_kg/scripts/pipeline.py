"""Longshan Temple KG pipeline.

Steps
  1. Extract   - parse the knowledge base markdown for numbered figures, their hall,
                 map number and aliases (rule-based, guided by the ontology's
                 SacredFigure / Hall / enshrinedIn / mapNumber terms).
  2. Resolve   - entity resolution: link every extracted name, and every mention in
                 the knowledge base, to one canonical entity (normalised + fuzzy match).
  3. Merge     - extracted facts + curated annotations -> RDF graph (ABox).
  4. Validate  - ontology domain/range check and SHACL constraints.
  5. Reason    - OWL 2 RL reasoner (owlrl) + rule R2 (SPARQL CONSTRUCT).
  6. Export    - Turtle, Neo4j CSV, GraphML, statistics, multi-hop query results.

Usage: python3 -I pipeline.py <kb_markdown> <ontology_dir> <out_dir>
"""
import csv
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import networkx as nx
import owlrl
from pyshacl import validate
from rapidfuzz import fuzz
from rdflib import RDF, RDFS, XSD, BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, OWL, SKOS

sys.path.insert(0, str(Path(__file__).parent))
import kg_annotations as A  # noqa: E402

KB, ONT_DIR, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)
LST = Namespace("http://example.org/longshan/ontology#")
RES = Namespace("http://example.org/longshan/resource/")
SCHEMA = Namespace("https://schema.org/")
report = {}


def norm(s):
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", s.lower())


# ---------------------------------------------------------------- 1. Extract
text = KB.read_text(encoding="utf-8")
deity_part = text.split("## Deities", 1)[1].split("\n## ", 1)[0]
extracted = []      # dicts: name, number, hall_name, aliases
extra_figures = []  # (name, hall_name) from "Also in this hall" lines
hall_name = None
for line in deity_part.splitlines():
    h = re.match(r"### (.+?)(?:,\s*deit(?:y|ies)\b.*)?$", line)
    if h:
        head = h.group(1)
        paren = re.search(r"\(([^)]*Hall)\)", head)
        hall_name = paren.group(1) if paren else re.sub(r"\s*\(.*\)", "", head).strip()
        continue
    m = re.match(r"(\d+)\. ([^.]+?)\. (.*)", line)
    if m and hall_name:
        num, name, rest = int(m.group(1)), m.group(2).strip(), m.group(3)
        aliases = set()
        # Alias patterns: 'Also X', 'Also called "X"', 'Also known as "X"', ', also X'
        for sent in re.split(r"(?<=[.;])\s", rest):
            hit = re.search(r"\b(?:Also known as|Also called|also called|Also|also)\s+(.*)", sent)
            if not hit:
                continue
            tail = hit.group(1)
            aliases.update(re.findall(r"\"([^\"]+)\"", tail))
            bare = re.sub(r"\"[^\"]+\"|\([^)]*\)", "", tail)
            for part in re.split(r",| or | and |;", bare):
                part = part.strip(" .")
                words = part.split()
                if words and len(words) <= 3 and all(w[0].isupper() for w in words) \
                        and not part.startswith(("One", "The", "In ")):
                    aliases.add(part)
        extracted.append(dict(name=name, number=num, hall_name=hall_name, aliases=sorted(aliases)))
    m2 = re.match(r"Also in this hall: (.+?)\.?\s*\[", line)
    if m2 and hall_name:
        for part in re.split(r",| and ", m2.group(1)):
            nm = re.sub(r"\s*\(.*?\)", "", part).strip()
            if nm and nm[0].isupper() and not nm.startswith(("the ", "Tianshang")):
                extra_figures.append((nm, hall_name))
report["extraction"] = {"numbered_figures": len(extracted),
                        "unnumbered_figures": [x[0] for x in extra_figures],
                        "halls_seen": sorted({x["hall_name"] for x in extracted})}

# ---------------------------------------------------------------- 2. Resolve
# Canonical index from curated nodes + figure ids
canon = {}  # id -> (label, aliases)
for id_, label, cls, aliases, desc, src in A.NODES:
    canon[id_] = (label, [a for a in aliases.split("|") if a])
FIGURE_LABELS = {  # canonical labels for the 27 figures whose node rows come from extraction
    "guanyin": "Guanyin Bodhisattva", "manjusri": "Mañjuśrī", "samantabhadra": "Samantabhadra",
    "skanda": "Skanda", "samgharama": "Samghārāma", "eighteen_arhats": "Eighteen Arhats",
    "da_kui": "Da Kui Xingjun", "wenchang": "Wenchang Dijun", "ma_ye": "Ma Ye", "ziyang": "Ziyang Fuzi",
    "fude": "Fudezhengshen", "chenghuang": "Chenghuang Ye", "long_ye": "Long Ye",
    "shuixian": "Shuixian Zunwang", "taiyang": "Taiyang Xingjun", "mazu": "Tianshang Shengmu",
    "taiyin": "Taiyin Xingjun", "zhusheng": "Zhusheng Niang Niang", "chitou": "Chitou Furen",
    "shier_pozhe": "Shier Pozhe", "sanguan": "Sanguan Dadi", "guan_yu": "Guan Sheng Di Jun",
    "ksitigarbha": "Ksitigarbha Bodhisattva", "yuelao": "Yuelao Shenjun", "huatuo": "Huatuo Xianshi",
    "qianliyan": "Qianliyan", "shunfenger": "Shunfenger",
}
for id_, label in FIGURE_LABELS.items():
    canon.setdefault(id_, (label, list(A.FIGURE_ALIASES.get(id_, []))))

alias_index = {}
for id_, (label, aliases) in canon.items():
    for a in [label] + aliases:
        alias_index.setdefault(norm(a), id_)


def resolve(name, threshold=82):
    k = norm(name)
    if k in alias_index:
        return alias_index[k], "exact", 100
    best = max(alias_index, key=lambda a: fuzz.ratio(k, a))
    score = fuzz.ratio(k, best)
    if score >= threshold:
        return alias_index[best], "fuzzy", score
    # Token stage: the mention contains a full canonical name plus generic words
    toks = set(words(name)) - GENERIC
    for id_, (label, aliases) in canon.items():
        for a in [label] + aliases:
            at = set(words(a)) - GENERIC
            if at and at <= toks and len(" ".join(at)) >= 5:
                return id_, "token", round(fuzz.token_set_ratio(name, a), 1)
    return None, "new", score


GENERIC = {"temple", "hall", "bodhisattva", "lord", "god", "goddess", "deity", "of", "the"}


def words(s):
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.findall(r"[a-z0-9]+", s)


er_rows = []
figure_facts = []   # (fig_id, number|None, hall_id, aliases)
for x in extracted:
    fid, how, sc = resolve(x["name"])
    hid, hhow, hsc = resolve(x["hall_name"])
    er_rows.append(dict(mention=x["name"], kind="figure", entity=fid, method=how, score=sc))
    er_rows.append(dict(mention=x["hall_name"], kind="hall", entity=hid, method=hhow, score=hsc))
    resolved_aliases = []
    for a in x["aliases"]:
        aid, ahow, asc = resolve(a)
        er_rows.append(dict(mention=a, kind="alias", entity=aid or fid,
                            method=ahow if aid else "alias-attached", score=round(asc, 1)))
        resolved_aliases.append(a)
    figure_facts.append((fid, x["number"], hid, resolved_aliases))
for nm, hn in extra_figures:
    fid, how, sc = resolve(nm)
    hid, _, _ = resolve(hn)
    er_rows.append(dict(mention=nm, kind="figure", entity=fid, method=how, score=sc))
    figure_facts.append((fid, None, hid, []))

# register extracted aliases so mention scanning finds them
for fid, _, _, aliases in figure_facts:
    for a in aliases:
        alias_index.setdefault(norm(a), fid)
        canon[fid][1].append(a) if a not in canon[fid][1] else None

# Spelling variants found in the brochure and web sources (not in the canonical index)
VARIANTS = ["Guan Sheng Dijun",          # brochure, Wenchang Dijun entry
            "Zitong ding Dijun",         # brochure typo
            "Banga Lungshan Temple",     # brochure history section
            "Kuanyin",                   # older romanization (web)
            "Lungshan Temple of Mengjia",  # web
            "Mañjuśrī Bodhisattva",      # web
            "Yue Lao",
            "main hall",
            "Matsu"]                     # web spelling of Mazu; should NOT auto-merge by spelling alone
for v in VARIANTS:
    vid, how, sc = resolve(v)
    er_rows.append(dict(mention=v, kind="variant", entity=vid, method=how, score=sc))

# Mention counts over the whole knowledge base (longest alias first, no double counting)
body = text.split("## Sources", 1)[0]
surface = sorted({a for _, (l, al) in canon.items() for a in [l] + al if len(a) >= 4}, key=lambda a: (-len(a), a))
mention_counts = Counter()
taken = []
for a in surface:
    for m in re.finditer(re.escape(a), body):
        if any(s <= m.start() < e for s, e in taken):
            continue
        taken.append((m.start(), m.end()))
        mention_counts[alias_index.get(norm(a))] += 1

# Candidate merges the resolver must NOT apply automatically (semantic, not lexical)
REVIEW = [
    ("ziyang", "zhu_xi", "Ziyang Fuzi is described as the Song Confucian scholar behind 'Zhuzi philosophy'; Zhu Xi is listed among the Wu Wenchang. The brochure never states they are the same person."),
    ("shuixian", "sanguan", "Shuixian Zunwang's main deity here is 'Dayu'; Sanguan Dadi are believed to be Yao, Shun and Yu. Shared figure Yu, different deities."),
    ("fude", "eighteen_arhats", "The Eighteen Arhats are worshipped with a 'Land God'; Fudezhengshen is the Lord of the Soil and the Ground. Not confirmed to be the same statue."),
]
report["entity_resolution"] = {
    "mentions_resolved": sum(1 for r in er_rows if r["entity"]),
    "mentions_total": len(er_rows),
    "by_method": dict(Counter(r["method"] for r in er_rows)),
    "unresolved": [r["mention"] for r in er_rows if not r["entity"]],
    "review_candidates_not_merged": [{"a": a, "b": b, "reason": why} for a, b, why in REVIEW],
}
with open(OUT / "entity_resolution.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["mention", "kind", "entity", "method", "score"])
    w.writeheader()
    w.writerows(er_rows)

# Extraction quality against the hand-checked list
agree = sum(1 for fid, _, hid, _ in figure_facts if A.CURATED_ENSHRINED.get(fid) == hid)
report["extraction_vs_curated"] = {"agree": agree, "extracted": len(figure_facts),
                                   "curated": len(A.CURATED_ENSHRINED),
                                   "missing": sorted(set(A.CURATED_ENSHRINED) - {f[0] for f in figure_facts}),
                                   "disagree": [(f[0], f[2]) for f in figure_facts if A.CURATED_ENSHRINED.get(f[0]) != f[2]]}

# ---------------------------------------------------------------- 3. Merge -> RDF
ont = Graph().parse(ONT_DIR / "longshan_ontology.ttl")
kg = Graph()
for p, ns in [("lst", LST), ("res", RES), ("schema", SCHEMA), ("skos", SKOS), ("dcterms", DCTERMS), ("owl", OWL)]:
    kg.bind(p, ns)

src_iri = {}
for tag, (title, url) in A.SOURCES.items():
    s = RES["source_" + tag]
    src_iri[tag] = s
    kg.add((s, RDF.type, LST.SourceDocument))
    kg.add((s, RDFS.label, Literal(title, lang="en")))
    kg.add((s, LST.sourceTag, Literal(tag)))
    if url:
        kg.add((s, SCHEMA.url, Literal(url, datatype=XSD.anyURI)))


def add_node(id_, label, cls, aliases, desc, src):
    s = RES[id_]
    for c in cls.split("|"):
        kg.add((s, RDF.type, LST[c]))
    kg.add((s, RDFS.label, Literal(label, lang="en")))
    for a in aliases:
        kg.add((s, SKOS.altLabel, Literal(a)))
    if desc:
        kg.add((s, SCHEMA.description, Literal(desc, lang="en")))
    for tag in src.split("|"):
        kg.add((s, DCTERMS.source, src_iri[tag]))


for id_, label, cls, aliases, desc, src in A.NODES:
    add_node(id_, label, cls, [a for a in aliases.split("|") if a], desc, src)
for fid, num, hid, aliases in figure_facts:
    add_node(fid, FIGURE_LABELS[fid], A.FIGURE_CLASS[fid], aliases, "", "B")
    kg.add((RES[fid], LST.enshrinedIn, RES[hid]))
    if num is not None:
        kg.add((RES[fid], LST.mapNumber, Literal(num, datatype=XSD.integer)))
domains = {o for _, p, o, _ in A.EDGES if p == "blessesFor"}
for d in domains:
    kg.add((RES[d], RDF.type, LST.BlessingDomain))
    kg.add((RES[d], RDFS.label, Literal(d[4:].replace("_", " "), lang="en")))
    kg.add((RES[d], SKOS.prefLabel, Literal(d[4:].replace("_", " "), lang="en")))
for s, p, o, src in A.EDGES:
    kg.add((RES[s], LST[p], RES[o]))
DT = {"integer": XSD.integer, "decimal": XSD.decimal, "gYear": XSD.gYear, "string": XSD.string}
for s, p, v, dt, src in A.LITERALS:
    pred = SCHEMA[p] if p in ("address", "telephone") else LST[p]
    kg.add((RES[s], pred, Literal(v, datatype=DT[dt]) if dt != "string" else Literal(v)))
for sid, name, spaces, note, conf in A.SCENES:
    sc = RES["scene_" + sid.replace("-", "_")]
    kg.add((sc, RDF.type, LST.TourScene))
    kg.add((sc, RDFS.label, Literal(name, lang="en")))
    kg.add((sc, LST.sceneId, Literal(sid)))
    kg.add((sc, SCHEMA.description, Literal(f"{note} ({conf})", lang="en")))
    kg.add((sc, DCTERMS.source, src_iri["TOUR"]))
    for sp in spaces:
        kg.add((sc, LST.depictsSpace, RES[sp]))
scenes_out = [{"id": sid, "label": name, "spaces": ["res:" + sp for sp in spaces], "note": note, "match": conf}
              for sid, name, spaces, note, conf in A.SCENES]
(OUT / "scenes.json").write_text(json.dumps(scenes_out, ensure_ascii=False, indent=2), encoding="utf-8")
for cid, subj, prop, val, src in A.CLAIMS:
    c = RES[cid]
    kg.add((RES[subj], LST.hasClaim, c))
    kg.add((c, RDF.type, LST.Claim))
    kg.add((c, LST.claimProperty, Literal(prop)))
    kg.add((c, LST.claimValue, Literal(val)))
    kg.add((c, LST.claimSource, src_iri[src]))

# ---------------------------------------------------------------- 4. Validate
# 4a. domain/range check of every asserted object-property triple against the ontology
full = ont + kg
sub = defaultdict(set)
for c, _, sup in full.triples((None, RDFS.subClassOf, None)):
    sub[c].add(sup)


def ancestors(c):
    seen, stack = {c}, [c]
    while stack:
        for sup in sub[stack.pop()]:
            if sup not in seen:
                seen.add(sup)
                stack.append(sup)
    return seen


def types(x):
    out = set()
    for t in kg.objects(x, RDF.type):
        out |= ancestors(t)
    return out


def prop_decl(p, kind):
    """Domain/range of p, inherited from super-properties."""
    seen, stack = {p}, [p]
    while stack:
        q = stack.pop()
        for v in ont.objects(q, kind):
            return v
        for sp in ont.objects(q, RDFS.subPropertyOf):
            if sp not in seen:
                seen.add(sp)
                stack.append(sp)
    return None


violations = []
obj_props = set(ont.subjects(RDF.type, OWL.ObjectProperty))
for s, p, o in kg:
    if p in obj_props:
        d, r = prop_decl(p, RDFS.domain), prop_decl(p, RDFS.range)
        if d is not None and d not in types(s):
            violations.append(f"domain: {s.n3(kg.namespace_manager)} {p.n3(kg.namespace_manager)} (needs {d.n3(kg.namespace_manager)})")
        if r is not None and r not in types(o):
            violations.append(f"range: {o.n3(kg.namespace_manager)} via {p.n3(kg.namespace_manager)} (needs {r.n3(kg.namespace_manager)})")
report["domain_range_violations"] = violations

# 4b. SHACL
conforms, _, shacl_text = validate(kg, shacl_graph=Graph().parse(ONT_DIR / "shapes.ttl"),
                                   ont_graph=ont, inference="none", advanced=True)
report["shacl"] = {"conforms": conforms}
(OUT / "shacl_report.txt").write_text(shacl_text, encoding="utf-8")

# ---------------------------------------------------------------- 5. Reason
asserted = Graph()
for t in kg:
    asserted.add(t)
closure = Graph()
for t in ont + kg:
    closure.add(t)
owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(closure)
R2 = """
PREFIX lst: <http://example.org/longshan/ontology#>
CONSTRUCT { ?hall lst:recommendedFor ?domain }
WHERE {
  ?fig  lst:enshrinedIn ?hall .
  ?fig  lst:blessesFor  ?domain .
}"""
(OUT / "rule_R2.rq").write_text(R2.strip() + "\n", encoding="utf-8")
for t in closure.query(R2):
    closure.add(t)
owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(closure)

# keep only new triples about KG resources (drop OWL RL's axiomatic noise)
inferred = Graph()
for p, ns in [("lst", LST), ("res", RES)]:
    inferred.bind(p, ns)
for s, p, o in closure:
    if (s, p, o) in asserted or (s, p, o) in ont:
        continue
    if not str(s).startswith(str(RES)):
        continue
    if p in (OWL.sameAs,) or (p == RDF.type and not str(o).startswith(str(LST))):
        continue
    if isinstance(o, BNode) or (p == RDF.type and o == LST.Claim):
        continue
    inferred.add((s, p, o))

by_pred = Counter(p.n3(inferred.namespace_manager) for _, p, _ in inferred)
report["inference"] = {"asserted_triples": len(asserted), "inferred_triples": len(inferred), "by_property": dict(by_pred)}


def has(g, s, p, o):
    return (RES[s], LST[p], RES[o]) in g


EXAMPLES = [
    ("R1 property chain", "shier_pozhe", "locatedIn", "rear_hall"),
    ("R1 property chain", "shier_pozhe", "locatedIn", "lungshan_temple"),
    ("R1 property chain", "great_bell", "locatedIn", "east_wing"),
    ("R2 recommendation rule", "wenchang_hall", "recommendedFor", "dom_learning"),
    ("R2 recommendation rule", "tianshang_hall", "recommendedFor", "dom_childbirth"),
    ("R3 inverse property", "zhusheng", "hasAttendant", "shier_pozhe"),
    ("R4 sub-property", "qianliyan", "attendantOf", "mazu"),
    ("R6 symmetric property", "guansheng_hall", "adjacentTo", "yuelao_hall"),
]
report["inferred_examples"] = [dict(rule=r, triple=f"{s} {p} {o}", inferred=has(inferred, s, p, o),
                                    asserted=has(asserted, s, p, o)) for r, s, p, o in EXAMPLES]
attendant_types = sorted(str(s).rsplit("/", 1)[1] for s in inferred.subjects(RDF.type, LST.AttendantDeity))
report["inferred_examples"].append(dict(rule="R5 defined class (attendantOf some Deity)",
                                        triple="rdf:type lst:AttendantDeity -> " + ", ".join(attendant_types),
                                        inferred=bool(attendant_types), asserted=False))

# ---------------------------------------------------------------- 6. Export
asserted.serialize(OUT / "longshan_kg.ttl", format="turtle")
inferred.serialize(OUT / "longshan_kg_inferred.ttl", format="turtle")
merged = Graph()
for t in ont + asserted + inferred:
    merged.add(t)
merged.serialize(OUT / "longshan_full.ttl", format="turtle")


def short(x):
    return str(x).rsplit("/", 1)[-1].rsplit("#", 1)[-1]


# Neo4j CSVs (asserted + inferred object edges; one primary label per node)
nodes_out, edges_out = {}, []
for s in set(asserted.subjects(RDFS.label, None)):
    if not str(s).startswith(str(RES)):
        continue
    t = sorted((short(c) for c in asserted.objects(s, RDF.type)), key=lambda c: c != "Hall")
    nodes_out[short(s)] = dict(id=short(s), label=str(asserted.value(s, RDFS.label)), type=t[0] if t else "",
                               aliases="|".join(str(a) for a in asserted.objects(s, SKOS.altLabel)),
                               mapNumber=str(asserted.value(s, LST.mapNumber) or ""),
                               description=str(asserted.value(s, SCHEMA.description) or ""))
for g, kind in [(asserted, "asserted"), (inferred, "inferred")]:
    for s, p, o in g:
        if str(p).startswith(str(LST)) and str(o).startswith(str(RES)) and p != LST.hasClaim and p != LST.claimSource:
            edges_out.append(dict(source=short(s), relation=short(p), target=short(o), kind=kind))
with open(OUT / "neo4j_nodes.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["id", "label", "type", "aliases", "mapNumber", "description"])
    w.writeheader()
    w.writerows(sorted(nodes_out.values(), key=lambda r: r["id"]))
with open(OUT / "neo4j_edges.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["source", "relation", "target", "kind"])
    w.writeheader()
    w.writerows(sorted(edges_out, key=lambda r: (r["kind"], r["source"], r["relation"])))

G = nx.MultiDiGraph()
for r in nodes_out.values():
    G.add_node(r["id"], **r)
for r in edges_out:
    G.add_edge(r["source"], r["target"], relation=r["relation"], kind=r["kind"])
nx.write_graphml(G, OUT / "longshan_kg.graphml")

# Statistics
cls_counts = Counter()
for s, _, c in asserted.triples((None, RDF.type, None)):
    if str(s).startswith(str(RES)):
        cls_counts[short(c)] += 1
report["stats"] = {
    "ontology": {"classes": len(set(ont.subjects(RDF.type, OWL.Class))),
                 "object_properties": len(obj_props),
                 "datatype_properties": len(set(ont.subjects(RDF.type, OWL.DatatypeProperty)))},
    "kg": {"entities": len(nodes_out), "asserted_triples": len(asserted),
           "asserted_object_edges": sum(1 for r in edges_out if r["kind"] == "asserted"),
           "inferred_object_edges": sum(1 for r in edges_out if r["kind"] == "inferred"),
           "entities_by_class": dict(cls_counts.most_common())},
    "kb_mentions_top": dict(sorted(mention_counts.items(), key=lambda kv: (-kv[1], str(kv[0])))[:10]),
}

# ---------------------------------------------------------------- Multi-hop queries
QUERIES = {
    "Q2 childbirth attendants": """
        SELECT ?attendantLabel ?goddessLabel ?hallLabel ?otherLabel WHERE {
          ?a lst:attendantOf ?g . ?g lst:enshrinedIn ?h .
          ?other lst:enshrinedIn ?h ; lst:blessesFor res:dom_childbirth .
          FILTER(?other != ?a && ?other != ?g)
          ?a rdfs:label ?attendantLabel . ?g rdfs:label ?goddessLabel .
          ?h rdfs:label ?hallLabel . ?other rdfs:label ?otherLabel .
          FILTER(?g = res:zhusheng) }""",
    "Q3 Wu Wenchang member in another hall": """
        SELECT ?memberLabel ?hallLabel WHERE {
          res:wenchang lst:memberOf ?grp ; lst:enshrinedIn ?h0 .
          ?m lst:memberOf ?grp ; lst:enshrinedIn ?h .
          FILTER(?h != ?h0)
          ?m rdfs:label ?memberLabel . ?h rdfs:label ?hallLabel }""",
    "Q4 where to pray for learning (uses rule R2)": """
        SELECT ?hallLabel ?figLabel WHERE {
          ?h lst:recommendedFor res:dom_learning ; rdfs:label ?hallLabel .
          ?f lst:enshrinedIn ?h ; lst:blessesFor res:dom_learning ; rdfs:label ?figLabel }""",
    "Q5 mold maker of entrance artwork sharing a novel with the front wall": """
        SELECT ?artLabel ?novelLabel ?makerLabel WHERE {
          res:front_wall_stone lst:depictsCharactersFrom ?novel .
          ?art lst:depictsCharactersFrom ?novel ; lst:moldMadeBy ?maker .
          FILTER(?art != res:front_wall_stone)
          ?art rdfs:label ?artLabel . ?novel rdfs:label ?novelLabel . ?maker rdfs:label ?makerLabel }""",
    "Q6 servants of the sea goddess and their hall": """
        SELECT ?servantLabel ?hallLabel WHERE {
          ?s lst:servantOf res:mazu ; lst:enshrinedIn ?h .
          ?s rdfs:label ?servantLabel . ?h rdfs:label ?hallLabel }""",
    "Q9 bodhisattvas outside the main hall and their attendants": """
        SELECT ?bLabel ?hallLabel ?attLabel WHERE {
          ?b lst:memberOf res:four_bodhisattvas ; lst:enshrinedIn ?h .
          FILTER(?h != res:yuantong_hall)
          OPTIONAL { ?b lst:hasAttendant ?att . ?att rdfs:label ?attLabel }
          ?b rdfs:label ?bLabel . ?h rdfs:label ?hallLabel }""",
    "Q8 opening hours claims (conflict kept)": """
        SELECT ?value ?sourceLabel WHERE {
          res:lungshan_temple lst:hasClaim ?c . ?c lst:claimProperty "openingHours" ;
             lst:claimValue ?value ; lst:claimSource ?src . ?src rdfs:label ?sourceLabel }""",
    "Scene: figures visible in panorama 'Guan sheng dijun - Yue lao hall'": """
        SELECT ?figLabel ?num ?hallLabel WHERE {
          ?sc lst:sceneId "guansheng-yuelao-hall" ; lst:depictsSpace ?h .
          ?f lst:enshrinedIn ?h ; rdfs:label ?figLabel . ?h rdfs:label ?hallLabel .
          OPTIONAL { ?f lst:mapNumber ?num } }""",
    "Everything located in the rear hall (uses rule R1)": """
        SELECT (COUNT(DISTINCT ?x) AS ?n) WHERE { ?x lst:locatedIn res:rear_hall }""",
}
prefix = "PREFIX lst: <http://example.org/longshan/ontology#>\nPREFIX res: <http://example.org/longshan/resource/>\nPREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>\n"
qres = {}
for name, q in QUERIES.items():
    rows = [[str(v) for v in r] for r in merged.query(prefix + q)]
    qres[name] = {"query": q.strip(), "rows": sorted(rows)}
(OUT / "multihop_queries.json").write_text(json.dumps(qres, ensure_ascii=False, indent=2), encoding="utf-8")
(OUT / "pipeline_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
for k, v in qres.items():
    print("\n#", k)
    for r in v["rows"]:
        print("  ", r)
