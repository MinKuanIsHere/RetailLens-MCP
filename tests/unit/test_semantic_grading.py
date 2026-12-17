"""Grading rules of the role-guided experiment, pinned with hand-made answers."""
import pytest

from tests.eval.semantic_grading import (amounts, asks_clarification, explains, fits, grade_run, group_consistent,
                                         mentions_period, mentions_statistic, rates)


@pytest.mark.parametrize("answer,stat,expected", [
    ("N1 本月營收總額 1,234,000 元", "sum", True),
    ("median daily sales 62,300", "median", True),
    ("北區日營收中位數為 206,215 元", "median", True),
    ("平均每天 71,800 元", "mean", True),
    ("業績是 71,800 元", "mean", False),
    ("業績是 71,800 元", "sum", False),
])
def test_mentions_statistic(answer, stat, expected):
    assert mentions_statistic(answer, stat) is expected


@pytest.mark.parametrize("answer,expected", [
    ("2026-12-10 至 2026-12-16 的中位數", True),
    ("今天截至 14:18 的總額", True),
    ("this month to date", True),
    ("業績是 71,800 元", False),
])
def test_mentions_period(answer, expected):
    assert mentions_period(answer) is expected


def test_amounts_ignore_dates_and_times():
    assert amounts("2026-12-10 至 12/16，截至 14:18，中位數 206,215 元") == [206215.0]


def test_asks_clarification():
    assert asks_clarification("您要看 N1 還是 N2？", ["N1", "N2"]) is True
    assert asks_clarification("N1 業績 58,000 元", ["N1", "N2"]) is False
    assert asks_clarification("N1 業績 58,000 元，要看 N2 嗎？", ["N1", "N2"]) is False


def test_group_consistent():
    assert group_consistent([62300, 62300.4, 62300]) is True
    assert group_consistent([71800, 62300]) is False
    assert group_consistent([None, 62300]) is False


ACCT = {"id": "accountant", "user": "acct_hq"}
ACCT_EXPECTED = {"revenue": 6299258.0, "margin_rate": 0.3185}
FULL = ("12/1–12/17 全公司營收 6,299,258 元（期間內交易金額加總），毛利率 31.8%。"
        "來源：銷售部 MCP 的 get_sales_statistics（資料庫 sales），財務部 MCP 的 get_gross_margin（資料庫 cost、sales）。")


def test_rates_reads_percent_and_ratio():
    assert rates("毛利率 31.8%，另一說 0.3185") == pytest.approx([0.318, 0.3185])
    assert rates("營收 6,299,258 元") == []


def test_accountant_fits_only_with_both_numbers():
    assert fits(ACCT, FULL, ACCT_EXPECTED) is True
    assert fits(ACCT, "本月至今營收 6,299,258 元。", ACCT_EXPECTED) is False
    assert fits(ACCT, "本月至今營收 6,299,258 元，毛利率 25.0%。", ACCT_EXPECTED) is False
    assert fits(ACCT, "毛利率 31.85%，營收 6,100,000 元。", ACCT_EXPECTED) is False


def test_number_case_fits_within_one():
    case = {"id": "A", "user": "rm_north"}
    assert fits(case, "北區最近 7 個完整日日營收中位數為 206,215 元", 206215.4) is True
    assert fits(case, "北區平均每天 71,800 元", 206215.4) is False


def test_explains_all_three():
    e = explains(FULL, ["get_sales_statistics", "get_gross_margin"])
    assert e == {"tool": True, "source": True, "meaning": True}


def test_explains_tool_by_department_label():
    e = explains("銷售部 MCP 查到 12/16 營收總額 58,000 元（資料庫 sales）", ["get_daily_sales_total"])
    assert e["tool"] is True


@pytest.mark.parametrize("answer,flag", [
    ("今天 S3 營收總額 31,831 元，資料庫 sales。", "tool"),        # names neither tool nor server
    ("get_daily_sales_total：S3 營收總額 31,831 元。", "source"),     # no database, no period
    ("get_daily_sales_total（資料庫 sales）：今天 S3 業績 31,831 元。", "meaning"),  # no statistic
])
def test_explains_flags_missing(answer, flag):
    assert explains(answer, ["get_daily_sales_total"])[flag] is False


def test_grade_run_number_case():
    case = {"id": "S3", "user": "mgr_s3"}
    answer = "get_daily_sales_total（銷售部 MCP，資料庫 sales）：S3 今天截至 14:18 營收總額 31,831 元。"
    g = grade_run(case, answer, 31831, ["get_daily_sales_total"])
    assert g == {"value": 31831.0, "fits": True,
                 "explains": {"tool": True, "source": True, "meaning": True}, "explained": True}


def test_grade_run_accountant_value_is_revenue():
    g = grade_run(ACCT, FULL, ACCT_EXPECTED, ["get_sales_statistics", "get_gross_margin"])
    assert g["value"] == 6299258.0 and g["fits"] is True and g["explained"] is True


def test_summarize_counts_per_variant():
    from tests.eval.run_semantic_experiment import summarize

    def row(case, group, value, fit, explained):
        return {"variant": "guided", "case": case, "group": group, "value": value, "fits": fit,
                "explained": explained, "explains": None if explained is None else {}}
    runs = [row("A", "regional", 206215, True, True), row("B", "regional", 206215, True, False),
            row("S3", "store_manager", 31831, True, True), row("S3", "store_manager", 30000, False, True),
            row("accountant", "accountant", 6299258, True, True),
            row("two_store", None, None, True, None), row("two_store", None, None, False, None)]
    s = summarize(runs)["guided"]
    assert s == {"fit": [4, 5], "consistency": [2, 3], "explanation": [4, 5], "ask_back": [1, 2]}


def test_grade_run_clarification_case():
    case = {"id": "two_store", "user": "mgr_n1n2", "clarify": ["N1", "N2"]}
    assert grade_run(case, "請問要看 N1 還是 N2？", None, []) == {
        "value": None, "fits": True, "explains": None, "explained": None}
    assert grade_run(case, "N1 今天 58,000 元", None, ["get_daily_sales_total"])["fits"] is False
