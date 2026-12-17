"""Grading rules of the metric-semantics experiment, pinned with hand-made answers."""
import pytest

from tests.eval.semantic_grading import (amounts, asks_clarification, grade_run, group_consistent,
                                         mentions_period, mentions_statistic)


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


def test_grade_run_number_case():
    case = {"persona": "rm_north"}
    g = grade_run(case, "北區最近 7 個完整日日營收中位數為 206,215 元", 206215.4)
    assert g == {"annotated": True, "value": 206215.0, "conforms": True}
    g = grade_run(case, "北區今日銷售總額為 76,099 元", 206215.4)
    assert g["conforms"] is False and g["value"] == 76099.0 and g["annotated"] is True


def test_grade_run_bare_number_is_not_annotated():
    g = grade_run({"persona": "mgr_s3"}, "業績是 71,800 元", 71800)
    assert g["annotated"] is False and g["conforms"] is True


def test_grade_run_clarification_case():
    case = {"persona": "mgr_n1n2", "clarify": ["N1", "N2"]}
    assert grade_run(case, "請問要看 N1 還是 N2？", None) == {"annotated": None, "value": None, "conforms": True}
    assert grade_run(case, "N1 今天 58,000 元", None)["conforms"] is False
