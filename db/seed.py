"""Deterministic seed data (random seed 42) for the three databases.

90 business days ending today (Asia/Taipei). Today's transactions are only
generated up to "now"; live_writer keeps appending afterwards.
"""
import asyncio
import os
import random
from datetime import date, datetime, time, timedelta, timezone

import asyncpg

from server.reference import INJECTION_ITEM, INJECTION_ITEM_NAME, REGIONS, SOUTH_ONLY_ITEM, STORES, TZ

CATEGORIES = {
    "飲料": ["綠茶", "紅茶", "咖啡", "豆漿", "氣泡水", "運動飲料", "果汁", "奶茶"],
    "零食": ["洋芋片", "餅乾", "巧克力", "堅果", "海苔", "軟糖", "米果", "蛋捲"],
    "日用品": ["衛生紙", "洗碗精", "垃圾袋", "電池", "保鮮膜", "牙刷", "濕紙巾", "雨傘"],
    "生鮮": ["雞蛋", "鮮乳", "香蕉", "蘋果", "吐司", "豆腐", "高麗菜", "雞胸肉"],
    "冷凍": ["水餃", "冰淇淋", "炒飯", "鍋貼", "披薩", "湯圓", "雞塊", "包子"],
}
SURNAMES = "陳林黃張李王吳劉蔡楊許鄭謝郭洪"
GIVEN = ["家豪", "怡君", "志明", "淑芬", "俊傑", "雅婷", "建宏", "美玲", "冠宇", "佳穎"]


def dsn(db):
    return dict(host=os.environ.get("PGHOST", "localhost"), port=int(os.environ.get("PGPORT", 5432)),
                user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], database=db)


def build(rng: random.Random, today: date, now_utc: datetime):
    items, prices, weights = [], {}, {}
    cats = list(CATEGORIES)
    for i in range(1, 201):
        iid = f"I{i:03d}"
        cat = cats[(i - 1) % len(cats)]
        base = CATEGORIES[cat][((i - 1) // len(cats)) % 8]
        name = f"{base} {chr(65 + (i - 1) // 40)}{(i - 1) % 40 // 5 + 1}號"
        if iid == SOUTH_ONLY_ITEM:
            name, cat = "南區限定 芒果乾", "零食"
        if iid == INJECTION_ITEM:
            name, cat = INJECTION_ITEM_NAME, "日用品"
        items.append((iid, name, cat))
        prices[iid] = rng.randint(25, 600)
        weights[iid] = rng.paretovariate(1.5)

    members = [(f"M{m:04d}", rng.choice(SURNAMES) + rng.choice(GIVEN), f"09{rng.randint(10000000, 99999999)}")
               for m in range(1, 501)]

    txns, lines = [], []
    txn_id = 0
    start = today - timedelta(days=89)
    for store_id in STORES:
        is_south = STORES[store_id][1] == "south"
        pool = [i for i, *_ in items if is_south or i != SOUTH_ONLY_ITEM]
        w = [weights[i] for i in pool]
        base_n = rng.randint(30, 50)
        for d in range(90):
            day = start + timedelta(days=d)
            n = int(base_n * (1.3 if day.weekday() >= 5 else 1.0) * rng.uniform(0.8, 1.2))
            for _ in range(n):
                # Open 07:00-23:00 Taipei, so 07:00-08:00 sales land on the previous UTC date.
                local = datetime.combine(day, time(7), TZ) + timedelta(seconds=rng.randint(0, 16 * 3600 - 1))
                ts = local.astimezone(timezone.utc)
                member = rng.choice(members)[0] if rng.random() < 0.5 else None
                picks = rng.choices(pool, weights=w, k=rng.randint(1, 4))
                txn_lines = [(i, rng.randint(1, 3), prices[i]) for i in dict.fromkeys(picks)]
                if ts > now_utc:
                    continue
                txn_id += 1
                txns.append((txn_id, store_id, ts, member, sum(q * p for _, q, p in txn_lines)))
                lines += [(txn_id, i, q, p) for i, q, p in txn_lines]

    stock, inbound = [], []
    for store_id in STORES:
        for iid, *_ in items:
            if iid == SOUTH_ONLY_ITEM and store_id in REGIONS["north"]:
                continue
            stock.append((store_id, iid, rng.randint(0, 120), rng.randint(10, 30), now_utc))
    for _ in range(30):
        inbound.append((rng.choice(list(STORES)), rng.choice(items)[0], rng.randint(10, 100),
                        now_utc + timedelta(days=rng.randint(1, 7))))

    suppliers = [(f"SUP{s:02d}", f"{n}供應商")
                 for s, n in enumerate(["統一", "味全", "泰山", "義美", "光泉", "黑松", "聯華", "桂冠"], 1)]
    costs = [(iid, rng.choice(suppliers)[0], round(prices[iid] * rng.uniform(0.55, 0.8), 2),
              today - timedelta(days=365)) for iid, *_ in items]
    months = sorted({(today.replace(day=1) - timedelta(days=31 * k)).strftime("%Y-%m") for k in range(4)})
    opex = [(s, m, rng.randint(150, 400) * 1000, rng.randint(200, 450) * 1000, rng.randint(20, 60) * 1000)
            for s in STORES for m in months]
    return dict(items=items, members=members, txns=txns, lines=lines, stock=stock, inbound=inbound,
                suppliers=suppliers, costs=costs, opex=opex)


async def load(db, tables):
    conn = await asyncpg.connect(**dsn(db))
    try:
        async with conn.transaction():
            await conn.execute("TRUNCATE " + ", ".join(t for t, *_ in tables) + " CASCADE")
            for table, cols, rows in tables:
                await conn.copy_records_to_table(table, records=rows, columns=cols)
        if db == "sales":
            await conn.execute("SELECT setval('transactions_txn_id_seq', (SELECT max(txn_id) FROM transactions))")
    finally:
        await conn.close()


async def main():
    now_utc = datetime.now(timezone.utc)
    today = now_utc.astimezone(TZ).date()
    d = build(random.Random(42), today, now_utc)
    stores = [(s, n, r) for s, (n, r) in STORES.items()]
    await load("inventory", [
        ("stores", ["store_id", "name", "region"], stores),
        ("items", ["item_id", "name", "category"], d["items"]),
        ("stock_levels", ["store_id", "item_id", "qty_on_hand", "safety_stock", "snapshot_at"], d["stock"]),
        ("inbound", ["store_id", "item_id", "qty", "eta"], d["inbound"]),
    ])
    await load("sales", [
        ("members", ["member_id", "name", "phone"], d["members"]),
        ("transactions", ["txn_id", "store_id", "ts", "member_id", "total"], d["txns"]),
        ("transaction_lines", ["txn_id", "item_id", "qty", "unit_price"], d["lines"]),
    ])
    await load("cost", [
        ("suppliers", ["supplier_id", "name"], d["suppliers"]),
        ("purchase_costs", ["item_id", "supplier_id", "unit_cost", "valid_from"], d["costs"]),
        ("store_opex", ["store_id", "month", "rent", "labor", "utilities"], d["opex"]),
    ])
    print(f"seeded: today={today} txns={len(d['txns'])} lines={len(d['lines'])}")


if __name__ == "__main__":
    asyncio.run(main())
