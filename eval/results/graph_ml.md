# Graph ML on the temple knowledge graph

From `longshan_kg.graphml`: asserted edges only, without `TourScene` and `SourceDocument` nodes. **114 nodes, 138 edges**; 1 without any asserted edge left out (Yun-Long imperial road).

## Top 10 nodes by PageRank (directed)

| # | Node | Type | PageRank | Edges in |
| --- | --- | --- | --- | --- |
| 1 | Banka Lungshan Temple | Temple | 0.1579 | 18 |
| 2 | Rear hall | Hall | 0.0661 | 4 |
| 3 | Buddha's birthday | Festival | 0.0373 | 1 |
| 4 | Lantern Exhibition | Festival | 0.0373 | 1 |
| 5 | Zhongyuan Yulan Festival | Festival | 0.0373 | 1 |
| 6 | Lungshan Temple, Jinan, Fujian | Temple | 0.0373 | 1 |
| 7 | Yuantong Hall | Hall | 0.0300 | 11 |
| 8 | Front hall | Hall | 0.0293 | 6 |
| 9 | Tianshang Shengmu Hall | Hall | 0.0286 | 12 |
| 10 | East wing | Area | 0.0189 | 4 |

## Communities (Louvain, seed 42, undirected)

9 communities, modularity 0.73. Over 20 other seeds the number of communities ranges from 9 to 11.

| # | Size | Best-connected members | All members |
| --- | --- | --- | --- |
| 1 | 19 | Banka Lungshan Temple, Yuelao Hall, Side gate (Yue Lao side) | 1738 founding, 1815 refurbishment, 1867 refurbishment, 1919 rebuild, 2018 National Historic Monument designation, 2020 incense ban, Buddha's birthday, Chang Tien-fa, Cut-and-pasted glass flying dragons, Lantern Exhibition, Lungshan Temple, Jinan, Fujian, Monk Fuzhi, Restroom (B1), Yuelao Shenjun, Zhongyuan Yulan Festival, marriage |
| 2 | 18 | Tianshang Shengmu Hall, Long Ye, Zhusheng Niang Niang | Chenghuang Ye, Chitou Furen, Qianliyan, Shier Pozhe, Shuixian Zunwang, Shunfenger, Taiyang Xingjun, Taiyin Xingjun, Tianshang Shengmu, childbirth, commerce, fishing, rain for farmers, shipping, weather |
| 3 | 18 | Wenchang Dijun, Wenchang Dijun Hall, Rear hall | Da Kui Xingjun, Fudezhengshen, Huatuo Hall, Huatuo Xianshi, Ma Ye, Ziyang Fuzi, career and promotion, good fortune, harvest, health, learning, literary careers, medicine, safety, writing |
| 4 | 15 | Yuantong Hall, 1945 wartime destruction, Four major bodhisattvas | Amitābha Buddha, Eighteen Arhats, Guanyin Bodhisattva, Guanyin statue (Yuantong Hall), Mahāsthāmaprāpta, Mañjuśrī, Samantabhadra, Samghārāma, Skanda, Spiral caisson ceiling, Three Sages in the West, Śākyamuni Statue after Completing his Meditation |
| 5 | 14 | Front wall stone engravings, Sanchuan Hall, Molded Copper Pillar With Dragon Patterns | 1709 exploration permit, Chen, Lai, Zhang Exploration Company, Forged bronze dragon pillars, Guanyin Bodhisattva Oracle Seat, Guanyin Mountain, Hung Kun-fu, Investiture of the Gods, Li Lu-hsing, Quanzhou, Romance of the Three Kingdoms, Xiamen |
| 6 | 11 | Guan Sheng Di Jun Hall, Ksitigarbha Bodhisattva, Wu Wenchang | Daoming, Guan Sheng Di Jun, Guan Sheng Di Jun Hall Oracle Seat, Lu Dongbin, Mingong, Sanguan Dadi, Zhu Xi, business |
| 7 | 8 | Front hall, Front courtyard, Humen Hall | Guanyin Incense Burner, Incense Vendor, Longmen Hall, Souvenir shop, Visitor Information Center |
| 8 | 6 | East wing, Bell Tower, Donation Booth | Bell of the Bell Tower, East Chamber, Oracle Interpretations |
| 9 | 5 | West wing, Drum Tower, Kaishan Hall | Tai Sui Hall, West Chamber |

## Which halls serve the most blessing domains (inferred `recommendedFor`)

| Hall | Domains | Which |
| --- | --- | --- |
| Tianshang Shengmu Hall | 10 | childbirth, commerce, fishing, good fortune, harvest, marriage, rain for farmers, safety, shipping, weather |
| Wenchang Dijun Hall | 5 | career and promotion, good fortune, learning, literary careers, writing |
| Huatuo Hall | 2 | health, medicine |
| Guan Sheng Di Jun Hall | 1 | business |
| Yuelao Hall | 1 | marriage |

17 of 17 domains have a recommended hall; served by more than one hall: good fortune, marriage.

## What it shows

**Insight: the Tianshang Shengmu Hall is the temple's all-purpose prayer hall.** It is recommended for 10 of the 17 blessing domains, twice as many as any other hall, because 12 figures share it. The other four halls are specialists: Wenchang Dijun Hall for study and career, Huatuo Hall for health, Guan Sheng Di Jun Hall for business, Yuelao Hall for marriage. Only good fortune and marriage are served by two halls.

- **The communities follow the building.** This is partly built in, because many edges are locations (`partOf`, `enshrinedIn`). Most groups match a real place: the main hall with its Buddhist figures, the Tianshang Shengmu Hall with the sea and childbirth deities, the front hall, the east wing and the west wing. Another groups the entrance artworks with their makers and the novels they depict.
- **Wu Wenchang joins two halls.** Guan Sheng Di Jun belongs to the five Wenchang deities but sits in his own hall, the link behind test question Q3.

## Limitations

- **PageRank partly measures edge direction, not importance.** Rank flows along edges such as "hall → temple" and leaves the temple only through its few outgoing edges. That is why three festivals and the temple in Jinan tie exactly for 3rd to 6th place with one incoming edge each, above the main hall with 11.
- **The graph reflects what the brochure mentions.** A deity with a longer entry has more edges; this is not a measure of religious importance or visitor numbers.
- **It is small** (114 nodes, 138 edges), and Louvain depends on its random seed: other seeds give 9 to 11 groups, so borderline members can move. Fudezhengshen, for example, is grouped with the Wenchang hall through a shared blessing (good fortune), although he is enshrined in the Tianshang Shengmu Hall.
- The recommendation counts come from inferred edges (rule R2: a hall is recommended for whatever its figures are prayed to for), so a hall with more figures gets more domains.
