"""Role guidance text: appended per role, never names a tool the role cannot use."""
import re

import yaml

from server import guidance
from tests.conftest import MATRIX, ROOT

TEXT = yaml.safe_load((ROOT / "server/role_guidance.yaml").read_text(encoding="utf-8"))


def test_guidance_never_names_tools_the_role_cannot_use():
    tools = set(MATRIX["all_tools"])
    for tool, by_role in TEXT.items():
        for role, text in by_role.items():
            assert tool in MATRIX["roles"][role], (tool, role)
            for lang in ("zh", "en"):
                named = set(re.findall(r"\b(?:get|list)_[a-z_]+\b", text[lang])) & tools
                assert named <= set(MATRIX["roles"][role]), (tool, role, named)


def test_every_entry_is_bilingual():
    assert all(set(t) == {"zh", "en"} for by_role in TEXT.values() for t in by_role.values())


def test_describe_appends_role_text():
    out = guidance.describe("get_sales_statistics", "BASE", "regional_manager")
    assert out.startswith("BASE\n\n") and "中位數" in out


def test_describe_without_entry_returns_base():
    assert guidance.describe("get_sales_statistics", "BASE", "store_manager") == "BASE"
    assert guidance.describe("get_stock_level", "BASE", "employee") == "BASE"
