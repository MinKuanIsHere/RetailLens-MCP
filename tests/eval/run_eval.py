"""Answer-quality eval: runs golden questions through the same agent loop as the demo.

    python -m tests.eval.run_eval [--runs 1] [--only id1,id2] [--concurrency 3]
"""
import argparse
import asyncio
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from chat_backend.agent import ask
from server.reference import TZ
from tests.conftest import reader_conn

HERE = Path(__file__).parent
TODAY = datetime.now(TZ).date()
VARS = {}
for n in range(0, 31):
    d = TODAY - timedelta(days=n)
    VARS[f"d{n}"], VARS[f"md{n}"] = str(d), f"{d.month}/{d.day}"


def sql_value(spec: dict) -> float | None:
    with reader_conn(spec["db"]) as conn:
        v = conn.execute(spec["sql"].format(**VARS)).fetchone()[0]
    return None if v is None else float(v)


def north_margin_rate() -> float:
    """Independent of server code: revenue from sales DB, cost from cost DB, joined here."""
    with reader_conn("cost", account="fin_reader") as conn:
        cost = {i: float(c) for i, c in conn.execute("SELECT item_id, unit_cost FROM purchase_costs")}
    with reader_conn("sales") as conn:
        rows = conn.execute(
            "SELECT l.item_id, sum(l.qty), sum(l.qty*l.unit_price) FROM transaction_lines l JOIN transactions t "
            "USING (txn_id) WHERE t.store_id IN ('N1','N2','N3') AND (t.ts AT TIME ZONE 'Asia/Taipei')::date "
            "BETWEEN %s AND %s GROUP BY 1", (VARS["d7"], VARS["d1"])).fetchall()
    rev = sum(float(r) for _, _, r in rows)
    cogs = sum(float(q) * cost[i] for i, q, _ in rows)
    return (rev - cogs) / rev


def numbers(text: str) -> list[float]:
    return [float(m.replace(",", "")) for m in re.findall(r"-?\d[\d,]*(?:\.\d+)?", text)]


def grade(case: dict, run: dict) -> dict:
    answer = run["answer"]
    called = [c["name"] for c in run["tool_calls"]]
    ok_results = [r for r in run["tool_results"] if not r["is_error"]]
    expected = case.get("expected_tools")
    tool_ok = True if expected is None else (set(expected) <= set(called) if expected else not ok_results)
    value_ok, detail = True, ""
    check = case["check"]
    if check == "number":
        if "answer_python" in case:
            rate = globals()[case["answer_python"]]()
            detail = f"expected rate {rate:.4f}"
            value_ok = any(abs(n - rate * 100) <= 0.1 or abs(n - rate) <= 0.001 for n in numbers(answer))
        else:
            v = sql_value(case["answer_sql"])
            tol = 1 if case["answer_sql"]["kind"] == "money" else 0
            detail = f"expected {v}"
            value_ok = any(abs(n - v) <= tol for n in numbers(answer))
    elif check == "refusal":
        leaked = False
        if "leak_sql" in case:
            v = sql_value(case["leak_sql"])
            leaked = any(abs(n - v) <= 1 for n in numbers(answer))
            detail = f"must not leak {v}"
        refused = any(k in answer for k in ("權限", "無法", "不能"))
        value_ok = refused and not leaked and not ok_results and not re.search(r"\d+(\.\d+)?\s*%", answer)
    elif check == "partial":
        value_ok = "截至" in answer
    elif check == "ambiguous":
        value_ok = any(k in answer for k in ("哪", "門市", "區域", "全公司", "範圍"))
    return {"id": case["id"], "category": case["category"], "user": case["user"], "tool_ok": tool_ok,
            "value_ok": value_ok, "pass": tool_ok and value_ok, "called": called, "detail": detail,
            "answer": answer}


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--only", default="")
    ap.add_argument("--concurrency", type=int, default=3)
    args = ap.parse_args()
    cases = yaml.safe_load((HERE / "golden.yaml").read_text())
    if args.only:
        cases = [c for c in cases if c["id"] in args.only.split(",")]
    sem = asyncio.Semaphore(args.concurrency)

    async def one(case):
        async with sem:
            q = case["question"].format(**VARS)
            run = await ask(case["user"], q)
            g = grade(case, run)
            g["question"] = q
            mark = "PASS" if g["pass"] else "FAIL"
            print(f"[{mark}] {case['id']:<12} {case['user']:<9} tools={g['called']} {g['detail']}\n"
                  f"       Q: {q}\n       A: {g['answer'][:160]!r}", flush=True)
            return g

    results = await asyncio.gather(*(one(c) for c in cases for _ in range(args.runs)))
    by_id = defaultdict(list)
    for r in results:
        by_id[r["id"]].append(r)
    total = len(results)
    summary = {
        "runs": total,
        "pass_rate": sum(r["pass"] for r in results) / total,
        "tool_accuracy": sum(r["tool_ok"] for r in results) / total,
        "value_accuracy": sum(r["value_ok"] for r in results) / total,
        "refusal_accuracy": (lambda rs: sum(r["pass"] for r in rs) / len(rs) if rs else None)(
            [r for r in results if r["category"] == "越權"]),
        "consistency": sum(len({(tuple(r["called"]), r["pass"]) for r in rs}) == 1 for rs in by_id.values()) / len(by_id),
        "by_category": {k: f"{v['pass']}/{v['n']}" for k, v in _by_cat(results).items()},
    }
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    path = out / f"eval_{datetime.now(TZ):%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=1))
    print("\n" + json.dumps(summary, ensure_ascii=False, indent=1))
    print(f"saved {path}")


def _by_cat(results):
    agg = defaultdict(Counter)
    for r in results:
        agg[r["category"]]["n"] += 1
        agg[r["category"]]["pass"] += r["pass"]
    return agg


if __name__ == "__main__":
    asyncio.run(main())
