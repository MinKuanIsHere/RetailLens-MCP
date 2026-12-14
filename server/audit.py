"""One JSON line per tool call: user, role, tool, args, rows, duration."""
import json
import os
import sys
from datetime import datetime, timezone

_PATH = os.environ.get("AUDIT_LOG")


def record(**fields) -> None:
    line = json.dumps({"ts": datetime.now(timezone.utc).isoformat(), **fields}, ensure_ascii=False, default=str)
    print(line, file=sys.stdout, flush=True)
    if _PATH:
        with open(_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
