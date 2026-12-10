"""Local Hugging Face model: device choice, optional 4-bit, chat templates, greedy generation.

No hosted APIs. The model loads lazily once per process; if loading fails the error is kept so
the API can still start and report it (brief 2.5).
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from contextlib import contextmanager

import torch

from agent.config import MAX_NEW_TOKENS, settings

log = logging.getLogger("agent.llm")

# Fixed date for chat templates that insert today's date (Llama 3.x): keeps the CAG prefix, and so
# its cache hash, stable from day to day.
TEMPLATE_DATE = "09 Dec 2026"


def pick_device() -> str:
    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def pick_dtype(device: str) -> torch.dtype:
    if device == "cuda":
        return torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    if device == "mps":
        return torch.float16
    return torch.float32


@contextmanager
def gradual_gpu_allocation():
    """Skip transformers' GPU "warm-up", which reserves the whole model in one block, on Windows.

    There every byte on the GPU also needs a byte of commit (RAM + page file). One 3 GB block uses up
    what is free before Windows can enlarge the page file, and loading fails with "The paging file
    is too small" (os error 1455). Allocating tensor by tensor needs the same total but lets the
    page file grow along the way. The warm-up only saves time, so nothing else changes.
    """
    import transformers.modeling_utils as mu

    original = getattr(mu, "caching_allocator_warmup", None)
    if sys.platform != "win32" or original is None:
        yield
        return
    mu.caching_allocator_warmup = lambda *args, **kwargs: None
    try:
        yield
    finally:
        mu.caching_allocator_warmup = original


class LLM:
    backend = "local"

    def __init__(self, model_name: str, load_4bit: bool = False, hf_token: str | None = None, device: str | None = None):
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.model_name = model_name
        self.device = device or pick_device()
        self.dtype = pick_dtype(self.device)
        self.load_4bit = bool(load_4bit and self.device == "cuda")
        if load_4bit and not self.load_4bit:
            log.warning("AGENT_LOAD_4BIT=true ignored: 4-bit (bitsandbytes) is CUDA-only, device is %s", self.device)

        t0 = time.perf_counter()
        self.tokenizer = AutoTokenizer.from_pretrained(model_name, token=hf_token)
        kwargs: dict = {"token": hf_token, "dtype": self.dtype}
        if self.load_4bit:
            from transformers import BitsAndBytesConfig

            kwargs["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=self.dtype
            )
        if self.device == "cuda":
            # stream the weights straight to the GPU instead of holding a full copy in CPU RAM first
            kwargs["device_map"] = "cuda"
        with gradual_gpu_allocation():
            self.model = AutoModelForCausalLM.from_pretrained(model_name, **kwargs)
        if self.device != "cuda":
            self.model.to(self.device)
        self.model.eval()
        self.load_seconds = time.perf_counter() - t0
        self.lock = threading.Lock()  # one generation at a time (shared GPU and CAG cache)

        eos = self.model.generation_config.eos_token_id
        self.eos_ids = [eos] if isinstance(eos, int) else list(eos or [])
        if self.tokenizer.eos_token_id is not None and self.tokenizer.eos_token_id not in self.eos_ids:
            self.eos_ids.append(self.tokenizer.eos_token_id)
        self.pad_id = self.tokenizer.pad_token_id if self.tokenizer.pad_token_id is not None else self.eos_ids[0]

    # ------------------------------------------------------------------ info
    @property
    def memory_gb(self) -> float:
        return self.model.get_memory_footprint() / 1024**3

    def describe(self) -> str:
        quant = ", 4-bit nf4" if self.load_4bit else ""
        extra = ""
        if self.device == "cuda":
            extra = f", CUDA allocated {torch.cuda.memory_allocated() / 1024**3:.2f} GB"
        return (
            f"Model {self.model_name} on {self.device} ({str(self.dtype).replace('torch.', '')}{quant}); "
            f"weights {self.memory_gb:.2f} GB{extra}; loaded in {self.load_seconds:.1f} s"
        )

    # ------------------------------------------------------------------ text
    def chat_text(self, messages: list[dict], add_generation_prompt: bool) -> str:
        return self.tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=add_generation_prompt, date_string=TEMPLATE_DATE
        )

    def encode(self, text: str) -> torch.Tensor:
        # The chat template already contains any BOS token, so don't add special tokens again.
        ids = self.tokenizer(text, add_special_tokens=False, return_tensors="pt").input_ids
        return ids.to(self.input_device)

    @property
    def input_device(self) -> torch.device:
        return self.model.get_input_embeddings().weight.device

    def count_tokens(self, text: str) -> int:
        return len(self.tokenizer(text, add_special_tokens=False).input_ids)

    # ------------------------------------------------------------------ generation
    def generate_ids(self, input_ids: torch.Tensor, past_key_values=None, max_new_tokens: int = MAX_NEW_TOKENS) -> str:
        """Greedy decoding. With `past_key_values`, `input_ids` is the full sequence and the cache
        already holds its first `cache.get_seq_length()` tokens, so only the rest is processed."""
        with torch.no_grad():
            out = self.model.generate(
                input_ids=input_ids,
                attention_mask=torch.ones_like(input_ids),
                past_key_values=past_key_values,
                max_new_tokens=max_new_tokens,
                do_sample=False,
                temperature=None,
                top_p=None,
                top_k=None,
                eos_token_id=self.eos_ids,
                pad_token_id=self.pad_id,
            )
        return self.tokenizer.decode(out[0, input_ids.shape[1] :], skip_special_tokens=True).strip()

    def chat(self, messages: list[dict], max_new_tokens: int = MAX_NEW_TOKENS) -> str:
        ids = self.encode(self.chat_text(messages, add_generation_prompt=True))
        with self.lock:
            return self.generate_ids(ids, max_new_tokens=max_new_tokens)


_llm: LLM | None = None
_llm_error: str | None = None
_llm_lock = threading.Lock()


def get_llm() -> LLM:
    """The shared model, loaded on first use. Raises EngineUnavailable if loading failed."""
    global _llm, _llm_error
    from agent.types import EngineUnavailable

    with _llm_lock:
        if _llm is None and _llm_error is None:
            try:
                _llm = LLM(settings.agent_model, settings.load_4bit, settings.hf_token)
                print(_llm.describe(), flush=True)
            except Exception as exc:  # keep the server alive; report through /health and /ask
                _llm_error = f"{type(exc).__name__}: {exc}"
                log.exception("Model %s failed to load", settings.agent_model)
        if _llm is None:
            raise EngineUnavailable(f"The language model {settings.agent_model} is not available ({_llm_error}).")
        return _llm


def llm_status() -> dict:
    return {
        "model": settings.agent_model,
        "loaded": _llm is not None,
        "device": _llm.device if _llm else pick_device(),
        "dtype": str(_llm.dtype).replace("torch.", "") if _llm else None,
        "memory_gb": round(_llm.memory_gb, 2) if _llm else None,
        "error": _llm_error,
    }
