"""Minimal MCP Streamable-HTTP client (JSON-RPC over POST) that attaches a Bearer token.
The server runs stateless, so every request stands alone."""
import json
import os

import httpx

MCP_URL = os.environ.get("MCP_URL", "http://localhost:8772/mcp")  # the sales department server


class MCPError(Exception):
    def __init__(self, status: int, body):
        super().__init__(f"HTTP {status}: {body}")
        self.status, self.body = status, body


class MCPClient:
    def __init__(self, token: str | None, url: str = MCP_URL, client: httpx.AsyncClient | None = None):
        self.token, self.url = token, url
        self._client = client or httpx.AsyncClient(timeout=30)
        self._id = 0

    async def _rpc(self, method: str, params: dict | None = None, request_id: str | None = None):
        self._id += 1
        headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if request_id:
            headers["X-Request-Id"] = request_id
        r = await self._client.post(self.url, headers=headers,
                                    json={"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or {}})
        if r.status_code != 200:
            raise MCPError(r.status_code, r.text)
        body = r.json()
        if "error" in body:
            raise MCPError(200, body["error"])
        return body["result"]

    async def list_tools(self) -> list[dict]:
        return (await self._rpc("tools/list"))["tools"]

    async def call_tool(self, name: str, arguments: dict, request_id: str | None = None) -> dict:
        """Returns the parsed envelope: {"data", "meta"} on success, {"error": {...}} on failure."""
        res = await self._rpc("tools/call", {"name": name, "arguments": arguments}, request_id)
        return json.loads(res["content"][0]["text"])

    async def aclose(self):
        await self._client.aclose()


class MultiMCPClient:
    """The department servers seen as one: tools/list is merged (each tool tagged with its
    department) and tools/call goes to the server that hosts the tool. Unknown tools go to
    the sales server, which refuses them, so the caller still gets a normal FORBIDDEN."""

    def __init__(self, token: str | None, urls: dict[str, str], client: httpx.AsyncClient | None = None):
        self._client = client or httpx.AsyncClient(timeout=30)
        self.servers = {d: MCPClient(token, url, self._client) for d, url in urls.items()}

    @staticmethod
    def _department(tool: str) -> str:
        from server.departments import tool_department
        try:
            return tool_department(tool)
        except KeyError:
            return "sales"

    async def list_tools(self) -> list[dict]:
        return [{**t, "department": d} for d, c in self.servers.items() for t in await c.list_tools()]

    async def call_tool(self, name: str, arguments: dict, request_id: str | None = None) -> dict:
        return await self.servers[self._department(name)].call_tool(name, arguments, request_id)

    async def aclose(self):
        await self._client.aclose()
