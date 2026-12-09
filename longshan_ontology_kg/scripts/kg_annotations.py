"""Curated annotations for the Longshan Temple KG.

Each node, edge and literal was read off longshan_knowledge.md (which cites the
temple brochure [B] and web sources). `src` is the knowledge-base source tag.
Deity-to-hall edges and map numbers are NOT listed here: extract.py pulls them
from the knowledge base automatically, and pipeline.py checks them against
CURATED_ENSHRINED below.
"""

NODES = []   # (id, label, class, aliases "a|b", description, src)
EDGES = []   # (subject, predicate, object, src)
LITERALS = []  # (subject, property, value, datatype, src)


def n(id_, label, cls, desc="", aliases="", src="B"):
    NODES.append((id_, label, cls, aliases, desc, src))


def e(s, p, o, src="B"):
    EDGES.append((s, p, o, src))


def lit(s, p, v, dt, src="B"):
    LITERALS.append((s, p, v, dt, src))


# ---------------- Sources ----------------
SOURCES = {
    "B": ("Banka Lungshan Temple: A brief introduction (temple brochure, English)", ""),
    "W1": ("Wikipedia: Longshan Temple (Taipei)", "https://en.wikipedia.org/wiki/Longshan_Temple_(Taipei)"),
    "T1": ("Taipei Travel: 10 things to pay attention to when visiting a Taiwanese temple", "https://www.travel.taipei/en/featured/details/19559"),
    "T2": ("Taipei Travel: Lungshan Temple attraction page", "https://www.travel.Taipei/en/attraction/details/487"),
    "N4": ("Focus Taiwan: Longshan Temple to ban incense burning from March 13 (2020-02-28)", "https://focustaiwan.tw/society/202002280016"),
}

# ---------------- Temple and spaces ----------------
n("lungshan_temple", "Banka Lungshan Temple", "Temple",
  "Temple in Wanhua, Taipei; main deity Guanyin; National Historic Monument since 2018",
  "Bangka Lungshan Temple|Banga Lungshan Temple|Mengjia Longshan Temple|Lungshan Temple of Manka|Longshan Temple|Lungshan Temple",
  src="B|W1")
lit("lungshan_temple", "areaPing", "1800", "decimal")
lit("lungshan_temple", "facing", "south", "string")
lit("lungshan_temple", "heritageStatus", "National Historic Monument (upgraded 2018)", "string")
lit("lungshan_temple", "address", "No. 211, Guangzhou St., Wanhua Dist., Taipei City", "string")
lit("lungshan_temple", "telephone", "02-2302-5162", "string")

n("front_hall", "Front hall", "Hall",
  "11 chambers comprising the Sanchuan Hall, Longmen Hall and Humen Hall; standard sanchuan layout with a sichui roof with hanging gable and a hip roof with eight eaves")
n("sanchuan_hall", "Sanchuan Hall", "Hall", "Central part of the front hall, along the street")
n("longmen", "Longmen Hall", "Hall|Gate", "Entrance, at the east end of the front hall", "Dragon Gate|Longmen")
n("humen", "Humen Hall", "Hall|Gate", "Exit, at the west end of the front hall", "Tiger Gate|Humen")
n("courtyard", "Front courtyard", "Area",
  "Open area between the front hall and Yuantong Hall where the brochure map draws the Guanyin Incense Burner; the brochure does not name it")
n("yuantong_hall", "Yuantong Hall", "Hall", "Main hall: double eave roof, verandah, 42 pillars, nail-free spiral caisson", "main hall")
lit("yuantong_hall", "pillarCount", "42", "integer")
n("rear_hall", "Rear hall", "Hall", "Double eave roof with single eaves at each side; three shrine sections", "back hall")
n("guansheng_hall", "Guan Sheng Di Jun Hall", "Hall", "West section of the rear hall")
n("tianshang_hall", "Tianshang Shengmu Hall", "Hall", "Centre section of the rear hall")
n("wenchang_hall", "Wenchang Dijun Hall", "Hall", "East section of the rear hall")
n("yuelao_hall", "Yuelao Hall", "Hall", "West side hall next to the rear hall")
n("huatuo_hall", "Huatuo Hall", "Hall", "East side hall next to the rear hall")
n("west_wing", "West wing", "Area", "")
n("east_wing", "East wing", "Area", "")
n("west_chamber", "West Chamber", "Area", "")
n("east_chamber", "East Chamber", "Area", "")
n("taisui_hall", "Tai Sui Hall", "Hall", "In the west wing")
n("kaishan_hall", "Kaishan Hall", "Hall", "In the west wing near the Drum Tower", "開山廳")
n("drum_tower", "Drum Tower", "Tower", "Flat hexagonal sedan-chair roof, the only one of its kind in Taiwan")
n("bell_tower", "Bell Tower", "Tower", "Flat hexagonal sedan-chair roof, the only one of its kind in Taiwan")
n("donation_booth", "Donation Booth", "Facility", "")
n("oracle_interp", "Oracle Interpretations", "Facility", "", "解籤處")
n("visitor_center", "Visitor Information Center", "Facility", "", "觀光服務處")
n("incense_vendor", "Incense Vendor", "Facility", "Shown on the brochure map", "香販賣處")
n("guanyin_oracle_seat", "Guanyin Bodhisattva Oracle Seat", "Facility", "", "觀音菩薩籤詩座")
n("guansheng_oracle_seat", "Guan Sheng Di Jun Hall Oracle Seat", "Facility", "", "關聖帝君籤詩座")

for s, o in [("front_hall", "lungshan_temple"), ("sanchuan_hall", "front_hall"), ("courtyard", "lungshan_temple"),
             ("yuantong_hall", "lungshan_temple"), ("rear_hall", "lungshan_temple"),
             ("west_wing", "lungshan_temple"), ("east_wing", "lungshan_temple"),
             ("yuelao_hall", "lungshan_temple"), ("huatuo_hall", "lungshan_temple"),
             ("longmen", "front_hall"), ("humen", "front_hall"),
             ("guansheng_hall", "rear_hall"), ("tianshang_hall", "rear_hall"), ("wenchang_hall", "rear_hall"),
             ("west_chamber", "west_wing"), ("taisui_hall", "west_wing"), ("kaishan_hall", "west_wing"),
             ("drum_tower", "west_wing"),
             ("east_chamber", "east_wing"), ("donation_booth", "east_wing"), ("oracle_interp", "east_wing"),
             ("bell_tower", "east_wing"),
             ("visitor_center", "front_hall"), ("incense_vendor", "front_hall"),
             ("guanyin_oracle_seat", "sanchuan_hall"), ("guansheng_oracle_seat", "guansheng_hall")]:
    e(s, "partOf", o)
# Walking order: map marks Longmen "Entrance" and Humen "Exit" [B]; front -> main -> rear hall per the temple guide [W1]
e("longmen", "leadsTo", "courtyard")
e("courtyard", "leadsTo", "yuantong_hall")
e("yuantong_hall", "leadsTo", "rear_hall", "W1")
e("courtyard", "leadsTo", "humen")
e("yuelao_hall", "adjacentTo", "guansheng_hall")
e("huatuo_hall", "adjacentTo", "wenchang_hall")

# ---------------- Figures (classes and blessings; halls come from extraction) ----------------
FIGURE_CLASS = {
    "guanyin": "Bodhisattva", "manjusri": "Bodhisattva", "samantabhadra": "Bodhisattva",
    "skanda": "GuardianDeity", "samgharama": "GuardianDeity", "eighteen_arhats": "DeityGroup",
    "da_kui": "CelestialDeity", "wenchang": "Deity", "ma_ye": "Deity", "ziyang": "DeifiedHuman",
    "fude": "Deity", "chenghuang": "GuardianDeity", "long_ye": "Deity", "shuixian": "Deity",
    "taiyang": "CelestialDeity", "mazu": "Deity", "taiyin": "CelestialDeity", "zhusheng": "Deity",
    "chitou": "DeifiedHuman", "shier_pozhe": "Deity", "sanguan": "Deity", "guan_yu": "DeifiedHuman",
    "ksitigarbha": "Bodhisattva", "yuelao": "Deity", "huatuo": "DeifiedHuman",
    "qianliyan": "Deity", "shunfenger": "Deity",
}
# Hand-checked deity -> hall list, used only to score the automatic extraction.
CURATED_ENSHRINED = {
    "guanyin": "yuantong_hall", "manjusri": "yuantong_hall", "samantabhadra": "yuantong_hall",
    "skanda": "yuantong_hall", "samgharama": "yuantong_hall", "eighteen_arhats": "yuantong_hall",
    "da_kui": "wenchang_hall", "wenchang": "wenchang_hall", "ma_ye": "wenchang_hall", "ziyang": "wenchang_hall",
    "fude": "tianshang_hall", "chenghuang": "tianshang_hall", "long_ye": "tianshang_hall",
    "shuixian": "tianshang_hall", "taiyang": "tianshang_hall", "mazu": "tianshang_hall",
    "taiyin": "tianshang_hall", "zhusheng": "tianshang_hall", "chitou": "tianshang_hall",
    "shier_pozhe": "tianshang_hall", "qianliyan": "tianshang_hall", "shunfenger": "tianshang_hall",
    "sanguan": "guansheng_hall", "guan_yu": "guansheng_hall", "ksitigarbha": "guansheng_hall",
    "yuelao": "yuelao_hall", "huatuo": "huatuo_hall",
}
lit("eighteen_arhats", "groupSize", "18", "integer")

# Names the knowledge base gives outside an "Also ..." phrase, so extraction cannot see them.
FIGURE_ALIASES = {
    "guan_yu": ["Guan Yu", "Wu Sheng"],
    "chitou": ["Pondside Lady"],
    "ma_ye": ["Lu Ma"],
}

# Only where the brochure says what people pray for, or who worships the deity for what.
# Not included: what a deity "symbolizes" (Manjusri: wisdom, Samantabhadra: virtue), guardian roles
# (Skanda, Samghārāma, Chenghuang), Mazu (described only as "the sea goddess") and Ziyang Fuzi
# ("worshipped as the main god in traditional academies", no stated blessing).
BLESSINGS = {
    "da_kui": ["literary careers"],
    "wenchang": ["writing", "learning", "career and promotion"], "ma_ye": ["career and promotion", "good fortune"],
    "fude": ["good fortune", "safety", "harvest"],
    "long_ye": ["weather", "fishing", "rain for farmers"], "shuixian": ["shipping", "commerce"],
    "zhusheng": ["childbirth", "marriage"], "chitou": ["childbirth"],
    "shier_pozhe": ["childbirth"], "guan_yu": ["business"], "yuelao": ["marriage"],
    "huatuo": ["medicine", "health"],
}
for fig, doms in BLESSINGS.items():
    for d in doms:
        e(fig, "blessesFor", "dom_" + d.lower().replace(" ", "_"))

# Figures not on the map, and groups
n("amitabha", "Amitābha Buddha", "Buddha", "One of the Three Sages in the West")
n("mahasthamaprapta", "Mahāsthāmaprāpta", "Deity", "One of the Three Sages in the West")
n("daoming", "Daoming", "Deity", "Attendant god of Ksitigarbha")
n("mingong", "Mingong", "Deity", "Attendant god of Ksitigarbha")
n("lu_dongbin", "Lu Dongbin", "Deity", "Listed among the five Wenchang deities")
n("zhu_xi", "Zhu Xi", "DeifiedHuman", "Listed among the five Wenchang deities")
n("wu_wenchang", "Wu Wenchang", "DeityGroup", "The five Wenchang deities of Daoism", "five Wenchang deities|five Wenchang")
n("three_sages_west", "Three Sages in the West", "DeityGroup", "Mahayana grouping")
n("four_bodhisattvas", "Four major bodhisattvas", "DeityGroup", "Mahayana grouping", "four major bodhisattvas")
e("qianliyan", "servantOf", "mazu")
e("shunfenger", "servantOf", "mazu")
e("shier_pozhe", "attendantOf", "zhusheng")
e("daoming", "attendantOf", "ksitigarbha")
e("mingong", "attendantOf", "ksitigarbha")
e("ma_ye", "mountOf", "wenchang")
for s in ["wenchang", "guan_yu", "zhu_xi", "lu_dongbin"]:
    e(s, "memberOf", "wu_wenchang")
for s in ["guanyin", "amitabha", "mahasthamaprapta"]:
    e(s, "memberOf", "three_sages_west")
for s in ["manjusri", "samantabhadra", "ksitigarbha"]:
    e(s, "memberOf", "four_bodhisattvas")

# ---------------- Artworks ----------------
n("guanyin_statue", "Guanyin statue (Yuantong Hall)", "Statue", "Survived the 1945 destruction of the main hall, seated on its lotus seat")
e("guanyin_statue", "depictsDeity", "guanyin")
e("guanyin_statue", "locatedIn", "yuantong_hall")
n("shakyamuni_statue", "Śākyamuni Statue after Completing his Meditation", "Statue", "", "釋迦出山像")
e("shakyamuni_statue", "locatedIn", "yuantong_hall")
n("copper_pillar", "Molded Copper Pillar With Dragon Patterns", "ArchitecturalElement",
  "Only molded copper pillar with dragon patterns in Taiwan; at the entrance in front of the Sanchuan Hall")
lit("copper_pillar", "year", "1920", "gYear")
e("copper_pillar", "locatedIn", "sanchuan_hall")
n("bronze_pillars", "Forged bronze dragon pillars", "ArchitecturalElement", "A pair with curling dragon patterns, unique to Taiwan, in front of the Sanchuan Hall")
e("bronze_pillars", "locatedIn", "sanchuan_hall")
n("front_wall_stone", "Front wall stone engravings", "ArchitecturalElement", "Stone engravings and inlays on the front wall")
e("front_wall_stone", "locatedIn", "sanchuan_hall")
n("imperial_road", "Yun-Long imperial road", "ArchitecturalElement", "Cloud dragon carving; figure with seal on the right, bead necklace on the left, carp, shrimps and crabs")
lit("imperial_road", "year", "1922", "gYear")
n("caisson", "Spiral caisson ceiling", "ArchitecturalElement", "Nail-free, held by dougong brackets and 8 dragon-head patterns; symbolizes the Wheel of Fortune")
e("caisson", "locatedIn", "yuantong_hall")
n("roof_cut_paste", "Cut-and-pasted glass flying dragons", "ArchitecturalElement", "Roof decoration")
e("roof_cut_paste", "locatedIn", "lungshan_temple")
n("great_bell", "Bell of the Bell Tower", "RitualObject", "")
lit("great_bell", "year", "1865", "gYear")
e("great_bell", "locatedIn", "bell_tower")
n("guanyin_burner", "Guanyin Incense Burner", "RitualObject", "Shown on the brochure map in the front courtyard")
e("guanyin_burner", "locatedIn", "courtyard")

n("hung_kunfu", "Hung Kun-fu", "Artisan", "Engraver from Xiamen")
n("li_luhsing", "Li Lu-hsing", "Artisan", "Cast the copper pillar at Taipei Iron Factory")
n("chang_tienfa", "Chang Tien-fa", "Artisan", "Cut-and-paste artisan")
n("monk_fuzhi", "Monk Fuzhi", "Person", "Abbot who led the 1919 rebuild")
e("copper_pillar", "moldMadeBy", "hung_kunfu")
e("copper_pillar", "castBy", "li_luhsing")
e("roof_cut_paste", "madeBy", "chang_tienfa")
n("xiamen", "Xiamen", "GeographicPlace", "")
e("hung_kunfu", "originatedFrom", "xiamen")

n("investiture_gods", "Investiture of the Gods", "LiteraryWork", "")
n("three_kingdoms_novel", "Romance of the Three Kingdoms", "LiteraryWork", "")
e("copper_pillar", "depictsCharactersFrom", "investiture_gods")
e("front_wall_stone", "depictsCharactersFrom", "investiture_gods")
e("front_wall_stone", "depictsCharactersFrom", "three_kingdoms_novel")
n("quanzhou", "Quanzhou", "GeographicPlace", "")
n("guanyin_mountain", "Guanyin Mountain", "GeographicPlace", "")
e("front_wall_stone", "materialFrom", "quanzhou")
e("front_wall_stone", "materialFrom", "guanyin_mountain")

# ---------------- History ----------------
EVENTS = [
    ("ev_1709", "1709 exploration permit", "1709", "Kangxi", "Chen, Lai, Zhang Exploration Company permitted to explore the Taipei Basin", "B"),
    ("ev_1738", "1738 founding", "1738", "Qianlong", "Guanyin's spirit divided from the Lungshan Temple in Jinan, Fujian; temple built", "B"),
    ("ev_1815", "1815 refurbishment", "1815", "Jiaqing", "Refurbished after a major earthquake", "B"),
    ("ev_1867", "1867 refurbishment", "1867", "Tongzhi", "Refurbished after rainstorm damage", "B"),
    ("ev_1919", "1919 rebuild", "1919", "Taisho", "Rebuilt after termite damage [B]; Wikipedia dates the rebuild 1919 to 1924 [W1]", "B|W1"),
    ("ev_1945", "1945 wartime destruction", "1945", "", "Main hall totally ruined in World War II [B]; Wikipedia: Taihoku Air Raid, 31 May 1945 [W1]", "B|W1"),
    ("ev_2018", "2018 National Historic Monument designation", "2018", "", "Upgraded to National Historic Monument", "B"),
    ("ev_2020", "2020 incense ban", "2020", "", "Incense burning banned from 13 March 2020", "N4"),
]
for id_, label, yr, reign, desc, src in EVENTS:
    n(id_, label, "HistoricalEvent", desc, src=src)
    lit(id_, "year", yr, "gYear", src)
    if reign:
        lit(id_, "reignPeriod", reign, "string", src)
    e(id_, "affected", "lungshan_temple", src)
e("ev_1945", "affected", "yuantong_hall")
e("guanyin_statue", "survived", "ev_1945")
e("ev_1919", "ledBy", "monk_fuzhi")
lit("ev_1919", "donationAmount", "7000", "decimal")
n("chen_lai_zhang", "Chen, Lai, Zhang Exploration Company", "Organization", "Formed by people from three counties in Quanzhou (Jinan, Nanan, Huian) and from Tongan")
e("ev_1709", "participant", "chen_lai_zhang")
e("chen_lai_zhang", "originatedFrom", "quanzhou")
n("lungshan_jinan", "Lungshan Temple, Jinan, Fujian", "Temple", "Ancestral temple of Guanyin's divided spirit")
e("lungshan_temple", "spiritDividedFrom", "lungshan_jinan")

# ---------------- Festivals ----------------
n("fest_lantern", "Lantern Exhibition", "Festival", "Held during the Lunar New Year")
n("fest_buddha", "Buddha's birthday", "Festival", "4th lunar month")
lit("fest_buddha", "lunarMonth", "4", "integer")
n("fest_yulan", "Zhongyuan Yulan Festival", "Festival", "Listed as intangible cultural heritage in 2013")
lit("fest_yulan", "heritageStatus", "Intangible cultural heritage (listed 2013)", "string")
for f in ["fest_lantern", "fest_buddha", "fest_yulan"]:
    e("lungshan_temple", "hosts", f)

# ---------------- Conflicting claims (kept, not resolved) ----------------
CLAIMS = [
    ("claim_hours_B", "lungshan_temple", "openingHours", "06:00-22:00", "B"),
    ("claim_hours_T2", "lungshan_temple", "openingHours", "06:00-21:30", "T2"),
    ("claim_incense_B", "lungshan_temple", "incense", "Brochure map shows a Guanyin Incense Burner and an Incense Vendor", "B"),
    ("claim_incense_N4", "lungshan_temple", "incense", "Incense burning banned from 2020-03-13", "N4"),
    ("claim_bell_B", "lungshan_temple", "bellDrumTiming", "Drum struck at dawn, bell at dusk", "B"),
    ("claim_bell_T1", "lungshan_temple", "bellDrumTiming", "Bell greets the morning, drum announces dusk (general temple guide)", "T1"),
]

# ---------------- iStaging tour scenes (18 panoramas, named by the team) ----------------
SOURCES["TOUR"] = ("Team iStaging LiveTour: panorama names and locations (2026-12-09)", "")
SOURCES["MAP2"] = ("Temple visitor map (isometric drawing supplied by the team)", "")
# (scene id, team's panorama name, spaces it shows, note, how sure)
# Left/right follow the team's visitor map: left = Drum Tower / Tiger Gate side (west),
# right = Bell Tower / Dragon Gate side (east), as seen from the street.
SCENES = [
    ("outside-temple", "Outside the temple", ["lungshan_temple"], "Street-side view of the temple; the brochure has no facts about the street itself", "named by team"),
    ("main-gate-front-yard", "Main Gate front yard", ["sanchuan_hall", "front_hall"], "In front of the Sanchuan Hall: copper and bronze dragon pillars, carved front wall", "confirmed by team map"),
    ("tiger-gate-exit", "Tiger Gate Exit", ["humen"], "Exit (Humen Hall)", "confirmed by brochure and team map"),
    ("dragon-gate-entrance", "Dragon Gate entrance", ["longmen"], "Entrance (Longmen Hall)", "confirmed by brochure and team map"),
    ("offerings-entrance", "Entrance (place where to buy offerings)", ["incense_vendor", "longmen"], "Brochure map puts the Incense Vendor beside Longmen", "matched to brochure map"),
    ("mid-right", "Mid-Right of temple", ["courtyard", "bell_tower"], "Courtyard on the Bell Tower side (green mark on the team map)", "confirmed by team map"),
    ("mid-central-praying-area", "Mid-Central Praying area", ["courtyard", "yuantong_hall"], "Courtyard facing the main hall, where the brochure map draws the Guanyin Incense Burner", "confirmed by team"),
    ("wenchang-huatuo-hall", "Wenchang Dijun - Huatuo Hall", ["wenchang_hall", "huatuo_hall"], "Deities 7 to 10 and 25", "named by team"),
    ("tianshang-shengmu-hall-1", "Tianshang Shengmu Hall 1", ["tianshang_hall"], "Deities 11 to 20 with Qianliyan and Shunfenger; which deities each of the 3 views shows is not recorded", "named by team"),
    ("tianshang-shengmu-hall-2", "Tianshang Shengmu Hall 2", ["tianshang_hall"], "Deities 11 to 20 with Qianliyan and Shunfenger; which deities each of the 3 views shows is not recorded", "named by team"),
    ("tianshang-shengmu-hall-3", "Tianshang Shengmu Hall 3", ["tianshang_hall"], "Deities 11 to 20 with Qianliyan and Shunfenger; which deities each of the 3 views shows is not recorded", "named by team"),
    ("guansheng-yuelao-hall", "Guan sheng dijun - Yue lao hall", ["guansheng_hall", "yuelao_hall"], "Deities 21 to 24", "named by team"),
    ("left-middle-hallway", "Left- Middle hall way", ["west_wing"], "Assumed: the corridor on the Drum Tower (west) side between the front and rear halls", "assumption"),
    ("mid-left", "Mid-left", ["courtyard", "drum_tower"], "Courtyard on the Drum Tower side (red mark on the team map)", "confirmed by team map"),
    ("souvenir-shop", "Souvenir shop", ["souvenir_shop", "humen"], "Souvenir shop just before the Tiger Gate exit", "location from team"),
    ("side-gate-1", "side gate 1", ["side_gate", "yuelao_hall"], "Side gate on the Yue Lao Hall side, toward the restroom", "location from team"),
    ("side-gate-2", "side gate 2", ["side_gate", "yuelao_hall"], "Side gate on the Yue Lao Hall side, toward the restroom", "location from team"),
    ("side-gate-3", "side gate 3", ["side_gate", "yuelao_hall"], "Side gate on the Yue Lao Hall side, toward the restroom", "location from team"),
]
# Spaces known only from the team's tour and visitor map (not in the brochure)
n("souvenir_shop", "Souvenir shop", "Facility", "Just before the Tiger Gate exit", src="TOUR")
e("souvenir_shop", "partOf", "front_hall", "TOUR")
e("souvenir_shop", "adjacentTo", "humen", "TOUR")
n("side_gate", "Side gate (Yue Lao side)", "Gate", "Side gate on the Yue Lao Hall side of the temple, leading toward the restroom", src="TOUR")
e("side_gate", "partOf", "lungshan_temple", "TOUR")
e("side_gate", "adjacentTo", "yuelao_hall", "TOUR")
n("restroom", "Restroom (B1)", "Facility", "Marked B1 on the visitor map, on the Tiger Gate / Yue Lao side", src="MAP2")
e("side_gate", "leadsTo", "restroom", "TOUR")
