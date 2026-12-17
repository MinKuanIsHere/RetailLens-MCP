import os

MODEL = os.environ.get("AGENT_MODEL", "claude-haiku-5-5")
_PORTS = {"guided": {"ops": 8771, "sales": 8772, "fin": 8773},
          "baseline": {"ops": 8781, "sales": 8782, "fin": 8783}}  # baseline: GUIDANCE=off
# One MCP server per department; override one with e.g. MCP_URL_GUIDED_FIN.
MCP_URLS = {v: {d: os.environ.get(f"MCP_URL_{v.upper()}_{d.upper()}", f"http://localhost:{p}/mcp")
                for d, p in ports.items()} for v, ports in _PORTS.items()}
MCP_URL = MCP_URLS["guided"]["sales"]
MCP_URL_BASELINE = MCP_URLS["baseline"]["sales"]
CLAUDE_BIN = os.environ.get("CLAUDE_BIN", "claude")
AGENT_TIMEOUT_SEC = int(os.environ.get("AGENT_TIMEOUT_SEC", 180))
_LOGS = os.environ.get("AUDIT_LOG_DIR", os.path.join(os.path.dirname(__file__), "..", "logs"))
AUDIT_LOGS = [os.path.join(_LOGS, f"audit-{d}.jsonl") for d in ("ops", "sales", "fin")]  # one per guided server
