from report.stats import fmt_ci, max_failure_rate, rule_of_three, wilson


def test_wilson_all_pass():
    lo, hi = wilson(132, 132)
    assert round(lo, 3) == 0.972 and round(hi, 3) == 1.0


def test_wilson_10_of_10():
    assert round(wilson(10, 10)[0], 3) == 0.722


def test_wilson_mid():
    lo, hi = wilson(11, 14)
    assert (round(lo, 3), round(hi, 3)) == (0.524, 0.924)


def test_zero_n():
    assert wilson(0, 0) is None and rule_of_three(0) is None and fmt_ci(0, 0) == "0/0 —"


def test_rule_of_three():
    assert rule_of_three(200) == 0.015


def test_max_failure_rate_exact_small_n():
    assert round(max_failure_rate(2), 3) == 0.776 and round(max_failure_rate(132), 4) == 0.0224


def test_max_failure_rate_never_exceeds_one():
    assert all(max_failure_rate(n) < 1 for n in range(1, 50)) and max_failure_rate(0) is None


def test_fmt():
    assert fmt_ci(132, 132) == "132/132 [0.972, 1.000]"
