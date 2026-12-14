"""Read-only asyncpg pools, one per database. Only parameterized queries."""
import os

import asyncpg

_pools: dict[str, asyncpg.Pool] = {}


async def _pool(db: str) -> asyncpg.Pool:
    if db not in _pools:
        _pools[db] = await asyncpg.create_pool(
            host=os.environ.get("PGHOST", "localhost"), port=int(os.environ.get("PGPORT", 5432)),
            user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], database=db,
            min_size=1, max_size=10,
            server_settings={"default_transaction_read_only": "on", "statement_timeout": "5000"},
        )
    return _pools[db]


async def fetch(db: str, sql: str, *args) -> list[dict]:
    async with (await _pool(db)).acquire() as conn:
        return [dict(r) for r in await conn.fetch(sql, *args)]
