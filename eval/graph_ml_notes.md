<!-- written for nodes=114 edges=138 -->
## What it shows

**Insight: the Tianshang Shengmu Hall is the temple's all-purpose prayer hall.** It is recommended for 10 of the 17 blessing domains, twice as many as any other hall, because 12 figures share it. The other four halls are specialists: Wenchang Dijun Hall for study and career, Huatuo Hall for health, Guan Sheng Di Jun Hall for business, Yuelao Hall for marriage. Only good fortune and marriage are served by two halls.

- **The communities follow the building.** This is partly built in, because many edges are locations (`partOf`, `enshrinedIn`). Most groups match a real place: the main hall with its Buddhist figures, the Tianshang Shengmu Hall with the sea and childbirth deities, the front hall, the east wing and the west wing. Another groups the entrance artworks with their makers and the novels they depict.
- **Wu Wenchang joins two halls.** Guan Sheng Di Jun belongs to the five Wenchang deities but sits in his own hall, the link behind test question Q3.

## Limitations

- **PageRank partly measures edge direction, not importance.** Rank flows along edges such as "hall → temple" and leaves the temple only through its few outgoing edges. That is why three festivals and the temple in Jinan tie exactly for 3rd to 6th place with one incoming edge each, above the main hall with 11.
- **The graph reflects what the brochure mentions.** A deity with a longer entry has more edges; this is not a measure of religious importance or visitor numbers.
- **It is small** (114 nodes, 138 edges), and Louvain depends on its random seed: other seeds give 9 to 11 groups, so borderline members can move. Fudezhengshen, for example, is grouped with the Wenchang hall through a shared blessing (good fortune), although he is enshrined in the Tianshang Shengmu Hall.
- The recommendation counts come from inferred edges (rule R2: a hall is recommended for whatever its figures are prayed to for), so a hall with more figures gets more domains.
