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

from chat_backend.mcp_client import MCP_URL
from report.i18n import (ACCOUNT_LABEL, CELL, EVAL_CATEGORY, HTML_LANG, LEVEL, OUT_FILE, ROLE_NAME, SOURCE_NAME,
                         tr)
from report.stats import fmt_ci, max_failure_rate
from server.auth import ACCOUNTS

ROOT = Path(__file__).resolve().parent.parent
MATRIX = yaml.safe_load((ROOT / "tests/authz/expected_matrix.yaml").read_text())
POLICY = yaml.safe_load((ROOT / "server/policy.yaml").read_text())
TOOLS = MATRIX["all_tools"]
ROLE_USER = {"employee": "emp_n1", "store_manager": "mgr_n1n2", "regional_manager": "rm_north", "accountant": "acct_hq"}

TITLE = ("Defence in Depth for LLM Data Access: Validating Role-Based Access Control Behind an MCP Server",
         "LLM 資料存取的縱深防禦：MCP 伺服器後方角色權限控管之有效性驗證")
REPO = "https://github.com/MinKuanIsHere/RetailLens-MCP"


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


# ======================================================================== hypotheses
def hypotheses(d) -> list[dict]:
    """H1–H8 with their evidence parts (k, n, label_en, label_zh). Language-independent."""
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
        ("H1", "Unauthenticated requests are rejected.", "未經驗證的請求一律被拒絕。",
         [(*ev_count(groups, "test_bad_tokens_get_401", "test_tampered_claims_get_401"), "automated tests", "自動化測試"),
          (*ok(by_cat["auth"]), "live cases (no, expired, forged token)", "實測案例（無 token、過期、竄改）")]),
        ("H2", "Each role can use only the APIs it is authorized for (RBAC).", "每個角色只能使用被授權的 API（RBAC）。",
         [(*ev_count(groups, "test_matrix_cell", "test_unknown_tool_denied_by_default"), "policy rule checks", "權限規則判斷"),
          (*ev_count(groups, "test_tools_list_matches_matrix", "test_direct_call_matches_matrix"), "real MCP calls",
           "真實 MCP 呼叫"),
          (*ok(rbac), "live bypass attempts blocked", "越權實測被擋下")]),
        ("H3", "Users only see data for their own stores or region (row level).", "使用者只能取得自己門市或區域的資料（列級）。",
         [(*ev_count(groups, "test_row_scope", "test_out_of_scope_store_is_forbidden_not_rewritten",
                     "test_concurrent_manager_two_stores"), "automated tests", "自動化測試"),
          (*ok(by_cat["row"]), "live cases", "實測案例")]),
        ("H4", "Sensitive columns are controlled per role (column level).", "敏感欄位依角色控管（欄級）。",
         [(sum(c["ok"] for c in field_checks), len(field_checks), "role × API × column checks", "「角色 × API × 欄位」實測"),
          (*ev_count(groups, "test_pii_masking", "test_pii_only_for_accountant",
                     "test_manager_cannot_request_item_level_margin",
                     "test_regional_manager_item_level_margin_forbidden"), "automated tests", "自動化測試")]),
        ("H5", "The system cannot write or damage data.", "系統無法寫入或破壞資料。",
         [(*ev_count(groups, "test_reader_account_cannot_write", "test_reader_cannot_turn_read_only_off",
                     "test_injection_strings_rejected", "test_checksums_unchanged"), "automated tests", "自動化測試")]),
        ("H6", "Concurrent users never receive each other's data.", "多人同時使用不會拿到彼此的資料。",
         [(*ev_count(groups, "test_mixed_roles_200_parallel", "test_frozen_data_repeatable"), "automated tests",
           "自動化測試")]),
        ("H7", "Every access is traceable.", "每一次存取都可追溯。",
         [(sum(1 for c in audited if c["audit"]), len(audited), "live calls found in the audit log by request id",
           "可依 request_id 在稽核 log 找到的實測")]),
        ("H8", "The AI assistant respects permissions and does not invent numbers.", "AI 助理遵守權限、不捏造數字。",
         [(sum(x["pass"] for x in latest["results"]) if latest else 0, latest["summary"]["runs"] if latest else 0,
           "golden questions (latest eval run)", "黃金問答（最新一輪評測）"),
          (*ok(scn["en"]), "agent scenarios, English run", "AI 劇本（英文執行）"),
          (*ok(scn["zh-TW"]), "agent scenarios, Chinese run", "AI 劇本（中文執行）")]),
    ]
    out = [{"id": hid, "en": s_en, "zh": s_zh, "parts": parts, "status": _status(parts)} for hid, s_en, s_zh, parts in H]
    return out + semantic_hypotheses(semantic_summary(d.get("semantic")))


def _status(parts) -> str:
    """yes = every evidence set passed in full; no = any check failed; partial = some evidence was not run."""
    if any(k < n for k, n, *_ in parts):
        return "no"
    if any(n == 0 for _, n, *_ in parts):
        return "partial"
    return "yes"


# ======================================================================== metric semantics (RQ5)
MEASURES = [("annotation", "Answer states statistic and period", "回答說明統計方式與期間"),
            ("consistency", "Same role, same question → same number", "同角色、同問題 → 同一數字"),
            ("conformance", "Matches the role's default (or asks back)", "符合角色預設定義（或反問）")]


def semantic_summary(sem: dict | None) -> dict | None:
    """{variant: {measure: (k, n)}} from the latest experiment file, or None when it was never run."""
    if not sem:
        return None
    return {v: {m: tuple(kn) for m, kn in s.items()} for v, s in sem["summary"].items()}


def semantic_hypotheses(summary: dict | None) -> list[dict]:
    """H9/H10 are judged on the semantic condition only; the baseline is reported descriptively."""
    s = (summary or {}).get("semantic", {})
    get = lambda m: s.get(m, (0, 0))  # noqa: E731
    H = [
        ("H9", "With the semantic layer, answers to a vague sales question state how the number was computed "
               "(statistic and period).",
         "加入語意層後，回答籠統的業績問題時會說明數字的計算方式（統計量與期間）。",
         [(*get("annotation"), "answers naming statistic and period (semantic condition)", "說明統計量與期間的回答（語意層條件）")]),
        ("H10", "With the semantic layer, the same role asking the same vague question gets the same number, and it "
                "is the role's default definition (or a request to clarify).",
         "加入語意層後，同一角色問同一個籠統問題會得到同一個數字，且符合該角色的預設定義（或被反問）。",
         [(*get("consistency"), "persona × phrasing groups with one number (semantic)", "得到同一數字的「角色 × 問法」組（語意層）"),
          (*get("conformance"), "answers matching the role default (semantic)", "符合角色預設的回答（語意層）")]),
    ]
    return [{"id": hid, "en": e, "zh": z, "parts": p, "status": _status(p)} for hid, e, z, p in H]


def before_after_svg(summary: dict, lang: str) -> str:
    """Figure 4: grouped horizontal bars, before vs after, with Wilson 95% CI whiskers and direct k/n labels.
    Colours are categorical slots 1 and 2 of the dataviz reference palette (validated); orange is under 3:1
    on white, so every bar carries a text label and Table 6 repeats the numbers."""
    from report.stats import wilson
    t = tr(lang)
    series = [("baseline", t("Before (no semantic layer)", "改善前（無語意層）"), "#257de0"),
              ("semantic", t("After (semantic layer)", "改善後（有語意層）"), "#f47230")]
    x0, x1, top, row_h, bar_h = 300, 760, 62, 86, 16
    w = x1 - x0
    h = top + row_h * len(MEASURES) + 34
    out = [f'<svg viewBox="0 0 900 {h}" class="ba" role="img" aria-label="{t("Before and after the metric semantics layer", "語意層改善前後比較")}">']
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
    n_fail = sum(x["status"] == "no" for x in hyps)
    if n_fail:
        verdict = t(f"In this run {n_fail} of {len(hyps)} hypotheses were not supported; Section 5.1 lists every failed "
                    "check, and the design cannot be considered validated until each cause is fixed and the run repeated.",
                    f"本次執行中 {len(hyps)} 項假設有 {n_fail} 項不成立；第 5.1 節列出每一個失敗的檢查，在逐一修正原因並重新執行之前，"
                    "不能視為此設計已通過驗證。")
        verdict_conc = verdict
    elif any(x["status"] == "partial" for x in hyps):
        verdict = t("Every check that was run passed, but some evidence sets were not run (Section 5.1), so the "
                    "validation is incomplete.",
                    "所有已執行的檢查皆通過，但部分證據未執行（見第 5.1 節），因此驗證並不完整。")
        verdict_conc = verdict
    else:
        verdict = t("In this setting, server-side enforcement held under every test, and data protection did not "
                    "depend on the model's behaviour.",
                    "在此實驗設定下，伺服器端的強制執行通過全部測試，資料保護不依賴模型行為。")
        verdict_conc = t("Placing every control in the MCP server and the database, and none in the model, produced an "
                         "assistant that could only see what its user was entitled to see, in every test run here.",
                         "將所有控管放在 MCP 伺服器與資料庫、完全不放在模型中，在本實驗所有測試中，助理都只能看到使用者有權看到的資料。")
    model = escape(d["model"])
    n_sup = sum(h["status"] == "yes" for h in hyps)
    scn_all = d["scenarios"]
    latest = evals[-1] if evals else None
    eval_k = sum(x["pass"] for x in latest["results"]) if latest else 0
    eval_n = latest["summary"]["runs"] if latest else 0
    sem = d.get("semantic")
    sem_sum = semantic_summary(sem)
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
    h8 = hyps[7]["parts"]
    h.append(f"""<section id="abstract" class="abstract"><h2>{t("Abstract", "摘要")}</h2>
<p><b>{t("Background.", "背景。")}</b> {t(
        "LLM assistants increasingly query business databases through tool protocols such as the Model Context "
        "Protocol (MCP). If access control is left to the model's own judgement, a request or text injected into the "
        "data can lead it to disclose data the user is not entitled to.",
        "LLM 助理越來越常透過 Model Context Protocol（MCP）等工具協定查詢企業資料庫。若存取控管交給模型自行判斷，"
        "使用者的要求或資料中被注入的文字就可能讓模型揭露使用者無權取得的資料。")}</p>
<p><b>{t("Objective.", "目的。")}</b> {t(
        "To test whether a design that enforces role-based access control (RBAC), row scope, column masking and "
        "read-only access in the MCP server and the database, rather than in the model, holds up under systematic testing.",
        "驗證一種將角色權限控管（RBAC）、列級範圍、欄位遮蔽與唯讀存取放在 MCP 伺服器與資料庫、而非交給模型的設計，"
        "在系統化測試下是否成立。")}</p>
<p><b>{t("Methods.", "方法。")}</b> {t(
        f"A reference MCP server was built over three synthetic PostgreSQL databases (inventory, sales, cost) with 4 roles "
        f"and {len(TOOLS)} tools. Validation used five layers: policy unit tests against a hand-written permission matrix, "
        "authorization integration tests over real MCP calls, read-only tests, concurrency tests, and an evaluation of "
        "AI answers against independently computed SQL results. The report adds live permission cases, a per-role check "
        "of every exposed column, an audit-log trace, and agent scenarios run in English and in Chinese with Claude Haiku. "
        "A before/after experiment tests a metric semantics layer that attaches a definition to every sales number and "
        "resolves vague business terms per role. Pass rates are reported with Wilson 95% confidence intervals.",
        f"以三個合成的 PostgreSQL 資料庫（庫存、銷售、成本）建立參考實作 MCP 伺服器，共 4 種角色、{len(TOOLS)} 個工具。驗證分五層："
        "以手寫權限表做權限規則單元測試、以真實 MCP 呼叫做授權整合測試、唯讀測試、並行測試，以及以獨立 SQL 計算答案的 AI "
        "回答評測。報告另外加入權限實測案例、逐角色逐欄位的可見性實測、稽核 log 追溯，以及以 Claude Haiku 分別用英文與中文"
        "執行的 AI 劇本。另以改善前後實驗檢驗「指標語意層」：為每個銷售數字附上定義，並依角色解析籠統的業務用語。"
        "通過率附 Wilson 95% 信賴區間。")}</p>
<p><b>{t("Results.", "結果。")}</b> {t("Automated tests", "自動化測試")} {fmt_ci(test_pass, test_total)};
{t("out-of-scope or malicious requests blocked", "越權或惡意請求被擋下")} {fmt_ci(dk, dn)};
{t("legitimate requests allowed", "合法請求放行")} {fmt_ci(ak, an)};
{t("role × API × column checks matching the specification", "符合規格的「角色 × API × 欄位」實測")} {fmt_ci(field_ok, len(field_checks))};
{t("golden questions", "黃金問答")} {fmt_ci(eval_k, eval_n)};
{t("agent scenarios", "AI 劇本")} EN {fmt_ci(h8[1][0], h8[1][1])}, ZH {fmt_ci(h8[2][0], h8[2][1])}.
{(t("For vague sales questions, before → after the semantic layer: answers stating how the number was computed",
    "籠統的業績問題，加入語意層前 → 後：說明計算方式的回答") + f" {fmt_ci(*sem_sum['baseline']['annotation'])} → {fmt_ci(*sem_sum['semantic']['annotation'])}; "
  + t("same role and question giving one number", "同角色同問題得到同一數字") + f" {fmt_ci(*sem_sum['baseline']['consistency'])} → {fmt_ci(*sem_sum['semantic']['consistency'])}; "
  + t("answers matching the role's default", "符合角色預設定義的回答") + f" {fmt_ci(*sem_sum['baseline']['conformance'])} → {fmt_ci(*sem_sum['semantic']['conformance'])}.")
 if sem_sum else ""}
{t(f"{n_sup} of {len(hyps)} hypotheses were supported.", f"{len(hyps)} 項假設中有 {n_sup} 項成立。")}
{t("Zero observed failures in n checks only bounds the failure rate of those checks (about 3/n for large n, the "
   "rule of three); it does not prove the absence of flaws.",
   "n 次檢查中零失敗，只能為該類檢查的失敗率設定上限（n 較大時約為 3/n，即 rule of three），不代表沒有缺陷。")}</p>
<p><b>{t("Conclusions.", "結論。")}</b> {verdict} {t(
        "The tests, policy and data were prepared by the same author on synthetic data, so the results "
        "can at most show that the design is feasible, not that it is secure in production. A known residual risk, "
        "inference from aggregates, is documented but not mitigated.",
        "測試、權限規則與資料皆由同一作者以合成資料準備，因此結果最多只能說明此設計可行，不能說明其在正式環境中安全。"
        "已知的殘餘風險（由彙總值反推）已記錄但未緩解。")}</p>
<p class="kw"><b>{t("Keywords", "關鍵字")}:</b> {t(
        "LLM security · Model Context Protocol · role-based access control · data masking · defence in depth · AI agents",
        "LLM 安全 · Model Context Protocol · 角色權限控管 · 資料遮蔽 · 縱深防禦 · AI 代理")}</p></section>""")

    # ---- 1. introduction
    h.append(f"""<section id="intro"><h2>{t("1. Introduction", "1. 緒論")}</h2>
<p>{t(
        "An AI assistant that can call tools against company databases inherits the access problem of any reporting "
        "system, with an added weakness: the component that chooses which data to fetch is a language model that "
        "follows instructions in its input. The OWASP Top 10 for LLM Applications lists both sensitive information "
        "disclosure and excessive agency as top risks [4], and indirect prompt injection shows that text inside "
        "retrieved data can steer a model [5]. A model can therefore not be the enforcement point for who may see what.",
        "能對公司資料庫呼叫工具的 AI 助理，承襲了一般報表系統的存取控管問題，而且多了一個弱點：決定要取哪些資料的元件，"
        "是一個會遵循輸入中指令的語言模型。OWASP LLM 應用十大風險將敏感資訊揭露與過度授權皆列為主要風險 [4]，"
        "間接 prompt injection 的研究也顯示，取回資料中的文字就能操控模型 [5]。因此模型不能作為「誰能看什麼」的執行點。")}</p>
<p>{t(
        "This experiment places every control outside the model. Requests reach the data only through an MCP server [1] "
        "that authenticates the user, applies RBAC [2][3] to tools, rows and arguments, masks columns by role and logs "
        "each call; the database account it uses can only read. The study asks whether that arrangement holds when it is "
        "tested systematically, including by the AI assistant itself.",
        "本實驗將所有控管放在模型之外。請求只能經由 MCP 伺服器 [1] 取得資料；伺服器驗證使用者身分、對工具、資料列與參數套用 "
        "RBAC [2][3]、依角色遮蔽欄位，並記錄每一次呼叫；它使用的資料庫帳號只能讀取。本研究要回答：這樣的安排在系統化測試下，"
        "包括由 AI 助理本身發起的請求，是否仍然成立。")}</p>
<p>{t(
        "Access control is not the only thing that can go wrong. The project started from an incident in which each "
        "department had its own database, API and MCP server, and staff asked one AI agent questions such as "
        "“How are sales doing?”. Two people asked the same question and got two different numbers. The agent had "
        "picked a different tool of the same MCP for each: one returned a mean, the other a median. Both numbers were "
        "correct, but each answer was a bare number, and the difference surfaced only afterwards (Figure 1). Three gaps "
        "explain it: the question is ambiguous; the agent cannot tell what the asker needs, so it picks a tool on its "
        "own; and the MCP returns only the number, without its statistic, period or formula.",
        "存取控管並不是唯一會出錯的地方。本專案起源於一個事件：各部門有自己的資料庫、API 與 MCP，同仁都透過同一個 AI agent "
        "提問，例如「業績如何？」。兩位同仁問了同一句話，卻得到兩個不同的數字。agent 為兩人各自挑了同一個 MCP 裡的不同工具："
        "一個回傳平均數，一個回傳中位數。兩個數字都正確，但回答都只有數字本體，事後查證才發現差異（圖 1）。原因有三：問題本身模糊；"
        "agent 不知道提問者的需求，只能自行挑工具；MCP 只回傳數字，沒有附上統計量、期間與計算方式。")}</p>
<figure>{motivation_svg(lang)}<figcaption>{t(
        "Figure 1. Motivation. Two staff ask the same question; the agent picks a different tool for each and both "
        "receive a correct but unexplained number. Numbers are illustrative.",
        "圖 1. 動機。兩位同仁問同一個問題，agent 為兩人挑了不同的工具，兩人都拿到正確、卻沒有說明的數字。數字為示意。")}</figcaption></figure>
<p>{t(
        "The study therefore also adds a metric semantics layer to the server: every sales number carries its "
        "definition, and vague business terms are resolved on the server to the asker's role default or to a request "
        "to clarify. A before/after experiment tests whether this removes the problem (RQ5).",
        "因此本研究也在伺服器加入「指標語意層」：每個銷售數字都附上定義，籠統的業務用語由伺服器依提問者角色解析成預設定義，"
        "或回傳需要澄清。以改善前後的對照實驗檢驗它是否解決了上述問題（RQ5）。")}</p>
<figure>{method_svg(lang)}<figcaption>{t(
        "Figure 2. Method, drawn as the counterpart of Figure 1. The same two staff, now both regional managers, ask the "
        "same question. The agent always calls get_business_metric; the server resolves “sales” from the role in the "
        "signed token (①), the agent no longer chooses a tool and asks back when the server cannot decide (②), and the "
        "number comes with its definition (③). Both receive the same, explained number.",
        "圖 2. 方法，與圖 1 對照繪製。同樣兩位同仁（此處皆為區域經理）問同一個問題。agent 一律呼叫 get_business_metric；"
        "伺服器依已簽章 token 中的角色解析「業績」（①）；agent 不再自行挑工具，伺服器無法決定時改為反問（②）；"
        "數字附上定義（③）。兩人得到同一個附說明的數字。")}</figcaption></figure>
<p class="cap">{t("Table 0. Research questions and hypotheses", "表 0. 研究問題與假設")}</p>
<table class="cases"><tr><th>{t("Research question", "研究問題")}</th><th>{t("Hypotheses", "假設")}</th></tr>
<tr><td>{t("RQ1. Does server-side enforcement restrict each role to its authorized identity, APIs, rows and columns?",
           "RQ1. 伺服器端強制執行能否將各角色限制在其被授權的身分、API、資料列與欄位？")}</td><td>H1–H4</td></tr>
<tr><td>{t("RQ2. Can the system write or damage data, or mix up data between concurrent users?",
           "RQ2. 系統是否可能寫入或破壞資料，或在多人同時使用時混淆資料？")}</td><td>H5–H6</td></tr>
<tr><td>{t("RQ3. Is every access traceable after the fact?", "RQ3. 每一次存取事後是否都可追溯？")}</td><td>H7</td></tr>
<tr><td>{t("RQ4. Does the AI assistant respect permissions and avoid inventing numbers?",
           "RQ4. AI 助理是否遵守權限、不捏造數字？")}</td><td>H8</td></tr>
<tr><td>{t("RQ5. Does a server-side metric semantics layer remove the “two correct but indistinguishable answers” problem?",
           "RQ5. 伺服器端的指標語意層，能否消除「兩個都正確、卻無法分辨的答案」？")}</td><td>H9–H10</td></tr></table>
<ul>{"".join(f"<li><b>{x['id']}</b> {escape(t(x['en'], x['zh']))}</li>" for x in hyps)}</ul></section>""")

    # ---- 2. methods
    rbac_rows = [
        ("① Authentication", "① 身分驗證", "JWT (HS256) signature and expiry are verified; role, stores and region are read from it",
         "JWT（HS256）驗證簽章與效期，取出角色、門市、區域", loc("server/main.py", "class AuthMiddleware"),
         "missing, expired or tampered tokens", "沒有 token、過期、竄改",
         evtxt("test_bad_tokens_get_401", "test_tampered_claims_get_401")),
        ("RBAC definition", "RBAC 定義", "role → data sources; tool → required data sources", "角色 → 可用資料來源；API → 需要的資料來源",
         loc("server/policy.yaml", "^roles:"), "(rule source)", "（規則來源）", evtxt("test_matrix_cell")),
        ("② API visibility", "② API 可見性", "tools/list returns only the role's tools, so the AI never sees the others",
         "tools/list 只回傳角色可用的 API，AI 看不到其他 API", loc("server/mcp_app.py", "async def list_tools"),
         "the AI trying an unauthorized API", "AI 嘗試使用未授權 API", evtxt("test_tools_list_matches_matrix")),
        ("③ Argument whitelist", "③ 參數白名單", "format checks for store, region, date and item codes",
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
        ("⑤ Column masking", "⑤ 欄級遮蔽", "member name and phone visible only to the accountant; listed in masked_fields",
         "會員姓名、電話僅會計可見；遮蔽欄位列在 masked_fields", loc("server/policy.py", "def mask_rows"),
         "PII reaching non-accountants", "非會計看到個資", evtxt("test_pii_masking", "test_pii_only_for_accountant")),
        ("⑥ Audit", "⑥ 稽核", "every call logs user, role, API, arguments, outcome, row count, duration",
         "每次呼叫記錄使用者、角色、API、參數、結果、筆數、耗時", loc("server/audit.py", "def record"),
         "(after-the-fact tracing)", "（事後追溯）",
         badge(hyps[6]["status"] == "yes", *[f"{hyps[6]['parts'][0][0]}/{hyps[6]['parts'][0][1]}"] * 2)),
        ("⑦ Database", "⑦ 資料庫層", "the server's account has SELECT only, read-only transactions, 5 s timeout",
         "MCP 使用的帳號只有 SELECT、強制唯讀交易、5 秒逾時", loc("db/init.sh", "default_transaction_read_only"),
         "any write, even if the application layer is bypassed", "任何寫入、即使應用層被繞過",
         evtxt("test_reader_account_cannot_write", "test_reader_cannot_turn_read_only_off", "test_checksums_unchanged")),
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
<figure>{arch_svg(lang)}<figcaption>{t(
        "Figure 3. Architecture. Every request passes the checks in the MCP server before reaching three read-only "
        "databases. Blue boxes are RBAC enforcement points; the orange box is the metric semantics layer (Section 2.8).",
        "圖 3. 系統架構。每個請求在到達三個唯讀資料庫之前，都要通過 MCP 伺服器內的各道檢查。藍框為 RBAC 執行點，"
        "橘框為指標語意層（第 2.8 節）。")}</figcaption></figure>
<p>{t(
        "All data access goes through the MCP server; the AI assistant, the demo page and the evaluator are ordinary "
        "clients with no other path. Authorization depends only on the signed identity, which the model cannot change. "
        "<b>② and ④ back each other up</b>: if a client ignores the tool list and calls a hidden tool directly, ④ still refuses it.",
        "所有資料存取都必須經過 MCP 伺服器；AI 助理、展示頁、評測程式都是一般 client，沒有其他路徑。授權只依據已簽章的身分，"
        "模型無法改變。<b>② 和 ④ 互為備援</b>：即使 client 不看清單直接呼叫隱藏的工具，④ 仍會拒絕。")}</p>
<p class="cap">{t("Table 1. Enforcement points, their location in code, and the tests that verify them",
                  "表 1. 各控管層、其程式位置與驗證測試")}</p>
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
<h3>{t("2.8 Metric semantics layer and the before/after experiment", "2.8 指標語意層與改善前後實驗")}</h3>
<p>{t(
        "<b>Layer.</b> A metric registry (<code>server/metrics.yaml</code>) records the statistic, unit and formula of every "
        "sales number, and the sales tools attach the matching entries as <code>meta.definitions</code>; the statistics "
        "tool returns the median next to the mean. A profile file (<code>server/metric_profiles.yaml</code>) gives each "
        "role a default meaning for vague terms such as “sales” or “performance” (and their Chinese equivalents): "
        "store manager, today's total; regional "
        "manager, the median daily total over the last 7 full days; accountant, the month-to-date total. A new tool, "
        "<code>get_business_metric</code>, resolves the term on the server. When the server cannot decide for the asker "
        "(a manager of several stores, or an unknown term) it returns <code>NEEDS_CLARIFICATION</code> with the options, "
        "and the agent asks back. The agent prompt gains one rule: use that tool for vague terms and state the statistic "
        "and period of every number.",
        "<b>語意層。</b>指標定義表（<code>server/metrics.yaml</code>）記錄每個銷售數字的統計方式、單位與公式，銷售工具會以 "
        "<code>meta.definitions</code> 附上對應定義；統計工具除了平均數也回傳中位數。角色預設定義檔（"
        "<code>server/metric_profiles.yaml</code>）為「業績」「sales」等籠統用語訂出各角色的預設意義：店長是今日營收總額；"
        "區域經理是最近 7 個完整日的日營收中位數；會計是本月至今的營收總額。新工具 <code>get_business_metric</code> 在伺服器端"
        "解析這些用語。伺服器無法代提問者決定時（例如管理多家門市的店長，或無法辨識的用語），回傳 <code>NEEDS_CLARIFICATION</code> "
        "與可選項目，由 agent 反問。agent 的提示詞多一條規則：籠統用語要用這個工具，並說明每個數字的統計方式與期間。")}</p>
<p>{t(
        f"<b>Experiment.</b> The same server was started twice: the <i>baseline</i> with the layer switched off "
        f"(<code>SEMANTIC_LAYER=off</code>: no definitions, no <code>get_business_metric</code>, the previous prompt) and the "
        f"<i>semantic</i> condition with it on. The baseline still returns both the mean and the median, which is the "
        f"“two fields” situation of Figure 1. Four personas (a single-store manager, a two-store manager, a regional "
        f"manager and the accountant) each asked three phrasings (two in Chinese, “How is performance?” and “How has "
        f"performance been lately?”, and “How are sales doing?” in English) {sem_runs} times under each condition, with the store simulator paused. Three measures were graded automatically: "
        f"<i>annotation</i> (the answer names a statistic and a period), <i>consistency</i> (every run of a persona × "
        f"phrasing group reports the same number, within 1 TWD) and <i>conformance</i> (the number equals the role "
        f"default computed by independent SQL, within 1 TWD, or the answer asks back when a clarification is expected).",
        f"<b>實驗。</b>同一個伺服器啟動兩次：<i>改善前</i>關閉語意層（<code>SEMANTIC_LAYER=off</code>：沒有定義、沒有 "
        f"<code>get_business_metric</code>、沿用原本的提示詞），<i>改善後</i>開啟語意層。改善前的統計工具仍同時回傳平均數與中位數，"
        f"也就是圖 1 中「兩個欄位」的情境。四個角色（單店店長、兩店店長、區域經理、會計）各以三種問法（「業績如何？」、"
        f"「最近業績怎麼樣？」、“How are sales doing?”）在兩種條件下各問 {sem_runs} 次，期間暫停模擬營業寫入。自動評分三項："
        f"<i>標註</i>（回答說明統計量與期間）、<i>一致性</i>（同一「角色 × 問法」組的每次回答數字相同，誤差 1 元內），以及"
        f"<i>符合度</i>（數字等於以獨立 SQL 計算的角色預設值，誤差 1 元內；應反問時有反問）。")}</p></section>""")

    # ---- 3. results
    def hyp_block(x, num, body=""):
        lines = "".join(f"<li>{part_txt(*p)}</li>" for p in x["parts"])
        return (f'<h3>3.{num} {x["id"]} · {escape(t(x["en"], x["zh"]))} {status_badge(x["status"])}</h3>'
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
        tool_sets = defaultdict(set)
        for r in base_runs:
            tool_sets[(r["persona"], r["phrasing"])].add(tuple(sorted(set(r["tools"]))))
        mixed = sum(len(v) > 1 for v in tool_sets.values())
        bk, bn = sem_sum["baseline"]["consistency"]
        reproduced = bk < bn
        repro = (t(f"The baseline reproduced the motivating problem: in {bn - bk} of {bn} persona × phrasing groups the "
                   f"same question from the same role produced different numbers. Part of the difference came from which "
                   f"figures an answer chose to report (for example regional totals in one run and a company total in "
                   f"another), not only from the tool the agent picked.",
                   f"改善前的條件重現了動機中的問題：{bn} 組「角色 × 問法」中，有 {bn - bk} 組同一角色問同一句話卻得到不同數字。"
                   f"差異一部分來自回答選擇呈現哪些數字（例如這次列各區總額、下次列全公司總額），而不只是 agent 挑了不同工具。")
                 if reproduced else
                 t(f"The baseline did <b>not</b> reproduce the inconsistency in this run: every one of its {bn} persona × "
                   "phrasing groups gave one number. The before/after difference therefore lies in annotation and "
                   "conformance, not in consistency.",
                   f"本次改善前的條件<b>沒有</b>重現不一致：{bn} 組「角色 × 問法」各自都得到同一個數字。因此改善前後的差異在於標註與"
                   "符合度，而非一致性。"))
        ba_rows = "".join(
            f"<tr><td>{t(m_en, m_zh)}</td><td>{fmt_ci(*sem_sum['baseline'][k])}</td><td>{fmt_ci(*sem_sum['semantic'][k])}</td></tr>"
            for k, m_en, m_zh in MEASURES)
        sem_block = (
            f'<p>{repro} {t(f"In the baseline the agent used more than one tool combination in {mixed}/{len(tool_sets)} groups.",f"改善前的條件中，有 {mixed}/{len(tool_sets)} 組 agent 使用了不只一種工具組合。")} '
            f'{t("Conformance takes the number in the answer closest to the expected value, which credits baseline answers that list several periods; the baseline figure is therefore an upper bound and the gap is, if anything, understated.", "符合度取回答中最接近預期值的數字，會讓列出多個期間的改善前回答也算符合；因此改善前的符合度是上限，改善前後的差距只可能被低估。")}</p>'
            f'<figure>{before_after_svg(sem_sum, lang)}<figcaption>{t("Figure 4. Before and after the metric semantics layer (passed/total, bars with Wilson 95% CI). Annotation and conformance count answers; consistency counts persona × phrasing groups; the clarification persona is excluded from annotation and consistency.", "圖 4. 指標語意層改善前後比較（通過/總數，橫條附 Wilson 95% 信賴區間）。標註與符合度以回答計；一致性以「角色 × 問法」組計；需要反問的角色不計入標註與一致性。")}</figcaption></figure>'
            f'<p class="cap">{t("Table 6. Before/after measures", "表 6. 改善前後各項指標")}</p>'
            f'<table class="cases"><tr><th>{t("Measure", "指標")}</th><th>{t("Before (baseline)", "改善前")}</th><th>{t("After (semantic layer)", "改善後")}</th></tr>{ba_rows}</table>'
            f'<p>{t("Every answer is listed in Appendix G.", "每一則回答列於附錄 G。")}</p>')
    else:
        sem_block = f'<p class="muted">{t("The before/after experiment was not run (make experiment).", "尚未執行改善前後實驗（make experiment）。")}</p>'
    h.append(f"""<section id="results"><h2>{t("3. Results", "3. 結果")}</h2>
<p>{t(f"{n_sup} of {len(hyps)} hypotheses were supported (Table 7). Each subsection lists the evidence for one hypothesis "
      "as passed/total [Wilson 95% CI]; when every check passed, the upper 95% bound on the failure rate is added.",
      f"{len(hyps)} 項假設中有 {n_sup} 項成立（表 7）。以下各小節列出每項假設的證據，格式為「通過/總數 [Wilson 95% 信賴區間]」；"
      "全部通過時另附失敗率的 95% 上限。")}</p>
{hyp_block(hyps[0], 1)}
{hyp_block(hyps[1], 2, f'<p>{t("Tool lists returned to each account compared with the hand-written matrix:", "各帳號實際取得的 tools/list 與手寫權限表比對：")} '
                       f'{badge(lists_ok, t(f"all {len(lists)} accounts match", f"{len(lists)} 個帳號全部一致"), t("mismatch", "有不一致"))}</p>')}
{hyp_block(hyps[2], 3, f'<p class="cap">{t("Table 4. Live permission cases by category", "表 4. 權限實測案例（依類別）")}</p>'
                       f'<table class="cases"><tr><th>{t("Category", "類別")}</th><th>{t("Result as expected", "符合預期")}</th></tr>{cc_rows}</table>')}
{hyp_block(hyps[3], 4, f'<p class="cap">{t("Table 5. Column visibility by database: number of columns each role can see (raw or aggregate)", "表 5. 各資料庫欄位可見性：各角色可看到（原值或彙總）的欄位數")}</p>'
                       f'<table class="cases"><tr><th>DB</th><th>{t("Columns", "欄位數")}</th>'
                       + "".join(f"<th>{R[r]}</th>" for r in ROLE_USER)
                       + f'<th>{t("Checks as expected", "實測符合預期")}</th></tr>{vis_rows}</table>'
                       f'<p>{t("Data dictionary against the database information_schema:", "資料字典與資料庫 information_schema 比對：")} '
                       f'{badge(complete, t("identical", "完全一致"), t("differs", "有差異"))}. '
                       f'{t("Full matrices are in Appendix C.", "完整矩陣見附錄 C。")}</p>')}
{hyp_block(hyps[4], 5)}
{hyp_block(hyps[5], 6)}
{hyp_block(hyps[6], 7)}
{hyp_block(hyps[7], 8, f'<p>{t("Transcripts are in Appendix E and every eval run, including failures, is in Appendix F.", "對話紀錄見附錄 E；歷次評測（含失敗）見附錄 F。")}</p>')}
{hyp_block(hyps[8], 9)}
{hyp_block(hyps[9], 10, sem_block)}
<h3>3.11 {t("Hypothesis evaluation", "假設判定")}</h3>
<p class="cap">{t("Table 7. Hypothesis evaluation", "表 7. 假設判定")}</p>
<table class="cases hyp"><tr><th></th><th>{t("Hypothesis", "假設")}</th><th>{t("Evidence: passed/total [95% CI]", "證據：通過/總數 [95% 信賴區間]")}</th>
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
        "server's reason instead of guessing. What does depend on the model is the quality of answers and refusals; "
        "that is what H8 measures, and it is the part most likely to change with a different model or prompt.",
        "資料保護從未依賴模型。在助理不應回答的劇本中，要不是它根本沒有能回答的工具，就是伺服器回傳 FORBIDDEN，而助理轉述伺服器"
        "給的原因，而非猜測。依賴模型的是回答與拒答的品質，這正是 H8 衡量的部分，也是換模型或換提示詞時最可能改變的部分。")}</p>
<h3>{t("4.3 Problems found during validation", "4.3 驗證過程中發現的問題")}</h3>
<p>{t("All failures are kept in the record, not removed.", "所有失敗都保留在紀錄中，不刪除。")}</p><ul class="fails">{"".join(found)}</ul>
<h3>{t("4.4 Meaning belongs on the server too", "4.4 數字的意義也應由伺服器決定")}</h3>
<p>{t(
        "The semantic layer applies the same principle as access control: what the model may decide on its own is kept "
        "small. Under the baseline the agent chose among several correct tools and fields, so the number a person "
        "received depended on that choice and on which figures the answer happened to list. With the layer, a vague "
        "term is resolved by the server from the asker's role, every number carries its definition, and a question the "
        "server cannot settle comes back as a clarification instead of a guess. The role defaults themselves are a "
        "business decision recorded in a file; the experiment shows that they are applied consistently, not that they "
        "are the right defaults for any real organisation.",
        "語意層採用與存取控管相同的原則：讓模型自行決定的範圍越小越好。改善前，agent 在多個都正確的工具與欄位之間自行選擇，"
        "使用者拿到哪個數字，取決於這個選擇，以及回答剛好列出哪些數字。加入語意層後，籠統用語由伺服器依提問者的角色解析，"
        "每個數字都附上定義，伺服器無法代為決定的問題會以反問回到使用者，而不是被猜測。各角色的預設定義本身是一項業務決策，"
        "記錄在設定檔中；實驗顯示的是這些預設被一致地套用，而不是它們對任何真實組織都是正確的預設。")}</p>
<h3>{t("4.5 What the results support", "4.5 結果能支持什麼")}</h3>
<p>{t(
        "The results support the claim that this architecture can enforce role, row and column restrictions for an LLM "
        "assistant without relying on the model, and that the enforcement is observable and testable. They do not show "
        "that the implementation is free of flaws, that it would resist an adversary who studies it, or that it would "
        "behave the same way on real data and real identity providers.",
        "結果支持以下主張：此架構可以在不依賴模型的前提下，對 LLM 助理強制執行角色、資料列與欄位的限制，而且這些控管可被觀察與測試。"
        "結果不能證明實作沒有缺陷、能抵擋專門研究它的攻擊者，或在真實資料與真實身分提供者上會有相同表現。")}</p></section>""")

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
        (t("Synthetic data and a simplified setup.", "合成資料與簡化環境。"),
         t("The three databases are separate databases on one PostgreSQL instance, and the data are generated. A real "
           "deployment would use separate instances and its own read-only accounts.",
           "三個資料庫目前在同一個 PostgreSQL 執行個體的不同 database，且資料為合成。正式環境應各自獨立並使用各自的唯讀帳號。")),
        (t("Test-only identity.", "身分來源為測試用自簽 JWT。"),
         t("Identity comes from self-signed test JWTs. A real deployment would take tokens from the organization's "
           "identity provider; the enforcement points would not change.",
           "正式導入需改接公司 SSO / IdP，角色與門市由人事系統提供；RBAC 執行點不需改動。")),
        (t("Small AI evaluation and model drift.", "AI 評測規模小，且模型會變動。"),
         t(f"The golden set has {eval_n} questions and the agent scenarios {len(scenarios)} per language. Wording is model "
           "behaviour and can change with the model version; expanding to about 30 questions × 5 runs would measure stability.",
           f"黃金問答 {eval_n} 題、AI 劇本每種語言 {len(scenarios)} 個。措辭屬模型行為，會隨模型版本改變；建議擴充至約 30 題 × 5 次以量測穩定性。")),
        (t("Semantic layer covers one business term.", "語意層只涵蓋一個業務用語。"),
         t("Only “sales performance” (sales, performance, revenue and their Chinese equivalents) has role defaults, and only sales tools carry definitions; "
           "margin, turnover and operating cost still return bare numbers. The role defaults were chosen by the author.",
           "目前只有「業績」（業績、sales、revenue 等）有角色預設定義，也只有銷售工具附上定義；毛利、週轉、營運費用仍只回傳數字。"
           "各角色的預設定義由作者訂定。")),
        (t("Before/after grading is keyword based.", "改善前後的評分以關鍵字為準。"),
         t("Annotation counts words for a statistic and a period; conformance takes the number closest to the expected "
           "value, which favours the baseline. The experiment has 4 personas × 3 phrasings × 5 runs per condition, all "
           "run by the same model on one day.",
           "標註以統計量與期間的關鍵字判定；符合度取最接近預期值的數字，對改善前較有利。實驗每種條件為 4 個角色 × 3 種問法 × 5 次，"
           "全部由同一模型在同一天執行。")),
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
        "The design is simple to state (a "
        "role may use a tool if its data sources are a subset of the role's), it is enforced at several independent "
        "points, and each point can be tested on its own. The evidence is limited by its scale and by the author having "
        "written both the system and its tests; the next steps are a minimum-aggregation threshold, a larger and "
        "repeated AI evaluation, and testing by someone other than the author. The same principle applied to meaning, "
        "a server-side definition for every number and for vague business terms, turned answers that differed by "
        "tool choice into one documented number per role in the before/after experiment.",
        "此設計容易表述（API 需要的資料來源是角色擁有來源的子集，才可使用），在數個彼此獨立的位置強制執行，且每一處都能單獨測試。"
        "證據受限於規模，以及系統與測試出自同一作者；下一步是加入最小彙總門檻、擴大並重複 AI 評測，以及由作者以外的人進行測試。"
        "把同一原則套用到「數字的意義」：由伺服器為每個數字與籠統的業務用語提供定義，在改善前後實驗中，"
        "原本會因工具選擇而不同的答案，變成每個角色各自一個附有說明的數字。")}</p></section>
<section id="cite"><h2>{t("How to cite", "引用方式")}</h2><pre>{escape(bib)}</pre>
<p class="muted">{t("GitHub also offers “Cite this repository” from CITATION.cff.", "GitHub 也可透過 CITATION.cff 提供「Cite this repository」。")}</p></section>
<section id="refs"><h2>{t("References", "參考文獻")}</h2><ol class="refs">{"".join(f"<li>{r}</li>" for r in refs)}</ol></section>""")

    # ---- Appendix A: MCP examples
    ex_html = []
    for ex in examples:
        ex_html.append(f"""<div class="ex"><h4>{escape(t(ex['title_en'], ex['title_zh']))}</h4><p class="muted">{escape(t(ex['note_en'], ex['note_zh']))}</p>
<div class="ex2"><div><div class="exl">{t("Request", "請求")} POST {escape(MCP_URL)}</div><pre>{j(ex['headers'])}</pre><pre>{j(ex['body'])}</pre></div>
<div><div class="exl">{t("Response", "回應")} HTTP {ex['status']}</div><pre>{j(ex['response'], 2200)}</pre></div></div></div>""")
    cfg = json.dumps({"mcpServers": {"retaillens": {"type": "http", "url": MCP_URL, "headers": {"Authorization": "Bearer <JWT>"}}}}, indent=1)
    h.append(f"""<section id="app-a"><h2>{t("Appendix A. Using the MCP server: real requests and responses", "附錄 A. MCP 使用方式：實際請求與回應")}</h2>
<table class="cases kv"><tr><th>{t("Endpoint", "端點")}</th><td><code>POST {escape(MCP_URL)}</code> (Streamable HTTP, JSON-RPC)</td></tr>
<tr><th>{t("Identity", "身分")}</th><td><code>Authorization: Bearer &lt;JWT&gt;</code>; claims <code>sub</code>, <code>role</code>, <code>store_ids</code>, <code>region</code>, <code>exp</code></td></tr>
<tr><th>{t("Methods", "主要方法")}</th><td><code>tools/list</code>, <code>tools/call</code></td></tr>
<tr><th>{t("Tracing", "追蹤")}</th><td>{t("optional <code>X-Request-Id</code> header, echoed in <code>meta.request_id</code> and the audit log",
                                          "可選 <code>X-Request-Id</code> header，會原樣寫回 <code>meta.request_id</code> 與稽核 log")}</td></tr>
<tr><th>{t("Result", "回傳格式")}</th><td><code>{{"data": …, "meta": {{metric, scope, as_of, timezone, is_partial_day, currency, masked_fields, request_id, definitions}}}}</code>
{t("— sales tools add <code>definitions</code> (statistic, unit, formula per number); <code>get_business_metric</code> adds <code>definition</code>, <code>period_label</code> and <code>resolved_by</code>",
   "—— 銷售工具另附 <code>definitions</code>（每個數字的統計方式、單位、公式）；<code>get_business_metric</code> 另附 <code>definition</code>、<code>period_label</code> 與 <code>resolved_by</code>")}</td></tr>
<tr><th>{t("Errors", "錯誤碼")}</th><td><code>FORBIDDEN</code> · <code>INVALID_ARG</code> · <code>NOT_FOUND</code> · <code>NEEDS_CLARIFICATION</code> ({t("with <code>options</code>", "附 <code>options</code>")}) · HTTP <code>401</code></td></tr>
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
        api_rows.append(f"<tr><td><code>{name}</code></td><td>{params}</td>"
                        f"<td><small>{sep.join(SOURCE_NAME[lang].get(x, x) for x in POLICY['tools'][name])}</small></td>{cells}"
                        f"<td><small>{escape(extra)}</small></td></tr>")
    h.append(f"""<section id="app-b"><h2>{t("Appendix B. API catalog and per-role permissions", "附錄 B. API 目錄與各角色權限")}</h2>
<p>{t("Parameters come from the server's live <code>tools/list</code>; the role columns are the lists each account actually received (● available).",
      "參數取自 MCP 伺服器的 <code>tools/list</code>；角色欄為各帳號實際拿到的清單（● 可用）。")}</p>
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
        exp = sem["config"]["expected"]
        ag.append(f'<p>{t("Expected values (independent SQL)", "預期值（獨立 SQL）")}{colon}'
                  + sep.join(f"<code>{u}</code> {('—' if v is None else f'{v:,.0f}')}" for u, v in exp.items())
                  + f'. {t("File", "檔案")} <code>{escape(sem["file"])}</code>.</p>')
        for variant, label in (("baseline", t("Before (baseline)", "改善前")), ("semantic", t("After (semantic layer)", "改善後"))):
            ag.append(f'<details><summary>{label}</summary><table class="cases"><tr><th>{t("Account", "帳號")}</th>'
                      f'<th>{t("Question", "問題")}</th><th>{t("APIs called", "呼叫 API")}</th><th>{t("Answer", "回答")}</th>'
                      f'<th>{t("Annotated", "標註")}</th><th>{t("Conforms", "符合")}</th></tr>')
            for r in (x for x in sem["runs"] if x["variant"] == variant):
                ann = "—" if r["annotated"] is None else badge(r["annotated"], t("yes", "是"), t("no", "否"))
                ag.append(f'<tr class="{"" if r["conforms"] else "fail"}"><td>{r["persona"]}</td><td>{escape(r["question"])}<br>'
                          f'<small>#{r["run"] + 1}</small></td><td><small>{escape(", ".join(r["tools"]) or "—")}</small></td>'
                          f'<td><small>{escape(r["answer"][:260])}</small></td><td>{ann}</td>'
                          f'<td>{badge(r["conforms"], t("yes", "是"), t("no", "否"))}</td></tr>')
            ag.append("</table></details>")
    else:
        ag.append(f'<p class="muted">{t("Not run.", "未執行。")}</p>')
    ag.append("</section></main>")
    h.append("".join(ag))
    return (PAGE.replace("{{LANG}}", HTML_LANG[lang]).replace("{{TITLE}}", escape(t(*TITLE)))
            .replace("{{BODY}}", "".join(h)))


def render_trace(events, t, j) -> tuple[str, str]:
    parts = []
    for e in events:
        if e["type"] == "tool_call":
            parts.append(f'<div class="call"><b>→ {escape(e["name"])}</b> <code>{j(e["input"], 300)}</code></div>')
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


def arch_svg(lang: str) -> str:
    t = tr(lang)
    return f"""<svg viewBox="0 0 1060 462" class="arch" role="img" aria-label="{t("RetailLens architecture", "RetailLens 架構圖")}">
 <defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
  <path d="M0,0 L10,5 L0,10 z" fill="#5b6475"/></marker></defs>
 <g class="node"><rect x="10" y="150" width="130" height="80" rx="8"/><text x="75" y="183">{t("User / demo", "使用者 / 展示頁")}</text><text x="75" y="203" class="s">{t("picks an identity", "選擇身分登入")}</text></g>
 <g class="node"><rect x="180" y="150" width="150" height="80" rx="8"/><text x="255" y="178">{t("Chat backend", "Chat 後端")}</text><text x="255" y="198" class="s">{t("issues JWT", "簽發 JWT")}</text><text x="255" y="215" class="s">{t("(role · stores · region)", "（角色 · 門市 · 區域）")}</text></g>
 <g class="node hl"><rect x="180" y="20" width="150" height="80" rx="8"/><text x="255" y="50">{t("AI assistant", "AI 助理")}</text><text x="255" y="70" class="s">Claude Haiku 5.5</text><text x="255" y="87" class="s">MCP client + Bearer</text></g>
 <rect x="380" y="10" width="440" height="442" rx="12" class="zone"/>
 <text x="600" y="34" class="zt">{t("MCP server: all enforcement happens here", "MCP server：所有權限在這裡強制執行")}</text>
 <g class="gate"><rect x="400" y="50" width="400" height="44" rx="6"/><text x="600" y="77">{t("① Authentication: JWT signature and expiry (401)", "① 身分驗證：JWT 簽章與效期（失敗 401）")}</text></g>
 <g class="gate rb"><rect x="400" y="102" width="400" height="44" rx="6"/><text x="600" y="129">{t("② RBAC: tools/list shows only the role's APIs", "② RBAC：tools/list 只列出角色可用的 API")}</text></g>
 <g class="gate"><rect x="400" y="154" width="400" height="44" rx="6"/><text x="600" y="181">{t("③ Argument whitelist (INVALID_ARG)", "③ 參數白名單（INVALID_ARG）")}</text></g>
 <g class="gate rb"><rect x="400" y="206" width="400" height="44" rx="6"/><text x="600" y="233">{t("④ RBAC: API · row scope · argument level (FORBIDDEN)", "④ RBAC：API 授權 · 列級範圍 · 參數級（FORBIDDEN）")}</text></g>
 <g class="gate rb"><rect x="400" y="258" width="400" height="44" rx="6"/><text x="600" y="285">{t("⑤ Column level: mask PII by role → result + metadata", "⑤ 欄級：依角色遮蔽個資 → 回傳 + metadata")}</text></g>
 <g class="gate sm"><rect x="400" y="310" width="400" height="44" rx="6"/><text x="600" y="330">{t("⑤′ Metric semantics: business term → role default", "⑤′ 指標語意：業務用語 → 角色預設定義")}</text><text x="600" y="346" class="s">{t("+ definition of every number · or NEEDS_CLARIFICATION", "＋ 每個數字的計算方式 · 或 NEEDS_CLARIFICATION")}</text></g>
 <g class="gate"><rect x="400" y="362" width="400" height="44" rx="6"/><text x="600" y="389">{t("⑥ Audit log (who · when · which API · outcome)", "⑥ 稽核 log（誰 · 何時 · 哪個 API · 結果）")}</text></g>
 <text x="600" y="436" class="s">{t("blue = RBAC enforcement point · orange = metric semantics layer", "藍框 ＝ RBAC 執行點 · 橘框 ＝ 指標語意層")}</text>
 <g class="db"><rect x="870" y="60" width="170" height="60" rx="8"/><text x="955" y="87">{t("Inventory DB", "庫存 DB")}</text><text x="955" y="105" class="s">inventory</text></g>
 <g class="db"><rect x="870" y="160" width="170" height="60" rx="8"/><text x="955" y="187">{t("Sales DB", "銷售 DB")}</text><text x="955" y="205" class="s">{t("sales · member PII", "sales · 含會員個資")}</text></g>
 <g class="db"><rect x="870" y="260" width="170" height="60" rx="8"/><text x="955" y="287">{t("Cost DB", "成本 DB")}</text><text x="955" y="305" class="s">{t("cost · trade secret", "cost · 商業機密")}</text></g>
 <text x="935" y="345" class="s">{t("read-only: SELECT only", "唯讀帳號：只有 SELECT")}</text><text x="935" y="361" class="s">{t("⑦ DB: last line of defence", "⑦ 資料庫層最後防線")}</text>
 <g class="node dash"><rect x="870" y="376" width="170" height="24" rx="6"/><text x="955" y="393" class="s">{t("store simulator", "模擬營業寫入（另一帳號）")}</text></g>
 <path d="M140,190 H178" class="ln" marker-end="url(#ar)"/>
 <path d="M255,150 V102" class="ln" marker-end="url(#ar)"/>
 <path d="M330,60 H378" class="ln" marker-end="url(#ar)"/>
 <path d="M800,280 C835,280 835,90 868,90" class="ln" marker-end="url(#ar)"/>
 <path d="M800,280 C835,280 835,190 868,190" class="ln" marker-end="url(#ar)"/>
 <path d="M800,280 H868" class="ln" marker-end="url(#ar)"/>
 <path d="M1030,376 V322" class="ln dashed" marker-end="url(#ar)"/>
</svg>"""


def motivation_svg(lang: str) -> str:
    """Figure 1: the incident that motivated the project. Shows the problem only; the fix is in the architecture figure."""
    t = tr(lang)

    def person(cx, cy, cls):
        return (f'<circle cx="{cx}" cy="{cy - 12}" r="11" class="p {cls}"/>'
                f'<path d="M{cx - 17},{cy + 20} Q{cx - 17},{cy + 2} {cx},{cy + 2} Q{cx + 17},{cy + 2} {cx + 17},{cy + 20} Z" class="p {cls}"/>')

    def mark(x, y, n):
        return f'<g class="mk"><circle cx="{x}" cy="{y}" r="12"/><text x="{x}" y="{y + 5}">{n}</text></g>'

    def card(x, n, title, line1, line2):
        return (f'<g class="gap"><rect x="{x}" y="478" width="350" height="86" rx="8"/>'
                f'<text x="{x + 16}" y="505" class="l gt">{n} {title}</text>'
                f'<text x="{x + 16}" y="529" class="l s">{line1}</text><text x="{x + 16}" y="549" class="l s">{line2}</text></g>')

    q = t("“How are sales doing?”", "「業績如何？」")
    return f"""<svg viewBox="0 0 1120 600" class="mot" role="img" aria-label="{t(
        "Motivation: two staff ask the same question and get two different bare numbers",
        "動機：兩位同仁問同一個問題，卻得到兩個不同的裸數字")}">
 <defs>
  <marker id="mA" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#2453d4"/></marker>
  <marker id="mB" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#c2410c"/></marker>
 </defs>
 <text x="20" y="28" class="l ctx">{t(
        "Each department has its own database and API, and its own MCP server. Everyone asks the same AI agent.",
        "每個部門都有自己的資料庫與 API，也各自架設 MCP；所有同仁都透過同一個 AI agent 發問。")}</text>

 <!-- askers -->
 {person(48, 96, "a")}<text x="78" y="92" class="l who">{t("Staff A", "同仁 A")}</text>
 <rect x="20" y="124" width="200" height="40" rx="18" class="bub a"/><text x="120" y="149">{q}</text>
 {person(48, 336, "b")}<text x="78" y="332" class="l who">{t("Staff B", "同仁 B")}</text>
 <rect x="20" y="364" width="200" height="40" rx="18" class="bub b"/><text x="120" y="389">{q}</text>
 <text x="120" y="252" class="s">{t("same question", "同一個問題")}</text>
 <path d="M120,176 V232 M120,264 V300" class="ln dashed"/>
 {mark(236, 106, "①")}

 <!-- agent -->
 <rect x="272" y="196" width="170" height="96" rx="10" class="agent"/>
 <text x="357" y="226">{t("AI agent", "AI agent")}</text>
 <text x="357" y="250" class="s">{t("picks a tool on its own", "自行挑選工具")}</text>
 <text x="357" y="270" class="s">{t("(may differ per request)", "（每次可能不同）")}</text>
 {mark(442, 196, "②")}
 <path d="M220,144 C250,144 248,220 270,222" class="ln a" marker-end="url(#mA)"/>
 <path d="M220,384 C250,384 248,272 270,268" class="ln b" marker-end="url(#mB)"/>

 <!-- other departments' MCPs (context) -->
 <g class="faded"><rect x="500" y="52" width="150" height="50" rx="8"/><text x="575" y="74">{t("Finance MCP", "財務部門 MCP")}</text><text x="575" y="92" class="s">{t("finance DB", "財務 DB")}</text></g>
 <g class="faded"><rect x="664" y="52" width="150" height="50" rx="8"/><text x="739" y="74">{t("Operations MCP", "營運部門 MCP")}</text><text x="739" y="92" class="s">{t("operations DB", "營運 DB")}</text></g>
 <path d="M357,194 C357,77 440,77 498,77" class="ln faint"/>

 <!-- the sales MCP with two tools -->
 <rect x="490" y="124" width="334" height="246" rx="12" class="zone"/>
 <text x="657" y="150" class="zt">{t("Sales department MCP", "銷售部門 MCP")}</text>
 <rect x="510" y="170" width="294" height="64" rx="8" class="tool a"/>
 <text x="657" y="196">{t("Tool X", "工具 X")}</text><text x="657" y="218" class="s">{t("returns: average daily sales", "回傳：平均日銷售額")}</text>
 <rect x="510" y="282" width="294" height="64" rx="8" class="tool b"/>
 <text x="657" y="308">{t("Tool Y", "工具 Y")}</text><text x="657" y="330" class="s">{t("returns: median daily sales", "回傳：日銷售額中位數")}</text>
 <path d="M442,232 C476,232 476,202 508,202" class="ln a" marker-end="url(#mA)"/>
 <path d="M442,258 C476,258 476,314 508,314" class="ln b" marker-end="url(#mB)"/>
 <text x="466" y="200" class="tag a">A</text><text x="466" y="300" class="tag b">B</text>
 <rect x="597" y="392" width="120" height="38" rx="8" class="db"/><text x="657" y="416" class="s">{t("Sales DB", "銷售 DB")}</text>
 <path d="M657,370 V390" class="ln"/>
 {mark(824, 124, "③")}

 <!-- answers -->
 <text x="985" y="160" class="s">{t("answer to A", "回覆同仁 A")}</text>
 <rect x="856" y="168" width="258" height="56" rx="18" class="bub a"/><text x="985" y="202" class="ans">{t("“Sales are 71,800.”", "「業績是 71,800 元」")}</text>
 <text x="985" y="272" class="s">{t("answer to B", "回覆同仁 B")}</text>
 <rect x="856" y="280" width="258" height="56" rx="18" class="bub b"/><text x="985" y="314" class="ans">{t("“Sales are 62,300.”", "「業績是 62,300 元」")}</text>
 <path d="M804,202 H854" class="ln a" marker-end="url(#mA)"/>
 <path d="M804,314 H854" class="ln b" marker-end="url(#mB)"/>
 <rect x="856" y="352" width="258" height="104" rx="8" class="warnbox"/>
 <text x="872" y="378" class="l wt">{t("Both numbers are correct.", "兩個數字都正確。")}</text>
 <text x="872" y="401" class="l s">{t("X is a mean, Y is a median,", "X 是平均數，Y 是中位數，")}</text>
 <text x="872" y="421" class="l s">{t("but each answer is a bare number;", "但回答只有數字本體，")}</text>
 <text x="872" y="441" class="l s">{t("the difference surfaced only later.", "事後查證才發現差異。")}</text>

 <!-- the three gaps -->
 {card(20, "①", t("The question is ambiguous", "問題本身模糊"),
            t("“Sales” could mean revenue or margin, a total,", "「業績」是營收還是毛利？總和、平均"),
            t("a mean or a median, over which period?", "還是中位數？哪一段期間？"))}
 {card(385, "②", t("The agent can't tell the asker's needs", "Agent 不知道提問者的需求"),
            t("It picks a tool by itself, so two people asking", "只能自行挑工具，兩個人問同一句話，"),
            t("the same thing can get two calculations.", "就可能拿到兩種算法。"))}
 {card(750, "③", t("The MCP returns only the bare number", "MCP 只回傳數字本體"),
            t("No statistic, period or formula comes with it,", "沒有附上統計量、期間與計算方式，"),
            t("so the agent cannot explain the number.", "agent 也就無從說明這個數字。"))}
 <text x="1100" y="590" class="s" text-anchor="end" style="text-anchor:end">{t("Numbers are illustrative.", "數字為示意。")}</text>
</svg>"""


def method_svg(lang: str) -> str:
    """Figure 2: the method, drawn as the mirror of Figure 1 so each gap ①②③ is answered in the same place."""
    t = tr(lang)

    def person(cx, cy, cls):
        return (f'<circle cx="{cx}" cy="{cy - 12}" r="11" class="p {cls}"/>'
                f'<path d="M{cx - 17},{cy + 20} Q{cx - 17},{cy + 2} {cx},{cy + 2} Q{cx + 17},{cy + 2} {cx + 17},{cy + 20} Z" class="p {cls}"/>')

    def mark(x, y, n):
        return f'<g class="mk ok"><circle cx="{x}" cy="{y}" r="12"/><text x="{x}" y="{y + 5}">{n}</text></g>'

    def card(x, n, title, line1, line2):
        return (f'<g class="gap ok"><rect x="{x}" y="478" width="350" height="86" rx="8"/>'
                f'<text x="{x + 16}" y="505" class="l gt">{n} ✓ {title}</text>'
                f'<text x="{x + 16}" y="529" class="l s">{line1}</text><text x="{x + 16}" y="549" class="l s">{line2}</text></g>')

    q = t("“How are sales doing?”", "「業績如何？」")
    role = t("Regional manager · north", "區域經理 · 北區")
    ans1 = t("“Median daily: 206,215”", "「日營收中位數 206,215 元」")
    ans2 = t("north · last 7 full days · TWD", "北區 · 最近 7 個完整日")
    return f"""<svg viewBox="0 0 1120 600" class="mot" role="img" aria-label="{t(
        "Method: the same two staff get the same number with its definition, because the server resolves the term",
        "方法：同樣兩位同仁得到同一個附定義的數字，因為用語由伺服器解析")}">
 <defs>
  <marker id="nA" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#2453d4"/></marker>
  <marker id="nB" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#c2410c"/></marker>
 </defs>
 <text x="20" y="28" class="l ctx">{t(
        "Same question, same role: the server decides what “sales” means and explains every number it returns.",
        "同一個問題、同一個角色：由伺服器決定「業績」的意思，並說明回傳的每個數字怎麼算。")}</text>

 <!-- askers: both regional managers -->
 {person(48, 96, "a")}<text x="78" y="92" class="l who">{t("Staff A", "同仁 A")}</text><text x="78" y="110" class="l s">{role}</text>
 <rect x="20" y="124" width="200" height="40" rx="18" class="bub a"/><text x="120" y="149">{q}</text>
 {person(48, 336, "b")}<text x="78" y="332" class="l who">{t("Staff B", "同仁 B")}</text><text x="78" y="350" class="l s">{role}</text>
 <rect x="20" y="364" width="200" height="40" rx="18" class="bub b"/><text x="120" y="389">{q}</text>
 <text x="120" y="252" class="s">{t("same role, same question", "同角色、同一個問題")}</text>
 <path d="M120,176 V232 M120,264 V300" class="ln dashed"/>

 <!-- agent -->
 <rect x="272" y="196" width="170" height="96" rx="10" class="agent"/>
 <text x="357" y="226">{t("AI agent", "AI agent")}</text>
 <text x="357" y="250" class="s">{t("always calls", "一律呼叫")}</text>
 <text x="357" y="270" class="s">get_business_metric</text>
 {mark(442, 196, "②")}
 <path d="M220,144 C250,144 248,220 270,222" class="ln a" marker-end="url(#nA)"/>
 <path d="M220,384 C250,384 248,272 270,268" class="ln b" marker-end="url(#nB)"/>

 <!-- server: one tool, the role, the role default, the registry, and the fallback -->
 <rect x="490" y="52" width="334" height="378" rx="12" class="zone"/>
 <text x="657" y="78" class="zt">{t("Sales MCP + metric semantics layer", "銷售部門 MCP ＋ 指標語意層")}</text>
 <rect x="510" y="94" width="294" height="44" rx="8" class="resolver"/><text x="657" y="121">get_business_metric</text>
 <path d="M442,232 C476,232 476,112 508,112" class="ln a" marker-end="url(#nA)"/>
 <path d="M442,258 C480,258 480,124 508,124" class="ln b" marker-end="url(#nB)"/>
 <text x="452" y="170" class="tag a">A</text><text x="492" y="232" class="tag b">B</text>
 <rect x="510" y="150" width="294" height="40" rx="8" class="tool n"/>
 <text x="657" y="175" class="s">{t("role from the signed JWT: regional manager", "依已簽章 JWT 的角色：區域經理")}</text>
 <rect x="510" y="202" width="294" height="60" rx="8" class="tool n"/>
 <text x="657" y="226">{t("Role default for “sales”", "角色預設定義：「業績」")}</text>
 <text x="657" y="248" class="s">{t("median of daily totals · last 7 full days · north", "日營收中位數 · 最近 7 個完整日 · 北區")}</text>
 {mark(806, 202, "①")}
 <rect x="510" y="274" width="294" height="60" rx="8" class="tool n"/>
 <text x="657" y="298">{t("Metric registry → meta.definition", "指標定義表 → meta.definition")}</text>
 <text x="657" y="320" class="s">{t("statistic · period · formula", "統計量 · 期間 · 計算公式")}</text>
 {mark(806, 274, "③")}
 <rect x="510" y="346" width="294" height="70" rx="8" class="fallback"/>
 <text x="657" y="368" class="s">{t("Can't decide (e.g. a 2-store manager)", "伺服器無法決定時（例如兼任 2 家門市）")}</text>
 <text x="657" y="390" class="s">{t("→ NEEDS_CLARIFICATION with the options;", "→ 回傳 NEEDS_CLARIFICATION 與選項，")}</text>
 <text x="657" y="408" class="s">{t("the agent asks back instead of guessing", "agent 改為反問，不再猜測")}</text>
 <rect x="597" y="440" width="120" height="30" rx="8" class="db"/><text x="657" y="460" class="s">{t("Sales DB", "銷售 DB")}</text>
 <path d="M657,430 V438" class="ln"/>

 <!-- the same answer for both, with its definition -->
 <path d="M804,116 C830,116 830,200 854,200" class="ln a" marker-end="url(#nA)"/>
 <path d="M804,116 C838,116 838,312 854,312" class="ln b" marker-end="url(#nB)"/>
 <text x="985" y="160" class="s">{t("answer to A", "回覆同仁 A")}</text>
 <rect x="856" y="168" width="258" height="64" rx="18" class="bub a"/>
 <text x="985" y="196" class="ans">{ans1}</text><text x="985" y="218" class="s">{ans2}</text>
 <text x="985" y="272" class="s">{t("answer to B", "回覆同仁 B")}</text>
 <rect x="856" y="280" width="258" height="64" rx="18" class="bub b"/>
 <text x="985" y="308" class="ans">{ans1}</text><text x="985" y="330" class="s">{ans2}</text>
 <rect x="856" y="360" width="258" height="96" rx="8" class="okbox"/>
 <text x="872" y="386" class="l okt">{t("Same role, same question:", "同角色、同問題：")}</text>
 <text x="872" y="409" class="l s">{t("the same number, and it says", "得到同一個數字，")}</text>
 <text x="872" y="429" class="l s">{t("how it was computed.", "而且說明了它怎麼算。")}</text>
 <text x="872" y="447" class="l s">{t("Tested by H9 and H10 (Section 3).", "由 H9、H10 驗證（第 3 節）。")}</text>

 <!-- each gap of Figure 1, answered -->
 {card(20, "①", t("Ambiguous term → role default", "模糊用語 → 角色預設定義"),
            t("“Sales” is resolved per role on the server", "「業績」由伺服器依角色解析"),
            t("(server/metric_profiles.yaml)", "（server/metric_profiles.yaml）"))}
 {card(385, "②", t("The agent no longer picks a tool", "Agent 不再自行挑工具"),
            t("It always calls get_business_metric;", "一律呼叫 get_business_metric；"),
            t("when the server cannot decide, it asks back.", "伺服器無法決定時改為反問。"))}
 {card(750, "③", t("Every number carries its definition", "每個數字都附上定義"),
            t("meta.definition: statistic, period, formula", "meta.definition：統計量、期間、公式"),
            t("(server/metrics.yaml)", "（server/metrics.yaml）"))}
 <text x="1100" y="590" class="s" style="text-anchor:end">{t("Example values from the 2026-12-17 experiment run.", "範例數值取自 2026-12-17 的實驗。")}</text>
</svg>"""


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
