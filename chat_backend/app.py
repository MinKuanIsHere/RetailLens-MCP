"""Demo backend: serves web/, lists accounts/tools, streams agent runs over SSE."""
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from chat_backend import config
from chat_backend.agent import run_agent
from chat_backend.mcp_client import MCPClient
from server.auth import ACCOUNTS, issue_token

WEB = Path(__file__).resolve().parent.parent / "web"
app = FastAPI(title="RetailLens demo")
app.mount("/static", StaticFiles(directory=WEB), name="static")


def _account(user: str) -> str:
    if user not in ACCOUNTS:
        raise HTTPException(404, "unknown account")
    return user


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


@app.get("/api/accounts")
def accounts():
    return [{"user_id": u, **a} for u, a in ACCOUNTS.items()]


@app.get("/api/tools")
async def tools(user: str = Query(...)):
    client = MCPClient(issue_token(_account(user)), config.MCP_URL)
    try:
        return [t["name"] for t in await client.list_tools()]
    finally:
        await client.aclose()


@app.get("/api/chat")
async def chat(user: str = Query(...), q: str = Query(..., max_length=500)):
    _account(user)

    async def stream():
        async for ev in run_agent(user, q):
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
        yield "event: end\ndata: {}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.get("/api/audit")
def audit(request_id: str = Query(..., max_length=64)):
    path = Path(config.AUDIT_LOG)
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if request_id in line]
