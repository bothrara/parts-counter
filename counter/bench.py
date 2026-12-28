"""Runs whole conversations: python -m counter.bench --make 160 --seed 5 | --run split"""
from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .assistant import split
from .cases import make
from .catalog import load
from .llm import ask
from .others import rag, tools

METHODS = dict(rag=rag, tools=tools, split=split)
SHOP = """You are a mechanic talking to a parts seller. Answer the seller's question in a few words, only from your car's data. Give only what was asked. If the data does not say, answer "not sure".
Never volunteer other details."""


def talk_through(cat, case, method) -> dict:
    """Up to four turns. The shop answers questions from the facts of its car and knows nothing else."""
    talk, use, asked, t = [("shop", case["text"])], {}, 0, time.time()
    verdict = None                                           # the last yes or no counts, also if the talk goes on about other parts
    for _ in range(4):
        r = dict(parts=[], ask=False, fits=None, say="no usable reply")
        for _ in range(2):                                   # one more try if the reply has no JSON
            try:
                r = METHODS[method](cat, talk, use)
                break
            except (ValueError, RuntimeError):
                pass
        verdict = r["fits"] if isinstance(r.get("fits"), bool) else verdict
        if not r.get("ask"):
            break
        asked += verdict is None or case["want"]["task"] == "find"
        car = {("front rotor size" if k == "brakes" else "build month" if k == "built" else k): v for k, v in case["car"].items()}
        talk += [("counter", str(r.get("say"))), ("shop", ask(SHOP, f"Your car: {json.dumps(car)}\nSeller: {r.get('say')}", {}, model="claude-haiku-4-5"))]
    return dict(final=r | dict(fits=verdict), asked=asked, calls=use.get("calls", 0), seconds=round(time.time() - t, 1), talk=talk)


def grade(case, run) -> dict:
    f, truth = run["final"], case["truth"]
    parts = {str(p).upper() for p in (f.get("parts") or [])}
    if case["want"]["task"] == "find":
        wrong = bool(parts - set(truth))
        right = not f.get("ask") and not wrong and (bool(parts) == bool(truth))
        full = right and parts == set(truth)
    else:
        right = full = f.get("fits") is truth
        wrong = f.get("fits") is True and not truth          # says yes to a part that does not fit
    return dict(right=right, all_brands=full, wrong_part=wrong, needless=max(0, run["asked"]) > 0 and not case["must_ask"], skipped=case["must_ask"] and run["asked"] == 0)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--make", type=int)
    a.add_argument("--seed", type=int, default=5)
    a.add_argument("--hard", action="store_true")
    a.add_argument("--cases", default="results/cases.json")
    a.add_argument("--run", nargs="*", default=[])
    a.add_argument("--out", default="results")
    a.add_argument("--tag", default="", help="added to the name of the results, for runs with another COUNTER_MODEL")
    x = a.parse_args()
    cat = load()
    if x.make:
        cases = make(cat, x.make, x.seed, x.hard)
        Path(x.cases).write_text(json.dumps(cases, indent=1))
        print(len(cases), Counter(c["kind"] for c in cases), sum(c["must_ask"] for c in cases))
    cases = json.loads(Path(x.cases).read_text())
    for m in x.run:
        with ThreadPoolExecutor(8) as ex:
            runs = list(ex.map(lambda c: talk_through(cat, c, m), cases))
        g = [grade(c, r) for c, r in zip(cases, runs)]
        s = {k: sum(q[k] for q in g) for k in g[0]} | dict(cases=len(cases), calls=round(sum(r["calls"] for r in runs) / len(runs), 1), seconds=sorted(r["seconds"] for r in runs)[len(runs) // 2])
        s["by_kind"] = {k: f"{sum(q['right'] for q, c in zip(g, cases) if c['kind'] == k)}/{sum(c['kind'] == k for c in cases)}" for k in sorted({c["kind"] for c in cases})}
        m += x.tag
        if cases[0].get("twist"):
            s["by_twist"] = {k: f"{sum(q['right'] for q, c in zip(g, cases) if c['twist'] == k)}/{sum(c['twist'] == k for c in cases)}" for k in sorted({c["twist"] for c in cases})}
        print(m, s, flush=True)
        Path(x.out, f"runs_{m}.json").write_text(json.dumps([r | q for r, q in zip(runs, g)], indent=1))
        p = Path(x.out, "scores.json")
        p.write_text(json.dumps((json.loads(p.read_text()) if p.exists() else {}) | {m: s}, indent=1))


if __name__ == "__main__":
    main()
