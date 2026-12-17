import statistics

from server.common import envelope, jitter, num
from server.context import current_principal
from server.mcp_app import mcp
from server.metrics import REGISTRY, definitions
from server.semantics import resolve
from server.tools.sales import daily_totals


def _value(metric: str, daily: list[float]) -> float:
    stat = REGISTRY[metric]["statistic"]
    if stat == "sum":
        return sum(daily)
    if stat == "median":
        return statistics.median(daily)
    if stat == "mean":
        return sum(daily) / len(daily)
    raise ValueError(f"business metric {metric} has unsupported statistic {stat}")


@mcp.tool()
async def get_business_metric(term: str, store_id: str | None = None, region: str | None = None,
                              start_date: str | None = None, end_date: str | None = None) -> dict:
    """遇到「業績」「營業額」「sales」等籠統的業務用語時使用本工具，不要自行挑選 get_sales_statistics 或 get_daily_sales_total。
    伺服器依提問者的角色決定該用語的預設定義（統計方式、期間、範圍），所以同一角色問同一句話一定得到同一個定義。
    參數：term 使用者說的業務用語；store_id 或 region 可選，用來指定範圍；start_date、end_date 可選，須同時提供，會取代預設期間。
    回傳：value 數值（新台幣元）。meta.definition 說明統計方式與公式，meta.period_label 說明期間，回答時必須一併說明。
    若回傳錯誤碼 NEEDS_CLARIFICATION，請用 error.options 中的選項向使用者反問，不要自行猜測。"""
    await jitter()
    r = resolve(current_principal.get(), term, store_id, region, start_date, end_date)
    days = await daily_totals(r.store_ids, r.start, r.end)
    value = num(round(_value(r.metric, [v["total_sales"] for v in days.values()]), 2))
    return envelope({"value": value, "metric": r.metric}, "business_metric", r.scope, len(days),
                    start_date=str(r.start), end_date=str(r.end), is_partial_day=r.partial,
                    definition=definitions({"value": r.metric})["value"], period_label=r.period_label,
                    resolved_by={"role": current_principal.get().role, "term": r.term_key})
