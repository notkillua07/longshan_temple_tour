"""Tour scenes: one source of truth (KG_DIR/tour/scenes.json), every id resolves to KG spaces."""

import json

import pytest

from agent.config import settings
from agent.engines.base import ordered_scene_figures, scene_context
from agent.kg import get_kg, load_scenes

SCENES = load_scenes()


def test_there_are_18_scenes():
    assert len({s["id"] for s in SCENES}) == 18


@pytest.mark.parametrize("scene_id", [s["id"] for s in SCENES])
def test_scene_resolves_to_kg_spaces(scene_id):
    kg = get_kg()
    spaces = kg.scene_spaces(scene_id)
    assert spaces and all(s in kg.labels for s in spaces)
    assert kg.label(spaces[0]) in scene_context(kg, scene_id)


def test_one_scene_can_show_two_halls():
    assert get_kg().scene_spaces("guansheng-yuelao-hall") == ["guansheng_hall", "yuelao_hall"]


def test_unknown_scene_is_ignored():
    assert get_kg().scene_spaces("no-such-scene") == [] and scene_context(get_kg(), "no-such-scene") == ""


def test_namesake_first_and_no_claim_about_views():
    kg = get_kg()
    for n in (1, 2, 3):
        scene = f"tianshang-shengmu-hall-{n}"
        assert ordered_scene_figures(kg, kg.scene_spaces(scene))[0] == "mazu"
        assert "not recorded" in scene_context(kg, scene)


@pytest.mark.parametrize("scene_id", ["souvenir-shop", "side-gate-1", "side-gate-2", "side-gate-3"])
def test_places_known_only_from_the_team_say_so(scene_id):
    context = scene_context(get_kg(), scene_id)
    assert "only records its location" in context


def test_api_serves_the_file_as_it_is():
    from fastapi.testclient import TestClient

    from agent.app import app

    with TestClient(app) as client:
        assert client.get("/scenes").json() == json.loads(settings.scenes_json.read_text(encoding="utf-8"))
