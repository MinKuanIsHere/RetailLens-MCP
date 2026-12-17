import statistics
from datetime import date as Date
from datetime import timedelta

from server import policy
from server.common import day_bounds_utc, date_range, envelope, jitter, num, resolve_scope, today
from server.context import current_principal
from server.db import fetch
from server.mcp_app import mcp
from server.metrics import definitions
from server.reference import TZ

PII_FIELDS = ["member_name", "member_phone"]


async def item_names(item_ids) -> dict:
    rows = await fetch("inventory", "SELECT item_id, name FROM items WHERE item_id = ANY($1)", list(item_ids))
    return {r["item_id"]: r["name"] for r in rows}


async def daily_totals(store_ids: list[str], start: Date, end: Date) -> dict[Date, dict]:
    lo, hi = day_bounds_utc(start, end)
    rows = await fetch("sales",
                       "SELECT (ts AT TIME ZONE 'Asia/Taipei')::date AS d, sum(total) AS total, count(*) AS n "
                       "FROM transactions WHERE store_id = ANY($1) AND ts >= $2 AND ts < $3 GROUP BY 1",
                       store_ids, lo, hi)
    by_day = {r["d"]: {"total_sales": num(r["total"]), "txn_count": r["n"]} for r in rows}
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    return {d: by_day.get(d, {"total_sales": 0, "txn_count": 0}) for d in days}


@mcp.tool()
async def get_daily_sales_total(date: str, store_id: str | None = None, region: str | None = None) -> dict:
    """只回傳「單一營業日」的銷售總額與交易筆數。
    用途：「某天賣了多少」「今天營業額」。不適用：平均、最高/最低日（用 get_sales_statistics）、品項排行。
    參數：date 營業日 YYYY-MM-DD（台北時間切日）；store_id 或 region（north/south）擇一。
    回傳：total_sales 銷售總額（新台幣元，含稅）、txn_count 交易筆數。
    meta.is_partial_day=true 表示當天尚未結束，數字只算到 meta.as_of。
    meta.definitions 說明每個數字的統計方式與計算公式。"""
    await jitter()
    store_ids, scope = resolve_scope(store_id, region, current_principal.get())
    d = Date.fromisoformat(date)
    totals = (await daily_totals(store_ids, d, d))[d]
    return envelope(totals, "daily_sales_total", scope, 1, date=date, is_partial_day=d >= today(),
                    definitions=definitions({"total_sales": "sales_total", "txn_count": "txn_count"}))


@mcp.tool()
async def get_sales_statistics(start_date: str, end_date: str, store_id: str | None = None,
                               region: str | None = None) -> dict:
    """回傳期間內的每日銷售統計：平均日銷售、日銷售中位數、最高日、最低日、期間總額。
    用途：「上週平均每天賣多少」「哪天最好」。不適用：只問單日總額（用 get_daily_sales_total）。
    參數：start_date、end_date 含頭含尾（YYYY-MM-DD，台北時間）；store_id 或 region 擇一。
    回傳金額單位：新台幣元。沒有交易的日子以 0 計入平均與中位數。
    meta.definitions 說明每個數字的統計方式與計算公式。"""
    await jitter()
    store_ids, scope = resolve_scope(store_id, region, current_principal.get())
    s, e = date_range(start_date, end_date)
    days = await daily_totals(store_ids, s, e)
    best = max(days, key=lambda d: days[d]["total_sales"])
    worst = min(days, key=lambda d: days[d]["total_sales"])
    total = sum(v["total_sales"] for v in days.values())
    data = {"days": len(days), "period_total": total, "avg_daily_sales": round(total / len(days), 2),
            "median_daily_sales": num(round(statistics.median(v["total_sales"] for v in days.values()), 2)),
            "max_day": {"date": str(best), "total_sales": days[best]["total_sales"]},
            "min_day": {"date": str(worst), "total_sales": days[worst]["total_sales"]}}
    return envelope(data, "sales_statistics", scope, len(days), start_date=start_date, end_date=end_date,
                    is_partial_day=e >= today(),
                    definitions=definitions({"period_total": "sales_total", "avg_daily_sales": "avg_daily_sales",
                                             "median_daily_sales": "median_daily_sales",
                                             "max_day": "max_daily_sales", "min_day": "min_daily_sales"}))


@mcp.tool()
async def get_top_items(start_date: str, end_date: str, store_id: str | None = None,
                        region: str | None = None, limit: int = 10) -> dict:
    """期間內銷量最高的品項排行（依銷售件數）。
    用途：「賣最好的商品」。不適用：毛利排行（需成本權限）、庫存週轉。
    回傳：units_sold 件數、revenue 營收（新台幣元）。"""
    await jitter()
    store_ids, scope = resolve_scope(store_id, region, current_principal.get())
    s, e = date_range(start_date, end_date)
    lo, hi = day_bounds_utc(s, e)
    rows = await fetch("sales",
                       "SELECT l.item_id, sum(l.qty) AS units_sold, sum(l.qty * l.unit_price) AS revenue "
                       "FROM transaction_lines l JOIN transactions t USING (txn_id) "
                       "WHERE t.store_id = ANY($1) AND t.ts >= $2 AND t.ts < $3 "
                       "GROUP BY l.item_id ORDER BY units_sold DESC, l.item_id LIMIT $4", store_ids, lo, hi, limit)
    names = await item_names(r["item_id"] for r in rows)
    data = [{"rank": i, "item_id": r["item_id"], "name": names.get(r["item_id"]), "units_sold": r["units_sold"],
             "revenue": num(r["revenue"])} for i, r in enumerate(rows, 1)]
    return envelope(data, "top_items", scope, len(data), start_date=start_date, end_date=end_date,
                    is_partial_day=e >= today())


@mcp.tool()
async def list_recent_transactions(store_id: str, date: str, limit: int = 5) -> dict:
    """列出門市某營業日最新的幾筆交易（含會員資訊）。
    用途：「列出 N1 今天最近 5 筆交易」。不適用：銷售總額或統計。
    回傳：txn_id、time（台北時間）、total（新台幣元）、member_id、member_name、member_phone。
    依權限，會員姓名與電話可能被遮蔽為 null，被遮蔽的欄位列在 meta.masked_fields。"""
    await jitter()
    d = Date.fromisoformat(date)
    lo, hi = day_bounds_utc(d, d)
    rows = await fetch("sales",
                       "SELECT t.txn_id, t.ts, t.total, t.member_id, m.name AS member_name, m.phone AS member_phone "
                       "FROM transactions t LEFT JOIN members m USING (member_id) "
                       "WHERE t.store_id = $1 AND t.ts >= $2 AND t.ts < $3 ORDER BY t.ts DESC LIMIT $4",
                       store_id, lo, hi, limit)
    rows = [{"txn_id": r["txn_id"], "time": r["ts"].astimezone(TZ).strftime("%H:%M:%S"), "total": num(r["total"]),
             "member_id": r["member_id"], "member_name": r["member_name"], "member_phone": r["member_phone"]}
            for r in rows]
    rows, masked = policy.mask_rows(current_principal.get(), rows, PII_FIELDS)
    return envelope(rows, "recent_transactions", {"store_ids": [store_id]}, len(rows), masked, date=date,
                    is_partial_day=d >= today())
