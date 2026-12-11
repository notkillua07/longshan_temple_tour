# Report material: from the brochure to the knowledge graph

Figures and numbers for the report. Everything here was produced or checked on 2026-12-11 and can be reproduced (last section).

## 1. Reading the brochure

**Source:** *Banka Lungshan Temple: A brief introduction*, the temple's English brochure. A PDF of 2 wide pages (6 folded panels each), made in Adobe InDesign.

**Method: text layer, not OCR.** The PDF was made on a computer, not scanned, so it contains its own text: 2,772 words. Copying that text involves no character recognition, so there are no recognition errors, and an "OCR accuracy" does not apply to it.

**The one exception is the temple map.** Its labels are partly drawn as shapes and are missing from the text. Five hall names appear nowhere in the text layer: Yuantong Hall, Tianshang Shengmu Hall, Wenchang Dijun Hall, Yuelao Hall and Huatuo Hall. Which deity stands in which hall is shown only on this map, so it had to be read from the picture.

### How we checked it

| Check | Result |
| --- | --- |
| Years, addresses, phone and other numbers with 3 or more digits that the knowledge base credits only to the brochure | 16 of 16 are in the brochure text |
| Names in those 76 statements | All are in the brochure, on the map, or a deliberate correction of a brochure typo |
| Deities in the hall shown on the map (25 numbered, plus Qianliyan and Shunfenger) | 27 of 27 match the knowledge graph |
| Independent OCR of the whole brochure, compared with the text layer (2,576 words of running text) | 99.5% of characters and 99.1% of words agree |

The OCR run is a cross-check only; its output is not used in the knowledge base. It also found the map labels the text layer lacks, but it read one Chinese label wrongly (開山庭 instead of 開山廳), so the map was checked by eye.

<details><summary>OCR details</summary>

RapidOCR (PP-OCR models, ONNX), read panel by panel and scored block by block against the text layer, ignoring accents, capitals, spaces and quotation-mark style.

| Resolution | Character error rate | Word error rate |
| --- | --- | --- |
| 100 dpi | 1.4% | 1.9% |
| **150 dpi** | **0.45%** | **0.9%** |
| 200 dpi | 0.58% | 1.2% |
| 300 dpi | 0.65% | 1.3% |

Most remaining errors are the circled numbers in the map legend (①, ②, ...), not words.

</details>

**Brochure typos corrected in the knowledge base**, with the original kept as a note or spelling variant: "Su Han" (Shu Han), "Zitong ding Dijun" (Zitong Dijun), "Guanyi Bodhisattva" (Guanyin Bodhisattva).

### From text to graph

The brochure text was summarised into a knowledge base in which every fact carries its source, and a script turned that into the graph (`longshan_ontology_kg/reports/pipeline_report.json`):

| Step | Result |
| --- | --- |
| Deities and their halls extracted automatically | 27 of 27 agree with a hand-checked list |
| Name mentions linked to the right entity | 80 of 82; "Kuanyin" and "Matsu" were left unlinked |
| Knowledge graph | 140 entities, 811 asserted and 298 inferred triples |
| Validation (SHACL) | conforms |

### Text for the report

> The main source is the temple's English brochure, a born-digital PDF. We extracted its embedded text layer directly, so no OCR was needed for the running text and no recognition errors could occur. The temple map is the exception: its hall names are drawn as graphics, and the assignment of deities to halls was read from the image. We verified the result in three ways. All 16 multi-digit numbers credited to the brochure occur in its text; all 27 deity-to-hall assignments match the map; and an independent OCR run agreed with the text layer on 99.5% of characters.

**Please check before using it:** the text was first extracted in an earlier chat on the Claude website, and no record of that step is in this project. The paragraph describes what the PDF contains and what was verified afterwards. If that chat shows a different method, mention it.

## 2. The knowledge graph in Neo4j

The graph was loaded into Neo4j 5.26: **140 nodes and 354 relationships** (167 asserted, 187 inferred), the same as in the exported files.

**Figure A: data model.** What kinds of things the database holds and how they are connected, with counts.

![Data model](neo4j_data_model.png)

**Figure B: the temple graph.** All 114 connected nodes and 138 asserted relationships that describe the temple. Tour scenes, sources and inferred relationships are left out so it stays readable. Use the [SVG](neo4j_full_graph.svg) for print: it stays sharp at any size.

![Full graph](neo4j_full_graph.png)

**Figure C: the same graph in Neo4j Browser.**

![Neo4j Browser](neo4j_browser_graph.png)

**Figure D: a multi-hop question as a Cypher query.** "Who attends the goddess of childbirth, and who else in that hall protects women in childbirth?" Shier Pozhe attend Zhusheng Niang Niang in the Tianshang Shengmu Hall, where Chitou Furen is also prayed to for childbirth.

![Cypher query](neo4j_browser_query.png)

```cypher
MATCH p = (a)-[:attendantOf]->(:Deity {id: 'zhusheng'})-[:enshrinedIn]->(hall)
          <-[:enshrinedIn]-(other)-[:blessesFor]->(:BlessingDomain {name: 'childbirth'})
WHERE other <> a
RETURN p
```

**What to mention:** the agent itself answers from the RDF version of the graph (with rdflib), not from Neo4j. Neo4j holds the same graph for exploring and presenting it. Conflicting statements (opening hours, incense, bell and drum) and the links from facts to sources exist only in the RDF version.

## 3. Reproduce it

- Neo4j and the queries: [docs/neo4j/README.md](../neo4j/README.md)
- Figures A and B, with Neo4j running and [Graphviz](https://graphviz.org/download/) installed: `uv run python scripts/neo4j_figures.py`
- OCR check: `uv run --no-project scripts/brochure_ocr.py <brochure.pdf>`. Results: [ocr_results.json](ocr_results.json). The brochure belongs to the temple and is not in this repository.
