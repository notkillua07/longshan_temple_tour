"""HTTP API: schema, errors, and staying up without a model (brief 2.5)."""

import pytest
from fastapi.testclient import TestClient

import agent.app as api
from agent.types import EngineUnavailable

RESPONSE_TYPES = {
    "answer": str, "engine": str, "hops": list, "scenes": list, "sources": list,
    "refused": bool, "clarify": bool, "latency_ms": int, "llm": str,
}


@pytest.fixture
def client(router, monkeypatch):
    with TestClient(api.app) as c:
        monkeypatch.setitem(api.state, "router", router)
        yield c


@pytest.mark.parametrize(
    "body, engine",
    [
        ({"question": "When was the temple founded?"}, "cag"),
        ({"question": "When was the temple founded?", "mode": "rag"}, "rag"),
        ({"question": "I have exams next week, where should I pray?"}, "graphrag"),
        ({"question": "What are the opening hours?"}, "claims"),
        ({"question": "What is the weather tomorrow?"}, "refusal"),
        ({"question": "What about the other one?", "session_id": "x", "scene": None}, "clarify"),
    ],
)
def test_ask_schema(client, body, engine):
    res = client.post("/ask", json=body)
    assert res.status_code == 200
    data = res.json()
    assert {k: type(v) for k, v in data.items()} == RESPONSE_TYPES
    assert data["engine"] == engine
    assert data["refused"] == (engine == "refusal") and data["clarify"] == (engine == "clarify")


@pytest.mark.parametrize("body", [{}, {"question": ""}, {"question": "hi", "mode": "magic"}, {"question": "hi", "llm": "other"}])
def test_bad_requests_are_rejected(client, body):
    assert client.post("/ask", json=body).status_code == 422


def test_without_a_model_the_server_stays_useful(client, engines, monkeypatch):
    def broken(*a, **k):
        raise EngineUnavailable("The language model X is not available (OSError: no memory).")

    monkeypatch.setattr(engines["cag"], "answer", broken)
    res = client.post("/ask", json={"question": "When was the temple founded?"})
    assert res.status_code == 503 and "not available" in res.json()["detail"]
    assert client.post("/ask", json={"question": "What are the opening hours?"}).json()["engine"] == "claims"

    monkeypatch.setattr("agent.llm._llm_error", "OSError: no memory")
    health = client.get("/health").json()
    assert health["status"] == "degraded" and health["model_error"] == "OSError: no memory"


def test_gemini_without_a_key_is_a_clear_error():
    with TestClient(api.app) as c:  # the real router: the fake engines never reach Gemini
        res = c.post("/ask", json={"question": "Who is Mazu?", "llm": "gemini"})
    assert res.status_code == 503 and "GEMINI_API_KEY" in res.json()["detail"]


def test_health_and_config(client):
    health = client.get("/health").json()
    assert {"model", "device", "knowledge_tokens", "kg_triples"} <= health.keys()
    assert health["status"] == "ok" and health["kg_triples"] == 1423


def test_config_names_the_models_in_use(client, monkeypatch):
    assert client.get("/config").json() == {
        "livetour_url": "https://livetour.istaging.com/test-tour",
        "default_llm": "local",
        "models": {"local": "Qwen/Qwen2.5-3B-Instruct", "gemini": None},  # no key, so not offered
    }
    monkeypatch.setattr(api, "gemini_available", lambda: True)
    assert client.get("/config").json()["models"]["gemini"] == "gemini-3.6-flash"


def test_labels_cover_everything_a_hop_can_contain(client):
    """The page shows KG paths in words: every node id and relation needs a readable name."""
    from agent.kg import get_kg

    labels = client.get("/labels").json()
    kg = get_kg()
    assert {n for e in kg.edges for n in (e.s, e.o)} <= labels["nodes"].keys()
    relations = {e.rel for e in kg.edges}
    assert relations <= labels["relations"].keys()
    assert relations <= labels["reversed"].keys()  # for steps read against the arrow: a <-rel- b
    assert labels["reversed"]["enshrinedIn"] == "houses"
    assert labels["nodes"]["wenchang_hall"] == "Wenchang Dijun Hall"
    assert labels["relations"]["enshrinedIn"] == "is enshrined in"


@pytest.mark.parametrize("origin, allowed", [("http://localhost:5500", True), ("http://127.0.0.1:5500", True), ("http://evil.example", False)])
def test_cors(client, origin, allowed):
    res = client.get("/config", headers={"Origin": origin})
    assert (res.headers.get("access-control-allow-origin") == origin) is allowed
