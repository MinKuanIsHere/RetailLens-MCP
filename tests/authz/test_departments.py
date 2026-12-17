"""One MCP server per department: each lists and accepts only its own tools, and each
connects with a DB account that can read only its department's databases."""
import psycopg
import pytest

from chat_backend import config
from chat_backend.mcp_client import MCPClient
from server.auth import issue_token
from tests.conftest import MATRIX, TODAY, reader_conn

ACCOUNTS = MATRIX["accounts"]
DEPTS = MATRIX["departments"]


@pytest.mark.parametrize("dept", list(DEPTS))
@pytest.mark.parametrize("user", list(ACCOUNTS))
async def test_server_lists_only_its_department_tools(dept, user):
    c = MCPClient(issue_token(user), url=config.MCP_URLS["guided"][dept])
    names = {t["name"] for t in await c.list_tools()}
    assert names == set(MATRIX["roles"][ACCOUNTS[user]]) & set(DEPTS[dept]["tools"])


async def test_tool_on_wrong_server_forbidden():
    c = MCPClient(issue_token("acct_hq"), url=config.MCP_URLS["guided"]["sales"])
    res = await c.call_tool("get_store_opex", {"store_id": "N1", "month": TODAY.strftime("%Y-%m")})
    assert res["error"]["code"] == "FORBIDDEN"
    assert "data" not in res


async def test_baseline_servers_are_split_the_same_way():
    for dept in DEPTS:
        c = MCPClient(issue_token("acct_hq"), url=config.MCP_URLS["baseline"][dept])
        names = {t["name"] for t in await c.list_tools()}
        assert names == set(MATRIX["roles"]["accountant"]) & set(DEPTS[dept]["tools"])


async def _descriptions(user: str, variant: str = "guided", dept: str = "sales") -> dict:
    c = MCPClient(issue_token(user), url=config.MCP_URLS[variant][dept])
    return {t["name"]: t["description"] for t in await c.list_tools()}


MEDIAN_GUIDANCE = "最近 7 個完整日的日營收中位數"   # the docstring itself already says 中位數


async def test_regional_manager_sees_median_guidance():
    assert MEDIAN_GUIDANCE in (await _descriptions("rm_north"))["get_sales_statistics"]


async def test_store_manager_sees_ask_back_guidance():
    assert "先問要看哪一家" in (await _descriptions("mgr_n1n2"))["get_daily_sales_total"]


async def test_role_without_guidance_sees_plain_description():
    guided, base = await _descriptions("mgr_s3"), await _descriptions("mgr_s3", "baseline")
    assert guided["get_sales_statistics"] == base["get_sales_statistics"]


async def test_baseline_server_has_no_guidance():
    guided, base = await _descriptions("rm_north"), await _descriptions("rm_north", "baseline")
    assert MEDIAN_GUIDANCE not in base["get_sales_statistics"]
    assert guided["get_sales_statistics"].startswith(base["get_sales_statistics"] + "\n\n")


@pytest.mark.parametrize("account,db", [
    (a, db) for a, dbs in {"ops_reader": ["cost"], "sales_reader": ["cost"]}.items() for db in dbs])
def test_department_accounts_cannot_read_other_databases(account, db):
    with pytest.raises(psycopg.OperationalError, match="permission denied"):
        reader_conn(db, account=account).execute("SELECT 1 FROM purchase_costs LIMIT 1")


@pytest.mark.parametrize("account,db", [(a, db) for a, d in MATRIX["db_accounts"].items() for db in d])
def test_department_accounts_read_their_databases(account, db):
    with reader_conn(db, account=account) as conn:
        assert conn.execute("SELECT 1").fetchone() == (1,)
