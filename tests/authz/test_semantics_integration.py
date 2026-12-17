"""Metric semantics layer over real MCP calls; expected values from independent SQL."""
from datetime import date

from tests.conftest import D, client
from tests.eval.semantic_sql import sql_median

NORTH = ["N1", "N2", "N3"]


async def test_statistics_returns_median_matching_sql():
    res = await client("rm_north").call_tool(
        "get_sales_statistics", {"region": "north", "start_date": D(7), "end_date": D(1)})
    expected = sql_median(NORTH, date.fromisoformat(D(7)), date.fromisoformat(D(1)))
    assert abs(res["data"]["median_daily_sales"] - expected) <= 1


async def test_sales_tools_carry_definitions():
    stats = await client("rm_north").call_tool(
        "get_sales_statistics", {"region": "north", "start_date": D(7), "end_date": D(1)})
    assert stats["meta"]["definitions"]["median_daily_sales"]["statistic"] == "median"
    assert stats["meta"]["definitions"]["avg_daily_sales"]["statistic"] == "mean"
    total = await client("rm_north").call_tool("get_daily_sales_total", {"store_id": "N1", "date": D(1)})
    assert total["meta"]["definitions"]["total_sales"]["statistic"] == "sum"
