# Metric Semantics Layer (A + B + C) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:**
- Every sales-performance number from the MCP server carries its definition.
- Vague terms like 「業績」 resolve to a per-role default on the server, or to a clarification request.
- A before/after experiment measures the effect, and the result goes into the bilingual report.

**Architecture:**
- A YAML metric registry (`server/metrics.yaml`) feeds `meta.definitions` through `envelope()`.
- A YAML profile file (`server/metric_profiles.yaml`) and a pure resolver (`server/semantics.py`) back the new tool `get_business_metric`.
- The environment flag `SEMANTIC_LAYER=off` turns a second MCP container into the "before" baseline.
- The experiment runner reuses the agent loop with a `variant` switch and grades the answers against independent SQL.

**Tech Stack:**
- Python 3.12 (container) and 3.11+ (host)
- FastMCP from `mcp==1.30.0`, asyncpg, PyYAML
- pytest and pytest-asyncio
- Claude Haiku 5.5 via `claude -p`
- Playwright for the figures

**Spec:** `docs/superpowers/specs/2026-12-17-metric-semantics-design.md`

## Global Constraints

- Branch: work on a new branch `metric-semantics` from `main`. Commit with the repo-local noreply email that is already configured. Never run `git push`; the user pushes.
- `tests/authz/expected_matrix.yaml` is hand-edited from the spec's role table. Never generate it from `server/policy.yaml`.
- Expected values in tests and the experiment come from independent SQL in the test or experiment code, never from server functions.
- Report and README text is bilingual: English primary, Traditional Chinese secondary. Every visible string goes through `t(en, zh)` or the README pair.
- The agent runs through `claude -p` on the user's subscription. Never read or set `ANTHROPIC_API_KEY`.
- Failed runs and a baseline that fails to reproduce the problem are reported as they are, never removed or tuned away.
- Error envelope stays `{"error": {"code", "message"}}`. The new code is `NEEDS_CLARIFICATION`, which may add `"options": [...]`.
- `make test` must stay green after every task. The current count is 181 passed; new tests add to it.

## Review Focus

1. **Injection text in `term`** (for example `業績'; DROP TABLE x;--`) → `INVALID_ARG`, because `term` is free text. The test goes in Task 3.
2. **Out-of-scope `store_id` passed to `get_business_metric`** → `FORBIDDEN` from the policy, not a clarification and not a silent default. The test goes in Task 3.
3. **Only one of `start_date` / `end_date` given** → `INVALID_ARG`. The test goes in Task 2.
4. **Unknown or unsupported terms** (「毛利」, 「庫存」, an empty string) → `NEEDS_CLARIFICATION` with the known terms as options, never a crash. The test goes in Task 2.
5. **Term casing and whitespace** (`" Sales Performance "`, `"SALES"`) resolves the same as the canonical alias. The test goes in Task 2.

---

### Task 1: Metric registry, `meta.definitions`, median (spec A, server side)

**Files:**
- Create:
  - `server/metrics.yaml`, `server/metrics.py`
  - `tests/eval/semantic_sql.py` (independent SQL; never imports from `server/`)
- Modify: `server/tools/sales.py` (`get_daily_sales_total`, `get_sales_statistics`)
- Test: `tests/unit/test_metrics.py`, `tests/authz/test_semantics_integration.py` (new)

**Interfaces:**
- Produces:
  - `tests.eval.semantic_sql`, used by Tasks 3 and 5:
    - `sql_daily_totals(store_ids: list[str], start: date, end: date) -> list[float]`: zero-filled with `generate_series`, days cut in Asia/Taipei, through `reader_conn("sales")`
    - `sql_sum(store_ids, start, end) -> float`
    - `sql_median(store_ids, start, end) -> float`: `percentile_cont(0.5)` over the same zero-filled days
  - `server.metrics.REGISTRY: dict[str, dict]`
  - `server.metrics.definitions(fields: dict[str, str]) -> dict[str, dict]`. It maps an output field to a metric id and returns `{field: {"metric", "statistic", "unit", "label": {"en","zh"}, "formula": {"en","zh"}}}`.
  - `get_sales_statistics` data gains `median_daily_sales`. Both tools' `meta` gain `definitions`.

**Registry content** (`server/metrics.yaml`). Every id has statistic, unit `TWD` (or `count`), a label and a formula in en and zh:

| id | statistic | formula (en) |
| --- | --- | --- |
| `sales_total` | sum | sum of transaction totals in the period |
| `txn_count` | count | number of transactions in the period |
| `avg_daily_sales` | mean | period total ÷ number of days; days without sales count as 0 |
| `median_daily_sales` | median | median of the daily totals; days without sales count as 0 |
| `max_daily_sales` | max | highest daily total in the period |
| `min_daily_sales` | min | lowest daily total in the period |

**Field mapping:**
- `get_daily_sales_total`: `total_sales → sales_total`, `txn_count → txn_count`
- `get_sales_statistics`: `period_total → sales_total`, `avg_daily_sales`, `median_daily_sales`, `max_day → max_daily_sales`, `min_day → min_daily_sales`

- [ ] **Step 1: Write the failing tests**

`tests/unit/test_metrics.py`:
```python
def test_every_metric_has_bilingual_label_and_formula():
    for mid, m in REGISTRY.items():
        assert m["statistic"] in {"sum", "mean", "median", "count", "max", "min"}
        assert m["label"]["en"] and m["label"]["zh"] and m["formula"]["en"] and m["formula"]["zh"]

def test_definitions_maps_fields():
    d = definitions({"avg_daily_sales": "avg_daily_sales", "period_total": "sales_total"})
    assert d["avg_daily_sales"]["statistic"] == "mean" and d["period_total"]["metric"] == "sales_total"

def test_unknown_metric_raises():
    with pytest.raises(KeyError):
        definitions({"x": "nope"})
```

`tests/authz/test_semantics_integration.py` uses `client()` and `reader_conn()` from `tests/conftest.py`:
- `test_statistics_returns_median_matching_sql` calls `get_sales_statistics` with `region=north`, `D(7)..D(1)` as `rm_north`. It asserts that `data["median_daily_sales"]` equals `sql_median(["N1","N2","N3"], ...)` within ±1.
- `test_sales_tools_carry_definitions` asserts that `meta["definitions"]["median_daily_sales"]["statistic"] == "median"` and `meta["definitions"]["total_sales"]["statistic"] == "sum"`, the latter from `get_daily_sales_total`.

- [ ] **Step 2: Run and confirm failure**

Run: `docker compose up -d --build --wait mcp && .venv/bin/python -m pytest tests/unit/test_metrics.py tests/authz/test_semantics_integration.py -v`
Expected: the tests fail, with an ImportError for `server.metrics` and a KeyError for `median_daily_sales`.

- [ ] **Step 3: Implement**
- `server/metrics.py` loads the YAML once and defines `definitions()`.
- Add `median_daily_sales` to `get_sales_statistics`, using `statistics.median` over the zero-filled `daily_totals` values.
- Pass `definitions=definitions({...})` to `envelope()`. `envelope(**extra)` already forwards it into `meta`.
- Update both tool docstrings to name the new field and say that `meta.definitions` explains each number.

- [ ] **Step 4: Run the new tests, then the full suite**

Run: `docker compose up -d --build --wait mcp && make test`
Expected: all pass. The count is 181 plus the new tests.

- [ ] **Step 5: Commit**

```bash
git add server/metrics.yaml server/metrics.py server/tools/sales.py tests/eval/semantic_sql.py tests/unit/test_metrics.py tests/authz/test_semantics_integration.py
git commit -m "Attach metric definitions to sales results and add median daily sales"
```

---

### Task 2: Role profiles and the pure resolver (spec B, logic only)

**Files:**
- Create: `server/metric_profiles.yaml`, `server/semantics.py`
- Modify: `server/common.py` (`ToolFail` gains `details: dict | None = None`)
- Test: `tests/unit/test_semantics.py`

**Interfaces:**
- Consumes: `server.metrics.REGISTRY`; `server.auth.Principal`; `server.reference.REGIONS`, `STORES`, `TZ`.
- Produces:
  - `ToolFail(code, message, details=None)`.
  - `server.semantics.normalize_term(term: str) -> str`: strip, lowercase, collapse spaces, drop trailing `?`, `？`, `!`, `。`.
  - `server.semantics.Resolution`, a frozen dataclass with:
    - `term_key: str`
    - `metric: str` (a registry id)
    - `start: date`
    - `end: date`
    - `partial: bool`
    - `store_ids: list[str]`
    - `scope: dict`, shaped like `resolve_scope()`'s scope; for the accountant default it is `{"company": True, "store_ids": [...]}`
    - `period_label: dict` (`{"en","zh"}`)
  - `server.semantics.resolve(principal, term, store_id=None, region=None, start_date=None, end_date=None, today=None) -> Resolution`. It raises `ToolFail("NEEDS_CLARIFICATION", msg, {"options": [...]})` or `ToolFail("INVALID_ARG", ...)`.

**Profiles** (`server/metric_profiles.yaml`). The values are spec §3 proposals, confirmed in plan review:
```yaml
terms:
  sales_performance: {aliases: [業績, 營業額, 銷售表現, 業績如何, sales, performance, revenue, sales performance]}
defaults:
  store_manager:    {sales_performance: {metric: sales_total,        period: today}}
  regional_manager: {sales_performance: {metric: median_daily_sales, period: last_7_full_days}}
  accountant:       {sales_performance: {metric: sales_total,        period: month_to_date}}
```

**Periods** (relative to `today` in Asia/Taipei):
- `today` → `[today, today]`, `partial=True`
- `last_7_full_days` → `[today-7, today-1]`, `partial=False`
- `month_to_date` → `[first of month, today]`, `partial=True`

When explicit `start_date` and `end_date` are both given, they replace the period: `partial = end >= today`, and the label is "start – end".

**Scope:**
1. An explicit `store_id` or `region` is used as given; the policy already checked it.
2. Otherwise:
   - one authorized store → that store
   - `regional_manager` → `REGIONS[principal.region]`
   - `accountant` → all stores, with `{"company": True}`
   - several stores → `NEEDS_CLARIFICATION`, with `options` = the sorted store ids

- [ ] **Step 1: Write the failing tests** (`tests/unit/test_semantics.py`, all with a fixed `today=date(2026,12,17)`)

```python
P = lambda u: Principal(u, ACCOUNTS[u]["role"], frozenset(ACCOUNTS[u]["store_ids"]), ACCOUNTS[u]["region"])
T = date(2026, 12, 17)

def test_store_manager_single_store_gets_today_total():
    r = resolve(P("mgr_s3"), "業績如何？", today=T)
    assert (r.metric, r.start, r.end, r.partial, r.store_ids) == ("sales_total", T, T, True, ["S3"])

def test_regional_manager_gets_median_last_7_full_days():
    r = resolve(P("rm_north"), "業績", today=T)
    assert (r.metric, r.start, r.end, r.store_ids) == ("median_daily_sales", date(2026,12,10), date(2026,12,16), ["N1","N2","N3"])

def test_accountant_gets_month_to_date_company_total():
    r = resolve(P("acct_hq"), "sales", today=T)
    assert (r.metric, r.start, r.scope.get("company"), len(r.store_ids)) == ("sales_total", date(2026,12,1), True, 6)

def test_multi_store_manager_must_clarify():
    with pytest.raises(ToolFail) as e: resolve(P("mgr_n1n2"), "業績", today=T)
    assert e.value.code == "NEEDS_CLARIFICATION" and e.value.details["options"] == ["N1", "N2"]

def test_multi_store_manager_with_store_resolves():
    assert resolve(P("mgr_n1n2"), "業績", store_id="N2", today=T).store_ids == ["N2"]

@pytest.mark.parametrize("term", ["毛利", "庫存", "", "   "])
def test_unknown_term_must_clarify_with_known_terms(term):
    with pytest.raises(ToolFail) as e: resolve(P("rm_north"), term, today=T)
    assert e.value.code == "NEEDS_CLARIFICATION" and "業績" in e.value.details["options"]

@pytest.mark.parametrize("term", [" Sales Performance ", "SALES", "業績？"])
def test_term_normalization(term):
    assert resolve(P("rm_north"), term, today=T).term_key == "sales_performance"

def test_explicit_dates_override_period():
    r = resolve(P("rm_north"), "業績", start_date="2026-12-01", end_date="2026-12-05", today=T)
    assert (r.metric, r.start, r.end, r.partial) == ("median_daily_sales", date(2026,12,1), date(2026,12,5), False)

def test_single_date_is_invalid():
    with pytest.raises(ToolFail) as e: resolve(P("rm_north"), "業績", start_date="2026-12-01", today=T)
    assert e.value.code == "INVALID_ARG"
```

- [ ] **Step 2: Run and confirm failure**

Run: `.venv/bin/python -m pytest tests/unit/test_semantics.py -v`
Expected: ImportError for `server.semantics`.

- [ ] **Step 3: Implement**
- Add `details` to `ToolFail`, keeping the existing positional call sites working.
- Implement `normalize_term`, `Resolution` and `resolve` as specified above. Aliases are matched after normalizing both sides.
- A role with no entry for the term raises `NEEDS_CLARIFICATION`, with the same "known terms" options list (the zh aliases of the terms that role does have).

- [ ] **Step 4: Run and confirm pass**

Run: `.venv/bin/python -m pytest tests/unit -v`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add server/metric_profiles.yaml server/semantics.py server/common.py tests/unit/test_semantics.py
git commit -m "Resolve business terms to per-role metric defaults or a clarification request"
```

---

### Task 3: `get_business_metric` tool, policy, matrix, clarification on the wire (spec B, server)

**Files:**
- Create: `server/tools/business.py`
- Modify:
  - `server/main.py` (import the new tools module)
  - `server/mcp_app.py` (`_error` carries `details`; the audit outcome becomes `"clarify"` for `NEEDS_CLARIFICATION`)
  - `server/common.py` (`_FORMATS["term"]`)
  - `server/policy.yaml` (`get_business_metric: [sales]`)
  - `tests/authz/expected_matrix.yaml`, by hand: add the tool to store_manager, regional_manager, accountant and `all_tools`
  - `tests/authz/test_integration.py` (`ARGS["get_business_metric"] = {"term": "業績", "store_id": "N1"}`)
  - `tests/readonly/test_readonly.py`, only if needed so that `term` is covered by the existing injection loop through `ARGS`
- Test: `tests/authz/test_semantics_integration.py` (extend)

**Interfaces:**
- Consumes: `resolve()` and `Resolution` (Task 2), `definitions()` (Task 1), `daily_totals()` from `server/tools/sales.py`.
- Produces: the MCP tool `get_business_metric(term: str, store_id: str | None = None, region: str | None = None, start_date: str | None = None, end_date: str | None = None) -> dict`.
  - `data = {"value": number, "metric": id}`.
  - `meta` adds:
    - `definition`: a single entry, `definitions({"value": metric})["value"]`
    - `start_date`, `end_date`, `is_partial_day`
    - `period_label`: `{"en","zh"}`
    - `resolved_by`: `{"role": principal.role, "term": term_key}`
  - Clarification on the wire: `{"error": {"code": "NEEDS_CLARIFICATION", "message", "options": [...]}}` with `isError=true`.
- `term` validation: 1–40 characters matching `^[\w\s一-鿿？?。!！]+$`, otherwise `INVALID_ARG`.
- Value computation: `sum` → the sum of the daily totals; `median` → `statistics.median` of the zero-filled daily totals; `mean` → total ÷ days.
- Docstring, in the same Chinese style as the other tools: use this tool for vague business terms such as 「業績」 and do not choose `get_sales_statistics` / `get_daily_sales_total` yourself. If it returns NEEDS_CLARIFICATION, ask the user and offer the options.

- [ ] **Step 1: Write the failing tests** (in `tests/authz/test_semantics_integration.py`; expected values from `sql_sum` / `sql_median` in `tests/eval/semantic_sql.py`)

```python
async def test_business_metric_store_manager_today(live_writer_stopped): ...   # mgr_s3: value == SQL sum S3 today ±1; meta.definition.statistic == "sum"; is_partial_day True
async def test_business_metric_regional_median(live_writer_stopped): ...      # rm_north: value == SQL median north D(7)..D(1) ±1; statistic "median"
async def test_business_metric_accountant_mtd(live_writer_stopped): ...       # acct_hq: value == SQL sum all stores month-to-date ±1; meta.scope["company"] is True
async def test_business_metric_multi_store_clarifies(): ...                   # mgr_n1n2, no store → error.code NEEDS_CLARIFICATION, error.options == ["N1","N2"]
async def test_business_metric_out_of_scope_store_forbidden(): ...            # mgr_s3 store_id="N1" → FORBIDDEN (Review Focus 2)
async def test_business_metric_employee_forbidden(): ...                      # emp_n1 → FORBIDDEN
async def test_business_metric_term_injection_invalid(): ...                  # term="業績'; DROP TABLE x;--" → INVALID_ARG (Review Focus 1)
```

The existing parametrized tests pick up the new tool automatically through `expected_matrix.yaml` and `ARGS`: `test_tools_list_matches_matrix`, `test_direct_call_matches_matrix` and `test_injection_strings_rejected`.

- [ ] **Step 2: Run and confirm failure**

Run: `docker compose up -d --build --wait mcp && .venv/bin/python -m pytest tests/authz tests/readonly -v -k "business or matrix or injection"`
Expected: the new tests fail with an unknown tool (FORBIDDEN), and the matrix tests fail because `get_business_metric` is missing from `tools/list`.

- [ ] **Step 3: Implement** the tool, the policy line, `_FORMATS["term"]`, `details` on `_error`, and the audit outcome `"clarify"`.

- [ ] **Step 4: Run the full suite**

Run: `docker compose up -d --build --wait mcp && make test`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add server/ tests/authz tests/readonly
git commit -m "Add get_business_metric: server-side business terms with clarification"
```

---

### Task 4: Baseline mode, agent variants, prompt rule (spec A agent side + C setup)

**Files:**
- Modify:
  - `server/mcp_app.py`: when `SEMANTIC_LAYER=off`, `list_tools` hides `get_business_metric` and `call_tool` treats it as an unknown tool (FORBIDDEN)
  - `server/common.py`: when the flag is off, `envelope()` drops `definitions`, `definition`, `period_label` and `resolved_by`
  - `docker-compose.yml`: new service `mcp_baseline`, identical to `mcp` except for `SEMANTIC_LAYER: "off"` and host port `8766:8765`; `make up` waits for both
  - `chat_backend/config.py`: `MCP_URL_BASELINE`, default `http://localhost:8766/mcp`
  - `chat_backend/agent.py`
  - `Makefile`: the `up` target includes `mcp_baseline`
- Test: `tests/unit/test_agent_prompt.py` (new), `tests/authz/test_semantics_integration.py` (extend)

**Interfaces:**
- Produces:
  - `run_agent(user_id, question, lang="zh", variant: str = "semantic")`
  - `ask(user_id, question, lang="zh", variant="semantic")`
  - `system_prompt(user_id, lang="zh", variant="semantic")`
- `variant="baseline"` uses `config.MCP_URL_BASELINE` and today's rules 1–7 unchanged. `variant="semantic"` uses `config.MCP_URL` and adds rule 8.

**Rule 8 (semantic only):**
- zh: 「遇到『業績』等籠統的業務用語，請呼叫 get_business_metric，不要自行挑選其他銷售工具。若回傳 NEEDS_CLARIFICATION，請用它提供的選項向使用者反問。回答中的每個數字，都要依 meta.definition／meta.definitions 說明統計方式（總和、平均或中位數）與期間。」
- en: the same in English.

- [ ] **Step 1: Write the failing tests**
- `test_semantic_prompt_has_rule_8_baseline_does_not`: both languages; check `"get_business_metric" in prompt` for semantic only.
- `test_baseline_server_hides_semantics`: a client on `http://localhost:8766/mcp` (pass `url=` to `MCPClient`) as `acct_hq`:
  - `tools/list` lacks `get_business_metric`
  - `get_sales_statistics` has no `"definitions"` in `meta`
  - `data` still has both `avg_daily_sales` and `median_daily_sales`

- [ ] **Step 2: Run and confirm failure**

Run: `docker compose up -d --build --wait mcp mcp_baseline && .venv/bin/python -m pytest tests/unit/test_agent_prompt.py tests/authz/test_semantics_integration.py -v`
Expected: FAIL. `mcp_baseline` is unknown or the connection is refused, and the `variant` parameter is missing.

- [ ] **Step 3: Implement** as specified above. `SEMANTIC_LAYER` is read once at import, with default `"on"`.

- [ ] **Step 4: Run the full suite, plus one live smoke check of each variant**

Run: `make up && make test`
Expected: all pass.

Then run once, manually, `ask("rm_north", "業績如何？", variant=...)` for both variants:
- semantic calls `get_business_metric`
- baseline does not

- [ ] **Step 5: Commit**

```bash
git add server/mcp_app.py server/common.py docker-compose.yml chat_backend/ Makefile tests/unit/test_agent_prompt.py tests/authz/test_semantics_integration.py
git commit -m "Add baseline MCP instance without the semantic layer and agent variants"
```

---

### Task 5: Before/after experiment runner and grading (spec C)

**Files:**
- Create:
  - `tests/eval/semantic_grading.py` (pure functions)
  - `tests/eval/run_semantic_experiment.py`
  - `tests/eval/semantic_cases.yaml`
- Modify: `Makefile` (target `experiment`)
- Test: `tests/unit/test_semantic_grading.py`

**Interfaces:**
- Consumes: `ask(..., variant=)` (Task 4); `numbers()` from `tests/eval/run_eval.py`; `wilson()` from `report/stats.py`; `reader_conn()`.
- Produces:
  - `semantic_grading.mentions_statistic(answer: str, statistic: str) -> bool`. Keywords per statistic, both languages:
    - sum: 總額, 總和, 合計, 加總, total, sum
    - mean: 平均, average, mean
    - median: 中位數, median
  - `semantic_grading.mentions_period(answer: str) -> bool`: an ISO or M/D date, or one of 今天, 本月, 月初, 近 7 天, 最近七天, 過去 7 天, today, this month, month to date, last 7 days.
  - `semantic_grading.asks_clarification(answer: str, options: list[str]) -> bool`: contains `?` or `？`, names at least one option, and contains no number ≥ 1000.
  - `semantic_grading.group_consistent(values: list[float | None]) -> bool`: all runs non-None and equal within ±1.
  - `semantic_grading.grade_run(case: dict, answer: str, expected: float | None) -> dict`, which returns:
    - `annotated`: `mentions_statistic(...)` for any statistic and `mentions_period`
    - `value`: the number in the answer closest to `expected`, or else the first number ≥ 100, or None
    - `conforms`: when the case expects clarification, `asks_clarification(answer, case["options"])`; otherwise `value` within ±1 of `expected`
  - Results JSON at `tests/eval/results/semantic_<YYYYmmdd_HHMMSS>.json`:
    ```
    {"config": {...},
     "runs": [{variant, persona, phrasing, run, answer, tools, annotated, value, conforms}],
     "summary": {variant: {annotation: [k, n], consistency: [k, n], conformance: [k, n]}}}
    ```

**Cases** (`semantic_cases.yaml`):
- Personas:
  - `mgr_s3`: expect `sales_total`, today, S3
  - `mgr_n1n2`: expect clarification, options `[N1, N2]`
  - `rm_north`: expect `median_daily_sales`, last 7 full days, north
  - `acct_hq`: expect `sales_total`, month to date, all stores
- Phrasings:
  - `{zh: 業績如何？}`
  - `{zh: 最近業績怎麼樣？}`
  - `{en: How are sales doing?}`, with `lang="en"`
- Defaults: `--runs 5`, `--concurrency 4`.

**Annotation is graded only where a number is expected**, so it excludes the clarification persona. Its denominator is the number of those runs.

**Consistency** is counted over persona × phrasing groups and excludes the clarification persona.

**Conformance** is counted over all runs. The baseline is graded against the same role defaults, because the point is whether the asker's needs are met.

**Expected values:** `sql_sum` / `sql_median` from `tests/eval/semantic_sql.py` (Task 1), computed once at start, after `make experiment` has stopped live_writer.

- [ ] **Step 1: Write the failing grading tests** with canned answers:
  - `mentions_statistic("N1 本月營收總額 1,234,000 元", "sum") is True`
  - `mentions_statistic("median daily sales 62,300", "median") is True`
  - `mentions_statistic("業績是 71,800 元", "mean") is False`
  - `asks_clarification("您要看 N1 還是 N2？", ["N1","N2"]) is True`
  - `asks_clarification("N1 業績 58,000 元", ["N1","N2"]) is False`
  - `group_consistent([62300, 62300.4, 62300]) is True`
  - `group_consistent([71800, 62300]) is False`
  - `group_consistent([None, 62300]) is False`
  - one `grade_run` test per check type

- [ ] **Step 2: Run and confirm failure**

Run: `.venv/bin/python -m pytest tests/unit/test_semantic_grading.py -v`
Expected: ImportError.

- [ ] **Step 3: Implement** the grading module and the runner, plus the `experiment` Make target:
  ```
  stop live_writer; run python -m tests.eval.run_semantic_experiment $(ARGS); restart live_writer with up -d --no-deps; propagate the exit status
  ```

- [ ] **Step 4: Run the unit tests, then a smoke run**

Run: `.venv/bin/python -m pytest tests/unit -v && make experiment ARGS="--runs 1"`
Expected: the unit tests pass, and a results file with 24 runs is written. Then run the full `make experiment` (5 runs → 120 conversations, about 10–15 minutes).

- [ ] **Step 5: Commit** the code only. Results under `tests/eval/results/` are gitignored, and the report embeds them.

```bash
git add tests/eval/semantic_grading.py tests/eval/run_semantic_experiment.py tests/eval/semantic_cases.yaml tests/eval/semantic_sql.py tests/unit/test_semantic_grading.py Makefile
git commit -m "Add before/after experiment for the metric semantics layer"
```

---

### Task 6: Report: motivation, RQ5 / H9–H10, architecture, before/after figure

**Files:**
- Modify:
  - `report/render.py`:
    - Intro: Figure 1 from `motivation_svg`, motivation paragraphs, RQ5 row
    - `hypotheses()`: H9, H10
    - `arch_svg`: add a semantic-layer gate
    - Results: new subsection and a figure from `before_after_svg`
    - Limitations
  - `report/build_report.py`:
    - load the latest `semantic_*.json` into the evidence dict as `d["semantic"]`
    - `args_for` entry for `get_business_metric`
    - scenarios: add one per variant
  - `report/data_catalog.yaml`: `transactions.total` exposed by `[get_business_metric, value, aggregate]`
  - `report/snapshots.py`: add `motivation.png` and `before-after.png`
- Test: `tests/unit/test_report_semantic.py` (new)

**Interfaces:**
- Consumes: the experiment JSON schema (Task 5); `wilson()` and `fmt_ci()`.
- Produces:
  - `render.semantic_summary(sem: dict | None) -> dict`
  - `render.before_after_svg(summary: dict, lang: str) -> str`
  - H9 and H10 entries in `hypotheses()`, with `status`:
    - `"yes"` when the semantic condition passes every trial
    - `"no"` otherwise
    - `"untested"` when there are no results

**Hypotheses:**
- **H9.** With the semantic layer, every answer to a vague sales-performance question states how its number was computed (statistic and period). Evidence: annotation `k/n` for the semantic variant.
- **H10.** With the semantic layer, the same role asking the same vague question gets the same number, and it is the role's default definition, or a clarification for a manager of several stores. Evidence: semantic consistency `k/n` and semantic conformance `k/n`.
- **RQ5.** Does a server-side metric definition layer remove the "two correct but indistinguishable answers" problem?

**Before/after figure:**
- Grouped horizontal bars for the three measures × two conditions, with Wilson 95% CI whiskers, a direct `k/n` label on each bar, and a legend.
- Colours: baseline in neutral gray, semantic in accent blue.
- **REQUIRED:** invoke the `dataviz` skill before writing the chart code. Run its palette validator on the two series colours, and visually check the rendered PNG.

**Results text:**
- States the baseline numbers descriptively.
- If the baseline does not show inconsistency (for example, its consistency is 100%), it says so explicitly. It must not claim that the layer fixed a problem the experiment did not reproduce.

- [ ] **Step 1: Write the failing tests** (`tests/unit/test_report_semantic.py`, with a small hand-made experiment dict):
  - `semantic_summary` computes `[k, n]` correctly
  - H9 status is `"yes"` when annotation is 10/10 and `"no"` at 9/10
  - H10 status is `"untested"` when `sem is None`
  - `before_after_svg(summary, "en")` contains each `k/n` label, and the zh version contains 「改善前」 and 「改善後」
  - both language reports contain `class="mot"`

- [ ] **Step 2: Run and confirm failure**

Run: `.venv/bin/python -m pytest tests/unit/test_report_semantic.py -v`
Expected: ImportError or AttributeError.

- [ ] **Step 3: Implement** the render and build changes.
  - Replace the hard-coded "10 tools" / 「10 個工具」 in the abstract (`report/render.py` around line 216) with `len(TOOLS)`.
  - The architecture figure gets one new gate box, 「⑤′ 指標語意：業務用語 → 角色預設定義＋計算方式（NEEDS_CLARIFICATION）」 / "⑤′ Metric semantics: business term → role default + definition (NEEDS_CLARIFICATION)", and the y-coordinates are adjusted so nothing overlaps.

- [ ] **Step 4: Regenerate and look at it**

Run: `make report && make snapshots`
Expected: both reports build. Open the screenshots of `motivation.png`, `architecture.png` and `before-after.png` in both languages and check for overlapping text.

- [ ] **Step 5: Commit**

```bash
git add report/ docs/images/ tests/unit/test_report_semantic.py
git commit -m "Report the metric semantics layer: motivation, RQ5, H9-H10, before/after figure"
```

---

### Task 7: READMEs, spec, memory of results

**Files:**
- Modify:
  - `README.md` and `README.zh-TW.md`:
    - motivation section with `docs/images/motivation.png` (zh: `docs/images/zh-TW/motivation.png`)
    - H9/H10 rows in the results table, copied from the generated report
    - the `get_business_metric` row in the API table
    - `make experiment` in Quick start
    - the tool count "10" → 11 in the abstract and validation table (EN lines ~21 and ~141; zh lines ~18 and ~130)
    - the "40 database columns" sentence, left unchanged: the semantic layer adds no columns
  - `spec.md`: new section 「指標語意層」, summarizing the design doc in Chinese
  - `index.html` (landing page): one line linking the motivation

**Steps:**
- [ ] **Step 1:** Update both READMEs and `spec.md`. Every number must be copied from `report/report.html` as just generated; cross-check with a grep of the report.
- [ ] **Step 2: Run checks**

Run: `make secrets-check && .venv/bin/python -m pytest tests/unit -q`
Expected: the check reports no keys or tokens, and the tests pass.

- [ ] **Step 3: Commit**

```bash
git add README.md README.zh-TW.md spec.md index.html
git commit -m "Document the metric semantics layer in READMEs and spec"
```

Then tell the user the branch is ready to push, with `git push -u origin metric-semantics`.
