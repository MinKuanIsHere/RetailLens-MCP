"""FastMCP subclass that enforces policy on tools/list and tools/call."""
import json
import time
import uuid
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import ValidationError

from server import audit, guidance, policy
from server.departments import DEPARTMENT, DEPARTMENTS, TOOLS_HERE
from server.common import ToolFail, validate_args
from server.context import client_request_id, current_principal, current_request_id, current_tool, rows_returned


def _error(code: str, message: str, details: dict | None = None) -> ToolError:
    return ToolError(json.dumps({"error": {"code": code, "message": message, **(details or {})}}, ensure_ascii=False))


def _outcome(code: str) -> str:
    return "clarify" if code == "NEEDS_CLARIFICATION" else "error"


class RetailLensMCP(FastMCP):
    async def list_tools(self):
        p = current_principal.get()
        # Guidance is added only after RBAC and department filtering, so it never reveals a hidden tool.
        return [t.model_copy(update={"description": guidance.describe(t.name, t.description or "", p.role)})
                for t in await super().list_tools()
                if policy.can_use_tool(p, t.name) and t.name in TOOLS_HERE]

    async def call_tool(self, name: str, arguments: dict[str, Any]):
        p = current_principal.get()
        rid = client_request_id.get() or f"req_{uuid.uuid4().hex[:12]}"
        current_request_id.set(rid)
        rows_returned.set(None)
        current_tool.set(name)
        start = time.perf_counter()
        outcome, code = "ok", None
        try:
            if name not in TOOLS_HERE:
                raise policy.Forbidden(f"工具 {name} 不在{DEPARTMENTS[DEPARTMENT]['label']['zh']} MCP")
            validate_args(arguments)
            policy.authorize(p, name, arguments)
            return await super().call_tool(name, arguments)
        except ToolFail as e:
            outcome, code = _outcome(e.code), e.code
            raise _error(e.code, e.message, e.details)
        except policy.Forbidden as e:
            outcome, code = "denied", "FORBIDDEN"
            raise _error("FORBIDDEN", str(e))
        except ToolError as e:
            cause = e.__cause__
            if isinstance(cause, ToolFail):
                outcome, code = _outcome(cause.code), cause.code
                raise _error(cause.code, cause.message, cause.details)
            outcome, code = "error", "INVALID_ARG" if isinstance(cause, ValidationError) else "INTERNAL"
            raise _error(code, str(cause or e)[:300])
        finally:
            audit.record(request_id=rid, user=p.user_id if p else None, role=p.role if p else None,
                         tool=name, args=arguments, outcome=outcome, error_code=code,
                         rows=rows_returned.get(), duration_ms=round((time.perf_counter() - start) * 1000, 1))


mcp = RetailLensMCP("RetailLens", host="0.0.0.0", stateless_http=True, json_response=True)
