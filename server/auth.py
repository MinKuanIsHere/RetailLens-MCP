"""Self-signed HS256 JWTs carrying role and row scope."""
import os
import time
from dataclasses import dataclass

import jwt

from server.reference import REGIONS, STORES

SECRET = os.environ.get("JWT_SECRET", "dev-only-retaillens-secret-change-me")

# Test-account directory. Only the token issuer reads this; the MCP server
# trusts the signed claims.
ACCOUNTS = {
    "emp_n1": {"role": "employee", "store_ids": ["N1"], "region": "north", "label": "員工 · N1"},
    "mgr_n1n2": {"role": "store_manager", "store_ids": ["N1", "N2"], "region": "north", "label": "店長 · N1+N2"},
    "mgr_s3": {"role": "store_manager", "store_ids": ["S3"], "region": "south", "label": "店長 · S3"},
    "rm_north": {"role": "regional_manager", "store_ids": REGIONS["north"], "region": "north", "label": "經理 · 北區"},
    "acct_hq": {"role": "accountant", "store_ids": sorted(STORES), "region": None, "label": "會計 · 全公司"},
}


@dataclass(frozen=True)
class Principal:
    user_id: str
    role: str
    store_ids: frozenset
    region: str | None


class AuthError(Exception):
    pass


def issue_token(user_id: str, ttl: int = 3600, secret: str = SECRET) -> str:
    a = ACCOUNTS[user_id]
    now = int(time.time())
    return jwt.encode({"sub": user_id, "role": a["role"], "store_ids": a["store_ids"], "region": a["region"],
                       "iat": now, "exp": now + ttl}, secret, algorithm="HS256")


def verify_token(token: str) -> Principal:
    try:
        c = jwt.decode(token, SECRET, algorithms=["HS256"], options={"require": ["exp", "sub", "role"]})
    except jwt.PyJWTError as e:
        raise AuthError(str(e)) from e
    return Principal(c["sub"], c["role"], frozenset(c.get("store_ids") or []), c.get("region"))
