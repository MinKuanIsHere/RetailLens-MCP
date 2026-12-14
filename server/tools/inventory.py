from server.common import ToolFail, envelope, jitter, today
from server.db import fetch
from server.mcp_app import mcp


@mcp.tool()
async def get_stock_level(store_id: str, item_id: str | None = None) -> dict:
    """查詢門市目前庫存（最新快照）。
    用途：某門市某品項（或全部品項）的現有量。不適用：銷售、週轉、成本問題。
    參數：store_id 門市代碼（N1–N3 北區、S1–S3 南區）；item_id 品項代碼如 I001，省略則回傳全部品項。
    回傳欄位：qty_on_hand 現有量（件）、safety_stock 安全庫存（件）、snapshot_at 快照時間。"""
    await jitter()
    sql = ("SELECT s.item_id, i.name, s.qty_on_hand, s.safety_stock, s.snapshot_at FROM stock_levels s "
           "JOIN items i USING (item_id) WHERE s.store_id = $1 AND ($2::text IS NULL OR s.item_id = $2) "
           "ORDER BY s.item_id")
    rows = await fetch("inventory", sql, store_id, item_id)
    if item_id and not rows:
        raise ToolFail("NOT_FOUND", f"門市 {store_id} 沒有品項 {item_id} 的庫存紀錄（可能未在該門市販售）")
    for r in rows:
        r["snapshot_at"] = r["snapshot_at"].isoformat()
    return envelope(rows, "stock_level", {"store_ids": [store_id]}, len(rows), date=str(today()))


@mcp.tool()
async def list_low_stock(store_id: str) -> dict:
    """列出門市中「現有量低於安全庫存」的品項，依缺口大小排序。
    用途：補貨、缺貨風險。不適用：查單一品項庫存（用 get_stock_level）。
    回傳欄位：qty_on_hand 現有量、safety_stock 安全庫存、shortfall 缺口（件）。"""
    await jitter()
    sql = ("SELECT s.item_id, i.name, s.qty_on_hand, s.safety_stock, s.safety_stock - s.qty_on_hand AS shortfall "
           "FROM stock_levels s JOIN items i USING (item_id) WHERE s.store_id = $1 AND s.qty_on_hand < s.safety_stock "
           "ORDER BY shortfall DESC, s.item_id")
    rows = await fetch("inventory", sql, store_id)
    return envelope(rows, "low_stock", {"store_ids": [store_id]}, len(rows), date=str(today()))
