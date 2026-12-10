"""Matching the LiveTour panoramas to the tour scenes by name."""

import json
import re

from agent.config import PROJECT_ROOT
from agent.kg import get_kg, load_scenes
from agent.tour_map import match_panoramas

SCENES = load_scenes()
# The names the team gave the panoramas in iStaging (typo included), in the order the tour lists them
NAMES = [
    "Main Gate (Front Yard)", "Entrance (Place to Buy Offerings)", "Mid-Right", "Mid-Left", "Mid-Central Praying Area",
    "Wenchang Dijun - Huatuo Hall", "Tianshang Shengmu Hall 2", "Tianshang Shengmu Hall 1", "Tianshang Shengmu Hall 3",
    "Souvenir Shop", "SIide Gate 2", "Side Gate", "Side Gate 3", "Outside", "Tiger Gate (Exit)", "Dragon Gate (Entrance)",
    "Guan Sheng Dijun - Yue Lao Hall", "Left-Middle Hallway",
]


def test_every_panorama_finds_its_scene():
    got = match_panoramas(SCENES, [{"objectId": n, "category": n} for n in NAMES])
    assert len(got) == 18
    assert got["outside-temple"]["id"] == "Outside"
    assert got["offerings-entrance"]["id"] == "Entrance (Place to Buy Offerings)"
    assert got["dragon-gate-entrance"]["id"] == "Dragon Gate (Entrance)"
    assert got["mid-right"]["id"] == "Mid-Right" and got["mid-left"]["id"] == "Mid-Left"
    assert [got[f"side-gate-{i}"]["id"] for i in (1, 2, 3)] == ["Side Gate", "SIide Gate 2", "Side Gate 3"]
    assert [got[f"tianshang-shengmu-hall-{i}"]["id"][-1] for i in (1, 2, 3)] == ["1", "2", "3"]


def test_unknown_panoramas_stay_unmatched():
    got = match_panoramas(SCENES, [{"objectId": "x", "category": "Parking garage"}, {"objectId": "y", "category": ""}])
    assert got == {}


def test_the_committed_map_fits_the_scenes():
    data = json.loads((PROJECT_ROOT / "web" / "tour_map.json").read_text(encoding="utf-8"))
    assert set(data["panoramas"]) == set(get_kg().scene_by_id)
    ids = [p["id"] for p in data["panoramas"].values()]
    assert len(set(ids)) == 18 and all(re.fullmatch(r"[0-9a-f-]{36}", i) for i in [data["tour"], *ids])
