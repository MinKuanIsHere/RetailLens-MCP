import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import psycopg
import pytest
import yaml

from chat_backend.mcp_client import MCPClient
from server.auth import issue_token
from server.reference import TZ

ROOT = Path(__file__).resolve().parent.parent
MATRIX = yaml.safe_load((ROOT / "tests/authz/expected_matrix.yaml").read_text())
PG = dict(host="localhost", port=int(os.environ.get("PGPORT_HOST", 55432)))

TODAY = datetime.now(TZ).date()
D = lambda n: str(TODAY - timedelta(days=n))  # noqa: E731  (n days ago, YYYY-MM-DD)


def client(user: str | None) -> MCPClient:
    return MCPClient(issue_token(user) if user else None)


def reader_conn(db: str):
    return psycopg.connect(dbname=db, user="mcp_reader", password="reader_pw", autocommit=True, **PG)


def admin_conn(db: str):
    return psycopg.connect(dbname=db, user="postgres", password="admin_pw", autocommit=True, **PG)


@pytest.fixture
def live_writer_stopped():
    out = subprocess.run(["docker", "compose", "ps", "--status", "running", "--services"], cwd=ROOT,
                         capture_output=True, text=True).stdout
    if "live_writer" in out.split():
        pytest.fail("live_writer 正在寫入；請用 `make test`（會先暫停它）或 `docker compose stop live_writer`")
