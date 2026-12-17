"""MultiMCPClient routes each call to its department's server and merges tools/list."""
import json

import httpx

from chat_backend.mcp_client import MultiMCPClient

URLS = {"ops": "http://ops/mcp", "sales": "http://sales/mcp", "fin": "http://fin/mcp"}
LISTS = {"ops": ["get_stock_level"], "sales": ["get_daily_sales_total"], "fin": ["get_store_opex"]}


def _transport(seen: list):
    def handler(request: httpx.Request) -> httpx.Response:
        dept = request.url.host
        body = json.loads(request.content)
        seen.append((dept, body["method"], request.headers.get("authorization")))
        if body["method"] == "tools/list":
            result = {"tools": [{"name": n, "description": ""} for n in LISTS[dept]]}
        else:
            text = json.dumps({"data": {"server": dept}, "meta": {}})
            result = {"content": [{"type": "text", "text": text}]}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result})
    return httpx.MockTransport(handler)


async def test_call_tool_posts_to_the_tools_department():
    seen = []
    c = MultiMCPClient("tok", URLS, client=httpx.AsyncClient(transport=_transport(seen)))
    res = await c.call_tool("get_store_opex", {"store_id": "N1"})
    assert res["data"]["server"] == "fin"
    assert seen == [("fin", "tools/call", "Bearer tok")]


async def test_unknown_tool_goes_to_sales():
    seen = []
    c = MultiMCPClient("tok", URLS, client=httpx.AsyncClient(transport=_transport(seen)))
    await c.call_tool("no_such_tool", {})
    assert seen[0][0] == "sales"


async def test_list_tools_merges_and_tags_department():
    seen = []
    c = MultiMCPClient("tok", URLS, client=httpx.AsyncClient(transport=_transport(seen)))
    tools = await c.list_tools()
    assert {(t["name"], t["department"]) for t in tools} == {
        ("get_stock_level", "ops"), ("get_daily_sales_total", "sales"), ("get_store_opex", "fin")}
    assert sorted(d for d, *_ in seen) == ["fin", "ops", "sales"]
