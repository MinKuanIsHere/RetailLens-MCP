"""Before/after experiment for role-guided tool choice: the five cases of Figures 1 and 2,
one question 「業績如何？」, baseline (GUIDANCE=off) against guided servers.

    python -m tests.eval.run_semantic_experiment [--runs 5] [--concurrency 4]

Run through `make experiment`, which pauses live_writer so today's expected values stay fixed.
Results go to tests/eval/results/semantic_<timestamp>.json; the report reads the latest file.
"""
import argparse
import asyncio
import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml

from chat_backend.agent import ask
from report.stats import fmt_ci
from server.reference import TZ
from tests.eval.semantic_grading import grade_run, group_consistent
from tests.eval.semantic_sql import sql_margin_rate, sql_median, sql_sum

HERE = Path(__file__).parent


def period_bounds(name: str, today: date) -> tuple[date, date]:
    """Independent restatement of the periods in the role guidance (deliberately not read from server/)."""
    return {"today": (today, today),
            "last_7_full_days": (today - timedelta(days=7), today - timedelta(days=1)),
            "month_to_date": (today.replace(day=1), today)}[name]


def expected_value(expect: dict, today: date):
    start, end = period_bounds(expect["period"], today)
    stores = expect["stores"]
    if expect["metric"] == "revenue_and_margin_rate":
        return {"revenue": sql_sum(stores, start, end), "margin_rate": sql_margin_rate(stores, start, end)}
    return {"sales_total": sql_sum, "median_daily_sales": sql_median}[expect["metric"]](stores, start, end)


def summarize(runs: list[dict]) -> dict:
    """fit and explanation over the numeric cases; consistency over groups; ask_back over the two-store case."""
    out = {}
    for variant in sorted({r["variant"] for r in runs}):
        rs = [r for r in runs if r["variant"] == variant]
        numeric = [r for r in rs if r["explains"] is not None]
        asking = [r for r in rs if r["explains"] is None]
        groups = defaultdict(list)
        for r in numeric:
            groups[r["group"]].append(r["value"])
        out[variant] = {
            "fit": [sum(r["fits"] for r in numeric), len(numeric)],
            "consistency": [sum(group_consistent(v) for v in groups.values()), len(groups)],
            "explanation": [sum(r["explained"] for r in numeric), len(numeric)],
            "ask_back": [sum(r["fits"] for r in asking), len(asking)],
        }
    return out


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--concurrency", type=int, default=4)
    args = ap.parse_args()
    cfg = yaml.safe_load((HERE / "semantic_cases.yaml").read_text(encoding="utf-8"))
    today = datetime.now(TZ).date()
    expected = {c["id"]: (None if c.get("clarify") else expected_value(c["expect"], today)) for c in cfg["cases"]}
    q = cfg["question"]
    sem = asyncio.Semaphore(args.concurrency)

    async def one(variant, case, i):
        async with sem:
            res = await ask(case["user"], q["text"], q["lang"], variant)
        tools = [c["name"] for c in res["tool_calls"]]
        g = grade_run(case, res["answer"], expected[case["id"]], tools)
        row = {"variant": variant, "case": case["id"], "user": case["user"], "group": case.get("group"), "run": i,
               "question": q["text"], "answer": res["answer"], "tools": tools,
               "departments": [c.get("department") for c in res["tool_calls"]],
               "expected": expected[case["id"]], **g}
        print(f"[{variant:8}] {case['id']:10} #{i} tools={tools} value={row['value']} fits={row['fits']} "
              f"explained={row['explained']}", flush=True)
        return row

    runs = await asyncio.gather(*(one(v, c, i) for v in cfg["variants"] for c in cfg["cases"]
                                  for i in range(args.runs)))
    summary = summarize(runs)
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    path = out / f"semantic_{datetime.now(TZ):%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps({"config": {"runs": args.runs, "today": str(today), "expected": expected, **cfg},
                                "runs": runs, "summary": summary}, ensure_ascii=False, indent=1), encoding="utf-8")
    for variant, s in summary.items():
        print(f"{variant:8} " + "  ".join(f"{k}={fmt_ci(*v)}" for k, v in s.items()))
    print(f"saved {path}")


if __name__ == "__main__":
    asyncio.run(main())
