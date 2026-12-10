"""The text given to the model must not depend on Python's per-process hash seed.

rdflib graphs iterate in hash order, so unsorted reads made the CAG knowledge (and its cache hash)
and GraphRAG's facts differ from one process to the next, and with them the greedy answers.
"""

import os
import subprocess
import sys

from agent.config import PROJECT_ROOT

SCRIPT = """
import csv, hashlib
from agent.config import settings
from agent.engines.graphrag import GraphRAGEngine
from agent.knowledge import get_kb
kb, graph = get_kb(), GraphRAGEngine(llm=object())
parts = [kb.cag_knowledge(), str(kb.valid_tags)]
for r in csv.DictReader(open(settings.eval_questions_csv, encoding="utf-8")):
    ctx = graph.retrieve(r["question"], "tianshang-shengmu-hall-1")
    parts += [str(ctx.seeds), str(ctx.facts), str(ctx.paths), str(graph.retrieve(r["question"]).facts)]
    parts += [c.as_context() for c, _ in kb.retrieve(r["question"], 4)]
print(hashlib.sha256("|".join(parts).encode()).hexdigest())
"""


def fingerprint(seed: str) -> str:
    env = os.environ | {"PYTHONHASHSEED": seed, "PYTHONUTF8": "1"}
    out = subprocess.run([sys.executable, "-c", SCRIPT], cwd=PROJECT_ROOT, env=env, capture_output=True, text=True, check=True)
    return out.stdout.strip().splitlines()[-1]


def test_prompts_are_identical_across_processes():
    assert len({fingerprint(seed) for seed in ("0", "1", "2", "3")}) == 1
