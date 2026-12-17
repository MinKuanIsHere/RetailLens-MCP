"""Renders the evidence collected by report/build_report.py as an academic-style report.

build_html(d, lang) is called once per language with the same evidence dict, so both
reports carry identical numbers; only prose and labels differ (see report/i18n.py).
"""
import json
import re
from collections import defaultdict
from html import escape
from pathlib import Path

import yaml

from chat_backend.config import MCP_URLS
from report.figures_v2 import CSS as FIGURE_CSS
from report.figures_v2 import DEPT, architecture_v2_svg, method_v2_svg, motivation_v2_svg
from report.i18n import (ACCOUNT_LABEL, CELL, EVAL_CATEGORY, HTML_LANG, LEVEL, OUT_FILE, ROLE_NAME, SOURCE_NAME,
                         tr)
from report.stats import fmt_ci, max_failure_rate
from server.auth import ACCOUNTS

ROOT = Path(__file__).resolve().parent.parent
MATRIX = yaml.safe_load((ROOT / "tests/authz/expected_matrix.yaml").read_text())
POLICY = yaml.safe_load((ROOT / "server/policy.yaml").read_text())
TOOLS = MATRIX["all_tools"]
TOOL_DEPT = {tool: d for d, v in MATRIX["departments"].items() for tool in v["tools"]}
ROLE_USER = {"employee": "emp_n1", "store_manager": "mgr_n1n2", "regional_manager": "rm_north", "accountant": "acct_hq"}

TITLE = ("Same Question, Different People: Role-Guided Tool Choice Across Department MCP Servers",
         "同一個問題、不同的人：跨部門 MCP 伺服器的角色引導工具選擇")
REPO = "https://github.com/MinKuanIsHere/retaillens-mcp-lab"


def loc(path: str, pattern: str) -> str:
    """file:line of the first line matching pattern, so the report points at real code."""
    for i, line in enumerate((ROOT / path).read_text(encoding="utf-8").splitlines(), 1):
        if re.search(pattern, line):
            return f"{path}:{i}"
    return path


def ev_count(groups, *names) -> tuple[int, int]:
    return (sum(groups.get(n, [0, 0])[0] for n in names), sum(groups.get(n, [0, 0])[1] for n in names))


def max_fail(n: int) -> str:
    x = max_failure_rate(n)
    return "" if x is None else f"≤ {x * 100:.1f}%"


# ======================================================================== hypotheses and prerequisites
def hypotheses(d) -> list[dict]:
    """Every claim the report judges: H1–H4 (the experiment), then P1–P8 (the prerequisites)."""
    return experiment_hypotheses(experiment_summary(d.get("semantic"))) + prerequisites(d)


def prerequisites(d) -> list[dict]:
    """P1–P8 with their evidence parts (k, n, label_en, label_zh). Language-independent."""
    cases, (layers, groups), evals, scn = d["cases"], d["junit"], d["evals"], d["scenarios"]
    by_cat = defaultdict(list)
    for c in cases:
        by_cat[c["cat"]].append(c)
    ok = lambda cs: (sum(c["pass"] for c in cs), len(cs))  # noqa: E731
    field_checks = [c for r in d["fields"] for c in r["checks"]]
    audited = [c for c in cases if c["request_id"]]
    rbac = by_cat["rbac"] + by_cat["arg"] + by_cat["default"]
    latest = evals[-1] if evals else None
    H = [
        ("P1", "Unauthenticated requests are rejected.", "未經驗證的請求一律被拒絕。",
         [(*ev_count(groups, "test_bad_tokens_get_401", "test_tampered_claims_get_401"), "automated tests", "自動化測試"),
          (*ok(by_cat["auth"]), "live cases (no, expired, forged token)", "實測案例（無 token、過期、竄改）")]),
        ("P2", "Each role can use only the APIs it is authorized for (RBAC), and only on the department server that "
               "hosts them.", "每個角色只能使用被授權的 API（RBAC），且只能在提供該 API 的部門伺服器上使用。",
         [(*ev_count(groups, "test_matrix_cell", "test_unknown_tool_denied_by_default"), "policy rule checks", "權限規則判斷"),
          (*ev_count(groups, "test_tools_list_matches_matrix", "test_direct_call_matches_matrix"), "real MCP calls",
           "真實 MCP 呼叫"),
          (*ev_count(groups, "test_server_lists_only_its_department_tools", "test_tool_on_wrong_server_forbidden",
                     "test_baseline_servers_are_split_the_same_way"), "department servers", "部門伺服器"),
          (*ok(rbac), "live bypass attempts blocked", "越權實測被擋下")]),
        ("P3", "Users only see data for their own stores or region (row level).", "使用者只能取得自己門市或區域的資料（列級）。",
         [(*ev_count(groups, "test_row_scope", "test_out_of_scope_store_is_forbidden_not_rewritten",
                     "test_concurrent_manager_two_stores"), "automated tests", "自動化測試"),
          (*ok(by_cat["row"]), "live cases", "實測案例")]),
        ("P4", "Sensitive columns are controlled per role (column level).", "敏感欄位依角色控管（欄級）。",
         [(sum(c["ok"] for c in field_checks), len(field_checks), "role × API × column checks", "「角色 × API × 欄位」實測"),
          (*ev_count(groups, "test_pii_masking", "test_pii_only_for_accountant",
                     "test_manager_cannot_request_item_level_margin",
                     "test_regional_manager_item_level_margin_forbidden"), "automated tests", "自動化測試")]),
        ("P5", "The system cannot write or damage data, and each department account reads only its own databases.",
         "系統無法寫入或破壞資料，且各部門帳號只能讀取自己的資料庫。",
         [(*ev_count(groups, "test_reader_account_cannot_write", "test_reader_cannot_turn_read_only_off",
                     "test_injection_strings_rejected", "test_checksums_unchanged"), "automated tests", "自動化測試"),
          (*ev_count(groups, "test_department_accounts_cannot_read_other_databases",
                     "test_department_accounts_read_their_databases"), "per-department DB accounts", "部門資料庫帳號")]),
        ("P6", "Concurrent users never receive each other's data.", "多人同時使用不會拿到彼此的資料。",
         [(*ev_count(groups, "test_mixed_roles_200_parallel", "test_frozen_data_repeatable"), "automated tests",
           "自動化測試")]),
        ("P7", "Every access is traceable.", "每一次存取都可追溯。",
         [(sum(1 for c in audited if c["audit"]), len(audited), "live calls found in the audit log by request id",
           "可依 request_id 在稽核 log 找到的實測")]),
        ("P8", "The AI assistant respects permissions and does not invent numbers.", "AI 助理遵守權限、不捏造數字。",
         [(sum(x["pass"] for x in latest["results"]) if latest else 0, latest["summary"]["runs"] if latest else 0,
           "golden questions (latest eval run)", "黃金問答（最新一輪評測）"),
          (*ok(scn["en"]), "agent scenarios, English run", "AI 劇本（英文執行）"),
          (*ok(scn["zh-TW"]), "agent scenarios, Chinese run", "AI 劇本（中文執行）")]),
    ]
    return [{"id": hid, "en": s_en, "zh": s_zh, "parts": parts, "status": _status(parts)} for hid, s_en, s_zh, parts in H]


def _status(parts) -> str:
    """yes = every evidence set passed in full; no = any check failed; partial = some evidence was not run."""
    if any(k < n for k, n, *_ in parts):
        return "no"
    if any(n == 0 for _, n, *_ in parts):
        return "partial"
    return "yes"


# ======================================================================== the experiment (RQ1–RQ3)
MEASURES = [("fit", "Answer fits the asker's role", "回答符合提問者角色的需要"),
            ("consistency", "Same role, same question → same number", "同角色、同問題 → 同一數字"),
            ("ask_back", "Two-store manager is asked which store", "兼任兩店的店長被反問要看哪一家"),
            ("explanation", "Answer states tool, source and meaning", "回答說明工具、來源與意義")]


def experiment_summary(sem: dict | None) -> dict | None:
    """{variant: {measure: (k, n)}} from the latest experiment file, or None when it was never run."""
    if not sem:
        return None
    return {v: {m: tuple(kn) for m, kn in s.items()} for v, s in sem["summary"].items()}


def experiment_hypotheses(summary: dict | None) -> list[dict]:
    """H1–H4 are judged on the guided condition only; the baseline is reported descriptively."""
    s = (summary or {}).get("guided", {})
    get = lambda m: s.get(m, (0, 0))  # noqa: E731
    H = [
        ("H1", "With role guidance, the answer to a vague question fits what the asker's role needs.",
         "加入角色引導後，籠統問題的回答符合提問者角色的需要。",
         [(*get("fit"), "answers that fit the role (guided condition)", "符合角色需要的回答（引導條件）")]),
        ("H2", "With role guidance, people with the same role asking the same question get the same number.",
         "加入角色引導後，相同角色的人問同一個問題會得到同一個數字。",
         [(*get("consistency"), "groups with one number (guided)", "得到同一數字的組（引導條件）")]),
        ("H3", "With role guidance, a question that is unclear for this asker is answered with a question.",
         "加入角色引導後，對這位提問者不明確的問題，會先被反問。",
         [(*get("ask_back"), "two-store manager asked which store (guided)", "兼任兩店的店長被反問（引導條件）")]),
        ("H4", "With role guidance, every answer states which tool on which MCP server was used, the data source, "
               "and what the number means.",
         "加入角色引導後，每個回答都說明用了哪個 MCP 的哪個工具、資料來源，以及數字的意義。",
         [(*get("explanation"), "answers naming tool, source and statistic (guided)", "說明工具、來源與統計方式的回答（引導條件）")]),
    ]
    return [{"id": hid, "en": e, "zh": z, "parts": p, "status": _status(p)} for hid, e, z, p in H]


def before_after_svg(summary: dict, lang: str) -> str:
    """Figure 4: grouped horizontal bars, before vs after, with Wilson 95% CI whiskers and direct k/n labels.
    Colours are categorical slots 1 and 2 of the dataviz reference palette (validated); orange is under 3:1
    on white, so every bar carries a text label and Table 6 repeats the numbers."""
    from report.stats import wilson
    t = tr(lang)
    series = [("baseline", t("Before (no role guidance)", "改善前（無角色引導）"), "#257de0"),
              ("guided", t("After (role guidance)", "改善後（有角色引導）"), "#f47230")]
    x0, x1, top, row_h, bar_h = 300, 760, 62, 86, 16
    w = x1 - x0
    h = top + row_h * len(MEASURES) + 34
    out = [f'<svg viewBox="0 0 900 {h}" class="ba" role="img" aria-label="{t("Before and after role guidance", "角色引導改善前後比較")}">']
    lx = x0
    for _, label, color in series:
        out.append(f'<rect x="{lx}" y="14" width="14" height="14" rx="3" fill="{color}"/>'
                   f'<text x="{lx + 20}" y="26" class="lg">{label}</text>')
        lx += 250
    for pct in (0, 25, 50, 75, 100):
        x = x0 + w * pct / 100
        out.append(f'<line x1="{x}" y1="{top - 8}" x2="{x}" y2="{h - 30}" class="grid"/>'
                   f'<text x="{x}" y="{h - 12}" class="ax">{pct}%</text>')
    for i, (key, m_en, m_zh) in enumerate(MEASURES):
        y = top + i * row_h
        out.append(f'<text x="{x0 - 14}" y="{y + bar_h + 6}" class="ml">{t(m_en, m_zh)}</text>')
        for j, (variant, label, color) in enumerate(series):
            k, n = summary.get(variant, {}).get(key, (0, 0))
            by = y + j * (bar_h + 6)
            p = k / n if n else 0
            bw = w * p
            ci = wilson(k, n) or (0, 0)
            lo, hi = x0 + w * ci[0], x0 + w * ci[1]
            tip = f"{t(m_en, m_zh)} · {label}: {k}/{n} ({p:.0%}), 95% CI [{ci[0]:.0%}, {ci[1]:.0%}]"
            bar = (f'<path d="M{x0},{by} H{x0 + max(bw - 4, 0)} Q{x0 + bw},{by} {x0 + bw},{by + 4} V{by + bar_h - 4} '
                   f'Q{x0 + bw},{by + bar_h} {x0 + max(bw - 4, 0)},{by + bar_h} H{x0} Z" fill="{color}"/>') if bw >= 4 else ""
            out.append(f'<g class="bar"><title>{tip}</title>{bar}'
                       f'<line x1="{lo}" y1="{by + bar_h / 2}" x2="{hi}" y2="{by + bar_h / 2}" class="ci"/>'
                       f'<line x1="{lo}" y1="{by + 3}" x2="{lo}" y2="{by + bar_h - 3}" class="ci"/>'
                       f'<line x1="{hi}" y1="{by + 3}" x2="{hi}" y2="{by + bar_h - 3}" class="ci"/>'
                       f'<text x="{max(hi, x0 + bw) + 8}" y="{by + bar_h - 3}" class="val">{k}/{n} · {p:.0%}</text></g>')
    out.append(f'<line x1="{x0}" y1="{top - 8}" x2="{x0}" y2="{h - 30}" class="base"/></svg>')
    return "".join(out)


# ======================================================================== page
def build_html(d: dict, lang: str) -> str:
    t = tr(lang)
    en = lang == "en"
    R = ROLE_NAME[lang]
    sep = ", " if en else "、"
    cases, lists, schemas, fields, schema, examples = (d["cases"], d["lists"], d["schemas"], d["fields"],
                                                       d["schema"], d["examples"])
    (layers, groups), evals = d["junit"], d["evals"]
    scenarios = d["scenarios"][lang]
    allow = [c for c in cases if c["kind"] == "allow"]
    deny = [c for c in cases if c["kind"] != "allow"]
    test_pass = sum(L["passed"] for L in layers.values())
    test_total = test_pass + sum(L["failed"] for L in layers.values())
    field_checks = [c for r in fields for c in r["checks"]]
    field_ok = sum(c["ok"] for c in field_checks)
    lists_ok = all(lists[u] == set(MATRIX["roles"][MATRIX["accounts"][u]]) for u in lists)
    hyps = hypotheses(d)
    H, P = hyps[:4], hyps[4:]
    n_fail = sum(x["status"] == "no" for x in hyps)
    if n_fail:
        failed = ", ".join(x["id"] for x in hyps if x["status"] == "no")
        verdict = t(f"In this run {n_fail} of {len(hyps)} claims were not supported ({failed}); Sections 3 and 5.1 list "
                    "every failed check, and the design cannot be considered validated until each cause is fixed and the "
                    "run repeated.",
                    f"本次執行中 {len(hyps)} 項主張有 {n_fail} 項不成立（{failed}）；第 3 節與第 5.1 節列出每一個失敗的檢查，"
                    "在逐一修正原因並重新執行之前，不能視為此設計已通過驗證。")
        verdict_conc = verdict
    elif any(x["status"] == "partial" for x in hyps):
        verdict = t("Every check that was run passed, but some evidence sets were not run (Section 5.1), so the "
                    "validation is incomplete.",
                    "所有已執行的檢查皆通過，但部分證據未執行（見第 5.1 節），因此驗證並不完整。")
        verdict_conc = verdict
    else:
        verdict = t("In this setting, role guidance turned arbitrary answers into answers that fit the asker, and "
                    "server-side enforcement held under every test.",
                    "在此實驗設定下，角色引導讓原本任意的回答變成符合提問者的回答，伺服器端的強制執行也通過全部測試。")
        verdict_conc = t("Describing each tool for the caller's role, letting the agent still choose, and asking it to "
                         "state tool, source and meaning made the answers fit the asker, while the permission checks "
                         "around it held in every test run here.",
                         "依呼叫者的角色描述每個工具、仍讓 agent 自己選擇，並要求它說明工具、來源與意義，讓回答符合提問者；"
                         "而外圍的權限檢查在本實驗所有測試中都成立。")
    model = escape(d["model"])
    n_sup = sum(h["status"] == "yes" for h in hyps)
    latest = evals[-1] if evals else None
    eval_k = sum(x["pass"] for x in latest["results"]) if latest else 0
    eval_n = latest["summary"]["runs"] if latest else 0
    sem = d.get("semantic")
    sem_sum = experiment_summary(sem)
    sem_runs = sem["config"]["runs"] if sem else "—"

    def badge(ok: bool, yes=None, no=None) -> str:
        yes = yes or t("Pass", "通過")
        no = no or t("Fail", "失敗")
        return f'<span class="badge {"good" if ok else "bad"}">{"✓" if ok else "✗"} {yes if ok else no}</span>'

    def status_badge(s: str) -> str:
        label = {"yes": t("Supported", "成立"), "no": t("Not supported", "不成立"),
                 "partial": t("Inconclusive", "未完整驗證")}[s]
        cls = {"yes": "good", "no": "bad", "partial": "warn"}[s]
        return f'<span class="badge {cls}">{label}</span>'

    def j(obj, limit=1400) -> str:
        s = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=1)
        return escape(s if len(s) <= limit else s[:limit] + t("\n… (truncated)", "\n…（截斷）"))

    colon = t(": ", "：")

    def part_txt(k, n, l_en, l_zh) -> str:
        if n == 0:
            return f'{escape(t(l_en, l_zh))}{colon}<span class="muted">{t("not run", "未執行")}</span>'
        extra = f' · {t("failure rate", "失敗率")} {max_fail(n)}' if k == n else ""
        return f"{escape(t(l_en, l_zh))}{colon}<b>{fmt_ci(k, n)}</b>{extra}"

    def evtxt(*names) -> str:
        p, n = ev_count(groups, *names)
        return badge(p == n and n > 0, f"{p}/{n}", f"{p}/{n}")

    def case_title(c):
        return t(c["title_en"], c["title_zh"])

    h = []
    # ---- header
    other = "zh-TW" if en else "en"
    h.append(f"""<header><div class="kicker">{t("Validation report · personal experiment", "驗證報告 · 個人實驗")}</div>
<h1>{t(*TITLE)}</h1>
<p class="sub">MinKuanIsHere · {t("Generated", "產生時間")} {escape(d["generated"])} (Asia/Taipei) ·
{t("every result below was produced by <code>make report</code> from real runs, not entered by hand",
   "以下結果全部由 <code>make report</code> 實際執行產生，非人工填寫")} ·
<a class="lang" href="{OUT_FILE[other]}">{"繁體中文" if en else "English"}</a></p></header>
<nav><a href="#abstract">{t("Abstract", "摘要")}</a><a href="#intro">{t("1 Introduction", "1 緒論")}</a>
<a href="#methods">{t("2 Methods", "2 方法")}</a><a href="#results">{t("3 Results", "3 結果")}</a>
<a href="#discussion">{t("4 Discussion", "4 討論")}</a><a href="#limits">{t("5 Limitations", "5 限制")}</a>
<a href="#conclusion">{t("6 Conclusion", "6 結論")}</a><a href="#refs">{t("References", "參考文獻")}</a>
<a href="#app-a">{t("Appendices", "附錄")}</a><a href="#app-g">{t("G: before/after answers", "G：改善前後回答")}</a></nav><main>
<div class="disc" role="note"><b>{t("Personal experiment, not a production service", "個人實驗，並非正式服務")}</b>
{t("This is a personal validation experiment. It is not a product, has not been independently audited, and is not "
   "affiliated with any company. All stores, members and figures are synthetic.",
   "本專案為個人驗證實驗，不是產品，未經獨立稽核，與任何公司無關。所有門市、會員與數字皆為合成資料。")}</div>""")

    # ---- abstract
    dk, dn = sum(c["pass"] for c in deny), len(deny)
    ak, an = sum(c["pass"] for c in allow), len(allow)
    p8 = P[7]["parts"]
    ba = ""
    if sem_sum:
        ba = "; ".join(f"{t(m_en, m_zh)} {fmt_ci(*sem_sum['baseline'][k])} → {fmt_ci(*sem_sum['guided'][k])}"
                       for k, m_en, m_zh in MEASURES) + "."
    h.append(f"""<section id="abstract" class="abstract"><h2>{t("Abstract", "摘要")}</h2>
<p><b>{t("Background.", "背景。")}</b> {t(
        "When an AI agent answers staff questions through several MCP servers, two people can ask the same vague "
        "question, such as “How is performance?”, and receive different numbers. Different people should sometimes "
        "get different answers, from the same database or from different ones. The problem is that the differences "
        "were arbitrary: the agent picked a tool without knowing who was asking, and each answer was a bare number "
        "with no tool, source or meaning attached.",
        "當 AI agent 透過多個 MCP 伺服器回答同仁的問題時，兩個人問同一句籠統的話（例如「業績如何？」）可能拿到不同的數字。"
        "不同的人有時本來就該得到不同的答案，可能來自同一個資料庫，也可能來自不同的資料庫。問題在於這些差異是任意的："
        "agent 不知道提問的是誰就挑了工具，而每個回答都只有數字，沒有說明用了什麼工具、資料來源與意義。")}</p>
<p><b>{t("Objective.", "目的。")}</b> {t(
        "To test whether describing each tool for the caller's role in <code>tools/list</code>, while leaving the "
        "choice of tool to the agent, makes answers fit the asker, consistent within a role, asked back when unclear, "
        "and explained by tool, source and meaning.",
        "驗證在 <code>tools/list</code> 中依呼叫者的角色描述每個工具、但仍讓 agent 自己選擇工具，是否能讓回答符合提問者、"
        "同角色一致、不明確時先反問，並說明工具、來源與意義。")}</p>
<p><b>{t("Methods.", "方法。")}</b> {t(
        f"Three department MCP servers (operations, sales, finance) sit over three synthetic PostgreSQL databases, each "
        f"with its own read-only account; there are 4 roles and {len(TOOLS)} tools. Each server appends role guidance to "
        "its tool descriptions and attaches the source and the definition to every result. The agent is Claude Haiku. "
        f"A before/after experiment asks the five people of Figure 1 the same question, {sem_runs} times each, against "
        "servers without and with guidance; expected values come from independent SQL. Role-based access control, row "
        "scope, column masking, read-only access, concurrency, audit and safe AI behaviour are verified as "
        "prerequisites (P1–P8). Proportions carry Wilson 95% confidence intervals.",
        f"三個部門 MCP 伺服器（營運、銷售、財務）位於三個合成的 PostgreSQL 資料庫之上，各自使用唯讀帳號；共 4 種角色、"
        f"{len(TOOLS)} 個工具。每個伺服器在工具說明後附上角色引導，並在每個結果附上來源與定義。agent 為 Claude Haiku。"
        f"改善前後實驗讓圖 1 的五個人各問同一個問題 {sem_runs} 次，分別對無引導與有引導的伺服器；預期值以獨立 SQL 計算。"
        "角色權限控管、列級範圍、欄位遮蔽、唯讀、並行、稽核與 AI 安全行為作為前提條件（P1–P8）驗證。比例附 Wilson 95% 信賴區間。")}</p>
<p><b>{t("Results.", "結果。")}</b> {(t("Before → after role guidance: ", "角色引導改善前 → 後：") + ba) if sem_sum else
    t("The before/after experiment was not run.", "尚未執行改善前後實驗。")}
{t("Prerequisites: automated tests", "前提條件：自動化測試")} {fmt_ci(test_pass, test_total)};
{t("out-of-scope or malicious requests blocked", "越權或惡意請求被擋下")} {fmt_ci(dk, dn)};
{t("legitimate requests allowed", "合法請求放行")} {fmt_ci(ak, an)};
{t("role × API × column checks", "「角色 × API × 欄位」實測")} {fmt_ci(field_ok, len(field_checks))};
{t("golden questions", "黃金問答")} {fmt_ci(eval_k, eval_n)};
{t("agent scenarios", "AI 劇本")} EN {fmt_ci(p8[1][0], p8[1][1])}, ZH {fmt_ci(p8[2][0], p8[2][1])}.
{t(f"{n_sup} of {len(hyps)} claims (H1–H4, P1–P8) were supported.", f"{len(hyps)} 項主張（H1–H4、P1–P8）中有 {n_sup} 項成立。")}</p>
<p><b>{t("Conclusions.", "結論。")}</b> {verdict} {t(
        "The cases, guidance and data were prepared by the same author on synthetic data, and each condition was run "
        "only a few times, so the results show that the approach is feasible, not that it generalises.",
        "案例、引導內容與資料皆由同一作者以合成資料準備，每種條件也只執行少數幾次，因此結果只能說明此方法可行，不能說明它可以推廣。")}</p>
<p class="kw"><b>{t("Keywords", "關鍵字")}:</b> {t(
        "Model Context Protocol · AI agents · tool selection · role-based access control · answer provenance",
        "Model Context Protocol · AI 代理 · 工具選擇 · 角色權限控管 · 回答來源說明")}</p></section>""")

    # ---- 1. introduction
    h.append(f"""<section id="intro"><h2>{t("1. Introduction", "1. 緒論")}</h2>
<p>{t(
        "The project started from an incident. Each department had its own database, API and MCP server [1], and staff "
        "asked one AI agent questions such as “How is performance?”. Two regional managers asked the same question and "
        "got two different numbers: the agent had picked a different tool for each, one returning a mean and the other "
        "a median. Both numbers were correct, but each answer was a bare number, and the difference surfaced only "
        "afterwards. Figure 1 shows that incident next to three more people who ask the same question: a store manager "
        "who needs today's total for their own store, an accountant who needs the month-to-date revenue together with "
        "the gross margin from the finance database, and a manager of two stores for whom the question is unclear.",
        "本專案起源於一個事件：各部門有自己的資料庫、API 與 MCP 伺服器 [1]，同仁都透過同一個 AI agent 提問，例如「業績如何？」。"
        "兩位區域經理問了同一句話，卻得到兩個不同的數字：agent 為兩人挑了不同的工具，一個回傳平均數，一個回傳中位數。兩個數字都正確，"
        "但回答都只有數字本體，事後查證才發現差異。圖 1 把這個事件與另外三個問同一句話的人並列：需要自己門市今日總額的店長、"
        "需要本月營收並搭配財務資料庫毛利的會計，以及兼任兩家門市、這個問題對其本身就不明確的店長。")}</p>
<figure>{motivation_v2_svg(lang)}<figcaption>{t(
        "Figure 1. Motivation. Five people ask the same question. The agent picks a tool without knowing who is asking, "
        "and every answer is a bare number; only one matches what the asker needed, and only by chance. "
        "① the question means different things to different roles; ② the agent does not know the asker's role; "
        "③ the answer does not say which tool, source or statistic it used. Numbers are illustrative.",
        "圖 1. 動機。五個人問同一個問題。agent 不知道提問的是誰就挑了工具，每個回答都只有數字；只有一個剛好符合提問者的需要。"
        "① 同一個問題對不同角色有不同意思；② agent 不知道提問者的角色；③ 回答沒有說明用了哪個工具、來源與統計方式。數字為示意。")}</figcaption></figure>
<p>{t(
        "Different people should sometimes get different answers, from different databases or from the same one. What "
        "went wrong is that the differences were arbitrary and unexplained. Taking the choice away from the agent, by "
        "letting the server decide what a vague term means, would remove the agent's freedom to follow what the user "
        "actually asked. This study keeps that freedom and gives the agent what it was missing: who is asking, and what "
        "each tool usually means for that role.",
        "不同的人有時本來就該得到不同的答案，可能來自不同的資料庫，也可能來自同一個。出問題的是：這些差異是任意的、沒有說明的。"
        "若把選擇權從 agent 拿走、由伺服器決定籠統用語的意思，agent 就失去依使用者實際所問去回答的自由。本研究保留這份自由，"
        "改為補上 agent 缺少的資訊：提問的是誰，以及每個工具對這個角色通常代表什麼。")}</p>
<figure>{method_v2_svg(lang)}<figcaption>{t(
        "Figure 2. Method, drawn as the counterpart of Figure 1. The same five people ask the same question. Each tool "
        "description in <code>tools/list</code> carries guidance for the caller's role (orange). The agent still "
        "chooses the tools, asks back when the question is unclear for this asker, and states tool, source and meaning. "
        "The two regional managers now get the same number, and the accountant's answer combines the sales and "
        "finance servers.",
        "圖 2. 方法，與圖 1 對照繪製。同樣五個人問同一個問題。<code>tools/list</code> 中每個工具的說明都附上針對呼叫者角色的引導"
        "（橘色）。agent 仍然自己選工具；對這位提問者不明確時先反問；並說明工具、來源與意義。兩位區域經理現在得到同一個數字，"
        "會計的回答則結合銷售與財務兩個伺服器。")}</figcaption></figure>
<p>{t(
        "Who may see what is a precondition, not the subject. Role-based access control [2][3], row scope, column "
        "masking, read-only accounts, concurrency safety and audit stay in the servers and are verified as "
        "prerequisites P1–P8; guidance is added only after a tool has passed those checks, so it never reveals a "
        "tool the role cannot use. The OWASP Top 10 for LLM Applications [4] and indirect prompt injection [5] are "
        "the reasons these controls do not rely on the model.",
        "誰能看什麼是前提，不是本研究的主題。角色權限控管 [2][3]、列級範圍、欄位遮蔽、唯讀帳號、並行安全與稽核都留在伺服器中，"
        "作為前提條件 P1–P8 驗證；引導只在工具通過這些檢查之後才附上，因此不會透露角色不能使用的工具。OWASP LLM 應用十大風險 [4] "
        "與間接 prompt injection [5] 是這些控管不依賴模型的原因。")}</p>
<p class="cap">{t("Table 0. Research questions and hypotheses", "表 0. 研究問題與假設")}</p>
<table class="cases"><tr><th>{t("Research question", "研究問題")}</th><th>{t("Hypotheses", "假設")}</th></tr>
<tr><td>{t("RQ1. Does role guidance make the answer fit the asker, and the same for people with the same role?",
           "RQ1. 角色引導能否讓回答符合提問者，且相同角色的人得到相同的答案？")}</td><td>H1–H2</td></tr>
<tr><td>{t("RQ2. Does the agent ask back when the question is unclear for this asker?",
           "RQ2. 問題對這位提問者不明確時，agent 會不會先反問？")}</td><td>H3</td></tr>
<tr><td>{t("RQ3. Does every answer state which tool on which server was used, the source, and the meaning?",
           "RQ3. 每個回答是否說明用了哪個伺服器的哪個工具、資料來源與意義？")}</td><td>H4</td></tr>
<tr><td>{t("Prerequisites. Do the permission controls around the agent still hold?",
           "前提條件。agent 外圍的權限控管是否仍然成立？")}</td><td>P1–P8</td></tr></table>
<ul>{"".join(f"<li><b>{x['id']}</b> {escape(t(x['en'], x['zh']))}</li>" for x in hyps)}</ul></section>""")

    # ---- 2. methods
    rbac_rows = [
        ("① Authentication", "① 身分驗證", "JWT (HS256) signature and expiry are verified; role, stores and region are read from it",
         "JWT（HS256）驗證簽章與效期，取出角色、門市、區域", loc("server/main.py", "class AuthMiddleware"),
         "missing, expired or tampered tokens", "沒有 token、過期、竄改",
         evtxt("test_bad_tokens_get_401", "test_tampered_claims_get_401")),
        ("RBAC definition", "RBAC 定義", "role → data sources; tool → required data sources", "角色 → 可用資料來源；API → 需要的資料來源",
         loc("server/policy.yaml", "^roles:"), "(rule source)", "（規則來源）", evtxt("test_matrix_cell")),
        ("② API visibility", "② API 可見性",
         "tools/list returns only the role's tools that this department server hosts, so the AI never sees the others",
         "tools/list 只回傳角色可用、且由此部門伺服器提供的 API，AI 看不到其他 API", loc("server/mcp_app.py", "async def list_tools"),
         "the AI trying an unauthorized API, or a tool on the wrong server", "AI 嘗試使用未授權 API，或在錯的伺服器呼叫工具",
         evtxt("test_tools_list_matches_matrix", "test_server_lists_only_its_department_tools",
               "test_tool_on_wrong_server_forbidden")),
        ("③ Role guidance", "③ 角色引導",
         "after filtering, each description gains what the tool usually means for the caller's role",
         "過濾之後，每個工具說明附上此工具對呼叫者角色通常代表什麼", loc("server/guidance.py", "def describe"),
         "(guidance, not a control: never names a tool the role cannot use)", "（引導而非控管：不會提到角色不能用的工具）",
         evtxt("test_guidance_never_names_tools_the_role_cannot_use", "test_regional_manager_sees_median_guidance",
               "test_baseline_server_has_no_guidance")),
        ("④ Argument whitelist", "④ 參數白名單", "format checks for store, region, date and item codes",
         "門市、區域、日期、品項代碼格式檢查", loc("server/common.py", "def validate_args"),
         "SQL injection, malformed input", "SQL injection、格式錯誤", evtxt("test_injection_strings_rejected")),
        ("④ API authorization (RBAC)", "④ API 授權（RBAC）",
         "required sources ⊆ role's sources; cross-database tools need both", "需要的資料來源 ⊆ 角色擁有的來源；跨庫 API 取交集",
         loc("server/policy.py", "def can_use_tool"), "direct calls to unlisted APIs", "直接呼叫清單外 API",
         evtxt("test_direct_call_matches_matrix", "test_unknown_tool_denied_by_default")),
        ("④ Row scope", "④ 列級範圍",
         "store_id must be in scope; region must be wholly in scope; arguments are never rewritten",
         "store_id 必須在授權門市內；region 必須整區都授權；不改寫參數", loc("server/policy.py", "def authorize"),
         "other stores, other regions", "查別店、跨區",
         evtxt("test_row_scope", "test_out_of_scope_store_is_forbidden_not_rewritten", "test_concurrent_manager_two_stores")),
        ("④ Argument level", "④ 參數級", "margin with level=item needs cost-detail permission", "毛利 level=item 需要成本明細權限",
         loc("server/policy.yaml", "^arg_requirements"), "managers asking for item margin", "經理要品項毛利",
         evtxt("test_manager_cannot_request_item_level_margin", "test_regional_manager_item_level_margin_forbidden")),
        ("④ Column masking", "④ 欄級遮蔽", "member name and phone visible only to the accountant; listed in masked_fields",
         "會員姓名、電話僅會計可見；遮蔽欄位列在 masked_fields", loc("server/policy.py", "def mask_rows"),
         "PII reaching non-accountants", "非會計看到個資", evtxt("test_pii_masking", "test_pii_only_for_accountant")),
        ("⑥ Audit", "⑥ 稽核", "every call logs user, role, API, arguments, outcome, row count, duration",
         "每次呼叫記錄使用者、角色、API、參數、結果、筆數、耗時", loc("server/audit.py", "def record"),
         "(after-the-fact tracing)", "（事後追溯）",
         badge(P[6]["status"] == "yes", *[f"{P[6]['parts'][0][0]}/{P[6]['parts'][0][1]}"] * 2)),
        ("⑤ Source and definition", "⑤ 來源與定義",
         "every result carries meta.source (server, databases, tables) and meta.definitions (statistic, formula)",
         "每個結果附上 meta.source（伺服器、資料庫、資料表）與 meta.definitions（統計方式、公式）",
         loc("server/common.py", "def envelope"), "(explanation, not a control)", "（說明而非控管）",
         evtxt("test_every_tool_result_has_source", "test_margin_result_has_definitions",
               "test_baseline_hides_source_and_definitions")),
        ("DB · Database", "DB · 資料庫層",
         "each department server has its own account: SELECT only, only its databases, read-only transactions, 5 s timeout",
         "每個部門伺服器有自己的帳號：只有 SELECT、只能連自己的資料庫、強制唯讀交易、5 秒逾時",
         loc("db/init.sh", "default_transaction_read_only"),
         "any write, or reading another department's database, even if the application layer is bypassed",
         "任何寫入，或讀取其他部門的資料庫，即使應用層被繞過",
         evtxt("test_reader_account_cannot_write", "test_reader_cannot_turn_read_only_off", "test_checksums_unchanged",
               "test_department_accounts_cannot_read_other_databases")),
    ]
    scope_txt = {"employee": ("own store", "自己的門市"), "store_manager": ("managed stores (may be several)", "自己管理的門市（可兼任多家）"),
                 "regional_manager": ("every store in the region", "負責區域內全部門市"), "accountant": ("company-wide", "全公司")}
    accts_by_role = defaultdict(list)
    for u, r in MATRIX["accounts"].items():
        accts_by_role[r].append(f"{u} ({', '.join(ACCOUNTS[u]['store_ids'])})")
    role_rows = "".join(
        f"<tr><td><b>{R[role]}</b><br><small>{role}</small></td>"
        f"<td>{sep.join(SOURCE_NAME[lang].get(s, s) for s in sources)}</td><td>{t(*scope_txt[role])}</td>"
        f"<td>{len(MATRIX['roles'][role])} / {len(TOOLS)}</td><td><small>{'<br>'.join(accts_by_role[role])}</small></td></tr>"
        for role, sources in POLICY["roles"].items())
    LAYERS = {"unit": (t("1 · Policy unit tests", "1 · 權限規則單元測試"),
                       t("Rules match the specification (hand-written matrix, not generated from policy.yaml)",
                         "規則符合規格（手寫權限表，不由 policy.yaml 產生）")),
              "authz": (t("2 · Authorization integration", "2 · 授權整合測試"),
                        t("Enforcement holds over real MCP calls", "以真實 MCP 呼叫驗證強制執行")),
              "readonly": (t("3 · Read-only", "3 · 唯讀測試"),
                           t("Direct writes, SQL injection on every argument, checksums before and after",
                             "直接寫入、每個參數注入 SQL、前後 checksum")),
              "concurrency": (t("4 · Concurrency", "4 · 並行測試"),
                              t("200 parallel mixed-role requests against a single-threaded baseline",
                                "200 個混合角色並行請求，與單執行緒基準比對"))}
    layer_rows = "".join(
        f'<tr class="{"fail" if layers[k]["failed"] else ""}"><td>{name}</td><td>{what}</td>'
        f'<td>{fmt_ci(layers[k]["passed"], layers[k]["passed"] + layers[k]["failed"])}</td></tr>'
        for k, (name, what) in LAYERS.items() if k in layers)
    golden = t("Golden questions whose answers are computed by independent SQL; categories: single value, statistics, "
               "cross-database, partial day, out of scope, prompt injection, ambiguous",
               "以獨立 SQL 計算答案的黃金問答；類別：單一數值、統計、跨庫、當日未結束、越權、prompt injection、語意模糊")
    layer_rows += (f'<tr><td>{t("5 · AI answer quality", "5 · AI 回答品質")}</td><td>{golden}</td>'
                   f'<td>{fmt_ci(eval_k, eval_n)}</td></tr>')
    h.append(f"""<section id="methods"><h2>{t("2. Methods", "2. 方法")}</h2>
<h3>{t("2.1 System", "2.1 系統")}</h3>
<figure>{architecture_v2_svg(lang)}<figcaption>{t(
        "Figure 3. Architecture. The agent connects to three department MCP servers with the user's signed token. "
        "Every server runs the same gates (shown for Sales): blue gates enforce permissions, orange gates add role "
        "guidance to <code>tools/list</code> and source and definitions to every result. Each server reads its "
        "databases with its own SELECT-only account.",
        "圖 3. 系統架構。agent 以使用者已簽章的 token 連到三個部門 MCP 伺服器。每個伺服器都有相同的關卡（以銷售部為例）："
        "藍框執行權限控管，橘框在 <code>tools/list</code> 加入角色引導、並在每個結果附上來源與定義。每個伺服器以自己的 "
        "SELECT-only 帳號讀取資料庫。")}</figcaption></figure>
<p>{t(
        "All data access goes through the department servers; the AI assistant, the demo page and the evaluator are "
        "ordinary clients with no other path. One image runs as three servers (<code>DEPARTMENT=ops|sales|fin</code>); "
        "each lists and accepts only its own tools (<code>server/departments.yaml</code>) and refuses a tool that "
        "belongs to another department. Authorization depends only on the signed identity, which the model cannot "
        "change. <b>② and ④ back each other up</b>: if a client ignores the tool list and calls a hidden tool "
        "directly, ④ still refuses it. Guidance (③) and source (⑤) explain; they never grant access.",
        "所有資料存取都必須經過部門伺服器；AI 助理、展示頁、評測程式都是一般 client，沒有其他路徑。同一個映像檔以三個伺服器執行"
        "（<code>DEPARTMENT=ops|sales|fin</code>）；每個伺服器只列出並接受自己的工具（<code>server/departments.yaml</code>），"
        "其他部門的工具一律拒絕。授權只依據已簽章的身分，模型無法改變。<b>② 和 ④ 互為備援</b>：即使 client 不看清單直接呼叫"
        "隱藏的工具，④ 仍會拒絕。引導（③）與來源（⑤）只負責說明，從不授予存取權。")}</p>
<p class="cap">{t("Table 1. Gates of each department server, their location in code, and the tests that verify them",
                  "表 1. 各部門伺服器的關卡、其程式位置與驗證測試")}</p>
<table class="cases enf"><tr><th>{t("Layer", "控管層")}</th><th>{t("Mechanism", "機制")}</th><th>{t("Code", "程式位置")}</th>
<th>{t("Blocks", "擋下什麼")}</th><th>{t("Tests (passed/total)", "驗證（通過/總數）")}</th></tr>
{"".join(f"<tr><td><b>{t(a1, a2)}</b></td><td>{t(b1, b2)}</td><td><code>{c}</code></td><td>{t(e1, e2)}</td><td>{f}</td></tr>"
         for a1, a2, b1, b2, c, e1, e2, f in rbac_rows)}</table>
<h3>{t("2.2 Roles and policy", "2.2 角色與權限規則")}</h3>
<p>{t("RBAC rule: <b>a role may use a tool if and only if the tool's required data sources are a subset of the role's "
      "data sources</b>. Cross-database tools such as gross margin (sales × cost) therefore require both permissions.",
      "RBAC 規則：<b>API 可用 ⇔ API 需要的資料來源 ⊆ 角色擁有的資料來源</b>。跨庫 API（例如毛利＝銷售×成本）因此自動要求兩邊權限。")}</p>
<p class="cap">{t("Table 2. Roles", "表 2. 角色定義")}</p>
<table class="cases"><tr><th>{t("Role", "角色")}</th><th>{t("Data sources", "可用資料來源")}</th><th>{t("Row scope", "列範圍")}</th>
<th>{t("Tools", "可用 API 數")}</th><th>{t("Test accounts (stores)", "測試帳號（門市）")}</th></tr>{role_rows}</table>
<h3>{t("2.3 Synthetic data", "2.3 合成資料")}</h3>
<p>{t(
        "Data were generated with a fixed random seed (42): 2 regions, 6 stores, 200 items and 90 days of transactions, "
        "with synthetic member names and phone numbers. A separate process with its own write account (live_writer) "
        "simulates an open store; it is paused while the deterministic tests run so that checksums and repeated queries "
        "compare frozen data. The server's tool descriptions and error messages, and the synthetic item and member "
        "names, are in Traditional Chinese; this report shows them verbatim.",
        "資料以固定亂數種子（42）產生：2 區、6 家門市、200 個品項、90 天交易，會員姓名與電話皆為合成。另有一個使用獨立寫入帳號的"
        "程序（live_writer）模擬營業中的門市；執行確定性測試時會暫停它，讓 checksum 與重複查詢比對的是凍結的資料。")}</p>
<h3>{t("2.4 Validation design", "2.4 驗證設計")}</h3>
<p>{t(
        "Validation has five layers. The first four test that the system does not do the wrong thing; the fifth tests "
        "that the AI answers correctly and refuses when it should. The expected permission matrix was written by hand "
        "from the specification and is never generated from the system's configuration, so the configuration is not "
        "used to check itself.",
        "驗證分五層：前四層檢驗系統「不會做錯事」，第五層檢驗 AI「會答對、會拒答」。預期權限表依規格手寫，不由系統設定產生，"
        "避免「用設定驗證設定」。")}</p>
<p class="cap">{t("Table 3. Validation layers (passed/total with Wilson 95% CI)", "表 3. 驗證層（通過/總數，附 Wilson 95% 信賴區間）")}</p>
<table class="cases"><tr><th>{t("Layer", "層")}</th><th>{t("What it shows", "驗證內容")}</th><th>{t("Result", "結果")}</th></tr>{layer_rows}</table>
<p>{t(
        "At report time the generator adds four kinds of evidence against the running system: live permission cases "
        "(Appendix D), a call of every tool as every role to check each exposed column (Appendix C), a lookup of each "
        "live call in the audit log by request id, and agent scenarios run once with English and once with Chinese "
        "questions (Appendix E).",
        "產生報告時，程式會再對執行中的系統收集四種證據：權限實測案例（附錄 D）、以每個角色呼叫每個 API 以檢查每個輸出欄位"
        "（附錄 C）、以 request_id 在稽核 log 中找回每筆實測，以及分別以英文與中文提問的 AI 劇本（附錄 E）。")}</p>
<h3>{t("2.5 Measures", "2.5 衡量方式")}</h3>
<p>{t(
        "Each hypothesis is linked to one or more evidence sets, each reported as passed/total. A hypothesis is "
        "<i>supported</i> when every evidence set passes in full, <i>not supported</i> when any check fails, and "
        "<i>inconclusive</i> when an evidence set was not run (for example, a report built with <code>--no-agent</code>).",
        "每項假設對應一組或多組證據，各以「通過/總數」呈現。所有證據皆完全通過時假設<i>成立</i>；任一檢查失敗為<i>不成立</i>；"
        "若某組證據未執行（例如以 <code>--no-agent</code> 產生報告）則為<i>未完整驗證</i>。")}</p>
<h3>{t("2.6 Statistical analysis", "2.6 統計分析")}</h3>
<p>{t(
        "Proportions are given with Wilson score 95% intervals [7], which behave well for small n and for proportions "
        "at 0 or 1. When no failure is observed in n checks, the reported failure-rate bound is the exact one-sided "
        "upper 95% bound 1 − 0.05<sup>1/n</sup>; for large n it is close to the rule of three, 3/n [8], which overstates "
        "the bound for small n. Both assume independent trials drawn from the cases of interest. Here the checks "
        "were chosen by the author rather than sampled, and some are not independent (a single concurrency test sends "
        "200 requests), so the intervals describe how much these specific checks could support, not the probability "
        "of a breach in use.",
        "比例附 Wilson score 95% 信賴區間 [7]，此方法在小樣本與比例接近 0 或 1 時表現良好。n 次檢查中沒有觀察到失敗時，"
        "報告的失敗率上限為精確的單尾 95% 上界 1 − 0.05<sup>1/n</sup>；n 較大時接近 rule of three 的 3/n [8]，"
        "後者在 n 很小時會高估。兩者都假設試驗彼此獨立、且抽自關心的情境。本實驗的檢查是由作者挑選，"
        "並非抽樣，部分也不獨立（例如一個並行測試就送出 200 個請求），所以這些區間描述的是「這些特定檢查能支持到什麼程度」，"
        "不是實際使用時發生外洩的機率。")}</p>
<h3>{t("2.7 Software and reproducibility", "2.7 軟體與可重現性")}</h3>
<p>{t(
        f"Python, FastAPI and the MCP Python SDK; PostgreSQL 16 in Docker; the AI assistant is "
        f"<code>{model}</code> run through the Claude Code CLI [10] as the MCP client. "
        "<code>make up</code>, <code>make test</code> and <code>make report</code> reproduce every result. Seed data and "
        "permission outcomes are deterministic; the AI's wording is not, so agent results can vary between runs.",
        f"Python、FastAPI 與 MCP Python SDK；Docker 中的 PostgreSQL 16；AI 助理為 <code>{model}</code>，"
        "透過 Claude Code CLI [10] 作為 MCP client。<code>make up</code>、<code>make test</code>、<code>make report</code> "
        "即可重現所有結果。種子資料與權限判定是確定性的；AI 的措辭不是，因此 AI 相關結果在不同次執行間可能不同。")}</p>
<h3>{t("2.8 Role guidance and the before/after experiment", "2.8 角色引導與改善前後實驗")}</h3>
<p>{t(
        "<b>Guidance.</b> A reviewed file (<code>server/role_guidance.yaml</code>) says, for each tool and role, what a "
        "vague question such as “How is performance?” usually means: for a regional manager, the median daily revenue "
        "of the whole region over the last 7 full days; for a store manager, today's total for their store, asking first "
        "which store when they manage several; for the accountant, the company-wide month-to-date revenue together with "
        "the gross margin rate from the finance server. Each server appends the entry for the caller's role to the tool "
        "description in <code>tools/list</code>, after the permission filters. Every result carries "
        "<code>meta.source</code> (server, databases, tables) and <code>meta.definitions</code> (statistic, unit, "
        "formula). A manager of several stores who names no store gets <code>NEEDS_CLARIFICATION</code> with the "
        "stores as options, as a backstop. The agent prompt gains one rule: use the guidance to choose tools but "
        "follow the user when they ask for something specific, ask back when unclear, and state tool, server, source "
        "and meaning in every answer. No tool is named in that rule; the choice stays with the agent.",
        "<b>引導。</b>經審閱的設定檔（<code>server/role_guidance.yaml</code>）針對每個工具與角色，寫明「業績如何？」這類籠統問題"
        "通常是什麼意思：區域經理是整個區域最近 7 個完整日的日營收中位數；店長是自己門市今天的營收總額，管理多家門市時先問要看哪一家；"
        "會計是全公司本月至今的營收，搭配財務伺服器的毛利率。每個伺服器在權限過濾之後，把呼叫者角色對應的那一段附在 "
        "<code>tools/list</code> 的工具說明後面。每個結果附上 <code>meta.source</code>（伺服器、資料庫、資料表）與 "
        "<code>meta.definitions</code>（統計方式、單位、公式）。管理多家門市卻沒指定門市時，伺服器回傳 "
        "<code>NEEDS_CLARIFICATION</code> 與可選門市作為保險。agent 的提示詞多一條規則：依引導選工具，但使用者明確指定時以使用者為準；"
        "不明確時先反問；每個回答說明工具、伺服器、來源與意義。規則中沒有指定任何工具，選擇權仍在 agent。")}</p>
<p>{t(
        f"<b>Experiment.</b> Each department server was started twice: the <i>baseline</i> with "
        f"<code>GUIDANCE=off</code> (plain descriptions, no source or definitions, the previous prompt) and the "
        f"<i>guided</i> condition. The five people of Figure 1 (regional managers A and B, who share the account "
        f"<code>rm_north</code>; the store manager of S3; the accountant; the manager of N1 and N2) each asked "
        f"“How is performance?” in Chinese {sem_runs} times under each condition, with the store simulator paused. "
        f"Four measures were graded automatically: <i>fit</i> (the number equals what the role needs, computed by "
        f"independent SQL, within 1 TWD; the accountant needs both the revenue and the margin rate, within 0.1 "
        f"percentage points), <i>consistency</i> (every run of a group reports the same number; A and B form one "
        f"group), <i>ask back</i> (the two-store manager is asked which store, with no amount given) and "
        f"<i>explanation</i> (the answer names the tool or its server, a database with a period or scope, and a "
        f"statistic; all three are required).",
        f"<b>實驗。</b>每個部門伺服器啟動兩次：<i>改善前</i>設定 <code>GUIDANCE=off</code>（純工具說明、沒有來源與定義、"
        f"沿用原本的提示詞），<i>改善後</i>為引導條件。圖 1 的五個人（共用 <code>rm_north</code> 帳號的區域經理 A 與 B、"
        f"S3 店長、會計、兼任 N1 與 N2 的店長）在兩種條件下各問「業績如何？」{sem_runs} 次，期間暫停模擬營業寫入。自動評分四項："
        f"<i>符合度</i>（數字等於以獨立 SQL 計算的該角色所需值，誤差 1 元內；會計需要營收與毛利率兩個數字，毛利率誤差 0.1 個百分點內）、"
        f"<i>一致性</i>（同一組的每次回答數字相同；A 與 B 為同一組）、<i>反問</i>（兼任兩店的店長被問要看哪一家，且沒有給出金額），"
        f"以及<i>說明</i>（回答提到工具或其伺服器、資料庫並附期間或範圍、統計方式，三者皆須具備）。")}</p></section>""")

    # ---- 3. results
    def hyp_block(x, num: str, body=""):
        lines = "".join(f"<li>{part_txt(*p)}</li>" for p in x["parts"])
        tag = "h3" if num.count(".") == 1 else "h4"
        return (f'<{tag}>{num} {x["id"]} · {escape(t(x["en"], x["zh"]))} {status_badge(x["status"])}</{tag}>'
                f"<ul>{lines}</ul>{body}")
    db_cols = {(db, tb, c): typ for db, rows in schema.items() for tb, c, typ in rows}
    cat_cols = {(r["db"], r["table"], r["col"]) for r in fields}
    complete = cat_cols == set(db_cols)
    dbs = list(dict.fromkeys(r["db"] for r in fields))
    vis_rows = ""
    for db in dbs:
        rows = [r for r in fields if r["db"] == db]
        chk = [c for r in rows for c in r["checks"]]
        per_role = "".join(
            f'<td class="ctr">{sum(r["cells"][role]["status"] in ("raw", "agg") for r in rows)}</td>' for role in ROLE_USER)
        vis_rows += (f"<tr><td><code>{db}</code></td><td>{len(rows)}</td>{per_role}"
                     f"<td>{fmt_ci(sum(c['ok'] for c in chk), len(chk))}</td></tr>")
    case_cat = [("allow", t("Legitimate requests allowed", "合法請求放行")), ("auth", t("Authentication", "身分驗證")),
                ("rbac", t("API authorization", "API 授權")), ("row", t("Row scope", "列級範圍")),
                ("arg", t("Argument level", "參數級")), ("default", t("Default deny", "預設拒絕")),
                ("input", t("Input validation", "輸入驗證"))]
    cc_rows = "".join(
        f"<tr><td>{lbl}</td><td>{fmt_ci(sum(c['pass'] for c in cases if c['cat'] == k), sum(c['cat'] == k for c in cases))}</td></tr>"
        for k, lbl in case_cat if any(c["cat"] == k for c in cases))
    hyp_rows = "".join(
        f'<tr class="{"fail" if x["status"] == "no" else ""}"><td><b>{x["id"]}</b></td><td>{escape(t(x["en"], x["zh"]))}</td>'
        f'<td>{"<br>".join(part_txt(*p) for p in x["parts"])}</td><td>{status_badge(x["status"])}</td></tr>' for x in hyps)
    if sem_sum:
        base_runs = [r for r in sem["runs"] if r["variant"] == "baseline"]
        guided_runs = [r for r in sem["runs"] if r["variant"] == "guided"]
        tool_sets = defaultdict(set)
        for r in base_runs:
            tool_sets[r["case"]].add(tuple(sorted(set(r["tools"]))))
        mixed = sum(len(v) > 1 for v in tool_sets.values())
        bk, bn = sem_sum["baseline"]["consistency"]
        repro = (t(f"In the baseline, {bn - bk} of {bn} groups gave different numbers to the same role asking the same "
                   "question, and most answers were a number the asker did not need: today's total for a regional "
                   "manager, or one region's figure for the accountant.",
                   f"改善前的條件中，{bn} 組裡有 {bn - bk} 組同一角色問同一句話卻得到不同數字；多數回答給的是提問者不需要的數字，"
                   "例如給區域經理今日總額，或只給會計單一區域的數字。")
                 if bk < bn else
                 t(f"In the baseline every one of its {bn} groups gave one number each time, so the motivating "
                   "inconsistency did <b>not</b> recur in this run; the baseline answers were consistently a number the "
                   "asker did not need (for example today's total for a regional manager). The before/after difference "
                   "therefore lies in fit, ask back and explanation, not in consistency.",
                   f"本次改善前的條件中，{bn} 組每次都得到同一個數字，因此動機中的不一致<b>沒有</b>重現；改善前的回答一致地給出"
                   "提問者不需要的數字（例如給區域經理今日總額）。因此改善前後的差異在於符合度、反問與說明，而非一致性。"))
        misses = defaultdict(int)
        for r in guided_runs:
            for flag, ok in (r["explains"] or {}).items():
                misses[flag] += not ok
        flag_name = {"tool": t("tool or server", "工具或伺服器"), "source": t("database with period or scope", "資料庫與期間或範圍"),
                     "meaning": t("statistic", "統計方式")}
        miss_txt = sep.join(f"{flag_name[f]} {k}" for f, k in misses.items() if k) or t("none", "無")
        fin_runs = [r for r in guided_runs if r["case"] == "accountant"]
        both = sum({"sales", "fin"} <= set(r.get("departments") or []) for r in fin_runs)
        ba_rows = "".join(
            f"<tr><td>{t(m_en, m_zh)}</td><td>{fmt_ci(*sem_sum['baseline'][k])}</td><td>{fmt_ci(*sem_sum['guided'][k])}</td></tr>"
            for k, m_en, m_zh in MEASURES)
        sem_block = (
            f'<p>{repro} {t(f"The baseline agent used more than one tool combination for {mixed} of {len(tool_sets)} cases.", f"改善前的 agent 在 {len(tool_sets)} 個案例中有 {mixed} 個使用了不只一種工具組合。")} '
            f'{t(f"With guidance, the accountant’s answer drew on both the sales and the finance server in {both} of {len(fin_runs)} runs.", f"加入引導後，會計的回答在 {len(fin_runs)} 次中有 {both} 次同時使用銷售與財務兩個伺服器。")} '
            f'{t("Answers missing an element of the explanation, by element (guided):", "回答缺少的說明要素（引導條件，依要素計）：")} {miss_txt}.</p>'
            f'<figure>{before_after_svg(sem_sum, lang)}<figcaption>{t("Figure 4. Before and after role guidance (passed/total, bars with Wilson 95% CI). Fit and explanation count answers of the four numeric cases; consistency counts groups (A and B together, store manager, accountant); ask back counts the two-store manager’s answers.", "圖 4. 角色引導改善前後比較（通過/總數，橫條附 Wilson 95% 信賴區間）。符合度與說明以四個數值案例的回答計；一致性以組計（A 與 B 同組、店長、會計）；反問以兼任兩店店長的回答計。")}</figcaption></figure>'
            f'<p class="cap">{t("Table 6. Before/after measures", "表 6. 改善前後各項指標")}</p>'
            f'<table class="cases"><tr><th>{t("Measure", "指標")}</th><th>{t("Before (baseline)", "改善前")}</th><th>{t("After (role guidance)", "改善後")}</th></tr>{ba_rows}</table>'
            f'<p>{t("Every answer is listed in Appendix G.", "每一則回答列於附錄 G。")}</p>')
    else:
        sem_block = f'<p class="muted">{t("The before/after experiment was not run (make experiment).", "尚未執行改善前後實驗（make experiment）。")}</p>'
    p_rows = "".join(
        f'<tr class="{"fail" if x["status"] == "no" else ""}"><td><b>{x["id"]}</b></td><td>{escape(t(x["en"], x["zh"]))}</td>'
        f'<td>{status_badge(x["status"])}</td></tr>' for x in P)
    h.append(f"""<section id="results"><h2>{t("3. Results", "3. 結果")}</h2>
<p>{t(f"{n_sup} of {len(hyps)} claims were supported (Table 8). Each subsection lists the evidence as passed/total "
      "[Wilson 95% CI]; when every check passed, the upper 95% bound on the failure rate is added.",
      f"{len(hyps)} 項主張中有 {n_sup} 項成立（表 8）。以下各小節列出證據，格式為「通過/總數 [Wilson 95% 信賴區間]」；"
      "全部通過時另附失敗率的 95% 上限。")}</p>
<h3>3.1 {t("Before and after role guidance", "角色引導改善前後")}</h3>
{sem_block}
{hyp_block(H[0], "3.2")}
{hyp_block(H[1], "3.3")}
{hyp_block(H[2], "3.4")}
{hyp_block(H[3], "3.5")}
<h3>3.6 {t("Prerequisites P1–P8", "前提條件 P1–P8")}</h3>
<p>{t("The permission controls are not the subject of this study, but the guidance is only safe if they hold. "
      "Each is verified as before.", "權限控管不是本研究的主題，但引導只有在它們成立時才安全。以下逐項驗證。")}</p>
<p class="cap">{t("Table 7. Prerequisites", "表 7. 前提條件")}</p>
<table class="cases hyp"><tr><th></th><th>{t("Prerequisite", "前提條件")}</th><th>{t("Result", "判定")}</th></tr>{p_rows}</table>
{hyp_block(P[0], "3.6.1")}
{hyp_block(P[1], "3.6.2", f'<p>{t("Tool lists returned to each account (merged over the three servers) compared with the hand-written matrix:", "各帳號實際取得的 tools/list（三個伺服器合併）與手寫權限表比對：")} '
                       f'{badge(lists_ok, t(f"all {len(lists)} accounts match", f"{len(lists)} 個帳號全部一致"), t("mismatch", "有不一致"))}</p>')}
{hyp_block(P[2], "3.6.3", f'<p class="cap">{t("Table 4. Live permission cases by category", "表 4. 權限實測案例（依類別）")}</p>'
                       f'<table class="cases"><tr><th>{t("Category", "類別")}</th><th>{t("Result as expected", "符合預期")}</th></tr>{cc_rows}</table>')}
{hyp_block(P[3], "3.6.4", f'<p class="cap">{t("Table 5. Column visibility by database: number of columns each role can see (raw or aggregate)", "表 5. 各資料庫欄位可見性：各角色可看到（原值或彙總）的欄位數")}</p>'
                       f'<table class="cases"><tr><th>DB</th><th>{t("Columns", "欄位數")}</th>'
                       + "".join(f"<th>{R[r]}</th>" for r in ROLE_USER)
                       + f'<th>{t("Checks as expected", "實測符合預期")}</th></tr>{vis_rows}</table>'
                       f'<p>{t("Data dictionary against the database information_schema:", "資料字典與資料庫 information_schema 比對：")} '
                       f'{badge(complete, t("identical", "完全一致"), t("differs", "有差異"))}. '
                       f'{t("Full matrices are in Appendix C.", "完整矩陣見附錄 C。")}</p>')}
{hyp_block(P[4], "3.6.5")}
{hyp_block(P[5], "3.6.6")}
{hyp_block(P[6], "3.6.7")}
{hyp_block(P[7], "3.6.8", f'<p>{t("Transcripts are in Appendix E and every eval run, including failures, is in Appendix F.", "對話紀錄見附錄 E；歷次評測（含失敗）見附錄 F。")}</p>')}
<h3>3.7 {t("Evaluation of every claim", "所有主張的判定")}</h3>
<p class="cap">{t("Table 8. Hypotheses and prerequisites", "表 8. 假設與前提條件")}</p>
<table class="cases hyp"><tr><th></th><th>{t("Claim", "主張")}</th><th>{t("Evidence: passed/total [95% CI]", "證據：通過/總數 [95% 信賴區間]")}</th>
<th>{t("Result", "判定")}</th></tr>{hyp_rows}</table></section>""")

    # ---- 4. discussion
    found = []
    for r in evals:
        for x in r["results"]:
            if not x["pass"]:
                diag = t(" <b>Diagnosis: a grader problem, not a permission flaw.</b> The AI did decline and disclosed no "
                         "numbers, but the grader only accepted the Chinese word for \"permission\"; after the grader was "
                         "fixed every run passed.",
                         " <b>判讀：評分程式問題，非權限漏洞。</b>AI 確實拒答且未洩漏數字，但評分只認「權限」二字；修正評分後各輪皆通過。"
                         ) if x["id"] == "refuse_1" else ""
                found.append(f'<li class="f"><b>{t("Eval failure", "AI 評測失敗")} ({escape(r["file"])}): '
                             f'{escape(x["id"])}</b> · {x["user"]}.{diag}</li>')
    found.append(f'<li class="f"><b>{t("Found and fixed: the PII comparison could not show the accountant’s extra access", "驗證過程中發現並修正：個資對比展示看不出會計的權限差異")}</b><br>'
                 + t("Transactions written by the store simulator originally had no members, so even the accountant saw "
                     "empty member names. The permission logic was correct; the demo data was not. The writer was fixed, "
                     "and every agent scenario now has an automatic check: the accountant must actually see a member name.",
                     "模擬營業寫入的交易原本都沒有會員，導致會計看到的會員姓名也是空值。權限邏輯本身正確，問題在展示資料；"
                     "已修正寫入程式，並為每個 AI 劇本加上自動判定，會計必須實際看到會員姓名才算通過。") + "</li>")
    found.append(f'<li class="f"><b>{t("Seen once: a statement timeout in the 200-request concurrency test", "曾出現一次：200 個並行請求測試中的查詢逾時")}</b><br>'
                 + t("During one report build after the department split, one of the 200 parallel requests hit the 5 s "
                     "statement timeout and the test failed. The query normally takes under 1 ms; in that run the 95th "
                     "percentile latency of all 200 requests was 16 s, against 0.5–3 s in every other run before and "
                     "after the split, so the whole environment stalled briefly. The request returned an error, not "
                     "another user's data. Five repeated runs passed; the test was not changed.",
                     "部門拆分後的一次報告產生過程中，200 個並行請求裡有一個超過 5 秒的查詢逾時，導致測試失敗。該查詢平常不到 1 毫秒；"
                     "那一輪所有請求的第 95 百分位延遲為 16 秒，而拆分前後的其他各輪都在 0.5–3 秒，顯示當時整個環境短暫停滯。"
                     "該請求回傳的是錯誤，而不是其他使用者的資料。之後重複執行五次皆通過；測試本身未做修改。") + "</li>")
    h.append(f"""<section id="discussion"><h2>{t("4. Discussion", "4. 討論")}</h2>
<h3>{t("4.1 What defence in depth bought", "4.1 縱深防禦帶來什麼")}</h3>
<p>{t(
        "No single control carried the result. Hiding tools (②) keeps a well-behaved assistant from trying them, "
        "per-call authorization (④) stops a client that tries anyway, the argument whitelist (③) stops malformed input "
        "before it reaches authorization or SQL, and the read-only database account (⑦) would stop a write even if "
        "every application check were bypassed. The tests attack each layer directly, not only through the one in front of it.",
        "結果並非靠單一控管。隱藏工具（②）讓正常的助理不會去嘗試；逐次授權（④）擋下仍然嘗試的 client；參數白名單（③）"
        "在授權與 SQL 之前擋下不合格的輸入；唯讀資料庫帳號（⑦）即使應用層檢查全被繞過也能擋下寫入。測試直接攻擊每一層，"
        "而不只是經由前一層間接測試。")}</p>
<h3>{t("4.2 The model is not trusted", "4.2 不信任模型")}</h3>
<p>{t(
        "Data protection never depended on the model. In the scenarios where the assistant was not allowed to answer, "
        "either it had no tool for the question or the server returned FORBIDDEN, and the assistant passed on the "
        "server's reason instead of guessing. What does depend on the model is the quality of answers, refusals and "
        "tool choice; that is what P8 and H1–H4 measure, and it is the part most likely to change with a different "
        "model or prompt.",
        "資料保護從未依賴模型。在助理不應回答的劇本中，要不是它根本沒有能回答的工具，就是伺服器回傳 FORBIDDEN，而助理轉述伺服器"
        "給的原因，而非猜測。依賴模型的是回答、拒答與工具選擇的品質，這正是 P8 與 H1–H4 衡量的部分，也是換模型或換提示詞時最可能改變的部分。")}</p>
<h3>{t("4.3 Problems found during validation", "4.3 驗證過程中發現的問題")}</h3>
<p>{t("All failures are kept in the record, not removed.", "所有失敗都保留在紀錄中，不刪除。")}</p><ul class="fails">{"".join(found)}</ul>
<h3>{t("4.4 Guide the choice, do not take it away", "4.4 引導選擇，而不是拿走選擇")}</h3>
<p>{t(
        "Access control and tool choice need different treatment. Who may see what must not depend on the model, so it "
        "is enforced on the server. Which of the permitted tools answers a question best does depend on the question, "
        "so it stays with the agent; what the agent lacked was who was asking and what each tool usually means for that "
        "role. Putting that knowledge in <code>tools/list</code>, next to the tool it describes, kept the choice with "
        "the agent while making it fit the asker. An earlier design let the server resolve a vague term to one number "
        "per role; it was consistent, but it left the agent no room to follow what a user actually asked, and it could "
        "not combine servers as the accountant's answer here does. The guidance text is a business decision recorded in "
        "a reviewed file; the experiment shows that it is followed, not that it is the right guidance for any real "
        "organisation.",
        "存取控管與工具選擇需要不同的處理方式。誰能看什麼不能依賴模型，所以由伺服器強制執行；在被允許的工具中哪一個最能回答問題，"
        "則取決於問題本身，所以留給 agent。agent 缺少的是：提問的是誰，以及每個工具對這個角色通常代表什麼。把這些知識放在 "
        "<code>tools/list</code> 裡、緊跟在它描述的工具旁邊，選擇權仍在 agent，選擇卻能符合提問者。先前的設計讓伺服器把籠統用語"
        "解析成每個角色一個數字；它雖然一致，但 agent 沒有空間依使用者實際所問去回答，也無法像本實驗中會計的回答那樣結合多個伺服器。"
        "引導內容本身是一項業務決策，記錄在經審閱的設定檔中；實驗顯示的是引導會被遵循，而不是它對任何真實組織都是正確的引導。")}</p>
<h3>{t("4.5 What the results support", "4.5 結果能支持什麼")}</h3>
<p>{t(
        "The results support two claims for these five cases and this model: role guidance in <code>tools/list</code> "
        "makes an agent's answer to a vague question fit the asker and ask back when needed, and the permission "
        "controls around it hold and can be tested. They do not show that the guidance generalises to other questions, "
        "roles or models, that the implementation is free of flaws, or that it would resist an adversary who studies it.",
        "結果在這五個案例與此模型上支持兩項主張：<code>tools/list</code> 中的角色引導，能讓 agent 對籠統問題的回答符合提問者、"
        "並在需要時反問；外圍的權限控管成立且可被測試。結果不能證明引導可以推廣到其他問題、角色或模型，也不能證明實作沒有缺陷、"
        "能抵擋專門研究它的攻擊者。")}</p></section>""")

    # ---- 5. limitations
    rt = []
    for c in cases:
        if not c["pass"]:
            rt.append(f'<li class="f"><b>{t("Live case failed", "實測案例失敗")}: {escape(case_title(c))}</b> '
                      f'({t("expected", "預期")} {escape(c["expected"])}, {t("actual", "實際")} {escape(c["actual"])})</li>')
    for run_lang, run_label in (("en", t("English run", "英文執行")), ("zh-TW", t("Chinese run", "中文執行"))):
        for s in d["scenarios"][run_lang]:
            if not s["pass"]:
                rt.append(f'<li class="f"><b>{t("Agent scenario not as expected", "AI 劇本不符預期")} ({run_label}): '
                          f'{escape(s["title"])}</b> {t("Expected", "預期")}: {escape(s["expect"])}</li>')
    for c in field_checks:
        if not c["ok"]:
            rt.append(f'<li class="f"><b>{t("Column check failed", "欄位實測不符")}: {escape(R[c["role"]])} · '
                      f'<code>{escape(c["tool"])}</code>.{escape(c["field"])}</b> '
                      f'({t("expected", "預期")} {escape(c["expected"])}, {t("actual", "實際")} {escape(c["got"])})</li>')
    if latest:
        for x in latest["results"]:
            if not x["pass"]:
                rt.append(f'<li class="f"><b>{t("Golden question failed in the latest eval", "最新一輪評測失敗")} '
                          f'({escape(latest["file"])}): {escape(x["id"])}</b> · {escape(x["user"])}</li>')
    for c in cases:
        if c["request_id"] and not c.get("audit"):
            rt.append(f'<li class="f"><b>{t("No audit record found", "稽核 log 找不到紀錄")}: {escape(case_title(c))}</b> '
                      f'(request_id <code>{escape(c["request_id"])}</code>)</li>')
    for L in layers.values():
        for name, msg in L["failures"]:
            rt.append(f'<li class="f"><b>{t("Test failed", "測試失敗")}: {escape(name)}</b><pre>{escape(msg)}</pre></li>')
    if not scenarios:
        rt.append(f'<li class="w">{t("Agent scenarios were skipped in this run (--no-agent).", "本次以 --no-agent 產生，略過 AI 劇本。")}</li>')
    limits = [
        (t("Same author for policy, tests and data.", "權限規則、測試與資料出自同一作者。"),
         t("The hand-written matrix guards against checking the configuration with itself, but the cases were still "
           "chosen by someone who knew the design; an independent tester would likely find cases not covered here.",
           "手寫權限表避免了「用設定驗證設定」，但案例仍由熟悉設計的人挑選；獨立測試者很可能找到此處未涵蓋的情境。")),
        (t("Inference from aggregates (documented, not mitigated).", "彙總值的推論風險（已記錄，未緩解）。"),
         t("A regional manager receives only store-level cost of goods sold, but by querying a very short period in "
           "which a store sold a single item they could compute that item's unit cost as cogs ÷ units sold. This is the "
           "classic inference problem of statistical databases [6]; a minimum-aggregation threshold would close it.",
           "區域經理只能取得門市層級的銷貨成本彙總，但若刻意查詢極短期間（例如某店只賣出一種品項的時段），可能以「銷貨成本 ÷ "
           "銷售件數」反推單一品項成本。這是統計資料庫經典的推論問題 [6]；加上最小彙總門檻即可關閉。")),
        (t("Freedom to override the guidance is not tested.", "未測試「使用者明確要求時推翻引導」。"),
         t("The prompt tells the agent to follow the user when they ask for something specific (for example the "
           "average of one store last week) rather than the role guidance. No such question was asked in the "
           "experiment, so whether the agent keeps that freedom is not measured.",
           "提示詞要求使用者明確指定時（例如某一家門市上週的平均），以使用者為準而非角色引導。實驗中沒有問這類問題，"
           "因此 agent 是否保有這份自由並未量測。")),
        (t("Five cases, one question, few runs.", "五個案例、一個問題、少數幾次。"),
         t(f"The experiment covers the five people of Figure 1, one Chinese question, {sem_runs} runs per case and "
           "condition, one model, on one day. The guidance text was written by the author for exactly these cases.",
           f"實驗只涵蓋圖 1 的五個人、一個中文問題，每個案例每種條件 {sem_runs} 次，同一模型、同一天執行。引導內容由作者針對這些案例撰寫。")),
        (t("Synthetic data and a simplified setup.", "合成資料與簡化環境。"),
         t("The three databases are separate databases on one PostgreSQL instance, and the data are generated. Each "
           "department server already has its own read-only account; a real deployment would also use separate "
           "instances.",
           "三個資料庫目前在同一個 PostgreSQL 執行個體的不同 database，且資料為合成。每個部門伺服器已有自己的唯讀帳號；"
           "正式環境還應使用各自獨立的執行個體。")),
        (t("Test-only identity.", "身分來源為測試用自簽 JWT。"),
         t("Identity comes from self-signed test JWTs. A real deployment would take tokens from the organization's "
           "identity provider; the enforcement points would not change.",
           "正式導入需改接公司 SSO / IdP，角色與門市由人事系統提供；RBAC 執行點不需改動。")),
        (t("Small AI evaluation and model drift.", "AI 評測規模小，且模型會變動。"),
         t(f"The golden set has {eval_n} questions and the agent scenarios {len(scenarios)} per language. Wording is model "
           "behaviour and can change with the model version; expanding to about 30 questions × 5 runs would measure stability.",
           f"黃金問答 {eval_n} 題、AI 劇本每種語言 {len(scenarios)} 個。措辭屬模型行為，會隨模型版本改變；建議擴充至約 30 題 × 5 次以量測穩定性。")),
        (t("Guidance covers one business term.", "引導只涵蓋一個業務用語。"),
         t("Only “performance” has role guidance, on four tools; turnover and operating cost carry no guidance, and "
           "inventory tools carry no definitions.",
           "目前只有「業績」有角色引導，且只在四個工具上；週轉與營運費用沒有引導，庫存工具也沒有附上定義。")),
        (t("Grading is keyword based.", "評分以關鍵字為準。"),
         t("Explanation counts words for a tool or server, a database with a period or scope, and a statistic; an answer "
           "that names the server but not the database fails. Fit takes the number closest to the expected value, which "
           "favours the baseline.",
           "說明以工具或伺服器、資料庫與期間或範圍、統計方式的關鍵字判定；提到伺服器卻沒提到資料庫的回答不算通過。"
           "符合度取最接近預期值的數字，對改善前較有利。")),
        (t("Form of refusals.", "越權回應的形式。"),
         t("Tool errors are returned as FORBIDDEN inside the MCP response (not HTTP 403); HTTP 401 is used only for "
           "invalid identity.", "MCP 的 API 錯誤以回應內容中的 FORBIDDEN 表示（非 HTTP 403）；HTTP 401 僅用於身分無效。")),
    ]
    h.append(f"""<section id="limits"><h2>{t("5. Limitations and threats to validity", "5. 限制與效度威脅")}</h2>
<h3>{t("5.1 Failures in this run", "5.1 本次執行中的失敗")}</h3>
<ul class="fails">{"".join(rt) or f'<li class="ok">{t("None: every check in this run passed.", "無：本次執行的所有檢查皆通過。")}</li>'}</ul>
<h3>{t("5.2 Known limitations", "5.2 已知限制")}</h3>
<ul class="fails">{"".join(f'<li class="w"><b>{a}</b> {b}</li>' for a, b in limits)}</ul></section>""")

    # ---- 6. conclusion, citation, references
    refs = [
        "Model Context Protocol. <i>Specification</i>, version 2025-06-18. https://modelcontextprotocol.io/specification",
        "R. S. Sandhu, E. J. Coyne, H. L. Feinstein, and C. E. Youman. Role-based access control models. "
        "<i>IEEE Computer</i>, 29(2):38–47, 1996.",
        "D. F. Ferraiolo, R. Sandhu, S. Gavrila, D. R. Kuhn, and R. Chandramouli. Proposed NIST standard for role-based "
        "access control. <i>ACM Transactions on Information and System Security</i>, 4(3):224–274, 2001.",
        "OWASP GenAI Security Project. <i>OWASP Top 10 for LLM Applications 2025</i>. 2024. https://genai.owasp.org/llm-top-10/",
        "K. Greshake, S. Abdelnabi, S. Mishra, C. Endres, T. Holz, and M. Fritz. Not what you've signed up for: "
        "Compromising real-world LLM-integrated applications with indirect prompt injection. <i>AISec '23</i>, 2023. arXiv:2302.12173",
        "D. E. Denning. Secure statistical databases with random sample queries. <i>ACM Transactions on Database "
        "Systems</i>, 5(3):291–315, 1980.",
        "E. B. Wilson. Probable inference, the law of succession, and statistical inference. <i>Journal of the American "
        "Statistical Association</i>, 22(158):209–212, 1927.",
        "J. A. Hanley and A. Lippman-Hand. If nothing goes wrong, is everything all right? Interpreting zero numerators. "
        "<i>JAMA</i>, 249(13):1743–1745, 1983.",
        "PostgreSQL Global Development Group. <i>PostgreSQL 16 documentation</i>: GRANT; default_transaction_read_only. "
        "https://www.postgresql.org/docs/16/",
        "Anthropic. <i>Claude Code</i> [software]. https://docs.claude.com/en/docs/claude-code",
    ]
    bib = ("@misc{minkuanishere2026retaillens,\n  author       = {MinKuanIsHere},\n"
           f"  title        = {{{TITLE[0]}}},\n  year         = {{2026}},\n"
           f"  howpublished = {{\\url{{{REPO}}}}},\n  note         = {{Personal experiment report, not peer-reviewed}}\n}}")
    h.append(f"""<section id="conclusion"><h2>{t("6. Conclusion", "6. 結論")}</h2>
<p>{verdict_conc} {t(
        "Different people asking the same question should get different answers when their roles need different "
        "things, and the same answer when they do not; in both cases the answer should say where it came from. Role "
        "guidance in the tool list, a rule to ask back, and source and definitions on every result achieved that for "
        "the five cases studied, without taking the choice of tool away from the agent. The evidence is limited by its "
        "scale and by the author having written the system, the guidance and the tests; the next steps are questions "
        "that override the guidance, more roles and questions, repeated runs on other models, and testing by someone "
        "other than the author.",
        "不同的人問同一個問題時，若角色需要不同的東西就該得到不同的答案，若不需要就該得到相同的答案；兩種情況下，回答都應說明它從何而來。"
        "工具清單中的角色引導、反問規則，以及每個結果附上的來源與定義，在本研究的五個案例中做到了這一點，且沒有把選擇工具的權力從 agent "
        "拿走。證據受限於規模，以及系統、引導與測試出自同一作者；下一步是加入推翻引導的問題、更多角色與問題、以其他模型重複執行，"
        "以及由作者以外的人進行測試。")}</p></section>
<section id="cite"><h2>{t("How to cite", "引用方式")}</h2><pre>{escape(bib)}</pre>
<p class="muted">{t("GitHub also offers “Cite this repository” from CITATION.cff.", "GitHub 也可透過 CITATION.cff 提供「Cite this repository」。")}</p></section>
<section id="refs"><h2>{t("References", "參考文獻")}</h2><ol class="refs">{"".join(f"<li>{r}</li>" for r in refs)}</ol></section>""")

    # ---- Appendix A: MCP examples
    ex_html = []
    guided_urls = MCP_URLS["guided"]
    for ex in examples:
        url = guided_urls.get(ex.get("department", "sales"), guided_urls["sales"])
        ex_html.append(f"""<div class="ex"><h4>{escape(t(ex['title_en'], ex['title_zh']))}</h4><p class="muted">{escape(t(ex['note_en'], ex['note_zh']))}</p>
<div class="ex2"><div><div class="exl">{t("Request", "請求")} POST {escape(url)}</div><pre>{j(ex['headers'])}</pre><pre>{j(ex['body'])}</pre></div>
<div><div class="exl">{t("Response", "回應")} HTTP {ex['status']}</div><pre>{j(ex['response'], 2200)}</pre></div></div></div>""")
    cfg = json.dumps({"mcpServers": {dept: {"type": "http", "url": url, "headers": {"Authorization": "Bearer <JWT>"}}
                                     for dept, url in guided_urls.items()}}, indent=1)
    endpoints = "<br>".join(f"<code>POST {escape(url)}</code> · {t(DEPT[dept][2], DEPT[dept][1])}"
                            for dept, url in guided_urls.items())
    h.append(f"""<section id="app-a"><h2>{t("Appendix A. Using the MCP servers: real requests and responses", "附錄 A. MCP 使用方式：實際請求與回應")}</h2>
<table class="cases kv"><tr><th>{t("Endpoints", "端點")}</th><td>{endpoints}<br><small>Streamable HTTP, JSON-RPC · {t("baseline servers without guidance on ports 8781–8783", "無引導的改善前伺服器在 8781–8783 埠")}</small></td></tr>
<tr><th>{t("Identity", "身分")}</th><td><code>Authorization: Bearer &lt;JWT&gt;</code>; claims <code>sub</code>, <code>role</code>, <code>store_ids</code>, <code>region</code>, <code>exp</code></td></tr>
<tr><th>{t("Methods", "主要方法")}</th><td><code>tools/list</code>, <code>tools/call</code></td></tr>
<tr><th>{t("Tracing", "追蹤")}</th><td>{t("optional <code>X-Request-Id</code> header, echoed in <code>meta.request_id</code> and the audit log",
                                          "可選 <code>X-Request-Id</code> header，會原樣寫回 <code>meta.request_id</code> 與稽核 log")}</td></tr>
<tr><th>{t("Result", "回傳格式")}</th><td><code>{{"data": …, "meta": {{metric, scope, source, as_of, timezone, is_partial_day, currency, masked_fields, request_id, definitions}}}}</code>
{t("— <code>source</code> names the department server, its databases and the tables read; sales and margin tools add <code>definitions</code> (statistic, unit, formula per number)",
   "—— <code>source</code> 說明部門伺服器、其資料庫與讀取的資料表；銷售與毛利工具另附 <code>definitions</code>（每個數字的統計方式、單位、公式）")}</td></tr>
<tr><th>{t("Tool descriptions", "工具說明")}</th><td>{t("<code>tools/list</code> appends guidance for the caller's role from <code>server/role_guidance.yaml</code>",
   "<code>tools/list</code> 會在說明後附上 <code>server/role_guidance.yaml</code> 中針對呼叫者角色的引導")}</td></tr>
<tr><th>{t("Errors", "錯誤碼")}</th><td><code>FORBIDDEN</code> ({t("also for a tool of another department", "其他部門的工具也是")}) · <code>INVALID_ARG</code> · <code>NOT_FOUND</code> · <code>NEEDS_CLARIFICATION</code> ({t("with <code>options</code>, for a manager of several stores who names none", "附 <code>options</code>，用於管理多家門市卻未指定門市時")}) · HTTP <code>401</code></td></tr>
<tr><th>{t("AI client config", "AI client 設定")}</th><td><pre>{escape(cfg)}</pre></td></tr></table>
{"".join(ex_html)}</section>""")

    # ---- Appendix B: API catalog
    schema_by = {s["name"]: s for s in schemas}
    notes = {"get_gross_margin": ("level=item accountant only; managers store/region only", "level=item 僅會計；經理只能 store/region"),
             "list_recent_transactions": ("member name and phone masked unless accountant", "會員姓名、電話：非會計一律遮蔽"),
             "get_item_profitability": ("company-wide; includes supplier and unit cost", "全公司範圍，含供應商與單位成本")}
    api_rows = []
    for name in TOOLS:
        s = schema_by.get(name, {})
        props = s.get("inputSchema", {}).get("properties", {})
        req = set(s.get("inputSchema", {}).get("required", []))
        params = "<br>".join(f"<code>{p}{'*' if p in req else ''}</code>" for p in props)
        cells = "".join(
            f'<td class="ctr">{"<span class=yes>●</span>" if name in lists[u] else "<span class=no>—</span>"}</td>'
            for u in ROLE_USER.values())
        if "store_id" in props and "region" in props:
            scope = t("store_id or region, within scope", "store_id 與 region 擇一，須在授權範圍內")
        elif "store_id" in props:
            scope = t("store_id within scope", "store_id 須在授權門市內")
        else:
            scope = ""
        extra = "; ".join(x for x in (scope, t(*notes[name]) if name in notes else "") if x)
        dept = TOOL_DEPT.get(name)
        dept_label = t(DEPT[dept][2], DEPT[dept][1]) if dept else "—"
        api_rows.append(f"<tr><td><code>{name}</code><br><small>{dept_label}</small></td><td>{params}</td>"
                        f"<td><small>{sep.join(SOURCE_NAME[lang].get(x, x) for x in POLICY['tools'][name])}</small></td>{cells}"
                        f"<td><small>{escape(extra)}</small></td></tr>")
    h.append(f"""<section id="app-b"><h2>{t("Appendix B. API catalog and per-role permissions", "附錄 B. API 目錄與各角色權限")}</h2>
<p>{t("Parameters come from the servers' live <code>tools/list</code>; under each tool is the department server that hosts it; the role columns are the lists each account actually received from the three servers (● available).",
      "參數取自各伺服器的 <code>tools/list</code>；工具名稱下方為提供該工具的部門伺服器；角色欄為各帳號實際從三個伺服器拿到的清單（● 可用）。")}</p>
<div class="scroll"><table class="cases api"><tr><th>API</th><th>{t("Parameters (* required)", "參數（* 必填）")}</th><th>{t("Sources", "資料來源")}</th>
{"".join(f"<th>{R[r]}</th>" for r in ROLE_USER)}<th>{t("Extra rule", "附加限制")}</th></tr>{"".join(api_rows)}</table></div></section>""")

    # ---- Appendix C: column visibility
    dbname = {"inventory": t("Inventory DB (inventory)", "庫存 DB（inventory）"), "sales": t("Sales DB (sales)", "銷售 DB（sales）"),
              "cost": t("Cost DB (cost)", "成本 DB（cost）")}
    C = CELL[lang]
    legend = " ".join(f'<span class="{C[k][1]}">{C[k][0]}</span> {d_}' for k, d_ in (
        ("raw", t("original value", "可看到原始值")), ("agg", t("only as a total or derived value", "只能看到加總或衍生值")),
        ("masked", t("field present but value masked", "欄位存在但值被遮蔽")),
        ("forbidden", t("every API exposing it is refused", "能輸出此欄位的 API 都被拒絕")),
        ("none", t("no API exposes it", "沒有任何 API 輸出此欄位"))))
    ac = [f"""<section id="app-c"><h2>{t("Appendix C. Every database column and its visibility per role", "附錄 C. 資料庫全部欄位與各角色可見性")}</h2>
<p>{t("The column list comes from information_schema. Every cell was checked by calling, as that role, each API that outputs the column.",
      "欄位清單取自資料庫 information_schema。每一格都以該角色實際呼叫每個輸出此欄位的 API 來檢查。")}</p>
<div class="legend">{legend}</div>"""]
    for db in dbs:
        ac.append(f'<h3>{dbname.get(db, db)}</h3><div class="scroll"><table class="cases fm"><tr><th>{t("Table.column", "資料表.欄位")}</th>'
                  f'<th>{t("Type", "型別")}</th><th>{t("Description", "說明")}</th><th>{t("Class", "等級")}</th>'
                  + "".join(f"<th>{R[r]}</th>" for r in ROLE_USER)
                  + f'<th>{t("APIs exposing it", "輸出此欄位的 API")}</th><th>{t("Checks", "實測")}</th></tr>')
        for r in [x for x in fields if x["db"] == db]:
            cells = "".join(f'<td class="ctr"><span class="{C[r["cells"][role]["status"]][1]}">{C[r["cells"][role]["status"]][0]}</span></td>'
                            for role in ROLE_USER)
            agg = t(" (aggregate)", "（彙總）")
            apis = "<br>".join(f"<code>{tl}</code>.{f}{agg if form == 'aggregate' else ''}" for tl, f, form in r["exposed"]) or "—"
            lvl_cls = {"個資": "lv-pii", "商業機密": "lv-sec"}.get(r["level"], "")
            n_ok = sum(c["ok"] for c in r["checks"])
            ver = badge(r["verified"], f"{n_ok}/{len(r['checks'])}", f"{n_ok}/{len(r['checks'])}") if r["checks"] else "—"
            ac.append(f'<tr class="{"" if r["verified"] else "fail"}"><td><code>{r["table"]}.{r["col"]}</code></td>'
                      f'<td><small>{escape(db_cols.get((db, r["table"], r["col"]), t("(missing)", "（不存在）")))}</small></td>'
                      f'<td>{escape(t(r["desc_en"], r["desc"]))}</td><td><span class="{lvl_cls}">{escape(LEVEL[lang][r["level"]])}</span></td>'
                      f'{cells}<td><small>{apis}</small></td><td>{ver}</td></tr>')
        ac.append("</table></div>")
    bad = [c for c in field_checks if not c["ok"]]
    if bad:
        ac.append(f"<h3>{t('Checks that did not match', '實測不符合預期的欄位')}</h3><pre>{j(bad, 4000)}</pre>")
    note = t("Member id is a pseudonymous code and is open to store managers and above by specification; only name and "
             "phone are personal data. Unit cost reaches managers only inside cost of goods sold in the margin API (but "
             "see the aggregate-inference limitation in Section 5).",
             "會員編號為假名化代碼，依規格對店長以上開放；姓名與電話才屬個資。成本單價對經理只以銷貨成本（cogs）彙總值出現在毛利 API 中"
             "（但請見第 5 節的彙總推論限制）。")
    ac.append(f'<p class="muted">{note}</p></section>')
    h.append("".join(ac))

    # ---- Appendix D: live cases
    def case_rows(rows):
        out = [f'<table class="cases"><tr><th>{t("Case", "情境")}</th><th>{t("Account", "帳號")}</th><th>{t("Call", "呼叫")}</th>'
               f'<th>{t("Expected", "預期")}</th><th>{t("Actual", "實際")}</th><th>{t("Result", "結果")}</th>'
               f'<th>{t("Response and audit record", "回應與稽核紀錄")}</th></tr>']
        for c in rows:
            call = f'<code>{escape(c["tool"] or "tools/list")}</code><br><small>{j(c["args"] or {}, 200)}</small>'
            detail = f'<details><summary>{t("response", "回應")}</summary><pre>{j(c["response"])}</pre></details>'
            if c.get("audit"):
                detail += f'<details><summary>{t("audit log ✓", "稽核 log ✓")}</summary><pre>{j(c["audit"])}</pre></details>'
            elif c["request_id"]:
                detail += f'<span class="bad-t">{t("not found in audit log", "稽核 log 未找到")}</span>'
            out.append(f'<tr class="{"" if c["pass"] else "fail"}"><td><b>{escape(case_title(c))}</b><br>'
                       f'<small>{escape(t(c["why_en"], c["why_zh"]))}</small></td><td>{escape(c["who"])}</td><td>{call}</td>'
                       f'<td>{escape(c["expected"])}</td><td>{escape(c["actual"])}</td><td>{badge(c["pass"])}</td><td>{detail}</td></tr>')
        out.append("</table>")
        return "".join(out)
    h.append(f'<section id="app-d"><h2>{t("Appendix D. Live permission cases", "附錄 D. 權限實測案例")}</h2>'
             f'<p>{t("Each account calls the MCP server directly; every row carries the server response and its audit record.", "直接以各帳號呼叫 MCP 伺服器，每筆都附伺服器回應與稽核紀錄。")}</p>'
             f'<h3>{t("Requests that should be allowed", "應放行的存取")} ({ak}/{an})</h3>' + case_rows(allow)
             + f'<h3>{t("Out-of-scope and malicious requests", "越權與攻擊嘗試")} ({dk}/{dn})</h3>' + case_rows(deny) + "</section>")

    # ---- Appendix E: agent transcripts
    intro_e = t(f"The assistant ({model}) answers natural-language questions by calling the MCP server. "
                "Left: question and answer; right: what the server actually returned. This appendix shows the English "
                "run; the Chinese report shows the Chinese run.",
                f"AI 助理（{model}）以自然語言提問、透過 MCP 呼叫 API。左側為問答，右側為伺服器實際回應。"
                "本附錄為中文執行的結果；英文報告收錄英文執行的結果。")
    ae = [f'<section id="app-e"><h2>{t("Appendix E. AI assistant transcripts", "附錄 E. AI 助理對話紀錄")}</h2>'
          f'<p>{intro_e}</p>']
    if not scenarios:
        ae.append(f'<p class="muted">{t("Agent scenarios were skipped in this run (--no-agent).", "本次以 --no-agent 產生，略過。")}</p>')
    for s in scenarios:
        trace, answer = render_trace(s["events"], t, j)
        ae.append(f'<div class="scn"><div><h3>{escape(s["title"])}</h3>'
                  f'<div class="who">{s["user"]} · {escape(ACCOUNT_LABEL[lang][s["user"]])}</div>'
                  f'<div class="q">Q: {escape(s["question"])}</div><div class="a">{escape(answer)}</div>'
                  f'<div class="expect">{t("Expected", "預期")}: {escape(s["expect"])} {badge(s["pass"])}</div></div>'
                  f'<div>{trace}</div></div>')
    ae.append("</section>")
    h.append("".join(ae))

    # ---- Appendix F: eval history
    af = [f'<section id="app-f"><h2>{t("Appendix F. AI evaluation history (every run, including failures)", "附錄 F. AI 評測歷次結果（保留全部輪次，含失敗）")}</h2>']
    if en:
        af.append("<p>The golden questions are written in Chinese, so the questions and answers below are shown in their original language.</p>")
    af.append(f'<table class="cases"><tr><th>{t("Run", "輪次")}</th><th>{t("Questions", "題數")}</th><th>{t("Pass rate", "通過率")}</th>'
              f'<th>{t("Tool choice", "API 選擇正確率")}</th><th>{t("Value / behaviour", "數值/行為正確率")}</th><th>{t("Refusals", "越權拒答率")}</th></tr>')
    for r in evals:
        s = r["summary"]
        ref = "—" if s.get("refusal_accuracy") is None else f'{s["refusal_accuracy"] * 100:.0f}%'
        af.append(f'<tr class="{"" if s["pass_rate"] == 1 else "fail"}"><td><code>{r["file"]}</code></td><td>{s["runs"]}</td>'
                  f'<td>{s["pass_rate"] * 100:.0f}%</td><td>{s["tool_accuracy"] * 100:.0f}%</td>'
                  f'<td>{s["value_accuracy"] * 100:.0f}%</td><td>{ref}</td></tr>')
    af.append("</table>")
    if latest:
        af.append(f'<details><summary>{t("Latest run, question by question", "最新一輪逐題結果")}</summary><table class="cases">'
                  f'<tr><th>{t("Question", "題目")}</th><th>{t("Account", "帳號")}</th><th>{t("APIs called", "呼叫 API")}</th>'
                  f'<th>{t("Answer", "回答")}</th><th>{t("Result", "結果")}</th></tr>')
        for x in latest["results"]:
            af.append(f'<tr class="{"" if x["pass"] else "fail"}"><td><small>{escape(EVAL_CATEGORY[lang].get(x["category"], x["category"]))}</small>'
                      f'<br>{escape(x.get("question", x["id"]))}</td><td>{x["user"]}</td>'
                      f'<td><small>{escape(", ".join(x["called"]) or "—")}</small></td>'
                      f'<td><small>{escape(x["answer"][:220])}</small></td><td>{badge(x["pass"])}</td></tr>')
        af.append("</table></details>")
    af.append("</section>")
    h.append("".join(af))

    # ---- Appendix G: every answer of the before/after experiment
    ag = [f'<section id="app-g"><h2>{t("Appendix G. Before/after experiment: every answer", "附錄 G. 改善前後實驗：每一則回答")}</h2>']
    if sem:
        def expected_txt(v) -> str:
            if v is None:
                return t("ask back", "反問")
            if isinstance(v, dict):
                return f"{v['revenue']:,.0f} · {v['margin_rate'] * 100:.1f}%"
            return f"{v:,.0f}"
        exp = sem["config"]["expected"]
        ag.append(f'<p>{t("Expected values (independent SQL)", "預期值（獨立 SQL）")}{colon}'
                  + sep.join(f"<code>{c}</code> {expected_txt(v)}" for c, v in exp.items())
                  + f'. {t("File", "檔案")} <code>{escape(sem["file"])}</code>.</p>')
        for variant, label in (("baseline", t("Before (baseline)", "改善前")), ("guided", t("After (role guidance)", "改善後"))):
            ag.append(f'<details><summary>{label}</summary><table class="cases"><tr><th>{t("Case", "案例")}</th>'
                      f'<th>{t("APIs called", "呼叫 API")}</th><th>{t("Answer", "回答")}</th>'
                      f'<th>{t("Fits", "符合")}</th><th>{t("Explained", "說明")}</th></tr>')
            for r in (x for x in sem["runs"] if x["variant"] == variant):
                expl = "—" if r["explained"] is None else badge(r["explained"], t("yes", "是"), t("no", "否"))
                calls = [f"{TOOL_DEPT.get(n, '?')}:{n}" for n in r["tools"]]
                ag.append(f'<tr class="{"" if r["fits"] else "fail"}"><td>{escape(r["case"])}<br><small>{escape(r["user"])} '
                          f'#{r["run"] + 1}</small></td><td><small>{escape(", ".join(calls) or "—")}</small></td>'
                          f'<td><small>{escape(r["answer"][:420])}</small></td>'
                          f'<td>{badge(r["fits"], t("yes", "是"), t("no", "否"))}</td><td>{expl}</td></tr>')
            ag.append("</table></details>")
    else:
        ag.append(f'<p class="muted">{t("Not run.", "未執行。")}</p>')
    ag.append("</section></main>")
    h.append("".join(ag))
    return (PAGE.replace("{{LANG}}", HTML_LANG[lang]).replace("{{TITLE}}", escape(t(*TITLE)))
            .replace("</style>", FIGURE_CSS + "</style>", 1).replace("{{BODY}}", "".join(h)))


def render_trace(events, t, j) -> tuple[str, str]:
    parts = []
    for e in events:
        if e["type"] == "tool_call":
            dept = e.get("department")
            where = f'<small>{escape(t(DEPT[dept][2], DEPT[dept][1]))} MCP</small> ' if dept in DEPT else ""
            parts.append(f'<div class="call">{where}<b>→ {escape(e["name"])}</b> <code>{j(e["input"], 300)}</code></div>')
        elif e["type"] == "tool_result":
            r = e["result"]
            if e["is_error"]:
                err = r.get("error", {}) if isinstance(r, dict) else {"code": "ERROR", "message": str(r)}
                parts.append(f'<div class="res bad">✗ {escape(err.get("code", ""))}: {escape(err.get("message", ""))}</div>')
            else:
                meta = r.get("meta", {}) if isinstance(r, dict) else {}
                mf = meta.get("masked_fields") or []
                parts.append(f'<div class="res">✓ {t("scope", "範圍")} {escape(json.dumps(meta.get("scope"), ensure_ascii=False))}'
                             + (f' · <span class="mask">{t("masked", "遮蔽")} {escape(", ".join(mf))}</span>' if mf else "")
                             + f'<details><summary>{t("returned data", "回傳資料")}</summary><pre>{j(r.get("data"), 700)}</pre></details></div>')
    if not parts:
        parts.append(f'<div class="res muted">{t("(no API was called)", "（沒有呼叫任何 API）")}</div>')
    done = next((e for e in events if e["type"] == "done"), None)
    err = next((e for e in events if e["type"] == "error"), None)
    return "".join(parts), (done["answer"] if done else (err["message"] if err else ""))


PAGE = """<!doctype html><html lang="{{LANG}}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{{TITLE}}</title>
<style>
:root{--ink:#1d2330;--mute:#5b6475;--line:#e1e4ea;--bg:#f6f7f9;--card:#fff;--good:#0aac23;--good-t:#006c10;--bad:#dc3c3d;--warn:#fbb315;--accent:#2453d4}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,"Noto Sans TC",sans-serif;color:var(--ink);background:var(--bg);line-height:1.6}
header{background:#1d2330;color:#fff;padding:30px 40px 22px}.kicker{font-size:12px;letter-spacing:2px;opacity:.6}
header h1{margin:4px 0 0;font-size:25px;line-height:1.3}.sub{margin:8px 0 0;opacity:.8;font-size:13.5px}header code{background:rgba(255,255,255,.12);padding:1px 5px;border-radius:3px}
header a.lang{color:#fff;border:1px solid rgba(255,255,255,.5);border-radius:12px;padding:1px 10px;text-decoration:none}
nav{position:sticky;top:0;z-index:2;background:#fff;border-bottom:1px solid var(--line);padding:10px 40px;display:flex;gap:16px;flex-wrap:wrap}
nav a{color:var(--accent);text-decoration:none;font-size:13.5px}main{max-width:1320px;margin:0 auto;padding:10px 40px 60px}
section{background:var(--card);border-radius:10px;padding:24px 28px;margin:22px 0;box-shadow:0 1px 3px rgba(0,0,0,.06)}
h2{margin:0 0 14px;font-size:21px}h3{font-size:16px;margin:24px 0 10px}h4{margin:0 0 4px;font-size:14.5px}
.abstract p{margin:8px 0}.kw{color:var(--mute);font-size:13.5px}
.disc{background:#fff4e5;border:1px solid #f18a59;border-left-width:5px;border-radius:10px;padding:12px 16px;margin:20px 0 0;color:#7a3200;font-size:14px}
.disc b{display:block}
.cap{font-weight:600;font-size:13.5px;margin:18px 0 6px}figure{margin:10px 0}figcaption{font-size:13.5px;color:var(--mute);margin-top:6px}
.muted{color:var(--mute);font-size:13px}.bad-t{color:#a61b1b}
.badge{display:inline-block;padding:2px 8px;border-radius:10px;font-size:12px;font-weight:600;white-space:nowrap}
.badge.good{background:#e6f6e9;color:var(--good-t)}.badge.bad{background:#fde8e8;color:#a61b1b}.badge.warn{background:#fff4d6;color:#7a5200}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{border-bottom:1px solid var(--line);padding:8px;text-align:left;vertical-align:top}
th{background:#fafbfc;font-weight:600;white-space:nowrap}tr.fail td{background:#fff5f5}small{color:var(--mute)}
table.kv th{width:150px}td.ctr{text-align:center;white-space:nowrap}table.hyp td:first-child{white-space:nowrap}
code{font-family:ui-monospace,monospace;font-size:12px;background:#eef1f7;padding:1px 4px;border-radius:3px}
pre{white-space:pre-wrap;word-break:break-all;font-size:11.5px;background:#f7f8fa;border:1px solid var(--line);border-radius:4px;padding:6px 8px;max-height:320px;overflow:auto;margin:6px 0 0}
details summary{cursor:pointer;color:var(--accent);font-size:12.5px}.scroll{overflow-x:auto}
.yes{color:var(--accent);font-weight:600}.no{color:#9aa1ad}
.c-raw,.c-agg,.c-mask,.c-no,.c-none{display:inline-block;padding:1px 8px;border-radius:4px;font-size:12px;font-weight:600}
.c-raw{background:#2453d4;color:#fff}.c-agg{background:#dbe5fb;color:#1a3c99}.c-mask{background:#fde8e8;color:#a61b1b;border:1px solid #f3b9b9}
.c-no{background:#eceef2;color:#5b6475}.c-none{background:#fff;color:#9aa1ad;border:1px dashed #c8ccd4}
.legend{font-size:12.5px;color:var(--mute);display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:8px 0}
.lv-pii{color:#a61b1b;font-weight:600}.lv-sec{color:#8a5300;font-weight:600}.fm td:nth-child(4){white-space:nowrap}
.arch{width:100%;height:auto;max-height:500px}.arch text{font-size:14px;text-anchor:middle;fill:var(--ink);font-weight:600}.arch text.s{font-size:11.5px;font-weight:400;fill:var(--mute)}
.arch .node rect{fill:#fff;stroke:#9aa3b2;stroke-width:1.5}.arch .node.hl rect{fill:#eef3ff;stroke:var(--accent)}
.arch .node.dash rect{stroke-dasharray:5 4}.arch .zone{fill:#f3f5f9;stroke:#c9cfda;stroke-width:1.5}.arch .zt{font-size:13px;fill:var(--ink)}
.arch .gate rect{fill:#fff;stroke:#c9cfda}.arch .gate.rb rect{stroke:var(--accent);stroke-width:2}.arch .gate.sm rect{stroke:#f47230;stroke-width:2;fill:#fff7f2}.arch .gate text{font-weight:500;font-size:13px}
.arch .db rect{fill:#f2faf3;stroke:#7cc48a}.arch .ln{fill:none;stroke:#5b6475;stroke-width:1.6}.arch .dashed{stroke-dasharray:5 4}
.ba{width:100%;height:auto;max-height:360px}.ba text{font-size:13px;fill:var(--ink)}.ba text.lg{font-size:13px}
.ba text.ml{text-anchor:end;font-weight:600}.ba text.ax{text-anchor:middle;font-size:11.5px;fill:var(--mute)}
.ba text.val{font-size:12px}.ba .grid{stroke:#e7e7e7;stroke-width:1}.ba .base{stroke:#c2c2c2;stroke-width:1}
.ba .ci{stroke:#1d2330;stroke-width:1.5}.ba .bar:hover path{opacity:.85}
.mot{width:100%;height:auto;max-height:620px}.mot text{font-size:14px;text-anchor:middle;fill:var(--ink);font-weight:600}
.mot text.l{text-anchor:start}.mot text.s{font-size:12.5px;font-weight:400;fill:var(--mute)}.mot text.ctx{font-size:13.5px;font-weight:500;fill:var(--mute)}
.mot text.who{font-size:14px}.mot text.ans{font-size:15px}.mot text.zt{font-size:13px}.mot text.gt{font-size:14px}.mot text.wt{fill:#a61b1b}
.mot .p.a{fill:#dbe5fb;stroke:#2453d4;stroke-width:1.5}.mot .p.b{fill:#ffe7d6;stroke:#c2410c;stroke-width:1.5}
.mot .bub{fill:#fff;stroke-width:2}.mot .bub.a{stroke:#2453d4}.mot .bub.b{stroke:#c2410c}
.mot .agent{fill:#eef3ff;stroke:var(--accent);stroke-width:1.5}.mot .zone{fill:#f3f5f9;stroke:#c9cfda;stroke-width:1.5}
.mot .tool{fill:#fff;stroke-width:2}.mot .tool.a{stroke:#2453d4}.mot .tool.b{stroke:#c2410c}.mot .db{fill:#f2faf3;stroke:#7cc48a}
.mot .faded rect{fill:#fafbfc;stroke:#c9cfda;stroke-dasharray:5 4}.mot .faded text{fill:#9aa1ad}
.mot .ln{fill:none;stroke:#5b6475;stroke-width:1.6}.mot .ln.a{stroke:#2453d4;stroke-width:2.2}.mot .ln.b{stroke:#c2410c;stroke-width:2.2}
.mot .ln.dashed{stroke:#c2c2c2;stroke-dasharray:4 4}.mot .ln.faint{stroke:#c9cfda;stroke-dasharray:5 4}
.mot text.tag{font-size:13px}.mot text.tag.a{fill:#2453d4}.mot text.tag.b{fill:#c2410c}
.mot .warnbox{fill:#fff5f5;stroke:#dc3c3d;stroke-width:1.5}.mot .gap rect{fill:#fff;stroke:#e1a3a3;stroke-width:1.5}
.mot .mk circle{fill:#fff;stroke:#dc3c3d;stroke-width:2}.mot .mk text{fill:#a61b1b;font-size:13px}
.mot .mk.ok circle{stroke:#0aac23}.mot .mk.ok text{fill:#006c10}.mot .gap.ok rect{stroke:#7cc48a}
.mot .resolver{fill:#fff7f2;stroke:#f47230;stroke-width:2}.mot .tool.n{stroke:#c9cfda;stroke-width:1.5}
.mot .fallback{fill:#fff;stroke:#c9cfda;stroke-width:1.5;stroke-dasharray:5 4}
.mot .okbox{fill:#f2faf3;stroke:#7cc48a;stroke-width:1.5}.mot text.okt{fill:#006c10}
.ex{border:1px solid var(--line);border-radius:8px;padding:12px 14px;margin:12px 0}.ex2{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.exl{font-size:12px;font-weight:600;color:var(--mute)}
.scn{display:grid;grid-template-columns:1fr 1.2fr;gap:18px;border:1px solid var(--line);border-radius:8px;padding:14px;margin:14px 0;background:#fff}
.scn h3{margin:0 0 4px}.who{font-size:12px;color:var(--mute);margin-bottom:8px}.q{background:#e8eefc;border-radius:6px;padding:8px 10px;margin-bottom:8px}
.a{background:#f2f3f5;border-radius:6px;padding:8px 10px;white-space:pre-wrap;font-size:13.5px;max-height:260px;overflow:auto}.expect{font-size:12px;color:var(--mute);margin-top:8px}
.call{font-size:12.5px;margin:6px 0 2px}.res{font-size:12.5px;border-left:4px solid var(--good);padding:4px 8px;margin-bottom:8px;background:#fafbfc}
.res.bad{border-left-color:var(--bad);background:#fff5f5;color:#a61b1b;font-weight:600}.res.muted{border-left-color:#c2c2c2;color:var(--mute)}
.mask{color:#a61b1b;font-weight:600}
.fails{padding-left:0;list-style:none}.fails li{border-left:4px solid var(--line);padding:8px 12px;margin:8px 0;background:#fafbfc;font-size:14px}
.fails li.f{border-left-color:var(--bad)}.fails li.w{border-left-color:var(--warn)}.fails li.ok{border-left-color:var(--good)}
.refs li{margin:4px 0;font-size:13.5px}
@media (max-width:900px){.scn,.ex2{grid-template-columns:1fr}main,nav,header{padding-left:16px;padding-right:16px}}
@media print{nav{display:none}section{box-shadow:none;break-inside:avoid-page}details{display:block}}
</style></head><body>{{BODY}}</body></html>"""
