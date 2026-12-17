"""Resolving vague business terms to each role's default metric definition (pure logic)."""
from datetime import date

import pytest

from server.auth import ACCOUNTS, Principal
from server.common import ToolFail
from server.semantics import resolve

T = date(2026, 12, 17)


def P(user: str) -> Principal:
    a = ACCOUNTS[user]
    return Principal(user, a["role"], frozenset(a["store_ids"]), a["region"])


def test_store_manager_single_store_gets_today_total():
    r = resolve(P("mgr_s3"), "業績如何？", today=T)
    assert (r.metric, r.start, r.end, r.partial, r.store_ids) == ("sales_total", T, T, True, ["S3"])


def test_regional_manager_gets_median_last_7_full_days():
    r = resolve(P("rm_north"), "業績", today=T)
    assert (r.metric, r.start, r.end, r.partial, r.store_ids) == (
        "median_daily_sales", date(2026, 12, 10), date(2026, 12, 16), False, ["N1", "N2", "N3"])


def test_accountant_gets_month_to_date_company_total():
    r = resolve(P("acct_hq"), "sales", today=T)
    assert (r.metric, r.start, r.end, r.partial) == ("sales_total", date(2026, 12, 1), T, True)
    assert r.scope.get("company") is True and len(r.store_ids) == 6


def test_multi_store_manager_must_clarify():
    with pytest.raises(ToolFail) as e:
        resolve(P("mgr_n1n2"), "業績", today=T)
    assert e.value.code == "NEEDS_CLARIFICATION" and e.value.details["options"] == ["N1", "N2"]


def test_multi_store_manager_with_store_resolves():
    assert resolve(P("mgr_n1n2"), "業績", store_id="N2", today=T).store_ids == ["N2"]


@pytest.mark.parametrize("term", ["毛利", "庫存", "", "   "])
def test_unknown_term_must_clarify_with_known_terms(term):
    with pytest.raises(ToolFail) as e:
        resolve(P("rm_north"), term, today=T)
    assert e.value.code == "NEEDS_CLARIFICATION" and "業績" in e.value.details["options"]


@pytest.mark.parametrize("term", [" Sales Performance ", "SALES", "業績？", "業績如何？"])
def test_term_normalization(term):
    assert resolve(P("rm_north"), term, today=T).term_key == "sales_performance"


def test_explicit_dates_override_period():
    r = resolve(P("rm_north"), "業績", start_date="2026-12-01", end_date="2026-12-05", today=T)
    assert (r.metric, r.start, r.end, r.partial) == ("median_daily_sales", date(2026, 12, 1), date(2026, 12, 5), False)


def test_single_date_is_invalid():
    with pytest.raises(ToolFail) as e:
        resolve(P("rm_north"), "業績", start_date="2026-12-01", today=T)
    assert e.value.code == "INVALID_ARG"


@pytest.mark.parametrize("start,end", [("2020-01-01", "2026-12-16"), ("0002-01-01", "9999-12-31"),
                                       ("2026-12-10", "2026-12-01")])
def test_explicit_range_obeys_the_same_limits_as_other_tools(start, end):
    """Over 120 days, or reversed, is INVALID_ARG, like every other sales tool (common.date_range)."""
    with pytest.raises(ToolFail) as e:
        resolve(P("rm_north"), "業績", start_date=start, end_date=end, today=T)
    assert e.value.code == "INVALID_ARG"


def test_period_label_is_bilingual():
    r = resolve(P("rm_north"), "業績", today=T)
    assert r.period_label["en"] and r.period_label["zh"]
