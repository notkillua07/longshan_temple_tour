# Longshan Temple Ontology and Knowledge Graph

Ontology (OWL 2, Turtle) and knowledge graph (RDF) for Bangka Lungshan Temple, Taipei, built for a GraphRAG / CAG virtual-tour agent. Final project, Data Mining and Knowledge Discovery.

## Contents

| Folder | File | What it is |
| --- | --- | --- |
| ontology | longshan_ontology.ttl | The ontology: 31 classes (under reused schema.org, FOAF, SKOS, PROV classes), 29 object properties, 14 data properties, property chain, disjointness |
| ontology | shapes.ttl | SHACL constraints C1 to C8 |
| ontology | rule_R2.rq | Rule R2 (hall recommendation) as SPARQL CONSTRUCT |
| kg | longshan_kg.ttl | Asserted KG (811 triples, including the 18 tour scenes) |
| kg | longshan_kg_inferred.ttl | Triples added by the reasoner and rule R2 (298) |
| kg | longshan_full.ttl | Ontology + asserted + inferred, one file (load this in Protégé or GraphDB) |
| kg | neo4j_nodes.csv, neo4j_edges.csv | Same graph for Neo4j; `kind` = asserted or inferred |
| kg | longshan_kg.graphml | Same graph for NetworkX or Gephi |
| data | longshan_knowledge.md | Source-tagged knowledge base built from the temple brochure (+ web sources for gaps) |
| data | eval_questions.csv | 9 test questions with gold answers and KG paths |
| tour | scenes.json | The 18 iStaging panoramas: scene id, team's name, the KG spaces each shows, how sure the match is |
| reports | pipeline_report.json | Counts, extraction score, entity resolution, validation, inference examples |
| reports | entity_resolution.csv | Every name mention and the entity it was linked to |
| reports | shacl_report.txt | SHACL validation report (conforms) |
| reports | multihop_queries.json | SPARQL queries and their results |
| figures | ontology_diagram.png/.svg, kg_core.png/.svg | Diagrams for slides |
| scripts | pipeline.py, kg_annotations.py | The KG pipeline and the hand annotations it merges |
| scripts | draw_ontology.py, draw_kg.py | Regenerate the figures (needs Graphviz) |

Namespaces: ontology `http://example.org/longshan/ontology#` (prefix `lst:`), resources `http://example.org/longshan/resource/` (prefix `res:`).

## Rebuild everything

Python 3.10+:

```bash
pip install rdflib owlrl pyshacl rapidfuzz networkx
python scripts/pipeline.py data/longshan_knowledge.md ontology build
python scripts/draw_ontology.py ontology/longshan_ontology.ttl build/ontology_diagram   # needs Graphviz `dot`
python scripts/draw_kg.py build/neo4j_nodes.csv build/neo4j_edges.csv build/kg_core
```

`pipeline.py` steps: extract figures, halls, map numbers and aliases from the knowledge base; resolve entities (exact, fuzzy, token match); merge with the hand annotations into RDF; check domain/range and SHACL; run the OWL 2 RL reasoner (owlrl) and rule R2; export Turtle, Neo4j CSV and GraphML; run the multi-hop SPARQL queries.

## Open in Protégé

File > Open > `kg/longshan_full.ttl`. Run Reasoner > HermiT (or Pellet) to see the inferred class AttendantDeity and the locatedIn chain. Rule R2 is SPARQL, so run `ontology/rule_R2.rq` in the SPARQL Query tab, or use the already-inferred triples in the file.

## Load into Neo4j

Copy the two CSVs into Neo4j's `import` folder, then:

```cypher
LOAD CSV WITH HEADERS FROM 'file:///neo4j_nodes.csv' AS r
MERGE (n:Entity {id: r.id})
SET n.label = r.label, n.type = r.type, n.aliases = r.aliases,
    n.mapNumber = r.mapNumber, n.description = r.description;

LOAD CSV WITH HEADERS FROM 'file:///neo4j_edges.csv' AS r
MATCH (a:Entity {id: r.source}), (b:Entity {id: r.target})
CALL apoc.create.relationship(a, r.relation, {kind: r.kind}, b) YIELD rel
RETURN count(rel);
```

Without APOC, create one `LOAD CSV` per relation type with a `WHERE r.relation = 'enshrinedIn'` filter.

Multi-hop example (who attends the goddess of childbirth, and where):

```cypher
MATCH (a)-[:attendantOf]->(g {id:'zhusheng'})-[:enshrinedIn]->(h)
RETURN a.label, g.label, h.label;
```

## Tour scenes

The 18 panoramas are `lst:TourScene` nodes (`res:scene_<id>`) linked to the spaces they show with `lst:depictsSpace`; `tour/scenes.json` is the same list for the web page. Left and right follow the team's visitor map (left = Drum Tower / Tiger Gate side). "Left- Middle hall way" is an assumed match (west corridor). The souvenir shop (before the Tiger Gate exit), the side gate on the Yue Lao Hall side and the restroom (B1) come from the team's tour and visitor map, not the brochure.

## Audit

Every node, edge and value was checked against the brochure text (version 1.1). Facts the brochure does not state were removed (for example blessings for deities it only says something "symbolizes"), the front hall is modeled as Sanchuan + Longmen + Humen halls, and brochure misspellings ("Su Han", "Zitong ding Dijun", "Guanyi") are normalized with the original kept as a variant in the entity-resolution test.

## Sources

Temple facts come from the English brochure "Banka Lungshan Temple: A brief introduction". Web sources used for gaps and conflicts are listed at the end of `data/longshan_knowledge.md`. Conflicting statements (opening hours, incense policy, bell and drum timing) are kept as separate `lst:Claim` nodes with their source.
