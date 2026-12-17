"""Before/after experiment for the metric-semantics layer.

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
from tests.eval.semantic_sql import sql_median, sql_sum

HERE = Path(__file__).parent


def period_bounds(name: str, today: date) -> tuple[date, date]:
    """Independent restatement of spec §3 periods (deliberately not imported from server/semantics.py)."""
    return {"today": (today, today),
            "last_7_full_days": (today - timedelta(days=7), today - timedelta(days=1)),
            "month_to_date": (today.replace(day=1), today)}[name]


def expected_value(expect: dict, today: date) -> float:
    start, end = period_bounds(expect["period"], today)
    fn = {"sales_total": sql_sum, "median_daily_sales": sql_median}[expect["metric"]]
    return fn(expect["stores"], start, end)


def summarize(runs: list[dict]) -> dict:
    out = {}
    for variant in sorted({r["variant"] for r in runs}):
        rs = [r for r in runs if r["variant"] == variant]
        numeric = [r for r in rs if r["annotated"] is not None]
        groups = defaultdict(list)
        for r in numeric:
            groups[(r["persona"], r["phrasing"])].append(r["value"])
        out[variant] = {
            "annotation": [sum(r["annotated"] for r in numeric), len(numeric)],
            "consistency": [sum(group_consistent(v) for v in groups.values()), len(groups)],
            "conformance": [sum(r["conforms"] for r in rs), len(rs)],
        }
    return out


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--concurrency", type=int, default=4)
    args = ap.parse_args()
    cfg = yaml.safe_load((HERE / "semantic_cases.yaml").read_text(encoding="utf-8"))
    today = datetime.now(TZ).date()
    expected = {p["user"]: (None if p.get("clarify") else expected_value(p["expect"], today)) for p in cfg["personas"]}
    sem = asyncio.Semaphore(args.concurrency)

    async def one(variant, persona, phrasing, i):
        async with sem:
            res = await ask(persona["user"], phrasing["text"], phrasing["lang"], variant)
        case = {"persona": persona["user"], "clarify": persona.get("clarify")}
        g = grade_run(case, res["answer"], expected[persona["user"]])
        row = {"variant": variant, "persona": persona["user"], "phrasing": phrasing["id"], "run": i,
               "question": phrasing["text"], "answer": res["answer"],
               "tools": [c["name"] for c in res["tool_calls"]], "expected": expected[persona["user"]], **g}
        print(f"[{variant:8}] {persona['user']:9} {phrasing['id']} #{i} tools={row['tools']} "
              f"value={row['value']} conforms={row['conforms']} annotated={row['annotated']}", flush=True)
        return row

    runs = await asyncio.gather(*(one(v, p, ph, i) for v in cfg["variants"] for p in cfg["personas"]
                                  for ph in cfg["phrasings"] for i in range(args.runs)))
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
