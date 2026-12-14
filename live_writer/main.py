"""Simulates an open store by appending one transaction for today every INTERVAL_SEC.
Uses the `writer` DB account, which the MCP server never receives."""
import asyncio
import os
import random
from datetime import datetime, timezone

import asyncpg

from db.seed import dsn
from server.reference import SOUTH_ONLY_ITEM, STORES


async def main():
    rng = random.Random()
    interval = float(os.environ.get("INTERVAL_SEC", 10))
    sales = await asyncpg.connect(**dsn("sales"))
    prices = {r["item_id"]: r["p"] for r in await sales.fetch(
        "SELECT item_id, max(unit_price) p FROM transaction_lines WHERE item_id <> $1 GROUP BY item_id",
        SOUTH_ONLY_ITEM)}
    items = sorted(prices)
    members = [r["member_id"] for r in await sales.fetch("SELECT member_id FROM members")]
    while True:
        store = rng.choice(list(STORES))
        lines = [(i, rng.randint(1, 3), prices[i]) for i in set(rng.sample(items, rng.randint(1, 3)))]
        member = rng.choice(members) if rng.random() < 0.5 else None  # same member share as the seed data
        async with sales.transaction():
            txn_id = await sales.fetchval(
                "INSERT INTO transactions (store_id, ts, member_id, total) VALUES ($1, $2, $3, $4) RETURNING txn_id",
                store, datetime.now(timezone.utc), member, sum(q * p for _, q, p in lines))
            await sales.executemany("INSERT INTO transaction_lines VALUES ($1, $2, $3, $4)",
                                    [(txn_id, i, q, p) for i, q, p in lines])
        print(f"live_writer: txn {txn_id} @ {store}", flush=True)
        await asyncio.sleep(interval)


if __name__ == "__main__":
    asyncio.run(main())
