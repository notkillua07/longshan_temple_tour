"""Configuration, read from environment variables (loaded from `.env` if present)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

# transformers 5 swaps in "hub kernels" (e.g. Liger) on CUDA; they need triton, which doesn't run on
# Windows, and they aren't needed for a 1.5-3B model. Off unless the environment turns them on.
os.environ.setdefault("USE_HUB_KERNELS", "NO")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    kg_dir: Path
    agent_model: str
    load_4bit: bool
    embed_model: str | None
    hf_token: str | None
    livetour_url: str
    web_origin: str
    offtopic_threshold: float
    offtopic_embed_threshold: float
    api_url: str
    preload_model: bool = True
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.6-flash"
    answer_llm: str = "local"  # default backend for /ask: local | gemini
    gemini_max_wait: float = 0.0  # seconds to wait out Gemini rate limits before giving up

    # Paths inside KG_DIR
    @property
    def ontology_ttl(self) -> Path:
        return self.kg_dir / "ontology" / "longshan_ontology.ttl"

    @property
    def full_ttl(self) -> Path:
        return self.kg_dir / "kg" / "longshan_full.ttl"

    @property
    def nodes_csv(self) -> Path:
        return self.kg_dir / "kg" / "neo4j_nodes.csv"

    @property
    def edges_csv(self) -> Path:
        return self.kg_dir / "kg" / "neo4j_edges.csv"

    @property
    def graphml(self) -> Path:
        return self.kg_dir / "kg" / "longshan_kg.graphml"

    @property
    def knowledge_md(self) -> Path:
        return self.kg_dir / "data" / "longshan_knowledge.md"

    @property
    def eval_questions_csv(self) -> Path:
        return self.kg_dir / "data" / "eval_questions.csv"

    @property
    def scenes_json(self) -> Path:
        return self.kg_dir / "tour" / "scenes.json"

    @property
    def multihop_queries_json(self) -> Path:
        return self.kg_dir / "reports" / "multihop_queries.json"


def load_settings() -> Settings:
    kg_dir = Path(os.getenv("KG_DIR") or "longshan_ontology_kg")
    if not kg_dir.is_absolute():
        kg_dir = PROJECT_ROOT / kg_dir
    return Settings(
        kg_dir=kg_dir,
        agent_model=os.getenv("AGENT_MODEL") or "Qwen/Qwen2.5-3B-Instruct",
        load_4bit=_bool(os.getenv("AGENT_LOAD_4BIT")),
        embed_model=os.getenv("EMBED_MODEL") or None,
        hf_token=os.getenv("HF_TOKEN") or None,
        livetour_url=os.getenv("LIVETOUR_URL") or "",
        web_origin=os.getenv("WEB_ORIGIN") or "http://localhost:5500,http://127.0.0.1:5500",
        offtopic_threshold=float(os.getenv("OFFTOPIC_THRESHOLD") or 0.6),
        offtopic_embed_threshold=float(os.getenv("OFFTOPIC_EMBED_THRESHOLD") or 0.35),
        api_url=os.getenv("API_URL") or "http://localhost:8000",
        preload_model=_bool(os.getenv("AGENT_PRELOAD"), default=True),
        gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
        gemini_model=os.getenv("GEMINI_MODEL") or "gemini-3.6-flash",
        answer_llm=(os.getenv("ANSWER_LLM") or "local").strip().lower(),
        gemini_max_wait=float(os.getenv("GEMINI_MAX_WAIT") or 0),
    )


settings = load_settings()

CACHE_DIR = PROJECT_ROOT / "cache"

# Generation and retrieval knobs (not secrets, so plain constants)
MAX_NEW_TOKENS = 320
RAG_TOP_K = 4
GRAPH_MAX_TRIPLES = 60
FUZZY_THRESHOLD = 82  # same as the KG pipeline's entity resolution

# Everyday words -> KG blessing domains (brief 1.4). The KG has no "exam" concept, so this map
# bridges visitor language to lst:BlessingDomain nodes. Keys are matched against question words
# (a trailing plural "s" is ignored).
DOMAIN_KEYWORDS: dict[str, list[str]] = {
    # learning
    "exam": ["dom_learning"],
    "test": ["dom_learning"],
    "study": ["dom_learning"],
    "studie": ["dom_learning"],
    "studying": ["dom_learning"],
    "school": ["dom_learning"],
    "student": ["dom_learning"],
    "learning": ["dom_learning"],
    "university": ["dom_learning"],
    "college": ["dom_learning"],
    # marriage
    "wedding": ["dom_marriage"],
    "partner": ["dom_marriage"],
    "love": ["dom_marriage"],
    "marriage": ["dom_marriage"],
    "marry": ["dom_marriage"],
    "boyfriend": ["dom_marriage"],
    "girlfriend": ["dom_marriage"],
    "soulmate": ["dom_marriage"],
    # childbirth
    "pregnant": ["dom_childbirth"],
    "pregnancy": ["dom_childbirth"],
    "baby": ["dom_childbirth"],
    "babie": ["dom_childbirth"],
    "childbirth": ["dom_childbirth"],
    # medicine and health
    "sick": ["dom_medicine", "dom_health"],
    "illness": ["dom_medicine", "dom_health"],
    "doctor": ["dom_medicine", "dom_health"],
    "medicine": ["dom_medicine", "dom_health"],
    "health": ["dom_medicine", "dom_health"],
    "healthy": ["dom_medicine", "dom_health"],
    # career and promotion
    "job": ["dom_career_and_promotion"],
    "promotion": ["dom_career_and_promotion"],
    "career": ["dom_career_and_promotion"],
    # business
    "business": ["dom_business"],
}

# Phrases that make a question a recommendation request even without a domain word.
RECOMMEND_PHRASES = ("where should i pray", "where to pray", "where can i pray", "which hall should", "who should i pray")
