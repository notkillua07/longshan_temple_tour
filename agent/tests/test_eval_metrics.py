"""Unit tests for the evaluation metrics (no model needed)."""

import csv
import json

import pytest

from agent.config import PROJECT_ROOT, settings
from agent.kg import get_kg
from eval import metrics as m

FACTS = json.loads((PROJECT_ROOT / "eval" / "key_facts.json").read_text(encoding="utf-8"))
QUESTIONS = list(csv.DictReader(open(settings.eval_questions_csv, encoding="utf-8")))


def test_body_strips_only_the_final_sources_line():
    assert m.body("Open 06:00 per [B].\n\nSources: [B], [T2]") == "Open 06:00 per [B]."


def test_entity_hit_counts_shared_entities():
    kg = get_kg()
    gold = "Shier Pozhe attend Zhusheng Niang Niang in the Tianshang Shengmu Hall."
    assert m.entity_hit(kg, gold, gold) == 1.0
    assert m.entity_hit(kg, gold, "They are in the Tianshang Shengmu Hall.") == pytest.approx(1 / 3)
    assert m.entity_hit(kg, "It stayed intact.", "anything") is None


def test_hops_correct_needs_every_relation():
    path = "dom_learning <-blessesFor- wenchang -enshrinedIn-> wenchang_hall; ma_ye -mountOf-> wenchang"
    assert m.relations_in(path) == {"blessesFor", "enshrinedIn", "mountOf"}
    assert m.hops_correct(path, ["dom_learning <-blessesFor- wenchang -enshrinedIn-> wenchang_hall", "ma_ye -mountOf-> wenchang"])
    assert m.hops_correct(path, ["wenchang -enshrinedIn-> wenchang_hall"]) is False
    assert m.hops_correct("n/a", []) is None


@pytest.mark.parametrize("row", QUESTIONS, ids=lambda r: r["id"])
def test_gold_answer_gives_every_asked_fact(row):
    """The patterns must accept the gold answer itself, else they would fail correct answers."""
    given = m.facts_given(FACTS[row["id"]], row["gold_answer"])
    assert all(given.values()), given


def test_hall_name_alone_does_not_count_as_the_deity():
    given = m.facts_given(FACTS["Q3"], "It is in the Guan Sheng Di Jun Hall.")
    assert given == {"Guan Sheng Di Jun (Guan Yu)": False, "Guan Sheng Di Jun Hall": True}
