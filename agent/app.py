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
from agent.kg import get_kg
from agent.knowledge import get_kb
from agent.llm import llm_status
from agent.router import Router
from agent.types import EngineUnavailable

log = logging.getLogger("agent.app")


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    scene: str | None = None
    mode: Literal["auto", "cag", "rag", "graphrag"] = "auto"
    session_id: str | None = None


class AskResponse(BaseModel):
    answer: str
    engine: Literal["cag", "rag", "graphrag", "claims", "refusal", "clarify"]
    hops: list[str]
    scenes: list[str]
    sources: list[str]
    refused: bool
    clarify: bool
    latency_ms: int


state: dict = {"router": None, "warmup": "not started", "cag_tokens": None}


def _warm_up() -> None:
    """Load the model and build/load the CAG cache, so the first question is fast."""
    state["warmup"] = "loading"
    try:
        from agent.engines import get_engine

        cag = get_engine("cag")
        state["cag_tokens"] = cag.knowledge_len
        state["warmup"] = "ready"
    except Exception as exc:  # the server stays up; /health shows the error
        state["warmup"] = f"failed: {type(exc).__name__}: {exc}"
        log.exception("Warm-up failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    state["router"] = Router()
    if settings.preload_model:
        threading.Thread(target=_warm_up, name="warm-up", daemon=True).start()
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
        result = router().ask(req.question, req.scene, req.mode, req.session_id)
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
    }


@app.get("/config")
def config() -> dict:
    return {"livetour_url": settings.livetour_url}


@app.get("/scenes")
def scenes() -> list[dict]:
    """KG_DIR/tour/scenes.json, as it is (one source of truth for the page and the backend)."""
    with open(settings.scenes_json, encoding="utf-8") as f:
        return json.load(f)
