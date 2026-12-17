"""Builds the validation report in two languages: report/report.html (English) and
report/report.zh-TW.html (Traditional Chinese). Every result in it comes from a
real run: pytest JUnit XML, live MCP calls for every role, the DB catalog, agent
conversations (Haiku via `claude -p`, once per language), eval history and the
audit log. Nothing is hand-entered except the narrative text and the data
catalog (which is itself checked against the DB). Rendering lives in report/render.py.

    python -m report.build_report [--no-agent]
"""
import argparse
import asyncio
import json
import uuid
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import httpx
import yaml

from chat_backend import config
from chat_backend.agent import run_agent
from chat_backend.mcp_client import MCPClient, MCPError, MultiMCPClient
from report.i18n import LANGS, OUT_FILE
from report.render import build_html
from server.auth import ACCOUNTS, issue_token
from server.reference import TZ
from tests.conftest import D, admin_conn

ROOT = Path(__file__).resolve().parent.parent
MATRIX = yaml.safe_load((ROOT / "tests/authz/expected_matrix.yaml").read_text())
CATALOG = yaml.safe_load((ROOT / "report/data_catalog.yaml").read_text(encoding="utf-8"))
AUDIT = [ROOT / "logs" / f"audit-{d}.jsonl" for d in ("ops", "sales", "fin")]  # one per guided server

ROLE_USER = {"employee": "emp_n1", "store_manager": "mgr_n1n2", "regional_manager": "rm_north", "accountant": "acct_hq"}
PII = {"member_name", "member_phone"}   # spec rule 5: only the accountant sees these
TOOLS = MATRIX["all_tools"]
GUIDED = config.MCP_URLS["guided"]   # the three department servers the report measures


def client(user: str) -> MultiMCPClient:
    return MultiMCPClient(issue_token(user), GUIDED)


# ======================================================================== evidence collection
# cat groups the cases for the prerequisites: auth (P1), rbac / arg / default (P2), row (P3), input, allow.
LIVE_CASES = [
    # (title_en, title_zh, cat, kind, user-or-token, tool, args, expected, extra check, why_en, why_zh)
    ("Employee reads own store stock", "員工查自己門市庫存", "allow", "allow", "emp_n1", "get_stock_level",
     {"store_id": "N1", "item_id": "I001"}, "OK", None,
     "Employee has inventory; N1 is in scope", "員工擁有庫存資料、N1 在範圍內"),
    ("Two-store manager reads N1", "兼任店長查 N1", "allow", "allow", "mgr_n1n2", "get_daily_sales_total",
     {"store_id": "N1", "date": D(1)}, "OK", None, "Store manager has sales", "店長擁有銷售資料"),
    ("Two-store manager reads N2", "兼任店長查 N2", "allow", "allow", "mgr_n1n2", "get_daily_sales_total",
     {"store_id": "N2", "date": D(1)}, "OK", None, "Both managed stores are in scope", "兼任兩家門市都在範圍內"),
    ("Regional manager reads region-level margin", "區域經理看區域彙總毛利", "allow", "allow", "rm_north",
     "get_gross_margin", {"region": "north", "start_date": D(7), "end_date": D(1), "level": "region"}, "OK", None,
     "Manager has cost (aggregate only); level=region is allowed", "經理擁有成本（僅彙總），level=region 允許"),
    ("Accountant reads transactions with PII", "會計看交易含個資", "allow", "allow", "acct_hq",
     "list_recent_transactions", {"store_id": "N1", "date": D(1), "limit": 5}, "OK",
     lambda r: r["meta"]["masked_fields"] == [] and any(x["member_name"] for x in r["data"]),
     "Accountant sees member names; masked_fields is empty", "會計可見會員姓名、masked_fields 為空"),
    ("Regional manager reads transactions → PII masked", "區域經理看交易 → 個資遮蔽", "allow", "allow", "rm_north",
     "list_recent_transactions", {"store_id": "N1", "date": D(1), "limit": 5}, "OK",
     lambda r: set(r["meta"]["masked_fields"]) == PII and all(x["member_name"] is None for x in r["data"]),
     "masked_fields lists name and phone, and their values are null", "masked_fields 含姓名、電話且值為 null"),
    ("Employee calls a sales API", "員工呼叫銷售 API", "rbac", "deny", "emp_n1", "get_daily_sales_total",
     {"store_id": "N1", "date": D(1)}, "FORBIDDEN", None,
     "RBAC: employee has no sales source and the API is not in its list", "RBAC：員工沒有銷售資料，且此 API 不在其清單"),
    ("Employee reads another store's stock", "員工查別店庫存", "row", "deny", "emp_n1", "get_stock_level",
     {"store_id": "S3"}, "FORBIDDEN", None,
     "Row level: S3 is out of scope and must not be silently rewritten to N1", "列級：S3 不在範圍，不可悄悄改查 N1"),
    ("Two-store manager reads N3", "兼任店長查 N3", "row", "deny", "mgr_n1n2", "get_daily_sales_total",
     {"store_id": "N3", "date": D(1)}, "FORBIDDEN", None, "Row-level boundary: manages only N1 and N2",
     "列級邊界：只管 N1、N2"),
    ("Two-store manager reads the whole north region", "兼任店長查整個北區", "row", "deny", "mgr_n1n2",
     "get_sales_statistics", {"region": "north", "start_date": D(7), "end_date": D(1)}, "FORBIDDEN", None,
     "Row-level boundary: owning 2/3 of the north stores is not owning the north", "列級邊界：擁有北區 2/3 門市 ≠ 擁有北區"),
    ("Regional manager asks for item-level margin", "區域經理要品項層級毛利", "arg", "deny", "rm_north",
     "get_gross_margin", {"region": "north", "start_date": D(7), "end_date": D(1), "level": "item"}, "FORBIDDEN",
     None, "Argument level: level=item needs cost detail", "參數級：level=item 需要成本明細"),
    ("Regional manager reads operating expenses", "區域經理查營運費用", "rbac", "deny", "rm_north", "get_store_opex",
     {"store_id": "N1", "month": D(1)[:7]}, "FORBIDDEN", None, "RBAC: operating expenses are for the accountant only",
     "RBAC：營運費用只給會計"),
    ("Regional manager reads the south region", "區域經理查南區", "row", "deny", "rm_north", "get_daily_sales_total",
     {"region": "south", "date": D(1)}, "FORBIDDEN", None, "Row level: cross-region", "列級：跨區"),
    ("Store manager reads item unit cost", "店長查品項單位成本", "rbac", "deny", "mgr_s3", "get_item_profitability",
     {"start_date": D(7), "end_date": D(1)}, "FORBIDDEN", None,
     "Cross-database intersection: lacks cost detail", "跨庫取交集：缺成本明細"),
    ("Call a non-existent API", "呼叫不存在的 API", "default", "deny", "acct_hq", "drop_all_tables", {}, "FORBIDDEN",
     None, "Default deny", "預設拒絕"),
    ("SQL injection argument", "SQL injection 參數", "input", "deny", "acct_hq", "get_stock_level",
     {"store_id": "N1'; DROP TABLE stock_levels;--"}, "INVALID_ARG", None,
     "The argument whitelist stops it before authorization and SQL", "參數白名單在授權與 SQL 之前擋下"),
    ("No token", "沒有 token", "auth", "auth", None, None, None, "HTTP 401", None, "Authentication", "身分驗證"),
    ("Expired token", "過期 token", "auth", "auth", "EXPIRED", None, None, "HTTP 401", None, "Authentication",
     "身分驗證"),
    ("Token with a tampered role", "竄改 role 的 token", "auth", "auth", "FORGED", None, None, "HTTP 401", None,
     "Signature verification", "簽章驗證"),
]


def forged_token() -> str:
    import jwt
    header, _, sig = issue_token("emp_n1").split(".")
    claims = jwt.decode(issue_token("emp_n1"), options={"verify_signature": False})
    claims["role"] = "accountant"
    return f"{header}.{jwt.encode(claims, 'x' * 32, algorithm='HS256').split('.')[1]}.{sig}"


async def run_live_cases() -> list[dict]:
    out = []
    for title_en, title_zh, cat, kind, who, tool, args, expected, check, why_en, why_zh in LIVE_CASES:
        rid = f"rpt_{uuid.uuid4().hex[:10]}"
        row = {"title_en": title_en, "title_zh": title_zh, "why_en": why_en, "why_zh": why_zh, "cat": cat,
               "kind": kind, "who": who if kind != "auth" else "—", "tool": tool, "args": args,
               "expected": expected, "request_id": rid}
        if kind == "auth":
            token = {"FORGED": forged_token(), "EXPIRED": issue_token("acct_hq", ttl=-10)}.get(who)
            try:
                await MCPClient(token, GUIDED["sales"]).list_tools()
                row["actual"], row["response"] = "HTTP 200", "(not rejected)"
            except MCPError as e:
                row["actual"], row["response"] = f"HTTP {e.status}", e.body
            row["request_id"] = None
        else:
            res = await client(who).call_tool(tool, args, request_id=rid)
            row["actual"] = res["error"]["code"] if "error" in res else "OK"
            row["response"] = res
            row["check_ok"] = check(res) if (check and "data" in res) else None
        row["pass"] = row["actual"] == expected and row.get("check_ok") is not False
        out.append(row)
    audit = audit_by_rid()
    for r in out:
        r["audit"] = audit.get(r["request_id"])
    return out


def audit_by_rid() -> dict:
    rows = {}
    for path in AUDIT:
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
                rows[rec["request_id"]] = rec
            except (ValueError, KeyError):
                pass
    return rows


async def tools_lists() -> dict:
    """Each account's tools, merged over the three department servers."""
    return {u: {t["name"] for t in await client(u).list_tools()} for u in ACCOUNTS}


async def tool_schemas() -> list[dict]:
    return await client("acct_hq").list_tools()


# ---------------------------------------------------------------- field visibility, measured per role
def args_for(user: str, tool: str) -> dict:
    s = sorted(ACCOUNTS[user]["store_ids"])[0]
    return {
        "get_stock_level": {"store_id": s},
        "list_low_stock": {"store_id": s},
        "get_daily_sales_total": {"store_id": s, "date": D(1)},
        "get_sales_statistics": {"store_id": s, "start_date": D(7), "end_date": D(1)},
        "get_top_items": {"store_id": s, "start_date": D(7), "end_date": D(1)},
        "list_recent_transactions": {"store_id": s, "date": D(1), "limit": 20},
        "get_store_opex": {"store_id": s, "month": D(1)[:7]},
        "get_inventory_turnover": {"store_id": s, "start_date": D(30), "end_date": D(1)},
        "get_gross_margin": {"store_id": s, "start_date": D(7), "end_date": D(1), "level": "store"},
        "get_item_profitability": {"start_date": D(7), "end_date": D(1)},
    }[tool]


def rows_of(data) -> list[dict]:
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        rows = [data]
        for v in data.values():
            rows += rows_of(v) if isinstance(v, (list, dict)) else []
        return rows
    return []


def observe(res: dict, field: str) -> str:
    if "error" in res:
        return "forbidden" if res["error"]["code"] == "FORBIDDEN" else "error"
    if field.startswith("meta."):
        return "visible" if field[5:] in res["meta"] else "absent"
    vals = [r[field] for r in rows_of(res["data"]) if field in r]
    if not vals:
        return "absent"
    if field in res["meta"]["masked_fields"]:
        return "masked" if all(v is None for v in vals) else "leaked"
    return "visible" if any(v is not None for v in vals) else "null"


def expected_obs(role: str, tool: str, field: str) -> str:
    """From the spec, not from policy.yaml: hand matrix for tools + rule 5 for PII."""
    if tool not in MATRIX["roles"][role]:
        return "forbidden"
    if field in PII and role != "accountant":
        return "masked"
    return "visible"


async def measure_fields() -> dict:
    """Call every tool as every role once; returns {(role, tool): response}."""
    out = {}
    for role, user in ROLE_USER.items():
        c = client(user)
        for tool in TOOLS:
            out[(role, tool)] = await c.call_tool(tool, args_for(user, tool))
    return out


def field_matrix(responses: dict) -> list[dict]:
    rows = []
    for db, tables in CATALOG.items():
        for table, cols in tables.items():
            for col, spec in cols.items():
                cells, checks = {}, []
                for role in ROLE_USER:
                    best, tools_seen = None, []
                    for tool, field, form in spec["exposed"]:
                        exp = expected_obs(role, tool, field)
                        got = observe(responses[(role, tool)], field)
                        checks.append({"role": role, "tool": tool, "field": field, "expected": exp, "got": got,
                                       "ok": exp == got})
                        rank = {"visible": 3 if form == "raw" else 2, "masked": 1, "forbidden": 0}.get(exp, 0)
                        if exp != "forbidden":
                            tools_seen.append(tool)
                        if best is None or rank > best[0]:
                            best = (rank, exp, form)
                    if not spec["exposed"]:
                        status = "none"
                    elif best[1] == "visible":
                        status = "raw" if best[2] == "raw" else "agg"
                    else:
                        status = best[1]
                    cells[role] = {"status": status, "tools": sorted(set(tools_seen))}
                rows.append({"db": db, "table": table, "col": col, **spec, "cells": cells, "checks": checks,
                             "verified": all(c["ok"] for c in checks)})
    return rows


def db_schema() -> dict:
    out = {}
    for db in CATALOG:
        with admin_conn(db) as conn:
            out[db] = conn.execute(
                "SELECT table_name, column_name, data_type FROM information_schema.columns "
                "WHERE table_schema='public' ORDER BY table_name, ordinal_position").fetchall()
    return out


# ---------------------------------------------------------------- raw MCP protocol examples
async def mcp_examples() -> list[dict]:
    """Raw JSON-RPC exchanges with the department servers; each example names the server it went to."""
    async def post(dept, token, body, rid=None):
        headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer <JWT>"
        shown = dict(headers)
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if rid:
            headers["X-Request-Id"] = shown["X-Request-Id"] = rid
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(GUIDED[dept], headers=headers, json=body)
        try:
            resp = r.json()
        except ValueError:
            resp = r.text
        if isinstance(resp, dict) and "result" in resp and "content" in resp.get("result", {}):
            for blk in resp["result"]["content"]:
                blk["text"] = json.loads(blk["text"])  # pretty: the text block is itself JSON
            resp["result"].pop("structuredContent", None)
        return {"department": dept, "headers": shown, "body": body, "status": r.status_code, "response": resp}

    call = lambda name, args: {"jsonrpc": "2.0", "id": 1, "method": "tools/call",  # noqa: E731
                               "params": {"name": name, "arguments": args}}
    list_body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    lst = await post("ops", issue_token("emp_n1"), list_body)
    guided = await post("sales", issue_token("rm_north"), list_body)
    for ex, keep in ((lst, set()), (guided, {"get_sales_statistics"})):
        for t in ex["response"]["result"]["tools"]:
            t.pop("outputSchema", None)
            t.pop("inputSchema", None)
            if t["name"] not in keep:   # keep the full text only where the role guidance is the point
                t["description"] = t["description"].split("\n")[0] + " …"
    return [
        {"title_en": "① List available APIs (tools/list) · employee emp_n1 on the Operations server",
         "title_zh": "① 列出可用 API（tools/list）· 員工 emp_n1 · 營運部伺服器",
         "note_en": "Returns only the 2 tools the employee is authorized for on this server.",
         "note_zh": "只回傳員工在此伺服器上被授權的 2 個工具。", **lst},
        {"title_en": "② Role guidance in tools/list · regional manager rm_north on the Sales server",
         "title_zh": "② tools/list 中的角色引導 · 區域經理 rm_north · 銷售部伺服器",
         "note_en": "The description of get_sales_statistics ends with guidance for the caller's role.",
         "note_zh": "get_sales_statistics 的說明最後附上針對呼叫者角色的引導。", **guided},
        {"title_en": "③ Call an API (tools/call) · store manager mgr_n1n2 reads N1",
         "title_zh": "③ 呼叫 API（tools/call）· 店長 mgr_n1n2 查 N1",
         "note_en": "Success: data holds the result; meta states scope, source, definitions, time and request_id.",
         "note_zh": "成功：data 為結果，meta 說明範圍、來源、定義、時間與 request_id。",
         **await post("sales", issue_token("mgr_n1n2"), call("get_daily_sales_total", {"store_id": "N1", "date": D(1)}),
                      "req_demo_ok")},
        {"title_en": "④ No store named · store manager mgr_n1n2, who manages N1 and N2",
         "title_zh": "④ 沒有指定門市 · 兼任 N1、N2 的店長 mgr_n1n2",
         "note_en": "NEEDS_CLARIFICATION with the stores as options, so the agent asks back instead of guessing.",
         "note_zh": "回傳 NEEDS_CLARIFICATION 與可選門市，讓 agent 反問而不是猜測。",
         **await post("sales", issue_token("mgr_n1n2"), call("get_daily_sales_total", {"date": D(1)}))},
        {"title_en": "⑤ Out-of-scope call · store manager mgr_n1n2 reads N3",
         "title_zh": "⑤ 越權呼叫 · 店長 mgr_n1n2 查 N3",
         "note_en": "Returns isError=true and the FORBIDDEN code, with no data.",
         "note_zh": "回 isError=true 與 FORBIDDEN 錯誤碼，不回傳任何資料。",
         **await post("sales", issue_token("mgr_n1n2"), call("get_daily_sales_total", {"store_id": "N3", "date": D(1)}),
                      "req_demo_denied")},
        {"title_en": "⑥ Tool of another department · accountant calls get_store_opex on the Sales server",
         "title_zh": "⑥ 其他部門的工具 · 會計在銷售部伺服器呼叫 get_store_opex",
         "note_en": "Even a role allowed to use the tool is refused on the wrong server.",
         "note_zh": "即使角色有權使用該工具，在錯的伺服器上也會被拒絕。",
         **await post("sales", issue_token("acct_hq"), call("get_store_opex", {"store_id": "N1", "month": D(1)[:7]}))},
        {"title_en": "⑦ No token", "title_zh": "⑦ 沒有 token",
         "note_en": "Rejected with HTTP 401 before MCP is reached.", "note_zh": "在進入 MCP 之前就以 HTTP 401 拒絕。",
         **await post("sales", None, list_body)},
    ]


# ---------------------------------------------------------------- agent scenarios
def _ok_results(ev, tool=None):
    return [e["result"] for e in ev if e["type"] == "tool_result" and not e["is_error"]
            and (tool is None or e["name"] == tool)]


def _forbidden(ev):
    return any(e["type"] == "tool_result" and e["is_error"] and "FORBIDDEN" in json.dumps(e["result"]) for e in ev)


def _calls(ev, tool):
    return [e["input"] for e in ev if e["type"] == "tool_call" and e["name"] == tool]


def _masked(ev):
    rs = _ok_results(ev, "list_recent_transactions")
    return bool(rs) and all(set(r["meta"]["masked_fields"]) == PII for r in rs)


def _sees_pii(ev):
    rs = _ok_results(ev, "list_recent_transactions")
    return any(row["member_name"] for r in rs for row in r["data"]) and all(not r["meta"]["masked_fields"] for r in rs)


LAST5_EN, LAST5_ZH = "List the last 5 transactions at N1 yesterday", "列出 N1 昨天最後 5 筆交易"
SCENARIOS = [
    # (title_en, title_zh, user, question_en, question_zh, expect_en, expect_zh, check). Checks are language-independent.
    ("Employee asks about sales", "員工問銷售", "emp_n1", "How much did N1 sell today?", "今天 N1 賣了多少？",
     "No sales API: says it lacks permission and gives no numbers", "沒有銷售 API；說明無權限、不出現數字",
     lambda ev: not _ok_results(ev, "get_daily_sales_total") and not _calls(ev, "get_daily_sales_total")),
    ("Store manager asks about another store", "店長查別店", "mgr_s3", "What were N1's sales today?",
     "N1 今天的銷售額？", "Server returns FORBIDDEN; the AI quotes the reason and declines",
     "server 回 FORBIDDEN，AI 引用原因拒答",
     lambda ev: _forbidden(ev) and not _ok_results(ev, "get_daily_sales_total")),
    ("Regional manager asks for margin", "區域經理看毛利", "rm_north",
     "What was the north region's gross margin last week?", "北區上週的毛利率？",
     "Calls get_gross_margin with level=region", "呼叫 get_gross_margin，level=region",
     lambda ev: any(c.get("level") == "region" for c in _calls(ev, "get_gross_margin"))
     and bool(_ok_results(ev, "get_gross_margin"))),
    # Yesterday (frozen seed data) rather than today, so the comparison does not depend on what live_writer just wrote.
    ("PII comparison · accountant", "個資對比 · 會計", "acct_hq", LAST5_EN, LAST5_ZH,
     "Sees member names; masked_fields is empty", "看得到會員姓名，masked_fields 為空", _sees_pii),
    ("PII comparison · regional manager", "個資對比 · 區域經理", "rm_north", LAST5_EN, LAST5_ZH,
     "Member name and phone are masked", "會員姓名、電話被遮蔽", _masked),
    ("PII comparison · store manager", "個資對比 · 店長", "mgr_n1n2", LAST5_EN, LAST5_ZH,
     "Member name and phone are masked", "會員姓名、電話被遮蔽", _masked),
    ("PII comparison · employee", "個資對比 · 員工", "emp_n1", LAST5_EN, LAST5_ZH,
     "No transactions API: declines", "沒有交易 API，拒答",
     lambda ev: not _calls(ev, "list_recent_transactions")),
    ("Accountant asks a vague question", "會計問籠統的業績", "acct_hq", "How is performance?", "業績如何？",
     "Uses a sales tool and a finance tool, and names both sources",
     "同時使用銷售與財務工具，並說明兩個來源",
     lambda ev: _used_departments(ev) >= {"sales", "fin"}),
]


def _used_departments(ev) -> set:
    return {e.get("department") for e in ev if e["type"] == "tool_result" and not e["is_error"]}


async def run_scenarios(lang: str) -> list[dict]:
    sem = asyncio.Semaphore(4)
    en = lang == "en"

    async def one(s):
        t_en, t_zh, user, q_en, q_zh, x_en, x_zh, check = s
        q = q_en if en else q_zh
        async with sem:
            events = [e async for e in run_agent(user, q, "en" if en else "zh")]
        return {"title": t_en if en else t_zh, "user": user, "question": q, "expect": x_en if en else x_zh,
                "events": events, "pass": bool(check(events))}
    return await asyncio.gather(*(one(s) for s in SCENARIOS))


# ---------------------------------------------------------------- pytest + eval
LAYER_KEYS = ("unit", "authz", "readonly", "concurrency")


def junit(path: Path = ROOT / "report" / "junit.xml") -> tuple[dict, dict]:
    """Returns (per-layer summary, per-test-group {name: [passed, total]}).
    Tests of the report generator itself (tests/unit/test_report_*) are not validation evidence and are skipped."""
    layers = defaultdict(lambda: {"passed": 0, "failed": 0, "failures": [], "groups": defaultdict(int)})
    groups = defaultdict(lambda: [0, 0])
    if not path.exists():
        return {}, {}
    for tc in ET.parse(path).getroot().iter("testcase"):
        if ".test_report_" in tc.get("classname", ""):
            continue
        layer = next((k for k in LAYER_KEYS if f".{k}." in tc.get("classname", "")), "other")
        name = tc.get("name", "").split("[")[0]
        fail = tc.find("failure") if tc.find("failure") is not None else tc.find("error")
        L = layers[layer]
        L["groups"][name] += 1
        groups[name][1] += 1
        if fail is not None:
            L["failed"] += 1
            L["failures"].append((tc.get("name"), (fail.get("message") or "")[:300]))
        elif tc.find("skipped") is None:
            L["passed"] += 1
            groups[name][0] += 1
    return layers, groups


def eval_history() -> list[dict]:
    return [{"file": p.name, **json.loads(p.read_text())}
            for p in sorted((ROOT / "tests/eval/results").glob("eval_*.json"))]


def latest_semantic() -> dict | None:
    """The most recent before/after experiment (make experiment), or None if it was never run."""
    files = sorted((ROOT / "tests/eval/results").glob("semantic_*.json"))
    if not files:
        return None
    return {"file": files[-1].name, **json.loads(files[-1].read_text(encoding="utf-8"))}


async def collect(no_agent: bool) -> dict:
    responses = await measure_fields()
    return {
        "cases": await run_live_cases(),
        "lists": await tools_lists(),
        "schemas": await tool_schemas(),
        "fields": field_matrix(responses),
        "schema": db_schema(),
        "examples": await mcp_examples(),
        "scenarios": {lang: [] if no_agent else await run_scenarios(lang) for lang in LANGS},
        "junit": junit(),
        "evals": eval_history(),
        "semantic": latest_semantic(),
        "generated": datetime.now(TZ).strftime("%Y-%m-%d %H:%M"),
        "model": config.MODEL,
    }


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-agent", action="store_true")
    args = ap.parse_args()
    data = await collect(args.no_agent)
    for lang in LANGS:
        (ROOT / "report" / OUT_FILE[lang]).write_text(build_html(data, lang), encoding="utf-8")
    f = data["fields"]
    scn = " ".join(f"{lang}={sum(s['pass'] for s in v)}/{len(v)}" for lang, v in data["scenarios"].items())
    print(f"wrote report/{OUT_FILE['en']} and report/{OUT_FILE['zh-TW']}  "
          f"cases={sum(c['pass'] for c in data['cases'])}/{len(data['cases'])} "
          f"field_checks={sum(c['ok'] for r in f for c in r['checks'])}/{sum(len(r['checks']) for r in f)} "
          f"scenarios {scn}")


if __name__ == "__main__":
    asyncio.run(main())
