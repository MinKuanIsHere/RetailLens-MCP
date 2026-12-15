from pathlib import Path

import yaml

from chat_backend.agent import system_prompt
from report.i18n import ACCOUNT_LABEL, EVAL_CATEGORY, LEVEL, ROLE_NAME, tr
from server.auth import ACCOUNTS

ROOT = Path(__file__).resolve().parents[2]


def test_prompt_lang():
    assert "English" in system_prompt("emp_n1", "en")
    assert "繁體中文" in system_prompt("emp_n1")


def test_tr():
    assert tr("en")("a", "甲") == "a" and tr("zh-TW")("a", "甲") == "甲"


def test_labels_cover_all():
    cat = yaml.safe_load((ROOT / "report/data_catalog.yaml").read_text(encoding="utf-8"))
    cols = [c for t in cat.values() for cs in t.values() for c in cs.values()]
    assert all(c.get("desc_en") for c in cols)
    assert {c["level"] for c in cols} <= set(LEVEL["en"])
    roles = {"employee", "store_manager", "regional_manager", "accountant"}
    assert set(ROLE_NAME["en"]) == set(ROLE_NAME["zh-TW"]) == roles
    assert {"單一數值", "統計", "跨庫", "今日未結束", "越權", "語意模糊"} <= set(EVAL_CATEGORY["en"])
    assert set(ACCOUNT_LABEL["en"]) == set(ACCOUNTS)
