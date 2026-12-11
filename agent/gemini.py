"""Optional hosted backend: Google Gemini (google-genai SDK), for answer quality.

The paper's CAG method (build a KV cache of the knowledge once, append only the question, crop the
cache back) is implemented locally in agent/engines/cag.py. On Gemini the closest equivalents are:

- explicit context caching: the knowledge is uploaded once as a cached content with a TTL and each
  question refers to it by name (used when the API key allows it);
- implicit context caching: the knowledge is sent with every request and Gemini reuses the
  repeated prefix on its side automatically, reporting the reused tokens as `cached_tokens`.

Both are server-side and can't be inspected or cropped, so the local engine stays the reference
implementation of the paper; Gemini is the quality backend (`llm: "gemini"` or ANSWER_LLM=gemini).
"""

from __future__ import annotations

import logging
import re
import threading
import time

from agent.config import settings
from agent.types import EngineUnavailable

log = logging.getLogger("agent.gemini")

MAX_OUTPUT_TOKENS = 2048  # includes the model's thinking tokens, so leave room
CACHE_TTL = "3600s"


BUSY_DELAYS = (1, 3, 6)  # seconds before trying again when Google's servers are overloaded (503)


class GeminiLLM:
    """Same `chat(messages)` interface as agent.llm.LLM, backed by the Gemini API."""

    backend = "gemini"

    def __init__(self, model_name: str, api_key: str):
        from google import genai

        self.model_name = model_name
        self.client = genai.Client(api_key=api_key)
        self.last_usage: dict = {}
        self.lock = threading.Lock()
        self.max_wait = settings.gemini_max_wait  # seconds to wait out rate limits (eval sets more)
        self.last_wait = 0.0  # seconds the last call slept on rate limits (not model time)

    def _config(self, system: str | None = None, cached_content: str | None = None):
        from google.genai import types

        return types.GenerateContentConfig(
            system_instruction=None if cached_content else (system or None),
            cached_content=cached_content,
            temperature=0.0,  # as close to greedy as the API allows
            seed=0,
            max_output_tokens=MAX_OUTPUT_TOKENS,
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
        )

    def chat(self, messages: list[dict], max_new_tokens: int | None = None, cached_content: str | None = None) -> str:
        from google.genai import types

        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        contents = [
            types.Content(role="model" if m["role"] == "assistant" else "user", parts=[types.Part(text=m["content"])])
            for m in messages
            if m["role"] != "system"
        ]
        t0 = time.perf_counter()
        resp = self._generate(contents, self._config(system, cached_content))
        u = resp.usage_metadata
        self.last_usage = {
            "prompt_tokens": getattr(u, "prompt_token_count", None),
            "cached_tokens": getattr(u, "cached_content_token_count", None),
            "output_tokens": getattr(u, "candidates_token_count", None),
            "seconds": round(time.perf_counter() - t0, 2),
        }
        return _answer_text(resp)

    def _generate(self, contents, config):
        """Call the API; on a rate limit (429) wait and retry while the wait fits in `max_wait`.
        Short "high demand" errors (503) are always tried again a few times."""
        waited = self.last_wait = 0.0
        busy_delays = list(BUSY_DELAYS)
        while True:
            try:
                return self.client.models.generate_content(model=self.model_name, contents=contents, config=config)
            except Exception as exc:
                if "PerDay" in str(exc):  # daily free quota used up: waiting a minute won't help
                    hours = (_retry_delay(exc) or 0) / 3600
                    when = f" It resets in about {hours:.0f} h." if hours >= 1 else ""
                    raise EngineUnavailable(
                        f"Gemini's daily free quota for {self.model_name} is used up (free tier: about 20 requests a day "
                        f"per model).{when} Use the local model, another Gemini model (GEMINI_MODEL), or a key with billing."
                    ) from exc
                if "503" in str(exc) and "UNAVAILABLE" in str(exc):
                    if not busy_delays:
                        raise EngineUnavailable(f"Gemini ({self.model_name}) is very busy right now. Please ask again in a minute.") from exc
                    delay = busy_delays.pop(0)
                    log.info("Gemini is overloaded; trying again in %d s", delay)
                    time.sleep(delay)
                    waited += delay
                    self.last_wait = waited
                    continue
                delay = _retry_delay(exc)
                if delay is not None and waited + delay <= self.max_wait:
                    log.info("Gemini rate limit; retrying in %.0f s", delay)
                    time.sleep(delay)
                    waited += delay
                    self.last_wait = waited
                    continue
                if delay is not None:
                    raise EngineUnavailable(
                        f"Gemini's per-minute free-tier limit is reached for {self.model_name}; "
                        f"try again in about {int(delay) + 1} s."
                    ) from exc
                raise EngineUnavailable(f"Gemini ({self.model_name}) request failed: {type(exc).__name__}: {str(exc)[:300]}") from exc


def _retry_delay(exc: Exception) -> float | None:
    """Seconds to wait if `exc` is a 429 rate-limit error, else None."""
    text = str(exc)
    if "429" not in text and "RESOURCE_EXHAUSTED" not in text:
        return None
    m = re.search(r"retry in ([0-9.]+)s", text) or re.search(r"'retryDelay': '([0-9.]+)s'", text)
    return float(m.group(1)) + 1.0 if m else 30.0


def _answer_text(resp) -> str:
    """The answer parts only: skip any 'thought' parts a thinking model returns."""
    try:
        parts = resp.candidates[0].content.parts or []
        text = "".join(p.text for p in parts if getattr(p, "text", None) and not getattr(p, "thought", False))
    except (AttributeError, IndexError, TypeError):
        text = resp.text or ""
    return text.strip()


class GeminiKnowledgeCache:
    """Explicit context cache of the CAG system prompt, reused by display name across restarts.

    Falls back to implicit caching (send the knowledge every time) when the key can't create
    caches; `mode` and `reason` say which is in use.
    """

    def __init__(self, llm: GeminiLLM, system: str, key: str):
        self.llm = llm
        self.system = system
        self.display_name = f"longshan-cag-{key}"
        self.name: str | None = None
        self.tokens: int | None = None
        self.mode = "implicit"
        self.reason = ""
        self._lock = threading.Lock()
        self.ensure()

    def ensure(self) -> str | None:
        from google.genai import types

        with self._lock:
            if self.name:
                return self.name
            try:
                for c in self.llm.client.caches.list():
                    if c.display_name == self.display_name and self.llm.model_name in (c.model or ""):
                        self.name = c.name
                        break
                if not self.name:
                    c = self.llm.client.caches.create(
                        model=self.llm.model_name,
                        config=types.CreateCachedContentConfig(
                            system_instruction=self.system, display_name=self.display_name, ttl=CACHE_TTL
                        ),
                    )
                    self.name = c.name
                    self.tokens = getattr(c.usage_metadata, "total_token_count", None)
                self.mode = "explicit"
            except Exception as exc:  # e.g. 404 when the key has no access to cachedContents
                self.name = None
                self.mode = "implicit"
                self.reason = f"{type(exc).__name__}: {str(exc)[:160]}"
                log.debug("Gemini explicit caching unavailable: %s", self.reason)
            return self.name

    def invalidate(self) -> None:
        with self._lock:
            self.name = None


_gemini: GeminiLLM | None = None
_lock = threading.Lock()


def gemini_available() -> bool:
    return bool(settings.gemini_api_key)


def get_gemini() -> GeminiLLM:
    global _gemini
    if not settings.gemini_api_key:
        raise EngineUnavailable("Gemini is not configured: set GEMINI_API_KEY (and optionally GEMINI_MODEL) in .env.")
    with _lock:
        if _gemini is None:
            _gemini = GeminiLLM(settings.gemini_model, settings.gemini_api_key)
        return _gemini
