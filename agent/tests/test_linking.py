"""Entity linking: names and aliases link to the right KG node, other temples don't link."""

import pytest

from agent.kg import get_kg


@pytest.mark.parametrize(
    "text, node",
    [
        ("Who is Mazu?", "mazu"),
        ("Tell me about Tianshang Shengmu", "mazu"),
        ("Where is Yue Lao?", "yuelao"),
        ("Tell me about Tudigong", "fude"),
        ("Who is Guanyin?", "guanyin"),  # short form without the title
        ("Who is Kuan Yin?", "guanyin"),  # fuzzy spelling
        ("Where can I find Guan Yu?", "guan_yu"),  # only in the node id
        ("Who is Manjusri?", "manjusri"),  # the KG label has accents
        ("Where is the main hall?", "yuantong_hall"),
        ("When was the temple founded?", "lungshan_temple"),
        ("Is Longshan Temple open on Sunday?", "lungshan_temple"),
        ("How old is Bangka Lungshan Temple?", "lungshan_temple"),
        ("Was it named after the Lungshan Temple in Jinan?", "lungshan_jinan"),
    ],
)
def test_links(text, node):
    assert get_kg().link(text).ids == [node]


@pytest.mark.parametrize(
    "text",
    [
        "Tell me about Lugang Longshan Temple",
        "When was Lugang's Longshan Temple built?",
        "Longshan Temple in Tainan history",
        "What is Fengshan Lungshan Temple famous for?",
    ],
)
def test_other_longshan_temples_do_not_link(text):
    link = get_kg().link(text)
    assert link.ids == []
    assert link.other_temple


def test_everyday_words_reach_blessing_domains():
    kg = get_kg()
    assert kg.link("I have exams next week").domains == ["dom_learning"]
    assert kg.link("My wedding is soon").domains == ["dom_marriage"]
    assert kg.link("I am sick").domains == ["dom_medicine", "dom_health"]


def test_weather_is_not_linked_although_the_kg_has_a_weather_domain():
    kg = get_kg()
    assert "dom_weather" in kg.domain_ids
    assert not kg.link("What is the weather tomorrow?").linked
