"""Role guidance: the same tool described for the caller's role in tools/list.
GUIDANCE=off runs the baseline servers, which list plain descriptions."""
import os
from pathlib import Path

import yaml

GUIDANCE: bool = os.environ.get("GUIDANCE", "on").lower() != "off"
_TEXT: dict = yaml.safe_load((Path(__file__).parent / "role_guidance.yaml").read_text(encoding="utf-8"))


def describe(tool: str, base: str, role: str) -> str:
    text = _TEXT.get(tool, {}).get(role)
    return f"{base}\n\n{text['zh']}" if GUIDANCE and text else base
