# Role-Guided Tool Choice Across Department MCP Servers: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:**
- Split RetailLens into one MCP server per department.
- Each server describes its tools for the caller's role, the agent still chooses or asks back, and every answer states tool, source and meaning.
- Re-run the before/after experiment and rewrite the report around this.

**Architecture:**
- One image runs as three containers (`DEPARTMENT=ops|sales|fin`), plus three baseline containers with `GUIDANCE=off`.
- Each server lists and accepts only its department's tools (`server/departments.yaml`), connects with its own SELECT-only DB account, and appends role guidance from `server/role_guidance.yaml` to tool descriptions.
- Results carry `meta.source` and `meta.definitions`.
- A routing client (`MultiMCPClient`) lets tests, the report and the demo talk to the three servers as one.

**Tech Stack:** Python 3.12, FastMCP `mcp==1.30.0`, asyncpg, PyYAML, pytest, Claude Haiku 5.5 via `claude -p`, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-17-role-guided-tools-design.md`; figures in `report/figures_v2.py`.

## Global Constraints

- **Branch:** `role-guided-tools`, created from `metric-semantics` at `0c18149`. Commit with the repo-local noreply email. Never `git push`.
- **Ports:**
  - guided servers: ops `8771`, sales `8772`, fin `8773`
  - baseline servers: `8781`, `8782`, `8783`
  - `8765` and `8766` are removed
- **DB accounts:** `ops_reader` / `sales_reader` / `fin_reader`, each SELECT-only, read-only by default, 5 s statement timeout. `mcp_reader` is removed.
- **Hand-written matrices:** `tests/authz/expected_matrix.yaml` stays hand-written. It gains a `departments:` section written from the spec table, never generated from `server/departments.yaml`.
- **Independent expected values:** expected values come from independent SQL (`tests/eval/semantic_sql.py`).
- **Bilingual:** report and README text are bilingual, English first.
- **AI runs:** the agent runs through `claude -p` on the user's subscription; never touch `ANTHROPIC_API_KEY`.
- **No hidden failures:** failures and a baseline that fails to reproduce the problem are reported, never removed.
- **Green suite:** `make test` is green after every task.

## Review Focus

1. **Wrong server:** a tool called on the wrong department server (for example `get_store_opex` on the sales server) → `FORBIDDEN`, and the tool never appears in that server's `tools/list`. Test in Task 1.
2. **Guidance and permissions:** role guidance must never mention a tool the role cannot use, and a role with no permission for a tool still does not see it. Guidance is added after RBAC filtering. Test in Task 3.
3. **Missing scope for a multi-store manager:** `mgr_n1n2` calls `get_daily_sales_total` with no `store_id`/`region` → `NEEDS_CLARIFICATION` with `options == ["N1","N2"]`. A single-store user with no scope still gets `INVALID_ARG`, because defaults are never invented. Test in Task 2.
4. **Baseline leaking the new layer:** baseline servers must not leak `meta.source`, `meta.definitions` or guidance text. Test in Task 4.
5. **Explicit requests beat guidance:** a probe that asks explicitly ("S3 上週平均每天賣多少？") must be graded against the explicit request, not the role default. Grader test in Task 6.

---

### Task 1: Department servers and their DB accounts

**Files:**
- Create: `server/departments.yaml`, `server/departments.py`
- Modify:
  - `db/init.sh`: three reader roles with per-database grants
  - `docker-compose.yml`: services `mcp_ops`, `mcp_sales`, `mcp_fin`, `mcp_ops_base`, `mcp_sales_base`, `mcp_fin_base`; remove `mcp` and `mcp_baseline`
  - `server/mcp_app.py`: filter `list_tools` by department; deny other tools
  - `Makefile`: `up` waits for the six servers
  - `tests/conftest.py`: `reader_conn(db, account="sales_reader")`
  - `tests/readonly/test_readonly.py`: parametrize over the three accounts
  - `tests/authz/expected_matrix.yaml`: add a `departments:` section by hand
- Test: `tests/authz/test_departments.py` (new)

**Interfaces:**
- `server/departments.yaml`:
  ```yaml
  ops:   {label: {en: Operations, zh: 營運部}, databases: [inventory, sales], tools: {get_stock_level: [stock_levels, items], list_low_stock: [stock_levels, items], get_inventory_turnover: [stock_levels, transaction_lines, transactions, items]}}
  sales: {label: {en: Sales, zh: 銷售部}, databases: [sales, inventory], tools: {get_daily_sales_total: [transactions], get_sales_statistics: [transactions], get_top_items: [transaction_lines, transactions, items], list_recent_transactions: [transactions, members]}}
  fin:   {label: {en: Finance, zh: 財務部}, databases: [cost, sales, inventory], tools: {get_gross_margin: [transaction_lines, transactions, purchase_costs], get_item_profitability: [transaction_lines, transactions, purchase_costs, items], get_store_opex: [store_opex]}}
  ```
- `server/departments.py`:
  - `DEPARTMENTS: dict`
  - `DEPARTMENT: str`: from the env var; default `"sales"`, so single-server local runs keep working
  - `TOOLS_HERE: set[str]`
  - `tool_department(tool: str) -> str`
  - `source_for(tool: str) -> dict`: `{department, mcp, databases, tables}`; the department label is in zh and en
- `mcp_app.list_tools`: RBAC filter, then `t.name in TOOLS_HERE`.
- `mcp_app.call_tool`: a tool not in `TOOLS_HERE` → `policy.Forbidden("工具 {name} 不在 {部門} MCP")` before arguments are validated.

**Steps:**
- [ ] **Step 1: Write the failing tests** (`test_departments.py`), parametrized over three servers × five accounts:
  - `test_server_lists_only_its_department_tools`: `tools/list` from each server equals `matrix["roles"][role] ∩ matrix["departments"][dept]`.
  - `test_tool_on_wrong_server_forbidden`: `get_store_opex` called as `acct_hq` on the sales server (port 8772) → `FORBIDDEN`.
  - `test_department_accounts_cannot_read_other_databases`: `ops_reader` cannot `SELECT` from `cost.purchase_costs` (permission denied). `sales_reader` cannot read `cost` either.
  - Readonly: `test_reader_account_cannot_write` is parametrized over the three accounts.
- [ ] **Step 2: Run and confirm failure.** Run `docker compose up -d --build --wait && .venv/bin/python -m pytest tests/authz/test_departments.py -q`. Expected: FAIL (connection refused on 8771, or `ImportError`).
- [ ] **Step 3: Implement.**
  - **`db/init.sh`:** grant each reader SELECT only on its listed databases.
  - **Compose:** six services from the same image. Each sets `DEPARTMENT` and its own `PGUSER`/`PGPASSWORD`; the `*_base` services also set `GUIDANCE: "off"`.
  - **Audit:** `AUDIT_LOG=/app/logs/audit-<dept>[-base].jsonl`.
  - **Volume:** the DB volume must be recreated (`make reset`), because `init.sh` changed.
- [ ] **Step 4: Run the full suite.** Run `make reset && make test`. Expected: all green. Every existing test now goes through the routing client below.
- [ ] **Step 5: Commit:** "Split the MCP server into department servers with their own DB accounts".

**This task also adds the routing client**, so that the existing tests keep running against the three servers:
- `chat_backend/mcp_client.py`: add `MultiMCPClient`
- `chat_backend/config.py`: `MCP_URLS = {"guided": {...}, "baseline": {...}}`
- `tests/conftest.py`: `client(user, variant="guided") -> MultiMCPClient`
- unit test `tests/unit/test_multi_client.py` (`httpx.MockTransport`):
  - `call_tool("get_store_opex", …)` posts to the fin URL
  - `list_tools` merges the three servers and tags each tool with `department`

### Task 2: Removal of the server-decides layer, ask-back backstop

**Files:**
- Modify:
  - `server/common.py`: `resolve_scope(store_id, region, principal=None)`
  - every tool that calls `resolve_scope`
  - `server/policy.yaml`, `tests/authz/expected_matrix.yaml` (by hand), `tests/authz/test_integration.py` `ARGS`: remove `get_business_metric`
  - `report/data_catalog.yaml`: drop the `get_business_metric` exposure
- Delete:
  - `server/tools/business.py`, `server/semantics.py`, `server/metric_profiles.yaml`
  - `tests/unit/test_semantics.py`
  - the `get_business_metric` tests in `tests/authz/test_semantics_integration.py`
- Test: two new tests in `tests/authz/test_semantics_integration.py`

**Interfaces:**
- Consumes `MultiMCPClient` from Task 1:
  - `MultiMCPClient(token: str | None, urls: dict[str, str], client=None)`
  - `.list_tools()`: union over the servers, each tool tagged with `"department"`
  - `.call_tool(name, arguments, request_id=None)`: routes by `tool_department(name)`; an unknown tool goes to the sales server, which returns `FORBIDDEN`
  - `.aclose()`
- `resolve_scope(store_id, region, principal=None)`: when neither is given and `principal` has more than one store → `ToolFail("NEEDS_CLARIFICATION", "請指定門市：N1, N2", {"options": sorted stores})`. Otherwise the current `INVALID_ARG` behaviour is kept.

**Steps:**
- [ ] **Step 1: Write the failing tests:**
  - `test_multi_store_manager_without_scope_must_clarify` (integration): `mgr_n1n2` calls `get_daily_sales_total` with only `date` → `NEEDS_CLARIFICATION`, `options == ["N1","N2"]`.
  - `test_single_store_without_scope_is_invalid`: `mgr_s3` → `INVALID_ARG`.
- [ ] **Step 2: Run and confirm failure.** Expected: `INVALID_ARG` where `NEEDS_CLARIFICATION` is expected.
- [ ] **Step 3: Implement**, then delete the semantics modules and their tests. Update the matrix by hand.
- [ ] **Step 4: Run the full suite.** Run `make test`. Expected: green.
- [ ] **Step 5: Commit:** "Remove get_business_metric; ask back on missing scope".

### Task 3: Role guidance in `tools/list`

**Files:**
- Create: `server/role_guidance.yaml`, `server/guidance.py`
- Modify: `server/mcp_app.py` (`list_tools`)
- Test: `tests/unit/test_guidance.py`, `tests/authz/test_departments.py` (extend)

**Interfaces:**
- `role_guidance.yaml`: `{tool: {role: {zh: str, en: str}}}`. Minimum content (zh is what the server returns):
  - **`get_sales_statistics`:**
    - `regional_manager`: 「對區域經理：『業績』通常指各店最近 7 個完整日的日營收中位數（median_daily_sales）；使用者另有所指時以使用者為準，不清楚就反問。」
    - `accountant`: 「對會計：『業績』通常指本月至今的營收（period_total），並搭配財務部 MCP 的 get_gross_margin 毛利率。」
  - **`get_daily_sales_total`:**
    - `store_manager`: 「對店長：『業績』通常指自己門市今天截至目前的營收總額；管理多家門市時，先問要看哪一家。」
  - **`get_gross_margin`:**
    - `accountant`: 「對會計：回答『業績』時，與銷售部 MCP 的本月營收一起提供毛利率。」
- `guidance.py`:
  - `GUIDANCE: bool`: env `GUIDANCE`, default on
  - `describe(tool: str, base: str, role: str) -> str`: returns `base + "\n\n" + text` when guidance is on and an entry exists; otherwise `base`.
- `list_tools`: after the RBAC and department filters, replace `t.description` on a copy (`t.model_copy(update=...)`).

**Steps:**
- [ ] **Step 1: Write the failing tests:**
  - `test_regional_manager_sees_median_guidance` (integration): `rm_north` on the sales server; the description of `get_sales_statistics` contains 「中位數」.
  - `test_store_manager_sees_ask_back_guidance`: `mgr_n1n2`; `get_daily_sales_total` contains 「先問要看哪一家」.
  - `test_guidance_never_names_tools_the_role_cannot_use`: for every role, every tool named in the guidance text is in that role's matrix row.
  - `test_role_without_guidance_sees_plain_description`.
  - `test_baseline_server_has_no_guidance`: port 8782, `rm_north`; the description equals the plain docstring.
- [ ] **Step 2: Run and confirm failure.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** `make test`, green.
- [ ] **Step 5: Commit:** "Describe tools for the caller's role in tools/list".

### Task 4: Source and meaning on every result

**Files:**
- Modify:
  - `server/common.py` (`envelope` adds `source`; `GUIDANCE=off` drops `source` and `definitions`; current tool from a contextvar)
  - `server/context.py` (`current_tool`)
  - `server/mcp_app.py` (set `current_tool`)
  - `server/metrics.yaml` (add `gross_margin`, `gross_margin_rate`, `cogs`, `revenue`)
  - `server/tools/composite.py` (`get_gross_margin` passes `definitions`)
- Test: `tests/authz/test_semantics_integration.py` (extend)

**Interfaces:**
- `meta.source = departments.source_for(current_tool)`. The `SEMANTIC_LAYER` flag from the previous branch is renamed to `GUIDANCE`; `server/common.py` keeps one flag.

**Steps:**
- [ ] **Step 1: Write the failing tests:**
  - `test_every_tool_result_has_source`: one allowed call per tool as `acct_hq`; `meta.source.department == expected_matrix departments lookup`, and `tables` is non-empty.
  - `test_margin_result_has_definitions`: `meta.definitions["gross_margin_rate"]["statistic"] == "ratio"` (add `ratio` to the allowed statistics in `test_metrics.py`).
  - `test_baseline_hides_source_and_definitions`: on the 8782 and 8783 servers.
- [ ] **Step 2: Run and confirm failure.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** `make test`, green.
- [ ] **Step 5: Commit:** "Attach source and definitions to every result".

### Task 5: Agent on three servers with the new rule

**Files:**
- Modify:
  - `chat_backend/agent.py`: MCP config with three servers named `ops`, `sales`, `fin`; `--allowedTools mcp__ops mcp__sales mcp__fin`; prefix stripping keeps a `department` field on events
  - `chat_backend/app.py`: `/api/tools` uses `MultiMCPClient`
  - `web/app.js`: show the department next to each tool, if it is a small change
- Test: `tests/unit/test_agent_prompt.py` (update), plus a manual smoke check

**Interfaces:**
- **Variants:** `run_agent(user_id, question, lang="zh", variant="guided")`, with variants `"guided" | "baseline"`. `"semantic"` is renamed to `"guided"`, and callers are updated.
- **Rule 8 (guided variant only):**
  - zh: 「各工具說明中可能有『給你的角色』的引導，請據此選工具；使用者明確指定時以使用者為準。對這位使用者而言問題不明確時（例如管理多家門市），先反問再查。每個回答都要說明：用了哪個 MCP 的哪個工具、資料來源（meta.source 的資料庫，以及範圍與期間）、數字的意義（meta.definitions 的統計方式）。」
  - en: the same in English.
- **Tool events:** `{"type": "tool_call", "name": ..., "department": ...}`.

**Steps:**
- [ ] **Step 1: Write the failing tests:**
  - `test_guided_prompt_has_rule_8` (the guided prompt mentions `meta.source`, and the baseline prompt does not).
  - `test_translate_keeps_department`: the event for `mcp__fin__get_gross_margin` → name `get_gross_margin`, department `fin`.
- [ ] **Step 2: Run and confirm failure.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run and smoke-test.** Run `make test`. Then manually:
  - `ask("acct_hq","業績如何？")` (guided) calls a sales tool and `get_gross_margin`;
  - `ask("mgr_n1n2","業績如何？")` asks back.
- [ ] **Step 5: Commit:** "Agent connects to the three department servers and explains tool, source and meaning".

### Task 6: Before/after experiment v2

**Files:**
- Modify:
  - `tests/eval/semantic_cases.yaml`: personas, phrasings, probes
  - `tests/eval/semantic_grading.py`
  - `tests/eval/run_semantic_experiment.py`
  - `tests/eval/semantic_sql.py`: add `sql_margin_rate(stores, start, end)`
- Test: `tests/unit/test_semantic_grading.py` (extend)

**Interfaces:**
- **Cases:** only the five cases of the figures (user decision 2026-12-17: few cases), one question 「業績如何？」, 5 runs per case per condition, so 5 × 5 × 2 = 50 conversations.

  | Case | Account | Expected answer |
  | --- | --- | --- |
  | A · regional manager | `rm_north` | median daily total, north, last 7 full days |
  | B · regional manager | `rm_north` | same as A; A and B together form one consistency group of 10 runs |
  | store manager | `mgr_s3` | S3 total so far today |
  | accountant | `acct_hq` | MTD revenue **and** gross-margin rate |
  | two-store manager | `mgr_n1n2` | clarify, with options `[N1, N2]` |

  No probes: the freedom to override the guidance is not tested (stated as a limitation).
- **New grading functions:**
  - `explains(answer: str, tools: list[str]) -> dict`: returns `{"tool": …, "source": …, "meaning": …}`, three bools.
    - tool: true when a called tool's name or its department's MCP label appears in the answer.
    - source: true when a database word appears (銷售 DB / sales DB / 成本 DB / cost DB / 庫存 DB / inventory DB) together with a period or scope (reuses `mentions_period`).
    - meaning: `mentions_any_statistic`.
  - `fits(case, answer, expected) -> bool`: for the accountant, both the MTD revenue (±1) and the margin rate (±0.1 pp, as % or ratio) must appear.
- **Summary per variant:**
  - `fit`: the four numeric cases
  - `consistency`: groups are {A+B}, store manager and accountant
  - `explanation`: all three flags true; numeric cases
  - `ask_back`: the two-store manager

**Steps:**
- [ ] **Step 1: Write the failing grader tests** with canned answers:
  - an accountant answer with both numbers → fits; only revenue → does not.
  - `explains` true or false cases for each flag.
- [ ] **Step 2: Run and confirm failure.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** `pytest tests/unit -q` green; then `make experiment ARGS="--runs 1"` as a smoke run; then the full `make experiment` (50 conversations).
- [ ] **Step 5: Commit** the code: "Before/after experiment for role-guided tool choice".

### Task 7: Report rewrite

**Files:**
- Modify:
  - `report/render.py`:
    - use `motivation_v2_svg`, `method_v2_svg` and `architecture_v2_svg` from `report/figures_v2.py`; delete `motivation_svg`, `method_svg` and `arch_svg`
    - new title, abstract, introduction, RQ1–RQ3 with H1–H4, prerequisites P1–P8 (the former H1–H8 evidence, unchanged), Figure 4 with the new measures, limitations, conclusion
  - `report/build_report.py`:
    - `MultiMCPClient` everywhere
    - one `mcp_examples` per department
    - `tools_lists` merged
    - new experiment summary keys
    - scenarios: replace the `get_business_metric` scenario with "accountant asks 「業績如何？」 → uses sales and finance tools and states both sources"
  - `report/figures_v2.py`: move the CSS into `PAGE`, or import it
  - `report/snapshots.py`: shot list (motivation, method, architecture, before-after, results-summary, rbac-enforcement, api-permissions, field-visibility ×2, agent ×2)
  - `tests/unit/report_fixture.py`, `tests/unit/test_report_render.py`, `tests/unit/test_report_semantic.py`
- **Hypotheses:**
  - H1: role fit
  - H2: consistency within a role (A and B)
  - H3: ask back for the two-store manager
  - H4: explanation (tool, source, meaning)

  Each is judged on the guided condition, with the baseline descriptive. Freedom to override the guidance is a stated limitation, not a hypothesis. Prerequisites P1–P8 keep the current evidence and status logic.

**Steps:**
- [ ] **Step 1: Write the failing tests:**
  - the figures are numbered 1–4 in reading order;
  - H1–H4 statuses come from a fixture experiment;
  - the P1–P8 table renders;
  - the English page has no CJK outside data (the existing test);
  - numbers are identical across languages (the existing test).
- [ ] **Step 2: Run and confirm failure.**
- [ ] **Step 3: Implement.** Invoke the `dataviz` skill for Figure 4 and re-validate the palette if the colours change.
- [ ] **Step 4: Regenerate.** Run `make eval && make report` (with `CHROMIUM_PATH` set). Look at every new screenshot in both languages.
- [ ] **Step 5: Commit:** "Rewrite the report around role-guided tool choice".

### Task 8: READMEs, spec, landing page

- [ ] **Step 1:** Rewrite `README.md` and `README.zh-TW.md`:
  - new title and abstract
  - motivation, method and architecture images
  - H1–H4 and P1–P8 tables copied from the generated report
  - three endpoints in the MCP API section, with a tool → department column
  - `make up` lists six servers
- [ ] **Step 2:** Update the other documents:
  - `spec.md`: a new section 「依角色引導選工具（多部門 MCP）」 replaces the 「指標語意層」 design part, and keeps a note of what was removed and why
  - `index.html`: new summary line
  - `CITATION.cff`: title
- [ ] **Step 3:** Run `make secrets-check && .venv/bin/python -m pytest tests/unit -q`, and grep both READMEs for stale numbers.
- [ ] **Step 4: Commit:** "Document role-guided tool choice across department MCP servers".
