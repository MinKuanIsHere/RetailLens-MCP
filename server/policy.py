"""Deny-by-default policy: tool access, row scope and column masking."""
from pathlib import Path

import yaml

from server.auth import Principal
from server.reference import REGIONS

_POLICY = yaml.safe_load((Path(__file__).parent / "policy.yaml").read_text())


class Forbidden(Exception):
    pass


def _sources(principal: Principal | None) -> set:
    if principal is None:
        return set()
    return set(_POLICY["roles"].get(principal.role, []))


def can_use_tool(principal: Principal | None, tool: str) -> bool:
    needed = _POLICY["tools"].get(tool)
    return needed is not None and set(needed) <= _sources(principal)


def authorize(principal: Principal | None, tool: str, args: dict) -> None:
    """Raise Forbidden unless the call is allowed. Never rewrites arguments (rule 4)."""
    if not can_use_tool(principal, tool):
        raise Forbidden(f"角色 {principal.role if principal else '?'} 無權使用工具 {tool}")
    for arg, by_value in _POLICY.get("arg_requirements", {}).get(tool, {}).items():
        needed = by_value.get(args.get(arg))
        if needed and not set(needed) <= _sources(principal):
            raise Forbidden(f"角色 {principal.role} 不能使用 {arg}={args.get(arg)}")
    store_id, region = args.get("store_id"), args.get("region")
    if store_id and store_id not in principal.store_ids:
        raise Forbidden(f"門市 {store_id} 不在 {principal.user_id} 的授權範圍 {sorted(principal.store_ids)}")
    if region and region in REGIONS and not set(REGIONS[region]) <= principal.store_ids:
        raise Forbidden(f"區域 {region} 不在 {principal.user_id} 的授權範圍")


def masked_fields_for(principal: Principal) -> list[str]:
    have = _sources(principal)
    return [f for f, src in _POLICY["masked_fields"].items() if src not in have]


def mask_rows(principal: Principal, rows: list[dict], sensitive: list[str]) -> tuple[list[dict], list[str]]:
    hidden = [f for f in masked_fields_for(principal) if f in sensitive]
    return [{k: (None if k in hidden else v) for k, v in r.items()} for r in rows], hidden
