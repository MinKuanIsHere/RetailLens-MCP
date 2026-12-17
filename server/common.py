"""Argument validation, scope resolution and the shared response envelope."""
import asyncio
import os
import random
import re
from datetime import date, datetime, time, timedelta, timezone

from server.context import current_request_id, rows_returned
from server.reference import REGIONS, STORES, TZ

_JITTER_MS = float(os.environ.get("JITTER_MS", 0))

# SEMANTIC_LAYER=off runs the "before" condition of the experiment: bare numbers without definitions.
SEMANTIC_LAYER = os.environ.get("SEMANTIC_LAYER", "on").lower() != "off"
_SEMANTIC_META = ("definitions",)


class ToolFail(Exception):
    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details


_FORMATS = {
    "store_id": lambda v: v in STORES,
    "region": lambda v: v in REGIONS,
    "item_id": lambda v: re.fullmatch(r"I\d{3}", v) is not None,
    "date": lambda v: _is_date(v),
    "start_date": lambda v: _is_date(v),
    "end_date": lambda v: _is_date(v),
    "month": lambda v: re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", v) is not None,
    "level": lambda v: v in ("store", "region", "item"),
}


def _is_date(v: str) -> bool:
    try:
        date.fromisoformat(v)
        return re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) is not None
    except ValueError:
        return False


def validate_args(args: dict) -> None:
    """Reject malformed values before authorization or SQL ever sees them."""
    for k, v in args.items():
        if v is None or k not in _FORMATS:
            continue
        if not isinstance(v, str) or not _FORMATS[k](v):
            raise ToolFail("INVALID_ARG", f"參數 {k} 格式不正確：{v!r}")
    if "limit" in args and args["limit"] is not None:
        if not isinstance(args["limit"], int) or not 1 <= args["limit"] <= 50:
            raise ToolFail("INVALID_ARG", "limit 必須是 1–50 的整數")


def resolve_scope(store_id: str | None, region: str | None, principal=None) -> tuple[list[str], dict]:
    """A caller who manages several stores and names none is asked which one; nobody else gets a default."""
    if not store_id and not region and principal is not None and len(principal.store_ids) > 1:
        options = sorted(principal.store_ids)
        raise ToolFail("NEEDS_CLARIFICATION", f"請指定門市：{', '.join(options)}", {"options": options})
    if bool(store_id) == bool(region):
        raise ToolFail("INVALID_ARG", "請提供 store_id 或 region 其中一個")
    if store_id:
        return [store_id], {"store_ids": [store_id]}
    return REGIONS[region], {"region": region, "store_ids": REGIONS[region]}


def today() -> date:
    return datetime.now(TZ).date()


def day_bounds_utc(start: date, end: date) -> tuple[datetime, datetime]:
    """Business days are cut at Asia/Taipei midnight; the DB stores UTC."""
    lo = datetime.combine(start, time(0), TZ).astimezone(timezone.utc)
    hi = datetime.combine(end + timedelta(days=1), time(0), TZ).astimezone(timezone.utc)
    return lo, hi


def date_range(start_date: str, end_date: str) -> tuple[date, date]:
    s, e = date.fromisoformat(start_date), date.fromisoformat(end_date)
    if s > e:
        raise ToolFail("INVALID_ARG", "start_date 不可晚於 end_date")
    if (e - s).days > 120:
        raise ToolFail("INVALID_ARG", "查詢區間最多 120 天")
    return s, e


def envelope(data, metric: str, scope: dict, rows: int, masked: list[str] | None = None, **extra) -> dict:
    rows_returned.set(rows)
    if not SEMANTIC_LAYER:
        extra = {k: v for k, v in extra.items() if k not in _SEMANTIC_META}
    return {
        "data": data,
        "meta": {
            "metric": metric, "scope": scope, **extra,
            "timezone": "Asia/Taipei",
            "as_of": datetime.now(TZ).isoformat(timespec="seconds"),
            "currency": "TWD",
            "masked_fields": masked or [],
            "request_id": current_request_id.get(),
        },
    }


async def jitter() -> None:
    if _JITTER_MS:
        await asyncio.sleep(random.random() * _JITTER_MS / 1000)


def num(x) -> float | int:
    """Decimal -> int when whole, else float rounded to 2 places."""
    f = float(x or 0)
    return int(f) if f.is_integer() else round(f, 2)
