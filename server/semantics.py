"""Resolves a vague business term (「業績」, "sales") to the asker's role default: metric, period and scope.

Pure logic: no I/O beyond reading the profile file at import. Anything the server cannot decide
on the asker's behalf raises NEEDS_CLARIFICATION with the choices, so the agent asks instead of guessing.
"""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml

from server.auth import Principal
from server.common import ToolFail
from server.metrics import REGISTRY
from server.reference import REGIONS, STORES, TZ

_PROFILES = yaml.safe_load((Path(__file__).parent / "metric_profiles.yaml").read_text(encoding="utf-8"))
for _role in _PROFILES["defaults"].values():
    for _entry in _role.values():
        assert _entry["metric"] in REGISTRY, _entry["metric"]


@dataclass(frozen=True)
class Resolution:
    term_key: str
    metric: str
    start: date
    end: date
    partial: bool
    store_ids: list[str]
    scope: dict
    period_label: dict


def normalize_term(term: str) -> str:
    t = re.sub(r"\s+", " ", (term or "").strip().lower())
    return t.rstrip("?？!！。. ")


_ALIASES = {normalize_term(a): key for key, spec in _PROFILES["terms"].items() for a in spec["aliases"]}


def _known_terms(role: str) -> list[str]:
    """The first (Chinese) alias of each term the role has a default for."""
    return [_PROFILES["terms"][k]["aliases"][0] for k in _PROFILES["defaults"].get(role, {})]


def _period(name: str, today: date) -> tuple[date, date, bool]:
    if name == "today":
        return today, today, True
    if name == "last_7_full_days":
        return today - timedelta(days=7), today - timedelta(days=1), False
    if name == "month_to_date":
        return today.replace(day=1), today, True
    raise ValueError(f"unknown period {name}")


def _scope(principal: Principal, store_id: str | None, region: str | None) -> tuple[list[str], dict]:
    if store_id:
        return [store_id], {"store_ids": [store_id]}
    if region:
        return REGIONS[region], {"region": region, "store_ids": REGIONS[region]}
    stores = sorted(principal.store_ids)
    if principal.role == "accountant":
        return sorted(STORES), {"company": True, "store_ids": sorted(STORES)}
    if principal.role == "regional_manager" and principal.region in REGIONS:
        return REGIONS[principal.region], {"region": principal.region, "store_ids": REGIONS[principal.region]}
    if len(stores) == 1:
        return stores, {"store_ids": stores}
    raise ToolFail("NEEDS_CLARIFICATION", f"你管理多家門市，請指定要看哪一家：{', '.join(stores)}",
                   {"options": stores})


def resolve(principal: Principal, term: str, store_id: str | None = None, region: str | None = None,
            start_date: str | None = None, end_date: str | None = None, today: date | None = None) -> Resolution:
    today = today or datetime.now(TZ).date()
    key = _ALIASES.get(normalize_term(term))
    default = _PROFILES["defaults"].get(principal.role, {}).get(key) if key else None
    if default is None:
        known = _known_terms(principal.role)
        raise ToolFail("NEEDS_CLARIFICATION", f"無法判斷「{term}」指的是哪個指標，可查詢的業務用語：{'、'.join(known)}",
                       {"options": known})
    if bool(start_date) != bool(end_date):
        raise ToolFail("INVALID_ARG", "start_date 與 end_date 必須同時提供或同時省略")
    if start_date:
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
        if start > end:
            raise ToolFail("INVALID_ARG", "start_date 不可晚於 end_date")
        partial, label = end >= today, {"en": f"{start} – {end}", "zh": f"{start} 至 {end}"}
    else:
        start, end, partial = _period(default["period"], today)
        label = _PROFILES["periods"][default["period"]]
    store_ids, scope = _scope(principal, store_id, region)
    return Resolution(key, default["metric"], start, end, partial, store_ids, scope, label)
