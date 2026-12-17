"""Expected values for the metric semantics layer, computed with independent SQL.

Never import from server/: these numbers are the yardstick the server is measured against.
"""
from datetime import date

from tests.conftest import reader_conn

_DAILY = """
SELECT coalesce(sum(t.total), 0)
FROM generate_series(%(start)s::date, %(end)s::date, interval '1 day') AS g(d)
LEFT JOIN transactions t
  ON (t.ts AT TIME ZONE 'Asia/Taipei')::date = g.d::date AND t.store_id = ANY(%(stores)s)
GROUP BY g.d ORDER BY g.d
"""


def sql_daily_totals(store_ids: list[str], start: date, end: date) -> list[float]:
    """One total per Asia/Taipei business day, days without sales as 0."""
    with reader_conn("sales") as conn:
        rows = conn.execute(_DAILY, {"start": start, "end": end, "stores": list(store_ids)}).fetchall()
    return [float(r[0]) for r in rows]


def sql_sum(store_ids: list[str], start: date, end: date) -> float:
    return sum(sql_daily_totals(store_ids, start, end))


def sql_margin_rate(store_ids: list[str], start: date, end: date) -> float:
    """Gross margin ÷ revenue: revenue from the sales DB, unit costs (latest valid on `end`) from the cost DB,
    joined here. Uses the finance reader, the only account that may read the cost DB."""
    with reader_conn("cost", account="fin_reader") as conn:
        cost = {i: float(c) for i, c in conn.execute(
            "SELECT DISTINCT ON (item_id) item_id, unit_cost FROM purchase_costs WHERE valid_from <= %s "
            "ORDER BY item_id, valid_from DESC", (end,))}
    with reader_conn("sales") as conn:
        rows = conn.execute(
            "SELECT l.item_id, sum(l.qty), sum(l.qty * l.unit_price) FROM transaction_lines l "
            "JOIN transactions t USING (txn_id) WHERE t.store_id = ANY(%s) "
            "AND (t.ts AT TIME ZONE 'Asia/Taipei')::date BETWEEN %s AND %s GROUP BY 1",
            (list(store_ids), start, end)).fetchall()
    rev = sum(float(r) for _, _, r in rows)
    return (rev - sum(float(q) * cost[i] for i, q, _ in rows)) / rev


def sql_median(store_ids: list[str], start: date, end: date) -> float:
    with reader_conn("sales") as conn:
        v = conn.execute(f"SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY s) FROM ({_DAILY}) AS x(s)",
                         {"start": start, "end": end, "stores": list(store_ids)}).fetchone()[0]
    return float(v)
