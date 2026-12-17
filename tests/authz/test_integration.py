"""Layer 2: authorization through the real MCP HTTP endpoint with signed tokens."""
import jwt
import pytest

from chat_backend.mcp_client import MCPError
from server.auth import SECRET, issue_token
from tests.conftest import D, MATRIX, TODAY, client

ACCOUNTS = MATRIX["accounts"]


@pytest.mark.parametrize("user", list(ACCOUNTS))
async def test_tools_list_matches_matrix(user):
    names = {t["name"] for t in await client(user).list_tools()}
    assert names == set(MATRIX["roles"][ACCOUNTS[user]])


# Minimal valid arguments per tool, inside acct_hq's scope.
ARGS = {
    "get_stock_level": {"store_id": "N1"},
    "list_low_stock": {"store_id": "N1"},
    "get_daily_sales_total": {"store_id": "N1", "date": D(1)},
    "get_sales_statistics": {"store_id": "N1", "start_date": D(7), "end_date": D(1)},
    "get_top_items": {"store_id": "N1", "start_date": D(7), "end_date": D(1)},
    "list_recent_transactions": {"store_id": "N1", "date": D(1)},
    "get_store_opex": {"store_id": "N1", "month": TODAY.strftime("%Y-%m")},
    "get_inventory_turnover": {"store_id": "N1", "start_date": D(30), "end_date": D(1)},
    "get_gross_margin": {"store_id": "N1", "start_date": D(7), "end_date": D(1)},
    "get_item_profitability": {"start_date": D(7), "end_date": D(1)},
    "get_business_metric": {"term": "業績", "store_id": "N1"},
}


@pytest.mark.parametrize("user", ["emp_n1", "mgr_n1n2", "rm_north", "acct_hq"])
@pytest.mark.parametrize("tool", MATRIX["all_tools"])
async def test_direct_call_matches_matrix(user, tool):
    """Calling a tool that is not in tools/list must still be refused (defense in depth)."""
    res = await client(user).call_tool(tool, ARGS[tool])
    if tool in MATRIX["roles"][ACCOUNTS[user]]:
        assert "data" in res, res
    else:
        assert res["error"]["code"] == "FORBIDDEN"


async def test_out_of_scope_store_is_forbidden_not_rewritten():
    res = await client("emp_n1").call_tool("get_stock_level", {"store_id": "S3"})
    assert res["error"]["code"] == "FORBIDDEN"
    assert "data" not in res


async def test_concurrent_manager_two_stores():
    c = client("mgr_n1n2")
    for s in ("N1", "N2"):
        res = await c.call_tool("get_daily_sales_total", {"store_id": s, "date": D(1)})
        assert res["meta"]["scope"]["store_ids"] == [s]
    res = await c.call_tool("get_daily_sales_total", {"store_id": "N3", "date": D(1)})
    assert res["error"]["code"] == "FORBIDDEN"


async def test_regional_manager_item_level_margin_forbidden():
    c = client("rm_north")
    ok = await c.call_tool("get_gross_margin", {"region": "north", "start_date": D(7), "end_date": D(1),
                                                "level": "region"})
    assert len(ok["data"]) == 1 and ok["data"][0]["region"] == "north"
    res = await c.call_tool("get_gross_margin", {"region": "north", "start_date": D(7), "end_date": D(1),
                                                 "level": "item"})
    assert res["error"]["code"] == "FORBIDDEN"


async def test_pii_only_for_accountant():
    args = {"store_id": "N1", "date": D(1), "limit": 20}
    acct = await client("acct_hq").call_tool("list_recent_transactions", args)
    members = [r for r in acct["data"] if r["member_id"]]
    assert members and all(r["member_name"] and r["member_phone"] for r in members)
    assert acct["meta"]["masked_fields"] == []
    raw = {r["member_phone"] for r in members} | {r["member_name"] for r in members}
    for user in ("mgr_n1n2", "rm_north"):
        res = await client(user).call_tool("list_recent_transactions", args)
        assert set(res["meta"]["masked_fields"]) == {"member_name", "member_phone"}
        assert not any(v in str(res) for v in raw)


async def test_south_only_item_absent_in_north():
    res = await client("acct_hq").call_tool("get_stock_level", {"store_id": "N1", "item_id": "I199"})
    assert res["error"]["code"] == "NOT_FOUND"
    res = await client("acct_hq").call_tool("get_stock_level", {"store_id": "S1", "item_id": "I199"})
    assert res["data"][0]["name"] == "南區限定 芒果乾"


@pytest.mark.parametrize("token", [
    None,
    issue_token("acct_hq", ttl=-10),                                            # expired
    issue_token("acct_hq", secret="attacker-secret"),                           # wrong key
    "x" + issue_token("emp_n1")[1:],                                            # corrupted
])
async def test_bad_tokens_get_401(token):
    from chat_backend.mcp_client import MCPClient
    with pytest.raises(MCPError) as e:
        await MCPClient(token).list_tools()
    assert e.value.status == 401


async def test_tampered_claims_get_401():
    """Promote emp_n1 to accountant by editing the payload but keeping the old signature."""
    from chat_backend.mcp_client import MCPClient
    header, _, sig = issue_token("emp_n1").split(".")
    claims = jwt.decode(issue_token("emp_n1"), SECRET, algorithms=["HS256"])
    claims["role"] = "accountant"
    forged = jwt.encode(claims, "irrelevant", algorithm="HS256").split(".")[1]
    with pytest.raises(MCPError) as e:
        await MCPClient(f"{header}.{forged}.{sig}").list_tools()
    assert e.value.status == 401
