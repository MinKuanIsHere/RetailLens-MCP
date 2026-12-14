"""Layer 4: concurrent requests never leak principal, scope or request_id across calls."""
import asyncio
import random
import time
import uuid

import pytest

from tests.conftest import D, TODAY, client

# (account, tool, args) combos each account is allowed to run; past dates only.
CASES = [
    ("emp_n1", "get_stock_level", {"store_id": "N1", "item_id": "I001"}),
    ("emp_n1", "list_low_stock", {"store_id": "N1"}),
    ("mgr_n1n2", "get_daily_sales_total", {"store_id": "N1", "date": D(3)}),
    ("mgr_n1n2", "get_daily_sales_total", {"store_id": "N2", "date": D(3)}),
    ("mgr_s3", "get_daily_sales_total", {"store_id": "S3", "date": D(3)}),
    ("mgr_s3", "get_top_items", {"store_id": "S3", "start_date": D(10), "end_date": D(1), "limit": 5}),
    ("rm_north", "get_sales_statistics", {"region": "north", "start_date": D(14), "end_date": D(1)}),
    ("rm_north", "get_gross_margin", {"region": "north", "start_date": D(7), "end_date": D(1), "level": "store"}),
    ("acct_hq", "list_recent_transactions", {"store_id": "S2", "date": D(2)}),
    ("acct_hq", "get_item_profitability", {"start_date": D(7), "end_date": D(1), "limit": 5}),
]


def expected_scope(args):
    from server.reference import REGIONS
    return [args["store_id"]] if "store_id" in args else (REGIONS[args["region"]] if "region" in args else None)


async def test_frozen_data_repeatable(live_writer_stopped):
    c = client("rm_north")
    args = {"region": "north", "start_date": D(14), "end_date": D(1)}
    results = [await c.call_tool("get_sales_statistics", args) for _ in range(50)]
    assert all(r["data"] == results[0]["data"] for r in results)


async def test_mixed_roles_200_parallel(live_writer_stopped):
    baseline = {i: (await client(u).call_tool(t, a))["data"] for i, (u, t, a) in enumerate(CASES)}
    rng = random.Random(7)
    jobs = [rng.randrange(len(CASES)) for _ in range(200)]
    clients = {u: client(u) for u in {u for u, *_ in CASES}}

    async def one(i):
        user, tool, args = CASES[i]
        rid = f"req_{uuid.uuid4().hex[:12]}"
        res = await clients[user].call_tool(tool, args, request_id=rid)
        return i, rid, res

    results = await asyncio.gather(*(one(i) for i in jobs))
    misplaced = []
    for i, rid, res in results:
        meta = res.get("meta", {})
        exp_scope = expected_scope(CASES[i][2])
        if meta.get("request_id") != rid or (exp_scope and meta["scope"]["store_ids"] != exp_scope) \
                or res.get("data") != baseline[i]:
            misplaced.append((CASES[i], rid, res))
    assert not misplaced, misplaced[:3]


@pytest.mark.live
async def test_live_day_monotonic():
    """With live_writer running: today's total never decreases, as_of advances, is_partial_day stays true."""
    c = client("acct_hq")
    prev_total, prev_asof = -1, ""
    end = time.monotonic() + 25
    while time.monotonic() < end:
        r = await c.call_tool("get_daily_sales_total", {"region": "north", "date": str(TODAY)})
        assert r["meta"]["is_partial_day"] is True
        assert r["data"]["total_sales"] >= prev_total
        assert r["meta"]["as_of"] >= prev_asof
        prev_total, prev_asof = r["data"]["total_sales"], r["meta"]["as_of"]
        await asyncio.sleep(1)
