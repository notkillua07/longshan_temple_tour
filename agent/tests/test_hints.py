"""The clickable example questions (web/hints.json): every one must lead to a real answer."""

import json

import pytest

from agent.config import PROJECT_ROOT
from agent.kg import load_scenes

HINTS = json.loads((PROJECT_ROOT / "web" / "hints.json").read_text(encoding="utf-8"))
SCENES = [s["id"] for s in load_scenes()]


def test_scene_ids_exist():
    assert set(HINTS["scenes"]) <= set(SCENES)


@pytest.mark.parametrize("scene", SCENES)
def test_hints_for_each_scene(router, scene):
    """As shown on the page: the scene's own hints, then the general ones."""
    hints = HINTS["scenes"].get(scene, []) + HINTS["general"]
    assert len(hints) == len(set(hints)), "the same hint twice"
    for question in hints:
        assert len(question) <= 60, f"too long for one line on a phone: {question}"
        assert router.decide(question, scene=scene).route not in ("refusal", "clarify"), question
