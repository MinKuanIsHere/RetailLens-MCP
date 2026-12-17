"""Per-request state. Everything lives in contextvars, never module globals,
so concurrent requests cannot see each other's principal or request_id."""
from contextvars import ContextVar

current_principal: ContextVar = ContextVar("current_principal", default=None)
client_request_id: ContextVar = ContextVar("client_request_id", default=None)
current_request_id: ContextVar = ContextVar("current_request_id", default=None)
rows_returned: ContextVar = ContextVar("rows_returned", default=None)
current_tool: ContextVar = ContextVar("current_tool", default=None)
