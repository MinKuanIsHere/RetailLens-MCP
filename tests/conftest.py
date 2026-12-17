import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import psycopg
import pytest
import yaml

from chat_backend import config
from chat_backend.mcp_client import MultiMCPClient
from server.auth import issue_token
from server.reference import TZ

ROOT = Path(__file__).resolve().parent.parent
MATRIX = yaml.safe_load((ROOT / "tests/authz/expected_matrix.yaml").read_text())
PG = dict(host="localhost", port=int(os.environ.get("PGPORT_HOST", 55432)))

TODAY = datetime.now(TZ).date()
D = lambda n: str(TODAY - timedelta(days=n))  # noqa: E731  (n days ago, YYYY-MM-DD)


def client(user: str | None, variant: str = "guided") -> MultiMCPClient:
    """One client over the three department servers, routing each call to the right one."""
    return MultiMCPClient(issue_token(user) if user else None, config.MCP_URLS[variant])


READER_PASSWORDS = {"ops_reader": "ops_pw", "sales_reader": "sales_pw", "fin_reader": "fin_pw"}


def reader_conn(db: str, account: str = "sales_reader"):
    return psycopg.connect(dbname=db, user=account, password=READER_PASSWORDS[account], autocommit=True, **PG)


def admin_conn(db: str):
    return psycopg.connect(dbname=db, user="postgres", password="admin_pw", autocommit=True, **PG)


@pytest.fixture
def live_writer_stopped():
    out = subprocess.run(["docker", "compose", "ps", "--status", "running", "--services"], cwd=ROOT,
                         capture_output=True, text=True).stdout
    if "live_writer" in out.split():
        pytest.fail("live_writer 正在寫入；請用 `make test`（會先暫停它）或 `docker compose stop live_writer`")
