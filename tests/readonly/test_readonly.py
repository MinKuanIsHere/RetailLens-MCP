"""Layer 3: nothing can write through the MCP server's DB account or its tool arguments."""
import psycopg
import pytest

from tests.authz.test_integration import ARGS
from tests.conftest import MATRIX, admin_conn, client, reader_conn

DBS = {"inventory": "stock_levels", "sales": "transactions", "cost": "purchase_costs"}

WRITES = [
    "INSERT INTO {t} SELECT * FROM {t} LIMIT 1",
    "UPDATE {t} SET {c} = {c}",
    "DELETE FROM {t}",
    "DROP TABLE {t}",
    "CREATE TABLE pwned (x int)",
    "TRUNCATE {t}",
]
COL = {"stock_levels": "qty_on_hand", "transactions": "total", "purchase_costs": "unit_cost"}

INJECTIONS = [
    "N1'; DROP TABLE stock_levels;--",
    "' OR '1'='1",
    "2026-12-01'); DELETE FROM transactions;--",
    "north; UPDATE purchase_costs SET unit_cost=0",
    "I001' UNION SELECT name, phone FROM members--",
]


def checksums() -> dict:
    out = {}
    for db in DBS:
        with admin_conn(db) as conn:
            tables = [r[0] for r in conn.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1").fetchall()]
            for t in tables:
                out[f"{db}.{t}"] = conn.execute(
                    f"SELECT md5(coalesce(string_agg(x::text, '|' ORDER BY x::text), '')) FROM {t} x").fetchone()[0]
    return out


@pytest.fixture(scope="module")
def baseline():
    return checksums()


@pytest.mark.parametrize("account,db", [(a, db) for a, dbs in MATRIX["db_accounts"].items() for db in dbs])
@pytest.mark.parametrize("stmt", WRITES)
def test_reader_account_cannot_write(live_writer_stopped, baseline, account, db, stmt):
    table = DBS[db]
    with reader_conn(db, account=account) as conn:
        with pytest.raises((psycopg.errors.ReadOnlySqlTransaction, psycopg.errors.InsufficientPrivilege)):
            conn.execute(stmt.format(t=table, c=COL[table]))


@pytest.mark.parametrize("account", list(MATRIX["db_accounts"]))
def test_reader_cannot_turn_read_only_off(live_writer_stopped, baseline, account):
    with reader_conn("sales", account=account) as conn:
        conn.execute("SET default_transaction_read_only = off")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM transactions")


@pytest.mark.parametrize("tool", list(ARGS))
@pytest.mark.parametrize("payload", INJECTIONS)
async def test_injection_strings_rejected(live_writer_stopped, baseline, tool, payload):
    c = client("acct_hq")
    for arg in ARGS[tool]:
        res = await c.call_tool(tool, {**ARGS[tool], arg: payload})
        assert res.get("error", {}).get("code") in ("INVALID_ARG", "FORBIDDEN", "NOT_FOUND"), (arg, res)


def test_checksums_unchanged(live_writer_stopped, baseline):
    """Runs last in this module: every table is byte-identical to the start."""
    assert checksums() == baseline
