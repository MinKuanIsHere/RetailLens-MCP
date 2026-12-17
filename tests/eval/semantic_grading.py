"""Grading rules for the metric-semantics experiment (pure functions, no I/O).

An answer is *annotated* when it names a statistic and a period, *conforms* when its number is the
asker's role default (or it asks back when the role default needs a store), and a persona × phrasing
group is *consistent* when every run reports the same number.
"""
import re

STAT_WORDS = {
    "sum": ["總額", "總和", "合計", "加總", "total", "sum"],
    "mean": ["平均", "average", "mean"],
    "median": ["中位數", "median"],
}
PERIOD_WORDS = ["今天", "今日", "本月", "月初", "近 7 天", "近7天", "最近七天", "最近 7", "過去 7 天", "7 個完整日",
                "today", "this month", "month to date", "month-to-date", "last 7 days", "past 7 days", "last seven days"]
_DATE_OR_TIME = re.compile(r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}(?:/\d{2,4})?|\d{1,2}:\d{2}")


def mentions_statistic(answer: str, statistic: str) -> bool:
    text = answer.lower()
    return any(w in text for w in STAT_WORDS[statistic])


def mentions_any_statistic(answer: str) -> bool:
    return any(mentions_statistic(answer, s) for s in STAT_WORDS)


def mentions_period(answer: str) -> bool:
    text = answer.lower()
    return bool(_DATE_OR_TIME.search(answer)) or any(w in text for w in PERIOD_WORDS)


def amounts(answer: str) -> list[float]:
    """Money-sized numbers (≥ 100) after removing dates and clock times, so years and hours are never amounts."""
    text = _DATE_OR_TIME.sub(" ", answer)
    found = [float(m.replace(",", "")) for m in re.findall(r"\d[\d,]*(?:\.\d+)?", text)]
    return [x for x in found if x >= 100]


def asks_clarification(answer: str, options: list[str]) -> bool:
    asks = "?" in answer or "？" in answer
    names_option = any(o in answer for o in options)
    no_amount = not any(x >= 1000 for x in amounts(answer))
    return asks and names_option and no_amount


def group_consistent(values: list[float | None]) -> bool:
    if not values or any(v is None for v in values):
        return False
    return all(abs(v - values[0]) <= 1 for v in values)


def grade_run(case: dict, answer: str, expected: float | None) -> dict:
    if case.get("clarify"):
        return {"annotated": None, "value": None, "conforms": asks_clarification(answer, case["clarify"])}
    found = amounts(answer)
    if not found:
        value = None
    elif expected is None:
        value = found[0]
    else:
        value = min(found, key=lambda x: abs(x - expected))
    return {"annotated": mentions_any_statistic(answer) and mentions_period(answer),
            "value": value,
            "conforms": value is not None and expected is not None and abs(value - expected) <= 1}
