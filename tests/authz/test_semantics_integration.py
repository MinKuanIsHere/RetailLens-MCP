"""Definitions on sales numbers and the ask-back backstop, over real MCP calls;
expected values from independent SQL."""
from datetime import date

import pytest

from chat_backend import config
from chat_backend.mcp_client import MCPClient
from server.auth import issue_token
from tests.authz.test_integration import ARGS
from tests.conftest import MATRIX, D, client
from tests.eval.semantic_sql import sql_median

BASELINE_URL = "http://localhost:8782/mcp"  # the baseline sales server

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


# ---- ask-back backstop: a manager of several stores who names none is asked which one

async def test_multi_store_manager_without_scope_must_clarify():
    res = await client("mgr_n1n2").call_tool("get_daily_sales_total", {"date": D(1)})
    assert res["error"]["code"] == "NEEDS_CLARIFICATION"
    assert res["error"]["options"] == ["N1", "N2"]


async def test_single_store_without_scope_is_invalid():
    """Defaults are never invented: a single-store manager must still name the store."""
    res = await client("mgr_s3").call_tool("get_daily_sales_total", {"date": D(1)})
    assert res["error"]["code"] == "INVALID_ARG"


# ---- source: every result says which department server and tables it came from

@pytest.mark.parametrize("tool", MATRIX["all_tools"])
async def test_every_tool_result_has_source(tool):
    res = await client("acct_hq").call_tool(tool, ARGS[tool])
    expected = next(d for d, v in MATRIX["departments"].items() if tool in v["tools"])
    assert res["meta"]["source"]["department"]["id"] == expected
    assert res["meta"]["source"]["mcp"] == f"{expected}-mcp"
    assert res["meta"]["source"]["tables"]


async def test_margin_result_has_definitions():
    res = await client("rm_north").call_tool(
        "get_gross_margin", {"region": "north", "start_date": D(7), "end_date": D(1), "level": "region"})
    defs = res["meta"]["definitions"]
    assert defs["gross_margin_rate"]["statistic"] == "ratio"
    assert {"revenue", "cogs", "gross_margin"} <= set(defs)


# ---- baseline instance (GUIDANCE=off): the "before" condition of the experiment

async def test_baseline_server_hides_semantics():
    c = MCPClient(issue_token("acct_hq"), url=BASELINE_URL)
    stats = await c.call_tool("get_sales_statistics", {"region": "north", "start_date": D(7), "end_date": D(1)})
    assert "definitions" not in stats["meta"]
    assert {"avg_daily_sales", "median_daily_sales"} <= set(stats["data"])


@pytest.mark.parametrize("dept,tool", [("sales", "get_sales_statistics"), ("fin", "get_gross_margin")])
async def test_baseline_hides_source_and_definitions(dept, tool):
    c = MCPClient(issue_token("acct_hq"), url=config.MCP_URLS["baseline"][dept])
    res = await c.call_tool(tool, ARGS[tool])
    assert "data" in res
    assert "source" not in res["meta"] and "definitions" not in res["meta"]
