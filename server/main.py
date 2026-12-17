"""ASGI entrypoint: JWT check -> FastMCP (tool filtering, authz, audit inside)."""
import json

from server import auth
from server.context import client_request_id, current_principal
from server.mcp_app import mcp
from server.tools import business, composite, cost, inventory, sales  # noqa: F401  (registers tools)


async def _send_json(send, status: int, body: dict) -> None:
    payload = json.dumps(body).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"www-authenticate", b"Bearer")]})
    await send({"type": "http.response.body", "body": payload})


class AuthMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if scope["path"] == "/health":
            return await _send_json(send, 200, {"ok": True})
        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        authz = headers.get("authorization", "")
        if not authz.startswith("Bearer "):
            return await _send_json(send, 401, {"error": {"code": "UNAUTHENTICATED", "message": "missing token"}})
        try:
            principal = auth.verify_token(authz[7:])
        except auth.AuthError as e:
            return await _send_json(send, 401, {"error": {"code": "UNAUTHENTICATED", "message": str(e)}})
        current_principal.set(principal)
        client_request_id.set(headers.get("x-request-id"))
        await self.app(scope, receive, send)


app = AuthMiddleware(mcp.streamable_http_app())
