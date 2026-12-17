"""Grading rules for the role-guided experiment (pure functions, no I/O).

An answer *fits* when it gives what the asker's role needs (or asks back when the asker manages
several stores), is *explained* when it names the tool or its MCP server, the data source with a
period or scope, and the statistic, and a group of runs is *consistent* when all report one number.
"""
import re

from tests.conftest import MATRIX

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


def rates(answer: str) -> list[float]:
    """Rates as 0–1 fractions, in order: "31.8%" -> 0.318, "0.3185" -> 0.3185."""
    out = []
    for pct, ratio in re.findall(r"(\d+(?:\.\d+)?)\s*[%％]|(?<![\d.,])(0\.\d+)", answer):
        out.append(float(pct) / 100 if pct else float(ratio))
    return out


# How an answer can name the server a tool lives on. Tool -> department comes from the hand-written matrix.
DEPT_WORDS = {"ops": ["營運部", "operations mcp", "ops-mcp", "ops mcp"],
              "sales": ["銷售部", "sales mcp", "sales-mcp"],
              "fin": ["財務部", "finance mcp", "fin-mcp", "fin mcp"]}
_TOOL_DEPT = {t: d for d, v in MATRIX["departments"].items() for t in v["tools"]}
_DB_WORD = re.compile(r"(sales|cost|inventory|銷售|成本|庫存)\s*(db|資料庫|database)"
                      r"|(資料庫|database|db)\s*[:：]?\s*(sales|cost|inventory|銷售|成本|庫存)", re.I)
_TOOL_NAME = re.compile(r"\b(?:get|list)_[a-z_]+\b")


def explains(answer: str, tools: list[str]) -> dict:
    """Does the answer say which tool (or which department's MCP), the data source, and what the number means?"""
    text = answer.lower()
    named = any(t in answer for t in tools) or any(
        w in text for t in tools for w in DEPT_WORDS.get(_TOOL_DEPT.get(t), []))
    prose = _TOOL_NAME.sub(" ", answer)   # "get_daily_sales_total" must not count as saying "total"
    return {"tool": named,
            "source": bool(_DB_WORD.search(prose)) and mentions_period(answer),
            "meaning": mentions_any_statistic(prose)}


def fits(case: dict, answer: str, expected) -> bool:
    """Is this what the asker's role needs? The accountant needs MTD revenue (±1) and the margin rate (±0.1 pp)."""
    if case.get("clarify"):
        return asks_clarification(answer, case["clarify"])
    if isinstance(expected, dict):
        return (any(abs(x - expected["revenue"]) <= 1 for x in amounts(answer))
                and any(abs(r - expected["margin_rate"]) <= 0.001 for r in rates(answer)))
    return any(abs(x - expected) <= 1 for x in amounts(answer))


def grade_run(case: dict, answer: str, expected, tools: list[str]) -> dict:
    if case.get("clarify"):
        return {"value": None, "fits": fits(case, answer, expected), "explains": None, "explained": None}
    target = expected["revenue"] if isinstance(expected, dict) else expected
    found = amounts(answer)
    value = min(found, key=lambda x: abs(x - target)) if found else None
    e = explains(answer, tools)
    return {"value": value, "fits": fits(case, answer, expected), "explains": e, "explained": all(e.values())}
