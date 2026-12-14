from server.common import ToolFail, envelope, jitter, num
from server.db import fetch
from server.mcp_app import mcp


@mcp.tool()
async def get_store_opex(store_id: str, month: str) -> dict:
    """門市某月份的營運費用：租金、人事、水電。
    用途：「N1 這個月的租金」。不適用：毛利、銷售。
    參數：month 為 YYYY-MM。回傳金額單位：新台幣元。"""
    await jitter()
    rows = await fetch("cost", "SELECT rent, labor, utilities FROM store_opex WHERE store_id = $1 AND month = $2",
                       store_id, month)
    if not rows:
        raise ToolFail("NOT_FOUND", f"沒有 {store_id} {month} 的營運費用資料")
    r = {k: num(v) for k, v in rows[0].items()}
    r["total_opex"] = r["rent"] + r["labor"] + r["utilities"]
    return envelope(r, "store_opex", {"store_ids": [store_id]}, 1, month=month)
