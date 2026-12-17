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


def sql_median(store_ids: list[str], start: date, end: date) -> float:
    with reader_conn("sales") as conn:
        v = conn.execute(f"SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY s) FROM ({_DAILY}) AS x(s)",
                         {"start": start, "end": end, "stores": list(store_ids)}).fetchone()[0]
    return float(v)
