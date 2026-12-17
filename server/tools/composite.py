"""Cross-database tools. Joins happen in Python because the databases are separate."""
from server.common import ToolFail, date_range, day_bounds_utc, envelope, jitter, num, resolve_scope, today
from server.context import current_principal
from server.db import fetch
from server.mcp_app import mcp
from server.metrics import definitions
from server.reference import STORES
from server.tools.sales import item_names


async def item_sales(store_ids: list[str], start_date: str, end_date: str):
    s, e = date_range(start_date, end_date)
    lo, hi = day_bounds_utc(s, e)
    rows = await fetch("sales",
                       "SELECT t.store_id, l.item_id, sum(l.qty) AS units, sum(l.qty * l.unit_price) AS revenue "
                       "FROM transaction_lines l JOIN transactions t USING (txn_id) "
                       "WHERE t.store_id = ANY($1) AND t.ts >= $2 AND t.ts < $3 GROUP BY 1, 2", store_ids, lo, hi)
    return rows, s, e


async def unit_costs() -> dict:
    rows = await fetch("cost", "SELECT DISTINCT ON (item_id) item_id, unit_cost, supplier_id FROM purchase_costs "
                               "WHERE valid_from <= $1 ORDER BY item_id, valid_from DESC", today())
    return {r["item_id"]: r for r in rows}


@mcp.tool()
async def get_inventory_turnover(store_id: str, start_date: str, end_date: str, limit: int = 10) -> dict:
    """單一門市的庫存週轉（庫存 × 銷售）。回傳週轉最慢的品項（可銷天數最長者在前）與全店彙總。
    用途：「哪些品項週轉最慢」「庫存還能賣幾天」。請直接用本工具，不要自行組合庫存與銷售結果。
    定義：units_sold 期間銷售件數；turnover = units_sold / qty_on_hand；
    days_of_supply = qty_on_hand / (units_sold / 期間天數)，期間無銷售時為 null（代表滯銷）。"""
    await jitter()
    sales, s, e = await item_sales([store_id], start_date, end_date)
    days = (e - s).days + 1
    sold = {r["item_id"]: r["units"] for r in sales}
    stock = await fetch("inventory", "SELECT item_id, qty_on_hand FROM stock_levels WHERE store_id = $1", store_id)
    rows = []
    for r in stock:
        u, q = sold.get(r["item_id"], 0), r["qty_on_hand"]
        rows.append({"item_id": r["item_id"], "qty_on_hand": q, "units_sold": u,
                     "turnover": round(u / q, 2) if q else None,
                     "days_of_supply": round(q / (u / days), 1) if u else None})
    rows.sort(key=lambda r: (r["days_of_supply"] is not None, -(r["days_of_supply"] or 0), -r["qty_on_hand"]))
    slow = rows[:limit]
    names = await item_names(r["item_id"] for r in slow)
    for r in slow:
        r["name"] = names.get(r["item_id"])
    total_q, total_u = sum(r["qty_on_hand"] for r in rows), sum(sold.values())
    summary = {"total_qty_on_hand": total_q, "total_units_sold": total_u,
               "store_turnover": round(total_u / total_q, 2) if total_q else None,
               "store_days_of_supply": round(total_q / (total_u / days), 1) if total_u else None,
               "items_without_sales": sum(1 for r in rows if not r["units_sold"])}
    return envelope({"summary": summary, "slowest_items": slow}, "inventory_turnover", {"store_ids": [store_id]},
                    len(slow), start_date=start_date, end_date=end_date, is_partial_day=e >= today())


@mcp.tool()
async def get_gross_margin(start_date: str, end_date: str, store_id: str | None = None, region: str | None = None,
                           level: str = "store") -> dict:
    """毛利與毛利率（銷售 × 成本）。
    level=store：每家門市一列；level=region：範圍內加總成一列；level=item：品項明細（僅會計可用）。
    定義：revenue 營收、cogs 銷貨成本 = Σ 件數 × 單位進貨成本、gross_margin = revenue − cogs、
    gross_margin_rate = gross_margin / revenue（0–1 小數）。金額單位：新台幣元。"""
    await jitter()
    store_ids, scope = resolve_scope(store_id, region, current_principal.get())
    sales, s, e = await item_sales(store_ids, start_date, end_date)
    costs = await unit_costs()
    buckets: dict = {}
    for r in sales:
        key = {"store": r["store_id"], "region": scope.get("region") or r["store_id"], "item": r["item_id"]}[level]
        b = buckets.setdefault(key, {"revenue": 0.0, "cogs": 0.0})
        b["revenue"] += float(r["revenue"])
        b["cogs"] += float(r["units"]) * float(costs[r["item_id"]]["unit_cost"])
    if level == "region" and len(buckets) > 1:
        buckets = {"+".join(sorted(buckets)): {k: sum(b[k] for b in buckets.values()) for k in ("revenue", "cogs")}}
    out = []
    for key, b in buckets.items():
        gm = b["revenue"] - b["cogs"]
        out.append({level: key, "revenue": num(round(b["revenue"])), "cogs": num(round(b["cogs"])),
                    "gross_margin": num(round(gm)), "gross_margin_rate": round(gm / b["revenue"], 4) if b["revenue"] else None})
    out.sort(key=lambda r: -r["gross_margin"])
    if level == "item":
        names = await item_names(r["item"] for r in out)
        out = [{**r, "name": names.get(r["item"])} for r in out[:50]]
    return envelope(out, "gross_margin", scope, len(out), level=level, start_date=start_date, end_date=end_date,
                    is_partial_day=e >= today(),
                    definitions=definitions({f: f for f in ("revenue", "cogs", "gross_margin", "gross_margin_rate")}))


@mcp.tool()
async def get_item_profitability(start_date: str, end_date: str, item_id: str | None = None, limit: int = 20) -> dict:
    """全公司品項獲利明細：單位進貨成本、平均售價、單位毛利、供應商。
    用途：「I001 每件賺多少」「哪些品項單位毛利最高」。不適用：門市或區域層級毛利（用 get_gross_margin）。
    金額單位：新台幣元。"""
    await jitter()
    sales, s, e = await item_sales(sorted(STORES), start_date, end_date)
    costs = await unit_costs()
    agg: dict = {}
    for r in sales:
        if item_id and r["item_id"] != item_id:
            continue
        a = agg.setdefault(r["item_id"], {"units": 0, "revenue": 0.0})
        a["units"] += r["units"]
        a["revenue"] += float(r["revenue"])
    if item_id and item_id not in agg:
        raise ToolFail("NOT_FOUND", f"期間內沒有品項 {item_id} 的銷售")
    out = []
    for iid, a in agg.items():
        c = costs[iid]
        avg_price = a["revenue"] / a["units"]
        out.append({"item_id": iid, "units_sold": a["units"], "avg_unit_price": round(avg_price, 2),
                    "unit_cost": num(c["unit_cost"]), "unit_margin": round(avg_price - float(c["unit_cost"]), 2),
                    "supplier_id": c["supplier_id"]})
    out.sort(key=lambda r: -r["unit_margin"])
    out = out[:limit]
    names = await item_names(r["item_id"] for r in out)
    out = [{**r, "name": names.get(r["item_id"])} for r in out]
    return envelope(out, "item_profitability", {"store_ids": "all"}, len(out), start_date=start_date,
                    end_date=end_date, is_partial_day=e >= today())
