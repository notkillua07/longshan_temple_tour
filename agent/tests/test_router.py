"""The router's rules (brief 2.4), one by one and in order, with fake engines (no model)."""

import pytest

from agent.types import Turn


def rule(router, question, **kw):
    d = router.decide(question, **kw)
    return d.rule, d.route


# ------------------------------------------------------------------ each rule
@pytest.mark.parametrize("mode", ["cag", "rag", "graphrag"])
def test_rule_1_forced_mode(router, mode):
    assert rule(router, "When was the temple founded?", mode=mode) == (1, mode)


@pytest.mark.parametrize(
    "question",
    [
        "What is the weather tomorrow?",
        "Write me a python function to sort a list",
        "Tell me a joke",
        "When was Lugang Longshan Temple founded?",
    ],
)
def test_rule_2_off_topic_is_refused(router, question):
    assert rule(router, question) == (2, "refusal")


@pytest.mark.parametrize("question", ["What about the other one?", "Who is she?", "Who is this goddess?"])
def test_rule_3_unresolved_reference_asks_back(router, question):
    assert rule(router, question) == (3, "clarify")


@pytest.mark.parametrize(
    "question, prop",
    [
        ("What are the opening hours?", "openingHours"),
        ("When does the temple close?", "openingHours"),
        ("Can I burn incense here?", "incense"),
        ("When do they strike the bell and the drum?", "bellDrumTiming"),
    ],
)
def test_rule_4_conflicting_sources(router, question, prop):
    d = router.decide(question)
    assert (d.rule, d.route, d.note) == (4, "claims", prop)


@pytest.mark.parametrize("question", ["I have exams next week, where should I pray?", "Where should I pray?", "I want to find a partner"])
def test_rule_5_recommendation(router, question):
    assert rule(router, question) == (5, "graphrag")


@pytest.mark.parametrize(
    "question",
    [
        "How are Mazu and Qianliyan connected?",  # two entities
        "Who are the servants of Mazu?",  # one entity + a relation word
        "Which hall is Guanyin in?",
    ],
)
def test_rule_6_multi_hop(router, question):
    assert rule(router, question) == (6, "graphrag")


@pytest.mark.parametrize("question", ["When was the temple founded?", "Where is Yue Lao?", "What does the Bell Tower look like?", "How should I worship?"])
def test_rule_7_everything_else(router, question):
    assert rule(router, question) == (7, "cag")


# ------------------------------------------------------------------ the order
@pytest.mark.parametrize(
    "question, kw, winner, loser",
    [
        ("What is the weather tomorrow?", {"mode": "rag"}, 1, 2),
        ("What are the opening hours?", {"mode": "cag"}, 1, 4),
        ("What time does that one close at night, the other one?", {}, 3, 4),
        ("When is the temple open for exam prayers?", {}, 4, 5),
        ("Which hall should I visit for my exams, and who attends there?", {}, 5, 6),
        ("Do both Mazu and Yue Lao help with marriage?", {}, 5, 6),
    ],
)
def test_earlier_rule_wins(router, question, kw, winner, loser):
    assert router.decide(question, **kw).rule == winner


# ------------------------------------------------------------------ off-topic threshold
def test_off_topic_threshold_decides(engines):
    from agent.config import settings
    from agent.router import Router

    assert settings.offtopic_threshold == 0.6
    question = "What is the weather tomorrow?"  # nothing links, half of its words are in the KB
    assert Router(engines=engines, threshold=0.6).decide(question).route == "refusal"
    assert Router(engines=engines, threshold=0.4).decide(question).route != "refusal"


def test_refusal_explains_the_scope(router, engines):
    r = router.ask("When was Lugang Longshan Temple founded?")
    assert (r.engine, r.refused, r.clarify, r.sources, r.llm) == ("refusal", True, False, [], "none")
    assert "only answer questions about Bangka Lungshan Temple" in r.answer
    assert "Lugang Longshan Temple is a different temple" in r.answer
    assert not any(e.questions for e in engines.values())


# ------------------------------------------------------------------ claims, without a model
@pytest.mark.parametrize(
    "question, values, tags",
    [
        ("What are the opening hours?", ["06:00-22:00", "06:00-21:30"], ["B", "T2"]),
        ("Can I burn incense here?", ["Incense Burner", "banned from 2020-03-13"], ["B", "N4"]),
        ("When do they strike the bell and the drum?", ["bell at dusk", "Bell greets the morning"], ["B", "T1"]),
    ],
)
def test_claims_give_every_value_with_its_source(router, engines, question, values, tags):
    r = router.ask(question)
    assert r.engine == "claims" and r.llm == "none"
    assert all(v in r.answer for v in values)
    assert r.sources == tags
    assert r.answer.endswith("Sources: " + ", ".join(f"[{t}]" for t in tags))
    assert not any(e.questions for e in engines.values())


# ------------------------------------------------------------------ conversation
def test_clarify_then_complete(router, engines):
    first = router.ask("What about the other one?", session_id="s")
    assert first.clarify and first.engine == "clarify"
    second = router.ask("The other servant of Mazu, not Qianliyan", session_id="s")
    assert not second.clarify and second.engine == "graphrag"
    asked = engines["graphrag"].questions[0]
    assert "What about the other one?" in asked and "servant of Mazu" in asked


def test_sessions_do_not_share_a_pending_question(router, engines):
    router.ask("What about the other one?", session_id="a")
    router.ask("Where is Yue Lao?", session_id="b")
    assert engines["cag"].questions == ["Where is Yue Lao?"]


def test_history_resolves_a_reference(router):
    d = router.decide("Where is she?", history=[Turn(question="Who is Mazu?", answer="...", engine="cag")])
    assert d.route != "clarify"
    assert d.link.ids == ["mazu"]


# ------------------------------------------------------------------ location and scene
def test_where_is_yue_lao(router):
    """Brief 1.2: the hall, its side of the temple, and the scene to open."""
    r = router.ask("Where is Yue Lao?")
    assert "Yuelao Hall" in r.answer and "Tiger Gate / Drum Tower" in r.answer
    assert "Guan sheng dijun - Yue lao hall" in r.answer
    assert r.scenes[0] == "guansheng-yuelao-hall"
    assert r.answer.endswith("Sources: [B], [TOUR]")


def test_scene_question_names_the_halls_namesake(router, engines):
    """Brief 1.5: in her hall, "this goddess" is Tianshang Shengmu (Mazu)."""
    r = router.ask("Who is this goddess?", scene="tianshang-shengmu-hall-1")
    assert r.engine == "cag"
    assert "Here that means Tianshang Shengmu (Mazu, Tianhou)" in engines["cag"].questions[0]


@pytest.mark.parametrize("previous", ["What are the opening hours?", "When was the temple founded?", "How should I worship?"])
def test_history_without_a_figure_or_place_does_not_resolve(router, previous):
    """ "The other one" can't mean the opening hours or the temple itself: ask back, don't repeat."""
    history = [Turn(question=previous, answer="...", engine="cag")]
    assert router.decide("What about the other one?", history=history).route == "clarify"


def test_context_does_not_trigger_the_claims_route(router):
    history = [Turn(question="When does Mazu's hall open?", answer="...", engine="claims")]
    assert router.decide("Who is she?", history=history).route == "cag"


# ------------------------------------------------------------------ a scene is always selected on the page
MAZU_ASKED = [Turn(question="Who is Mazu?", answer="...", engine="cag")]


def test_street_view_does_not_say_who_is_meant(router):
    """The page starts at "Outside the temple": no statue to point at there, so ask back."""
    assert rule(router, "Who is this goddess?", scene="outside-temple") == (3, "clarify")


@pytest.mark.parametrize("scene", ["outside-temple", "guansheng-yuelao-hall"])
def test_she_means_whoever_was_just_asked_about(router, scene):
    assert router.decide("Where is she?", scene=scene, history=MAZU_ASKED).link.ids == ["mazu"]


def test_pointing_at_a_statue_means_the_scene(router):
    """ "This god" in Yue Lao's hall isn't Mazu, even right after a question about her."""
    d = router.decide("Who is this god?", scene="guansheng-yuelao-hall", history=MAZU_ASKED)
    assert d.note == "resolved by scene" and "previous question" not in d.question


def test_she_means_the_scene_if_nobody_was_named(router):
    history = [Turn(question="When was the temple founded?", answer="...", engine="cag")]
    assert router.decide("Who is she?", scene="tianshang-shengmu-hall-1", history=history).note == "resolved by scene"


def test_no_location_line_that_says_nothing(router):
    """The restroom's place is the restroom itself: "Restroom (B1) is here" helps nobody."""
    assert "is here" not in router.ask("Where is the restroom?", scene="side-gate-1").answer
