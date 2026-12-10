"""On Windows the model must load without transformers' one-block GPU pre-allocation."""

import sys

import transformers.modeling_utils as mu

from agent.llm import gradual_gpu_allocation


def test_warmup_is_skipped_on_windows_only_and_restored(monkeypatch):
    original = mu.caching_allocator_warmup  # fails here if transformers renames it: then re-check loading
    monkeypatch.setattr(sys, "platform", "win32")
    with gradual_gpu_allocation():
        assert mu.caching_allocator_warmup is not original
        assert mu.caching_allocator_warmup("model", {}, None) is None
    assert mu.caching_allocator_warmup is original

    monkeypatch.setattr(sys, "platform", "linux")
    with gradual_gpu_allocation():
        assert mu.caching_allocator_warmup is original
