"""CAG: cache-augmented generation (Chan et al., "Don't Do RAG", WWW '25; github.com/hhhuang/CAG).

The whole knowledge (the KB text + the KG's asserted edges as sentences) is put in the system message
of the chat template and run through the model once to build a DynamicCache, which is saved to
cache/kv_<model>_<hash>.pt (the hash covers the model, load mode and the exact prefix text, so a
changed knowledge base never reuses an old cache). For each question only the question and the
assistant-turn tokens are appended; after generating, the cache is cropped back to the knowledge
length so questions never leak into each other.
"""

from __future__ import annotations

import hashlib
import logging
import re
import time
from pathlib import Path

import torch
from transformers import DynamicCache

from agent.config import CACHE_DIR, MAX_NEW_TOKENS
from agent.engines.base import CITE_RULE, RULES, finalize, relevant_scene, scene_context, user_message
from agent.kg import KnowledgeGraph, get_kg
from agent.knowledge import KnowledgeBase, get_kb
from agent.llm import LLM, get_llm
from agent.types import AgentResult, Turn

log = logging.getLogger("agent.cag")

PREFILL_CHUNK = 1024
CAG_SYSTEM = RULES + "\n" + CITE_RULE + "\n\nTEMPLE KNOWLEDGE:\n\n{knowledge}"


def cache_reset(cache: DynamicCache, length: int) -> None:
    """Crop the cache back to `length` tokens.

    transformers >= 5 takes a negative count of tokens to remove (a positive value raises).
    """
    extra = cache.get_seq_length() - length
    if extra > 0:
        cache.crop(-extra)


class CAGEngine:
    name = "cag"

    def __init__(self, llm: LLM | None = None, kb: KnowledgeBase | None = None, kg: KnowledgeGraph | None = None, cache_dir: Path | None = None):
        self.llm = llm or get_llm()
        self.kb = kb or get_kb()
        self.kg = kg or get_kg()
        self.cache_dir = Path(cache_dir or CACHE_DIR)
        self.knowledge = self.kb.cag_knowledge()
        self.system = CAG_SYSTEM.format(knowledge=self.knowledge)
        self.prefix_text = self.llm.chat_text([{"role": "system", "content": self.system}], add_generation_prompt=False)
        if self.knowledge.strip() not in self.prefix_text:  # Llama's template trims the message
            raise RuntimeError(
                f"The chat template of {self.llm.model_name} does not render a system message on its own, "
                "so the knowledge cannot be cached as a prefix"
            )
        self.prefix_ids = self.llm.encode(self.prefix_text)
        self.knowledge_len = int(self.prefix_ids.shape[1])
        self.cache_path = self.cache_dir / f"kv_{_safe(self.llm.model_name)}_{self._hash()}.pt"
        self.cache: DynamicCache | None = None
        self.cache_seconds = 0.0
        self.cache_from_disk = False
        self._prepare()

    # ------------------------------------------------------------------ cache
    def _hash(self) -> str:
        h = hashlib.sha256()
        mode = f"{self.llm.model_name}|{self.llm.dtype}|4bit={self.llm.load_4bit}"
        h.update(mode.encode())
        h.update(b"\n")
        h.update(self.prefix_text.encode("utf-8"))
        return h.hexdigest()[:16]

    def _prepare(self) -> None:
        t0 = time.perf_counter()
        if self.cache_path.exists():
            try:
                self.cache = self._load()
                self.cache_from_disk = True
            except Exception as exc:  # corrupt or incompatible file: rebuild it
                log.warning("Could not load %s (%s); rebuilding", self.cache_path, exc)
        if self.cache is None:
            self.cache = self._build()
            self._save()
        self.cache_seconds = time.perf_counter() - t0
        msg = (
            f"CAG knowledge: {self.knowledge_len} tokens ({len(self.knowledge)} characters); cache "
            f"{'loaded from' if self.cache_from_disk else 'built and saved to'} {self.cache_path.name} "
            f"({self.cache_bytes / 1024**2:.1f} MB) in {self.cache_seconds:.1f} s"
        )
        log.info(msg)
        print(msg, flush=True)

    def _build(self) -> DynamicCache:
        """One pass over the knowledge, fed in chunks into the same cache (chunked prefill).

        A single 9k-token forward pass needs a (heads x 9k x 9k) attention matrix, ~3.6 GB, which
        does not fit a 6 GB laptop GPU next to the weights. Each chunk attends to the cache plus
        itself, so the result is the same cache with a much smaller peak.
        """
        cache = DynamicCache(config=self.llm.model.config)
        n = self.knowledge_len
        with self.llm.lock, torch.no_grad():
            for start in range(0, n, PREFILL_CHUNK):
                ids = self.prefix_ids[:, start : start + PREFILL_CHUNK]
                # logits_to_keep=1: only the last position's logits, not (tokens x vocab) of them
                self.llm.model(
                    input_ids=ids,
                    attention_mask=torch.ones((1, start + ids.shape[1]), dtype=torch.long, device=ids.device),
                    past_key_values=cache,
                    use_cache=True,
                    logits_to_keep=1,
                )
        return cache

    def _save(self) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        layers = self.cache.layers
        torch.save(
            {
                "model": self.llm.model_name,
                "length": self.knowledge_len,
                # left on the GPU: torch.save moves them to disk one by one, so the whole cache
                # (1 GB for Llama 3B) never has to fit in normal memory as well
                "keys": [l.keys.detach() for l in layers],
                "values": [l.values.detach() for l in layers],
            },
            self.cache_path,
        )

    def _load(self) -> DynamicCache:
        data = torch.load(self.cache_path, map_location=self.llm.input_device, weights_only=True)
        if data["length"] != self.knowledge_len:
            raise ValueError("cached length does not match the knowledge length")
        return DynamicCache(ddp_cache_data=list(zip(data["keys"], data["values"])), config=self.llm.model.config)

    @property
    def cache_bytes(self) -> int:
        return self.cache_path.stat().st_size if self.cache_path.exists() else 0

    @property
    def cache_length(self) -> int:
        return self.cache.get_seq_length() if self.cache is not None else 0

    # ------------------------------------------------------------------ answer
    def generate_raw(self, question: str, scene: str | None = None, max_new_tokens: int = MAX_NEW_TOKENS) -> str:
        """Append the question to the knowledge cache, generate greedily, then reset the cache."""
        messages = [
            {"role": "system", "content": self.system},
            {"role": "user", "content": user_message(question, scene_context(self.kg, relevant_scene(self.kg, question, scene)))},
        ]
        full = self.llm.chat_text(messages, add_generation_prompt=True)
        if not full.startswith(self.prefix_text):
            raise RuntimeError("Chat template does not start with the cached knowledge prefix")
        suffix_ids = self.llm.encode(full[len(self.prefix_text) :])
        input_ids = torch.cat([self.prefix_ids, suffix_ids], dim=1)
        with self.llm.lock:
            try:
                return self.llm.generate_ids(input_ids, past_key_values=self.cache, max_new_tokens=max_new_tokens)
            finally:
                cache_reset(self.cache, self.knowledge_len)

    def answer(self, question: str, scene: str | None = None, history: list[Turn] | None = None) -> AgentResult:
        t0 = time.perf_counter()
        raw = self.generate_raw(question, scene)
        text, sources = finalize(raw, self.kb, allowed=None, fallback=self.kb.best_chunk_tags(raw))
        linked = self.kg.link(question).ids + self.kg.link(raw).ids
        scenes = self.kg.scenes_for(list(dict.fromkeys(linked)))
        return AgentResult(
            answer=text,
            engine="cag",
            scenes=scenes,
            sources=sources,
            latency_ms=int((time.perf_counter() - t0) * 1000),
        )


def _safe(model_name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "--", model_name)


class GeminiCAGEngine:
    """CAG on the Gemini backend: the same knowledge, cached on Google's side.

    Explicit context caching when the API key allows it (the knowledge is uploaded once, each
    question refers to the cache by name: the hosted counterpart of the local KV cache); otherwise
    implicit caching, where the knowledge goes in the system instruction on every call and Gemini
    reuses the repeated prefix itself (`llm.last_usage["cached_tokens"]`). The cache can't be
    inspected or cropped, so the local CAGEngine remains the paper's reference implementation.
    """

    name = "cag"

    def __init__(self, llm=None, kb: KnowledgeBase | None = None, kg: KnowledgeGraph | None = None):
        from agent.gemini import GeminiKnowledgeCache, get_gemini

        self.llm = llm or get_gemini()
        self.kb = kb or get_kb()
        self.kg = kg or get_kg()
        self.knowledge = self.kb.cag_knowledge()
        self.system = CAG_SYSTEM.format(knowledge=self.knowledge)
        key = hashlib.sha256(f"{self.llm.model_name}\n{self.system}".encode("utf-8")).hexdigest()[:16]
        self.cache = GeminiKnowledgeCache(self.llm, self.system, key)
        if self.cache.mode == "explicit":
            note = f"explicit context cache {self.cache.name}"
        else:
            note = "automatic (implicit) context caching; this API key has no access to explicit caching, which is fine"
        print(f"Gemini CAG ready: {self.llm.model_name}, {note}", flush=True)

    def answer(self, question: str, scene: str | None = None, history: list[Turn] | None = None) -> AgentResult:
        t0 = time.perf_counter()
        user = {"role": "user", "content": user_message(question, scene_context(self.kg, relevant_scene(self.kg, question, scene)))}
        raw = None
        if self.cache.mode == "explicit" and self.cache.ensure():
            try:
                raw = self.llm.chat([user], cached_content=self.cache.name)
            except Exception:  # cache expired or deleted: recreate once, else fall back
                self.cache.invalidate()
                if self.cache.ensure():
                    raw = self.llm.chat([user], cached_content=self.cache.name)
        if raw is None:
            raw = self.llm.chat([{"role": "system", "content": self.system}, user])
        text, sources = finalize(raw, self.kb, allowed=None, fallback=self.kb.best_chunk_tags(raw))
        linked = self.kg.link(question).ids + self.kg.link(raw).ids
        return AgentResult(
            answer=text,
            engine="cag",
            scenes=self.kg.scenes_for(list(dict.fromkeys(linked))),
            sources=sources,
            latency_ms=int((time.perf_counter() - t0) * 1000),
        )
