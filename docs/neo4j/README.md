# The knowledge graph in Neo4j

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/), running. Use PowerShell, in the project folder.

1. **Start Neo4j.** The first time it downloads about 600 MB.

   ```powershell
   docker run -d --name longshan-neo4j -p 127.0.0.1:7474:7474 -p 127.0.0.1:7687:7687 -e NEO4J_AUTH=none -v "${PWD}/longshan_ontology_kg/kg:/import:ro" -v "${PWD}/docs/neo4j:/scripts:ro" neo4j:5.26-community
   ```

2. **Wait about 20 seconds, then load the graph.**

   ```powershell
   docker exec longshan-neo4j cypher-shell -f /scripts/load.cypher
   ```

3. **Open http://localhost:7474.** The database has no password and is reachable only from your own computer. If the page asks for a password, type anything and click **Connect**.

4. **Try a query:**

   | Question | Cypher |
   | --- | --- |
   | The whole temple graph | `MATCH p = (n)-[{kind: 'asserted'}]->() WHERE NOT n:TourScene RETURN p` |
   | Who is in the Tianshang Shengmu Hall? | `MATCH p = (:SacredFigure)-[:enshrinedIn]->(:Hall {id: 'tianshang_hall'}) RETURN p` |
   | Where to pray for learning? | `MATCH p = (:Hall)-[:recommendedFor]->(:BlessingDomain {name: 'learning'}) RETURN p` |
   | Which of the five Wenchang deities is in another hall? | `MATCH p = ({id: 'wenchang_hall'})<-[:enshrinedIn]-({id: 'wenchang'})-[:memberOf]->()<-[:memberOf]-()-[:enshrinedIn]->(:Hall) RETURN p` |

5. **When you are finished:** `docker rm -f longshan-neo4j`. Repeat steps 1 and 2 to get it back.

Every relationship has a `kind`: `asserted` (stated by a source) or `inferred` (added by the reasoner).
