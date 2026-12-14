"""Minimal MCP Streamable-HTTP client (JSON-RPC over POST) that attaches a Bearer token.
The server runs stateless, so every request stands alone."""
import json
import os

import httpx

MCP_URL = os.environ.get("MCP_URL", "http://localhost:8765/mcp")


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
