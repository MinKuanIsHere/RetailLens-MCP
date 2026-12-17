"""Which department this server is, which tools it hosts, and where each tool's data comes from."""
import os
from pathlib import Path

import yaml

DEPARTMENTS: dict = yaml.safe_load((Path(__file__).parent / "departments.yaml").read_text())
# Default "sales" so a single server started without DEPARTMENT still serves the core sales tools.
DEPARTMENT: str = os.environ.get("DEPARTMENT", "sales")
if DEPARTMENT not in DEPARTMENTS:
    raise RuntimeError(f"unknown DEPARTMENT={DEPARTMENT!r}; expected one of {sorted(DEPARTMENTS)}")
TOOLS_HERE: set[str] = set(DEPARTMENTS[DEPARTMENT]["tools"])


def tool_department(tool: str) -> str:
    """The department whose server hosts `tool`; KeyError if none does."""
    for dept, d in DEPARTMENTS.items():
        if tool in d["tools"]:
            return dept
    raise KeyError(tool)


def source_for(tool: str) -> dict:
    """Where a tool's numbers come from, for meta.source."""
    dept = tool_department(tool)
    d = DEPARTMENTS[dept]
    return {"department": {"id": dept, **d["label"]}, "mcp": f"{dept}-mcp",
            "databases": list(d["databases"]), "tables": list(d["tools"][tool])}
