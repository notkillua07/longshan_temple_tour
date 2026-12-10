"""Run the test questions through CAG, RAG and GraphRAG and score the answers (brief 2.8).

    uv run python -m eval.run_eval                         # local model, all 9 questions
    uv run python -m eval.run_eval --no-bertscore          # skip the model-based similarities
    uv run python -m eval.run_eval --llm gemini --questions Q1,Q2,Q3,Q4,Q8
    uv run python -m eval.run_eval --resume eval/results/<file>.csv   # continue an interrupted run
    uv run python -m eval.run_eval --score-only eval/results/<file>.csv

Answers are saved one by one, and the scoring models load only after the language model is
released, so a small machine can finish (or resume) the run. Results: eval/results/<timestamp>.csv
and comparison.md (comparison_gemini.md for the Gemini backend).
"""

from __future__ import annotations

import argparse
import csv
import gc
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from statistics import mean, median

from agent.config import PROJECT_ROOT, settings
from agent.engines.graphrag import GraphRAGEngine
from agent.engines.rag import RAGEngine
from agent.kg import get_kg
from agent.knowledge import get_kb
from agent.types import EngineUnavailable
from eval import metrics as m

EVAL_DIR = PROJECT_ROOT / "eval"
RESULTS = EVAL_DIR / "results"
ENGINES = ["cag", "rag", "graphrag"]
SLIDE_QUESTIONS = ["Q1", "Q2", "Q3", "Q4", "Q8"]
WARM_UP = "Where is the Bell Tower?"  # not a test question; its latency is not recorded
FIELDS = [
    "llm", "model", "question_id", "type", "engine", "question", "gold_answer", "answer", "answer_sha",
    "asked_facts", "missing_facts", "missing_cause", "entity_hit", "bertscore_f1", "cag_repo_similarity",
    "hops_correct", "latency_ms", "hops", "sources", "error",
]


# ---------------------------------------------------------------------- answers
def questions() -> list[dict]:
    with open(settings.eval_questions_csv, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_facts() -> dict:
    return json.loads((EVAL_DIR / "key_facts.json").read_text(encoding="utf-8"))


class Contexts:
    """The text each engine's model is given for a question (retrieval only, no LLM)."""

    def __init__(self):
        self.cag = get_kb().cag_knowledge()
        self.rag = RAGEngine(llm=object())
        self.graph = GraphRAGEngine(llm=object())

    def get(self, engine: str, question: str) -> str:
        if engine == "cag":
            return self.cag
        if engine == "rag":
            return "\n".join(c.as_context() for c in self.rag.retrieve(question))
        return "\n".join(self.graph.retrieve(question).facts)


def check_row(row: dict, q: dict, facts: dict, contexts: Contexts) -> None:
    """Fill in every metric that needs no model."""
    given = m.facts_given(facts[q["id"]], m.body(row["answer"]))
    in_context = m.facts_given(facts[q["id"]], contexts.get(row["engine"], q["question"]))
    missing = [f for f, ok in given.items() if not ok]
    row["answer_sha"] = m.answer_sha(row["answer"])
    row["asked_facts"] = f"{sum(given.values())}/{len(given)}"
    row["missing_facts"] = "; ".join(missing)
    row["missing_cause"] = "; ".join("reading" if in_context[f] else "retrieval" for f in missing)
    hit = m.entity_hit(get_kg(), q["gold_answer"], row["answer"])
    row["entity_hit"] = "" if hit is None else round(hit, 3)
    ok = m.hops_correct(q["kg_path"], json.loads(row["hops"] or "[]")) if row["engine"] == "graphrag" else None
    row["hops_correct"] = "" if ok is None else ok


def generate(args, path: Path, rows: list[dict]) -> None:
    from agent.router import Router

    router = Router()
    facts, contexts = load_facts(), Contexts()
    done = {(r["question_id"], r["engine"]) for r in rows if not r["error"]}
    rows[:] = [r for r in rows if not r["error"]]
    todo = [q for q in questions() if not args.questions or q["id"] in args.questions]
    model = settings.gemini_model if args.llm == "gemini" else settings.agent_model
    for engine in args.engines:
        pending = [q for q in todo if (q["id"], engine) not in done]
        if not pending:
            continue
        if args.llm == "local":
            router.ask(WARM_UP, mode=engine, llm="local")
        for q in pending:
            row = dict.fromkeys(FIELDS, "") | {
                "llm": args.llm, "model": model, "question_id": q["id"], "type": q["type"], "engine": engine,
                "question": q["question"], "gold_answer": q["gold_answer"], "hops": "[]",
            }
            try:
                res = router.ask(q["question"], mode=engine, llm=args.llm)
            except EngineUnavailable as exc:
                row["error"] = str(exc)
                rows.append(row)
                save(path, rows)
                raise SystemExit(f"\nStopped at {q['id']} / {engine}: {exc}\nContinue later with: --resume {path}")
            waited = getattr(router.engine(engine, args.llm).llm, "last_wait", 0.0)
            row |= {"answer": res.answer, "hops": json.dumps(res.hops), "sources": " ".join(res.sources),
                    "latency_ms": int(res.latency_ms - waited * 1000)}
            check_row(row, q, facts, contexts)
            rows.append(row)
            save(path, rows)
            print(f"{q['id']} {engine:9} facts {row['asked_facts']} entity_hit {'-' if row['entity_hit'] == '' else row['entity_hit']:5} "
                  f"hops {'-' if row['hops_correct'] == '' else str(row['hops_correct']):5} {row['latency_ms']:6} ms", flush=True)
            time.sleep(args.pace)
    guard = run_guardrails(router, args.llm)
    path.with_name(path.stem + "_guardrails.json").write_text(json.dumps(guard, indent=2, ensure_ascii=False), encoding="utf-8")


def run_guardrails(router, llm: str) -> list[dict]:
    """Off-topic and clarify cases through mode=auto."""
    out = []
    for case in json.loads((EVAL_DIR / "guardrails.json").read_text(encoding="utf-8")):
        for i, turn in enumerate(case["turns"], 1):
            res = router.ask(turn["question"], mode="auto", session_id=f"eval-{case['id']}", llm=llm)
            ok = res.refused == turn["refused"] and res.clarify == turn["clarify"]
            if "must_mention" in turn:
                ok = ok and turn["must_mention"].lower() in res.answer.lower()
            out.append({"id": case["id"], "type": case["type"], "turn": i, "question": turn["question"], "engine": res.engine,
                        "refused": res.refused, "clarify": res.clarify, "passed": ok, "answer": m.body(res.answer)})
            print(f"{case['id']}.{i} {'PASS' if ok else 'FAIL'} engine={res.engine} refused={res.refused} clarify={res.clarify}", flush=True)
    return out


def release_llm() -> None:
    import torch

    import agent.llm as llm_module
    from agent.engines import get_engine

    get_engine.cache_clear()
    llm_module._llm = None
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


# ---------------------------------------------------------------------- files
def save(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def load(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------------- report
def explain(row: dict, notes: dict) -> str:
    """One line on why the answer is right or wrong: a reviewer's note when one exists for exactly
    this answer text, else what the automatic fact check found."""
    note = notes.get(f"{row['model']}|{row['question_id']}|{row['engine']}|{row['answer_sha']}")
    if note:
        return f"**{note['verdict']}**: {note['why']}"
    if not row["missing_facts"]:
        return "**all asked facts given** (automatic check)"
    causes = dict(zip(row["missing_facts"].split("; "), row["missing_cause"].split("; ")))
    parts = [f"{f} ({'was in its context: reading error' if c == 'reading' else 'not retrieved'})" for f, c in causes.items()]
    return "**misses** " + ", ".join(parts) + " (automatic check)"


def _num(rows, key):
    return [float(r[key]) for r in rows if r[key] not in ("", None)]


def _avg(rows, key, digits=2):
    v = _num(rows, key)
    return f"{mean(v):.{digits}f}" if v else "–"


def report_name(llm: str, model: str) -> str:
    """comparison.md belongs to the local model it was first written for; others get their own file."""
    if llm != "local":
        return f"comparison_{llm}.md"
    main = RESULTS / "comparison.md"
    if not main.exists() or main.read_text(encoding="utf-8").startswith(f"# Engine comparison: {model} "):
        return "comparison.md"
    return f"comparison_{model.split('/')[-1]}.md"


def report(path: Path, rows: list[dict]) -> Path:
    notes_file = EVAL_DIR / "review_notes.json"
    notes = json.loads(notes_file.read_text(encoding="utf-8")) if notes_file.exists() else {}
    llm, model = rows[0]["llm"], rows[0]["model"]
    ids = list(dict.fromkeys(r["question_id"] for r in rows))
    cell = {(r["question_id"], r["engine"]): r for r in rows}
    engines = [e for e in ENGINES if any(r["engine"] == e for r in rows)]
    esc = lambda s: m.body(s).replace("|", "\\|").replace("\n", "<br>")

    L = [f"# Engine comparison: {model} ({'local' if llm == 'local' else 'hosted'})", "",
         f"Generated by `eval/run_eval.py` from `{path.name}`. {len(ids)} questions, each engine forced with `mode`.", "",
         "## Summary", "", "| Metric | " + " | ".join(e.upper() for e in engines) + " |", "| --- |" + " --- |" * len(engines)]

    def line(name, fn):
        L.append(f"| {name} | " + " | ".join(fn([r for r in rows if r["engine"] == e]) for e in engines) + " |")

    def verdicts(rs):
        v = [notes.get(f"{r['model']}|{r['question_id']}|{r['engine']}|{r['answer_sha']}", {}).get("verdict") for r in rs]
        return "–" if None in v else ", ".join(f"{v.count(k)} {k}" for k in ("correct", "partial", "wrong", "no answer") if k in v)

    line("Verdict after reading the answers", verdicts)
    line("All asked facts given (automatic)", lambda rs: f"{sum(not r['missing_facts'] for r in rs)}/{len(rs)}")
    line("Entity hit (mean)", lambda rs: _avg(rs, "entity_hit"))
    line("BERTScore F1 (mean)", lambda rs: _avg(rs, "bertscore_f1", 3))
    line("CAG-repo similarity, MiniLM cosine (mean)", lambda rs: _avg(rs, "cag_repo_similarity", 3))
    line("Hops correct", lambda rs: (lambda h: f"{h.count('True')}/{len(h)}" if h else "–")([str(r["hops_correct"]) for r in rs if str(r["hops_correct"])]))
    line("Latency, median", lambda rs: f"{median(_num(rs, 'latency_ms')) / 1000:.1f} s")

    L += ["", "## Side by side (slide questions)", "", "| Question | " + " | ".join(e.upper() for e in engines) + " |", "| --- |" + " --- |" * len(engines)]
    for qid in [q for q in SLIDE_QUESTIONS if q in ids]:
        r0 = next(r for r in rows if r["question_id"] == qid)
        L.append(f"| **{qid}** ({r0['type']}) {esc(r0['question'])}<br><br>*Gold:* {esc(r0['gold_answer'])} | "
                 + " | ".join(esc(cell[qid, e]["answer"]) if (qid, e) in cell else "–" for e in engines) + " |")
        L.append("| *Why* | " + " | ".join(explain(cell[qid, e], notes) if (qid, e) in cell else "–" for e in engines) + " |")

    L += ["", "## All questions", "", "| Question | Engine | Asked facts | Entity hit | BERTScore F1 | MiniLM cosine | Hops | Latency | Why |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for qid in ids:
        for e in engines:
            if (r := cell.get((qid, e))) is None:
                continue
            f3 = lambda k: f"{float(r[k]):.3f}" if r[k] not in ("", None) else "n/a"
            L.append(f"| {qid} | {e} | {r['asked_facts']} | {r['entity_hit'] if r['entity_hit'] != '' else 'n/a'} | {f3('bertscore_f1')} | {f3('cag_repo_similarity')} | "
                     f"{r['hops_correct'] if str(r['hops_correct']) else 'n/a'} | {float(r['latency_ms']) / 1000:.1f} s | {explain(r, notes)} |")

    failed = [q for q in ids if all(cell[q, e]["missing_facts"] for e in engines if (q, e) in cell)]
    L += ["", f"**Questions where every engine misses an asked fact (automatic check):** {', '.join(failed) or 'none'}."]
    verdict = {k: notes.get(f"{r['model']}|{k[0]}|{k[1]}|{r['answer_sha']}", {}).get("verdict") for k, r in cell.items()}
    if None not in verdict.values():
        none_right = [q for q in ids if not any(verdict.get((q, e)) == "correct" for e in engines)]
        L += ["", f"**Questions no engine answered fully correctly (after reading):** {', '.join(none_right) or 'none'}."]

    guard = path.with_name(path.stem + "_guardrails.json")
    if guard.exists():
        L += ["", "## Guardrails (`mode=auto`)", "", "| Case | Question | Route | refused | clarify | Result |", "| --- | --- | --- | --- | --- | --- |"]
        for g in json.loads(guard.read_text(encoding="utf-8")):
            L.append(f"| {g['id']}.{g['turn']} {g['type']} | {g['question']} | {g['engine']} | {g['refused']} | {g['clarify']} | {'pass' if g['passed'] else 'FAIL'} |")

    L += ["", "## How to read the metrics", "",
          "- **Asked facts**: did the answer contain exactly what the question asks for (`eval/key_facts.json`, written from the gold answers before the first run)? A text match can't see a false claim made next to a correct name, so the answers were also read one by one by Claude, the AI assistant that built the agent (*verdict*, `eval/review_notes.json`). A team member should confirm them before they are presented.",
          "- **Entity hit**: share of the gold answer's KG entities named in the answer. n/a for Q7 and Q8, whose gold answers name no KG entity. It also counts entities the question didn't ask for, so a short correct answer can score low.",
          "- **BERTScore F1**: bert-score with `roberta-large`. **MiniLM cosine** is what the CAG repository calls `--similarity bertscore`; it is sentence-embedding similarity, not BERTScore. Both reward similar wording, including fluent wrong answers.",
          "- **Hops**: the returned KG path contains every relation named in the question's `kg_path` (relation names only, not which nodes they join).",
          "- **Latency**: per answer, after one unrecorded warm-up question; model loading, the one-time CAG cache build and rate-limit waits are not included.",
          "- **Limits**: 9 questions is a small set, so one answer moves a score by 11 points. GraphRAG's fallback seeding and class words were added in stage 4.3 after looking at Q6 and Q9, so its results on those two are not an independent test.", ""]
    out = RESULTS / report_name(llm, model)
    out.write_text("\n".join(L), encoding="utf-8")
    return out


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="eval.run_eval")
    p.add_argument("--llm", choices=["local", "gemini"], default="local")
    p.add_argument("--engines", type=lambda s: s.split(","), default=ENGINES)
    p.add_argument("--questions", type=lambda s: s.split(","), default=None, help="e.g. Q1,Q2 (default: all)")
    p.add_argument("--no-bertscore", action="store_true", help="skip BERTScore (large download) and the MiniLM similarity")
    p.add_argument("--resume", type=Path, help="continue an interrupted results CSV")
    p.add_argument("--score-only", type=Path, help="re-check and re-score an existing CSV, no answers generated")
    p.add_argument("--pace", type=float, default=None, help="seconds between answers (default: 13 for gemini's 5 per minute)")
    args = p.parse_args(argv)
    if args.pace is None:
        args.pace = 13.0 if args.llm == "gemini" else 0.0

    path = args.score_only or args.resume or RESULTS / f"{datetime.now():%Y%m%d-%H%M%S}.csv"
    rows = load(path) if (args.score_only or args.resume) else []
    if not args.score_only:
        generate(args, path, rows)
        release_llm()
    else:
        facts, contexts, by_id = load_facts(), Contexts(), {q["id"]: q for q in questions()}
        for r in rows:
            check_row(r, by_id[r["question_id"]], facts, contexts)
    if not args.no_bertscore:
        answers, golds = [r["answer"] for r in rows], [r["gold_answer"] for r in rows]
        for key, fn in (("cag_repo_similarity", m.cag_repo_similarity), ("bertscore_f1", m.bertscore_f1)):
            for r, v in zip(rows, fn(answers, golds)):
                r[key] = round(v, 4)
            save(path, rows)
    save(path, rows)
    print(f"\nSaved {path}\nSaved {report(path, rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
