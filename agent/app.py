"""HTTP API for the tour page.

    uv run uvicorn agent.app:app --port 8000

POST /ask, GET /health, GET /config, GET /scenes. The model loads in a background thread at start-up;
if it fails the server keeps running: /health reports the error, /ask answers with a clear 503
message, and routes that need no LLM (claims, refusal, clarify) still work.
"""

from __future__ import annotations

import json
import logging
import threading
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from agent.config import settings
from agent.kg import REVERSED_PHRASES, get_kg, relation_phrase
from agent.knowledge import get_kb
from agent.gemini import gemini_available
from agent.llm import llm_status
from agent.router import Router
from agent.types import EngineUnavailable

log = logging.getLogger("agent.app")


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    scene: str | None = None
    mode: Literal["auto", "cag", "rag", "graphrag"] = "auto"
    session_id: str | None = None
    llm: Literal["local", "gemini"] | None = None  # extension: answer with the optional Gemini backend


class AskResponse(BaseModel):
    answer: str
    engine: Literal["cag", "rag", "graphrag", "claims", "refusal", "clarify"]
    hops: list[str]
    scenes: list[str]
    sources: list[str]
    refused: bool
    clarify: bool
    latency_ms: int
    llm: Literal["local", "gemini", "none"] = "local"


state: dict = {"router": None, "warmup": "not started", "cag_tokens": None, "gemini_cache": None}


def _warm_up(local: bool, gemini: bool) -> None:
    """Prepare the CAG caches so the first question is fast: the local KV cache (loads the model)
    and/or the Gemini context cache."""
    state["warmup"] = "loading"
    errors = []
    from agent.engines import get_engine

    if gemini:
        try:
            eng = get_engine("cag", "gemini")
            state["gemini_cache"] = eng.cache.mode + (f" ({eng.cache.reason})" if eng.cache.reason else "")
        except Exception as exc:
            errors.append(f"gemini: {type(exc).__name__}: {exc}")
    if local:
        try:
            state["cag_tokens"] = get_engine("cag", "local").knowledge_len
        except Exception as exc:  # the server stays up; /health shows the error
            errors.append(f"local: {type(exc).__name__}: {exc}")
            log.exception("Local warm-up failed")
    state["warmup"] = "ready" if not errors else "failed: " + "; ".join(errors)


@asynccontextmanager
async def lifespan(app: FastAPI):
    state["router"] = Router()
    gemini = settings.answer_llm == "gemini" and gemini_available()
    if settings.preload_model or gemini:
        threading.Thread(target=_warm_up, args=(settings.preload_model, gemini), name="warm-up", daemon=True).start()
    yield


app = FastAPI(title="Longshan Temple Tour Agent", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.web_origin.split(",") if o.strip()],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


def router() -> Router:
    if state["router"] is None:
        state["router"] = Router()
    return state["router"]


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest) -> AskResponse:
    try:
        result = router().ask(req.question, req.scene, req.mode, req.session_id, req.llm)
    except EngineUnavailable as exc:
        raise HTTPException(status_code=503, detail=f"{exc} Questions about opening hours, incense and the bell and drum still work.")
    return AskResponse(**result.to_dict())


@app.get("/health")
def health() -> dict:
    llm = llm_status()
    return {
        "status": "ok" if llm["error"] is None and not str(state["warmup"]).startswith("failed") else "degraded",
        "model": llm["model"],
        "device": llm["device"],
        "dtype": llm["dtype"],
        "model_loaded": llm["loaded"],
        "model_memory_gb": llm["memory_gb"],
        "model_error": llm["error"],
        "warmup": state["warmup"],
        "knowledge_tokens": state["cag_tokens"],
        "kg_triples": get_kg().full_triple_count,
        "kg_resource_triples": len(get_kg().graph),
        "kb_chunks": len(get_kb().chunks),
        "answer_llm_default": settings.answer_llm,
        "gemini_available": gemini_available(),
        "gemini_model": settings.gemini_model if gemini_available() else None,
        "gemini_cache": state["gemini_cache"],
    }


@app.get("/config")
def config() -> dict:
    return {
        "livetour_url": settings.livetour_url,
        "default_llm": settings.answer_llm,
        "models": {"local": settings.agent_model, "gemini": settings.gemini_model if gemini_available() else None},
    }


@app.get("/labels")
def labels() -> dict:
    """Readable names for the ids and relations in `hops`, so the page can show paths in words.

    `reversed` words a relation from its other end, so that `hall <-enshrinedIn- deity` can be read
    from left to right: "hall houses deity".
    """
    kg = get_kg()
    relations = sorted({e.rel for e in kg.edges})
    return {
        "nodes": kg.labels,
        "relations": {r: relation_phrase(r) for r in relations},
        "reversed": {r: REVERSED_PHRASES[r] for r in relations if r in REVERSED_PHRASES},
    }


@app.get("/scenes")
def scenes() -> list[dict]:
    """KG_DIR/tour/scenes.json, as it is (one source of truth for the page and the backend)."""
    with open(settings.scenes_json, encoding="utf-8") as f:
        return json.load(f)
