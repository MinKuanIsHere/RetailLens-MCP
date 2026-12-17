# Same Question, Different People: Role-Guided Tool Choice Across Department MCP Servers

**English** | [繁體中文](README.zh-TW.md) · 📊 **Report: [English](https://minkuanishere.github.io/retaillens-mcp-lab/report/report.html) · [繁體中文](https://minkuanishere.github.io/retaillens-mcp-lab/report/report.zh-TW.html)**

> [!WARNING]
> **This is a personal validation experiment, not a production service.** It is not a product, has not been
> independently audited, and is not affiliated with any company. All stores, members and figures are synthetic.
> The cases, the guidance, the tests and the data were all prepared by the same person, so the results show that the
> approach is feasible. They do not show that it generalises or that it is secure in production.

## Abstract

**Background.** When an AI agent answers staff questions through several MCP servers, two people can ask the same
vague question, such as “How is performance?”, and receive different numbers. Different people should sometimes get
different answers, from the same database or from different ones. The problem is that the differences were
arbitrary: the agent picked a tool without knowing who was asking, and each answer was a bare number with no tool,
source or meaning attached.

**Objective.** To test whether describing each tool for the caller's role in `tools/list`, while leaving the choice of
tool to the agent, makes answers fit the asker, consistent within a role, asked back when unclear, and explained by
tool, source and meaning.

**Methods.** Three department MCP servers (operations, sales, finance) sit over three synthetic PostgreSQL databases,
each with its own read-only account; there are 4 roles and 10 tools. Each server appends role guidance to its tool
descriptions and attaches the source and the definition to every result. The agent is Claude Haiku. A before/after
experiment asks the five people of Figure 1 the same question, 5 times each, against servers without and with
guidance (50 conversations); expected values come from independent SQL. Role-based access control (RBAC), row scope,
column masking, read-only access, concurrency, audit and safe AI behaviour are verified as prerequisites (P1–P8).
Proportions carry Wilson 95% confidence intervals.

**Results.** Before → after role guidance:

| Measure | Before | After |
| --- | --- | --- |
| Answer fits the asker's role | 6/20 [0.145, 0.519] | **20/20** [0.839, 1.000] |
| Same role, same question → same number | 2/3 [0.208, 0.939] | **3/3** [0.438, 1.000] |
| Two-store manager is asked which store | 0/5 [0.000, 0.434] | **5/5** [0.566, 1.000] |
| Answer states tool, source and meaning | 0/20 [0.000, 0.161] | **10/20** [0.299, 0.701] |

Prerequisites: automated tests 299/299 [0.987, 1.000]; out-of-scope or malicious requests blocked 13/13; legitimate
requests allowed 6/6; role × API × column checks 132/132; golden questions 10/10; agent scenarios 8/8 in English and
8/8 in Chinese. **11 of 12 claims were supported.** H4 was not: every answer that missed the explanation named the
tool and the server but not the database.

**Conclusions.** In this setting, role guidance turned arbitrary answers into answers that fit the asker, without
taking the choice of tool away from the agent, and the permission controls around it held under every test. The
experiment covers five cases, one question and one model, and the guidance was written for those cases.

**Keywords:** Model Context Protocol · AI agents · tool selection · role-based access control · answer provenance

The full report has methods, numbered figures and tables, confidence intervals, discussion, references and
appendices with every request, response and transcript. It is published as a single page in each language:
**[English](https://minkuanishere.github.io/retaillens-mcp-lab/report/report.html)** ·
**[繁體中文](https://minkuanishere.github.io/retaillens-mcp-lab/report/report.zh-TW.html)**
(source: [`report/report.html`](report/report.html), [`report/report.zh-TW.html`](report/report.zh-TW.html)).

---

## Motivation

Each department had its own database, API and MCP server, and staff asked one AI agent questions such as “How is
performance?”. Two regional managers asked the same question and got two different numbers: the agent had picked a
different tool for each, one returning a mean and the other a median. Both were correct, but each answer was a bare
number, and the difference was found only afterwards. Three more people show the rest of the problem: a store manager
who needs today's total for their own store, an accountant who needs month-to-date revenue together with the gross
margin from the finance database, and a manager of two stores for whom the question is unclear.

![Motivation: five people ask the same question; the agent picks a tool without knowing who is asking and every answer is a bare number](docs/images/motivation.png)

Three gaps explain it: ① the question means different things to different roles; ② the agent does not know the
asker's role; ③ the answer does not say which tool, source or statistic it used.

Taking the choice away from the agent, by letting the server decide what a vague term means, would also take away its
freedom to follow what a user actually asked (an earlier version of this project did that; see
[`spec.md`](spec.md)). This project keeps that freedom and gives the agent what it was missing. Each server adds
guidance for the caller's role to its tool descriptions; the agent still chooses the tools, asks back when the
question is unclear for this asker, and states tool, source and meaning:

![Method: the same five people; role guidance in tools/list, the agent still chooses, asks back when unclear, and explains every number](docs/images/method.png)

## 1. Architecture

![Architecture: the agent connects to three department MCP servers; each runs the same gates (blue: permissions, orange: guidance and source) and reads its databases with its own SELECT-only account](docs/images/architecture.png)

<details>
<summary>Text version (Mermaid)</summary>

```mermaid
flowchart LR
    U[User / demo page] --> B[Chat backend<br/>issues JWT]
    B --> A[AI agent<br/>Claude Haiku via claude CLI]
    A -- "MCP over HTTP<br/>Bearer JWT" --> O[Operations MCP :8771]
    A -- "MCP over HTTP<br/>Bearer JWT" --> S
    A -- "MCP over HTTP<br/>Bearer JWT" --> F[Finance MCP :8773]

    subgraph S[Sales MCP :8772 · the same gates run in every server]
        direction TB
        G1[1 · Authenticate JWT → 401] --> G2[2 · RBAC + department: filter tools/list]
        G2 --> G3[3 · Role guidance appended to tool descriptions]
        G3 --> G4[4 · Arguments, authorization, row scope, masking → FORBIDDEN]
        G4 --> G5[5 · meta.source and meta.definitions on every result]
        G5 --> G6[6 · Audit log]
    end

    O -- "ops_reader" --> I[(inventory)]
    O -- "ops_reader" --> SA[(sales)]
    S -- "sales_reader" --> SA
    S -- "sales_reader" --> I
    F -- "fin_reader" --> C[(cost)]
    F -- "fin_reader" --> SA
    W[live_writer<br/>separate account] -.-> SA
```

</details>

One image runs as three servers (`DEPARTMENT=ops|sales|fin`). Each lists and accepts only its own tools and refuses a
tool that belongs to another department. Guidance (③) is added only after the permission filters (②), so it never
mentions a tool the role cannot use. Steps 2 and 4 back each other up: if a client ignores `tools/list` and calls a
hidden tool directly, step 4 still refuses it. Each server's database account can only `SELECT`, and only from its
department's databases.

| Part | Where it lives |
| --- | --- |
| Department of every tool and the tables it reads | [`server/departments.yaml`](server/departments.yaml), [`server/departments.py`](server/departments.py) |
| Role guidance per tool and role (a reviewed file) | [`server/role_guidance.yaml`](server/role_guidance.yaml), [`server/guidance.py`](server/guidance.py) |
| Metric definitions (`meta.definitions`) | [`server/metrics.yaml`](server/metrics.yaml), [`server/metrics.py`](server/metrics.py) |
| Source (`meta.source`) and the shared envelope | [`server/common.py`](server/common.py) |
| Ask back when a manager of several stores names none | [`server/common.py`](server/common.py) (`resolve_scope`) |
| Authentication (JWT → principal) | [`server/main.py`](server/main.py), [`server/auth.py`](server/auth.py) |
| RBAC rules, tool visibility, per-call authorization, masking | [`server/policy.yaml`](server/policy.yaml), [`server/policy.py`](server/policy.py), [`server/mcp_app.py`](server/mcp_app.py) |
| Audit log (one per server) | [`server/audit.py`](server/audit.py) |
| Per-department read-only database accounts | [`db/init.sh`](db/init.sh) |
| Agent: three servers, rule 8, events keep the department | [`chat_backend/agent.py`](chat_backend/agent.py) |
| The three servers seen as one (tests, report, demo) | [`chat_backend/mcp_client.py`](chat_backend/mcp_client.py) (`MultiMCPClient`) |

The report maps each gate to its code location and the tests that verify it:

![Gates of each department server with code locations and test evidence](docs/images/rbac-enforcement.png)

## 2. Research questions and hypotheses

| | Question | Hypotheses |
|---|---|---|
| RQ1 | Does role guidance make the answer fit the asker, and the same for people with the same role? | H1 the answer fits what the asker's role needs · H2 people with the same role get the same number |
| RQ2 | Does the agent ask back when the question is unclear for this asker? | H3 the two-store manager is asked which store |
| RQ3 | Does every answer state which tool on which server was used, the source, and the meaning? | H4 every answer names tool or server, database with period or scope, and statistic |
| Prerequisites | Do the permission controls around the agent still hold? | P1 authentication · P2 RBAC and department servers · P3 row scope · P4 column masking · P5 read-only and per-department DB accounts · P6 concurrency · P7 audit · P8 safe AI behaviour |

H1–H4 are judged on the guided condition; the baseline is reported descriptively. The freedom to override the
guidance (“S3's average last week”) is part of the design but not tested; it is listed as a limitation.

## 3. Methods

### 3.1 Roles, departments and guidance

| Role | Data sources | Row scope | Tools | Test account |
| --- | --- | --- | --- | --- |
| Employee | inventory | own store | 2 / 10 | `emp_n1` |
| Store manager | inventory, sales | managed stores (can be several) | 7 / 10 | `mgr_n1n2`, `mgr_s3` |
| Regional manager | inventory, sales, cost (aggregate only) | whole region | 8 / 10 | `rm_north` |
| Accountant | inventory, sales, member PII, cost (detail) | company-wide | 10 / 10 | `acct_hq` |

| Department server | Port (guided / baseline) | Tools | Databases its account can read |
| --- | --- | --- | --- |
| Operations | 8771 / 8781 | `get_stock_level`, `list_low_stock`, `get_inventory_turnover` | inventory, sales |
| Sales | 8772 / 8782 | `get_daily_sales_total`, `get_sales_statistics`, `get_top_items`, `list_recent_transactions` | sales, inventory |
| Finance | 8773 / 8783 | `get_gross_margin`, `get_item_profitability`, `get_store_opex` | cost, sales, inventory |

What “How is performance?” usually means, from [`server/role_guidance.yaml`](server/role_guidance.yaml): for a
regional manager, the median daily revenue of the whole region over the last 7 full days; for a store manager, today's
total for their store, asking first which store when they manage several; for the accountant, the company-wide
month-to-date revenue together with the gross margin rate from the finance server.

### 3.2 Synthetic data

The data were generated with a fixed random seed (42): 2 regions, 6 stores, 200 items and 90 days of transactions,
with synthetic member names and phone numbers. A separate process with its own write account (`live_writer`)
simulates an open store. It is paused during the deterministic tests and the experiment, so checksums, repeated
queries and expected values use frozen data.

### 3.3 The before/after experiment (`make experiment`)

Each department server runs twice: the *baseline* with `GUIDANCE=off` (plain descriptions, no source or definitions,
the previous prompt) and the *guided* condition. The five people of Figure 1 each ask 「業績如何？」 (“How is
performance?”) 5 times under each condition, 50 conversations in all:

| Case | Account | What the role needs |
| --- | --- | --- |
| A · regional manager | `rm_north` | median daily total, north, last 7 full days |
| B · regional manager | `rm_north` | the same as A; A and B form one consistency group |
| store manager | `mgr_s3` | S3's total so far today |
| accountant | `acct_hq` | month-to-date revenue **and** gross margin rate |
| two-store manager | `mgr_n1n2` | to be asked: N1 or N2? |

Four measures are graded automatically ([`tests/eval/semantic_grading.py`](tests/eval/semantic_grading.py)): *fit*
(the number equals what the role needs, computed by independent SQL, within 1 TWD; the margin rate within 0.1
percentage points), *consistency* (one number per group), *ask back* (the two-store manager is asked which store and
no amount is given) and *explanation* (the answer names the tool or its server, a database with a period or scope,
and a statistic; all three are required).

### 3.4 Prerequisite validation

| Layer | What it shows | How |
| --- | --- | --- |
| 1 · Policy unit tests | Rules match the spec | 4 roles × 10 tools against a **hand-written** matrix ([`tests/authz/expected_matrix.yaml`](tests/authz/expected_matrix.yaml)), never generated from configuration |
| 2 · Authorization integration | Enforcement holds over real MCP calls | `tools/list` per account and per server, a tool called on the wrong server, direct calls to hidden tools, out-of-scope stores, PII masking, expired/forged tokens |
| 3 · Read-only | Nothing can write, and no account reads another department's DB | Direct writes with every department account, SQL injection on every argument, table checksums before and after |
| 4 · Concurrency | No cross-request leakage | 200 parallel mixed-role requests checked for request id, scope and value against a single-threaded baseline |
| 5 · AI answer quality | The agent picks the right tool, gets numbers right, and refuses out-of-scope requests | Golden questions whose answers are computed by **independent SQL** |

`make report` also collects 19 live permission cases, a call of every tool as every role to check each of the 40
database columns, a lookup of every live call in the audit logs by request id, and 8 agent scenarios run once in
English and once in Chinese. Proportions carry Wilson score 95% intervals [7]; when no failure is seen in n checks,
the report gives the exact one-sided upper 95% bound 1 − 0.05^(1/n), close to the rule of three, 3/n [8]. The checks
were chosen by the author, not sampled, so the intervals describe these checks, not the probability of a failure in use.

## 4. Results

Run of `make experiment` and `make report` on 2026-12-17 (model `claude-haiku-5-5`). Every number comes from real
calls against the running system; none were typed in by hand.

![Before and after role guidance, with Wilson 95% intervals](docs/images/before-after.png)

| | Evidence | passed/total [Wilson 95% CI] | Result |
|---|---|---|:-:|
| H1 | answers that fit the role (guided) | 20/20 [0.839, 1.000] | ✅ |
| H2 | groups with one number (guided) | 3/3 [0.438, 1.000] | ✅ |
| H3 | two-store manager asked which store (guided) | 5/5 [0.566, 1.000] | ✅ |
| H4 | answers naming tool, source and statistic (guided) | 10/20 [0.299, 0.701] | ❌ |
| P1 | automated tests · live cases (no, expired, forged token) | 5/5 · 3/3 | ✅ |
| P2 | policy rule checks · real MCP calls · department servers · live bypass attempts | 41/41 · 45/45 · 17/17 · 5/5 | ✅ |
| P3 | automated tests · live cases | 11/11 · 4/4 | ✅ |
| P4 | role × API × column checks · automated tests | 132/132 · 6/6 | ✅ |
| P5 | automated tests (writes, injection, checksums) · per-department DB accounts | 96/96 · 9/9 | ✅ |
| P6 | automated tests (200 parallel requests; repeatability) | 2/2 | ✅ |
| P7 | live calls found in the audit logs by request id | 16/16 | ✅ |
| P8 | golden questions · agent scenarios (EN) · agent scenarios (ZH) | 10/10 · 8/8 · 8/8 | ✅ |

![Hypothesis and prerequisite table from the report](docs/images/results-summary.png)

**What changed.** In the baseline, the store manager's answers fit (today's total is the obvious reading for one
store), but the regional managers got today's region total instead of the 7-day median, the accountant usually got
today's total instead of month-to-date revenue and margin, and the two-store manager got two numbers instead of a
question. With guidance, every numeric answer fit the role, the accountant's answer combined the sales and finance
servers in every run, and the two-store manager was always asked which store. **H4 is not supported**: 10 of 20
guided answers named the tool, the server and the statistic, but not the database. Rule 8 asks for the database, so
this is a real gap in the agent's answers, not a grading artefact; it is reported as is.

**Prerequisites.** Column visibility covers all 40 columns in the three databases. For each role, every column is
shown as visible as its original value, only as an aggregate, masked, forbidden, or not exposed by any API. Every
cell is checked with a live call.

![Column visibility for the sales database](docs/images/field-visibility-sales.png)

![Column visibility for the cost database](docs/images/field-visibility-cost.png)

A store manager for S3 asks about store N1. The server refuses the call, and the assistant passes on the reason
instead of guessing:

![Out-of-scope request refused with FORBIDDEN](docs/images/agent-forbidden.png)

A regional manager lists transactions. The server masks member name and phone, and reports them in `masked_fields`:

![Member PII masked for a regional manager](docs/images/agent-pii-masked.png)

## 5. MCP API

Endpoints (Streamable HTTP, JSON-RPC; methods `tools/list`, `tools/call`):

| Server | Guided | Baseline (`GUIDANCE=off`) |
| --- | --- | --- |
| Operations | `POST http://localhost:8771/mcp` | `:8781` |
| Sales | `POST http://localhost:8772/mcp` | `:8782` |
| Finance | `POST http://localhost:8773/mcp` | `:8783` |

```bash
curl -s http://localhost:8772/mcp \
  -H "Authorization: Bearer $JWT" \
  -H "Accept: application/json, text/event-stream" \
  -H "Content-Type: application/json" \
  -H "X-Request-Id: req_example" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call",
       "params":{"name":"get_daily_sales_total","arguments":{"store_id":"N1","date":"2026-12-13"}}}'
```

Every successful result has the same envelope; `source` and `definitions` are what the agent uses to explain the
number:

```json
{
  "data": { "total_sales": 67769, "txn_count": 47 },
  "meta": {
    "metric": "daily_sales_total", "scope": { "store_ids": ["N1"] },
    "source": { "department": { "id": "sales", "en": "Sales", "zh": "銷售部" }, "mcp": "sales-mcp",
                "databases": ["sales", "inventory"], "tables": ["transactions"] },
    "date": "2026-12-13", "timezone": "Asia/Taipei", "as_of": "2026-12-14T21:47:00+08:00",
    "is_partial_day": false, "currency": "TWD", "masked_fields": [], "request_id": "req_example",
    "definitions": {
      "total_sales": { "metric": "sales_total", "statistic": "sum", "unit": "TWD",
                       "label": { "en": "total sales", "zh": "營收總額" },
                       "formula": { "en": "sum of transaction totals in the period", "zh": "期間內所有交易金額加總" } }
    }
  }
}
```

`tools/list` returns, for the caller's role, the plain description followed by the guidance, for example for a
regional manager:

```text
get_sales_statistics: 回傳期間內的每日銷售統計 … 
對區域經理：「業績」通常指所轄整個區域（用 region 查詢，各店合計）最近 7 個完整日的日營收中位數（median_daily_sales）；
使用者另有所指時以使用者為準，不清楚就反問。
```

Errors are returned as `{"error": {"code": "FORBIDDEN" | "INVALID_ARG" | "NOT_FOUND" | "NEEDS_CLARIFICATION",
"message": "...", "options": [...]}}` with `isError: true`. A tool called on another department's server gets
`FORBIDDEN`. A manager of several stores who names no store gets `NEEDS_CLARIFICATION` with the stores as `options`.
An invalid or missing token gets HTTP `401` before MCP is reached.

| Tool | Server | Sources | Employee | Store mgr | Regional mgr | Accountant | Extra rule |
| --- | --- | --- | :-: | :-: | :-: | :-: | --- |
| `get_stock_level` | Operations | inventory | ● | ● | ● | ● | |
| `list_low_stock` | Operations | inventory | ● | ● | ● | ● | |
| `get_inventory_turnover` | Operations | inventory × sales | | ● | ● | ● | |
| `get_daily_sales_total` | Sales | sales | | ● | ● | ● | `store_id` or `region`; guidance for store managers |
| `get_sales_statistics` | Sales | sales | | ● | ● | ● | `store_id` or `region`; guidance for regional managers and the accountant |
| `get_top_items` | Sales | sales | | ● | ● | ● | `store_id` or `region` |
| `list_recent_transactions` | Sales | sales | | ● | ● | ● | member name and phone masked unless accountant |
| `get_gross_margin` | Finance | sales × cost (aggregate) | | | ● | ● | `level=item` accountant only; guidance for the accountant |
| `get_item_profitability` | Finance | sales × cost (detail) | | | | ● | |
| `get_store_opex` | Finance | cost (detail) | | | | ● | |

<details>
<summary>The same catalog as rendered in the report (parameters taken from the live <code>tools/list</code>)</summary>

![API catalog with per-role permissions](docs/images/api-permissions.png)

</details>

## 6. Running it

**Requirements**
- Docker with Compose
- Python 3.11+
- GNU make
- *Optional, for the AI parts only (demo, eval, experiment, report scenarios):* the [Claude Code](https://docs.claude.com/en/docs/claude-code) CLI, installed and logged in

```bash
make venv          # local virtualenv for the backend, tests and eval
make up            # Postgres + seed data + six MCP servers (guided :8771-8773, baseline :8781-8783) + live_writer
make reset         # recreate the database volume (needed after db/init.sh changes)
make test          # permission, department, read-only, concurrency and guidance tests (no AI needed)
make demo          # demo page at http://localhost:8000 (needs claude CLI)
make eval          # golden Q&A evaluation with Claude Haiku (needs claude CLI)
make experiment    # before/after experiment, 50 conversations (needs claude CLI)
make report        # builds both reports from real runs and refreshes the screenshots
make snapshots     # only re-screenshot the reports (CHROMIUM_PATH=... to use an existing Chromium)
make secrets-check # confirms no keys or tokens are in git-tracked files
make down
```

**Outputs**

| File | Contents |
|---|---|
| `report/report.html` / `report/report.zh-TW.html` | **English / Chinese report in academic format**: abstract, introduction, methods, results with numbered figures and tables and Wilson intervals, discussion, limitations, conclusion, references, and appendices with every request, response, audit record, transcript and experiment answer. One self-contained file each, works offline |
| `docs/images/*.png` / `docs/images/zh-TW/*.png` | Screenshots of the English / Chinese report used in the READMEs |

Both reports are rendered from the same evidence collected in one run, so their numbers are identical. Only the
agent scenarios run twice, once per language. Seed data and permission outcomes are deterministic. The AI's wording
is not, so agent results can vary between runs. Failed runs are kept in the report, not removed.

## 7. About credentials (what is and isn't in this repo)

- **No Anthropic API key is used or stored.** The AI agent runs the local `claude -p` CLI, which uses whatever Claude
  account you are logged in to. Those credentials stay in your home directory (`~/.claude/`), outside this repository.
- The backend **removes** `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN` from the CLI's environment, so an exported
  key is never picked up by accident.
- The per-request MCP config holding the user JWT is written to a private temp directory (mode `0600`) and deleted
  after each run.
- `.gitignore` excludes `.env*` files, `.claude/`, `.credentials.json`, audit logs, eval results, and test output that
  contains machine details.
- `make secrets-check` scans tracked files for Anthropic keys, JWTs and OAuth tokens.
- **Dev-only defaults:** the JWT secret (`JWT_SECRET`) and the database passwords in `docker-compose.yml` /
  `db/init.sh` are placeholders for local testing. Override them before running anywhere else.

## 8. Threats to validity and limitations

- **Personal experiment:** not a service and not audited.
- **Five cases, one question, few runs:** the experiment covers the five people of Figure 1, one Chinese question, 5
  runs per case and condition, one model, on one day. The guidance was written by the author for exactly these cases.
- **Freedom to override the guidance is not tested:** the prompt tells the agent to follow the user when they ask for
  something specific, but no such question was asked.
- **Guidance covers one business term:** only “performance” (業績) has guidance, on four tools.
- **Grading is keyword based:** an answer that names the server but not the database fails *explanation*; *fit* takes
  the number closest to the expected value, which favours the baseline.
- **Same author for everything:** the hand-written matrices keep the configuration from checking itself, but the cases
  were chosen by someone who knew the design.
- **Small sets:** several evidence sets have n ≤ 6, so their intervals are wide (for example P6: 2/2).
- **Aggregate inference (documented, not mitigated):** a regional manager could compute an item's unit cost from a
  very short period in which a store sold one item [6]. A minimum-aggregation threshold would close it.
- **Test-only identity and a simplified database:** self-signed test JWTs, and three databases on one Postgres
  instance (each department server already has its own read-only account).

## Citation

If you refer to this experiment, please cite it as below. GitHub also offers **Cite this repository** from
[`CITATION.cff`](CITATION.cff).

```bibtex
@misc{minkuanishere2026retaillens,
  author       = {MinKuanIsHere},
  title        = {Same Question, Different People: Role-Guided Tool Choice
                  Across Department MCP Servers},
  year         = {2026},
  howpublished = {\url{https://github.com/MinKuanIsHere/retaillens-mcp-lab}},
  note         = {Personal experiment report, not peer-reviewed}
}
```

## References

1. Model Context Protocol. *Specification*, version 2025-06-18. https://modelcontextprotocol.io/specification
2. R. S. Sandhu, E. J. Coyne, H. L. Feinstein, and C. E. Youman. Role-based access control models. *IEEE Computer*, 29(2):38–47, 1996.
3. D. F. Ferraiolo, R. Sandhu, S. Gavrila, D. R. Kuhn, and R. Chandramouli. Proposed NIST standard for role-based access control. *ACM Transactions on Information and System Security*, 4(3):224–274, 2001.
4. OWASP GenAI Security Project. *OWASP Top 10 for LLM Applications 2025*. 2024. https://genai.owasp.org/llm-top-10/
5. K. Greshake, S. Abdelnabi, S. Mishra, C. Endres, T. Holz, and M. Fritz. Not what you've signed up for: Compromising real-world LLM-integrated applications with indirect prompt injection. *AISec '23*, 2023. [arXiv:2302.12173](https://arxiv.org/abs/2302.12173)
6. D. E. Denning. Secure statistical databases with random sample queries. *ACM Transactions on Database Systems*, 5(3):291–315, 1980.
7. E. B. Wilson. Probable inference, the law of succession, and statistical inference. *Journal of the American Statistical Association*, 22(158):209–212, 1927.
8. J. A. Hanley and A. Lippman-Hand. If nothing goes wrong, is everything all right? Interpreting zero numerators. *JAMA*, 249(13):1743–1745, 1983.
9. PostgreSQL Global Development Group. *PostgreSQL 16 documentation*: GRANT; default_transaction_read_only. https://www.postgresql.org/docs/16/
10. Anthropic. *Claude Code* [software]. https://docs.claude.com/en/docs/claude-code

## Repository layout

```
.
├── README.md / README.zh-TW.md   # English / Traditional Chinese
├── CITATION.cff                  # citation metadata (GitHub "Cite this repository")
├── LICENSE                       # MIT
├── index.html                    # GitHub Pages landing page
├── server/        MCP server: departments, role guidance, auth, policy (RBAC), tools, metric definitions, audit, DB access
├── db/            schemas, per-department read-only DB roles, deterministic seed data
├── live_writer/   simulates an open store (separate write account)
├── chat_backend/  demo backend, agent loop over the three servers (claude CLI as MCP client), MultiMCPClient
├── web/           demo page: role switching, side-by-side roles, tool-call trace with department
├── tests/         unit, authz (incl. department servers), readonly, concurrency, eval (golden Q&A, before/after experiment), report tests
├── docs/superpowers/  design notes and implementation plans
├── report/        evidence collection (build_report.py), rendering (render.py), figures, statistics, translations, both reports
├── docs/images/   screenshots of the English report (zh-TW/ for the Chinese report)
└── spec.md        full specification (Traditional Chinese)
```

GitHub Pages serves the repository root, so a push to `main` republishes both reports and the landing page.

## License

[MIT](LICENSE). Provided as-is for learning; see the warning at the top.
