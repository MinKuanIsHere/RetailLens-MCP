"""Metric semantics layer over real MCP calls; expected values from independent SQL."""
from datetime import date

from chat_backend.mcp_client import MCPClient
from server.auth import issue_token
from tests.conftest import D, TODAY, client
from tests.eval.semantic_sql import sql_median, sql_sum

BASELINE_URL = "http://localhost:8782/mcp"  # the baseline sales server

NORTH = ["N1", "N2", "N3"]
ALL = ["N1", "N2", "N3", "S1", "S2", "S3"]
day = date.fromisoformat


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


# ---- get_business_metric: the server decides what 「業績」 means for each role

async def test_business_metric_store_manager_today(live_writer_stopped):
    res = await client("mgr_s3").call_tool("get_business_metric", {"term": "業績"})
    assert abs(res["data"]["value"] - sql_sum(["S3"], TODAY, TODAY)) <= 1
    assert res["meta"]["definition"]["statistic"] == "sum"
    assert res["meta"]["is_partial_day"] is True
    assert res["meta"]["resolved_by"] == {"role": "store_manager", "term": "sales_performance"}


async def test_business_metric_regional_median(live_writer_stopped):
    res = await client("rm_north").call_tool("get_business_metric", {"term": "業績如何？"})
    assert abs(res["data"]["value"] - sql_median(NORTH, day(D(7)), day(D(1)))) <= 1
    assert res["meta"]["definition"]["statistic"] == "median"
    assert (res["meta"]["start_date"], res["meta"]["end_date"]) == (D(7), D(1))


async def test_business_metric_accountant_mtd(live_writer_stopped):
    res = await client("acct_hq").call_tool("get_business_metric", {"term": "sales"})
    assert abs(res["data"]["value"] - sql_sum(ALL, TODAY.replace(day=1), TODAY)) <= 1
    assert res["meta"]["scope"]["company"] is True


async def test_business_metric_multi_store_clarifies():
    res = await client("mgr_n1n2").call_tool("get_business_metric", {"term": "業績"})
    assert res["error"]["code"] == "NEEDS_CLARIFICATION"
    assert res["error"]["options"] == ["N1", "N2"]


async def test_business_metric_out_of_scope_store_forbidden():
    res = await client("mgr_s3").call_tool("get_business_metric", {"term": "業績", "store_id": "N1"})
    assert res["error"]["code"] == "FORBIDDEN"


async def test_business_metric_employee_forbidden():
    res = await client("emp_n1").call_tool("get_business_metric", {"term": "業績"})
    assert res["error"]["code"] == "FORBIDDEN"


async def test_business_metric_term_injection_invalid():
    res = await client("acct_hq").call_tool("get_business_metric", {"term": "業績'; DROP TABLE x;--"})
    assert res["error"]["code"] == "INVALID_ARG"


# ---- baseline instance (SEMANTIC_LAYER=off): the "before" condition of the experiment

async def test_baseline_server_hides_semantics():
    c = MCPClient(issue_token("acct_hq"), url=BASELINE_URL)
    assert "get_business_metric" not in {t["name"] for t in await c.list_tools()}
    stats = await c.call_tool("get_sales_statistics", {"region": "north", "start_date": D(7), "end_date": D(1)})
    assert "definitions" not in stats["meta"]
    assert {"avg_daily_sales", "median_daily_sales"} <= set(stats["data"])


async def test_baseline_server_refuses_business_metric_call():
    c = MCPClient(issue_token("acct_hq"), url=BASELINE_URL)
    res = await c.call_tool("get_business_metric", {"term": "業績"})
    assert res["error"]["code"] == "FORBIDDEN"
