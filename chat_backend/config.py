import os

MODEL = os.environ.get("AGENT_MODEL", "claude-haiku-5-5")
MCP_URL = os.environ.get("MCP_URL", "http://localhost:8765/mcp")
CLAUDE_BIN = os.environ.get("CLAUDE_BIN", "claude")
AGENT_TIMEOUT_SEC = int(os.environ.get("AGENT_TIMEOUT_SEC", 180))
AUDIT_LOG = os.environ.get("AUDIT_LOG", os.path.join(os.path.dirname(__file__), "..", "logs", "audit.jsonl"))
