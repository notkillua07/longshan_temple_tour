// Loads the temple knowledge graph into Neo4j 5.26 or newer. See README.md in this folder.
// Each node gets its ontology class as a label (Hall, Bodhisattva, ...) and, like in the ontology,
// the broader class it belongs to (Space, SacredFigure, Artwork), which the diagrams use for colours.
CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (n:Entity) REQUIRE n.id IS UNIQUE;

LOAD CSV WITH HEADERS FROM 'file:///neo4j_nodes.csv' AS r
MERGE (n:Entity {id: r.id})
SET n.name = r.label, n.type = r.type, n.description = r.description,
    n.mapNumber = toInteger(r.mapNumber),
    n.aliases = CASE WHEN r.aliases IS NULL THEN null ELSE split(r.aliases, '|') END
SET n:$(CASE
  WHEN r.type IN ['Hall', 'Area', 'Facility', 'Gate', 'Tower', 'Temple'] THEN ['Space']
  WHEN r.type IN ['Deity', 'Bodhisattva', 'Buddha', 'DeifiedHuman', 'GuardianDeity', 'CelestialDeity', 'DeityGroup'] THEN ['SacredFigure']
  WHEN r.type IN ['ArchitecturalElement', 'Statue', 'RitualObject'] THEN ['Artwork']
  WHEN r.type = 'Artisan' THEN ['Person']
  ELSE [r.type] END)
SET n:$(r.type);

LOAD CSV WITH HEADERS FROM 'file:///neo4j_edges.csv' AS r
MATCH (a:Entity {id: r.source}), (b:Entity {id: r.target})
MERGE (a)-[e:$(r.relation) {kind: r.kind}]->(b);

// 'Entity' was only needed to find nodes by id while loading. Without it, Neo4j Browser colours nodes
// by what they are.
MATCH (n:Entity) REMOVE n:Entity;
DROP CONSTRAINT entity_id;
