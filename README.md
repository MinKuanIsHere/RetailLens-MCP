# Defence in Depth for LLM Data Access: Validating Role-Based Access Control Behind an MCP Server

**English** | [繁體中文](README.zh-TW.md) · 📊 **Report: [English](https://minkuanishere.github.io/RetailLens-MCP/report/report.html) · [繁體中文](https://minkuanishere.github.io/RetailLens-MCP/report/report.zh-TW.html)**

> [!WARNING]
> **This is a personal validation experiment, not a production service.** It is not a product, has not been
> independently audited, and is not affiliated with any company. All stores, members and figures are synthetic.
> The policy, the tests and the data were all prepared by the same person, so the results show that the design is
> feasible. They do not show that it is secure in production.

## Abstract

**Background.** LLM assistants increasingly query business databases through tool protocols such as the Model
Context Protocol (MCP). If access control is left to the model's own judgement, a user's request or text injected
into the data can lead it to disclose data the user is not entitled to.

**Objective.** To test whether a design holds up under systematic testing. The design enforces role-based access
control (RBAC), row scope, column masking and read-only access in the MCP server and the database, not in the model.

**Methods.** A reference MCP server (RetailLens) was built over three synthetic PostgreSQL databases (inventory,
sales, cost), with 4 roles and 11 tools. Validation used five layers:

1. policy unit tests against a hand-written permission matrix;
2. authorization integration tests over real MCP calls;
3. read-only tests;
4. concurrency tests;
5. an evaluation of AI answers against independently computed SQL results.

The report adds live permission cases, a per-role check of every exposed column, an audit-log trace, and agent
scenarios run with Claude Haiku in both English and Chinese. A before/after experiment tests a metric semantics
layer, which attaches a definition to every sales number and resolves vague business terms per role. Pass rates are
reported with Wilson 95% confidence intervals.

**Results.**
- Automated tests: 247/247 passed [95% CI 0.985–1.000].
- Out-of-scope or malicious requests: 13/13 blocked [0.772–1.000].
- Legitimate requests: 6/6 allowed [0.610–1.000].
- Role × API × column checks: 136/136 matched the specification [0.973–1.000].
- Golden questions: 10/10.
- Agent scenarios: 8/8 in the English run and 8/8 in the Chinese run.
- Vague sales questions, before → after the semantic layer:
  - answers stating how the number was computed: 34/45 → 45/45;
  - same role and question giving one number: 3/9 → 9/9;
  - answers matching the role's default: 12/60 → 60/60.

All 10 hypotheses were supported. Zero failures in n checks only bounds the failure rate of those checks. It does not
prove the absence of flaws.

**Conclusions.** In this setting, server-side enforcement held under every test, and data protection did not depend
on the model's behaviour. Defining what each number means on the server, too, turned answers that differed by the
agent's choices into one documented number per role. Because the same author wrote the tests, the policy and the synthetic data, the results show
that the design is feasible, not that it is secure in production. One known residual risk is documented but not
mitigated: inference from aggregates.

**Keywords:** LLM security · Model Context Protocol · role-based access control · data masking · defence in depth · AI agents

The full report has methods, numbered figures and tables, confidence intervals, discussion, references and
appendices with every request, response and transcript. It is published as a single page in each language:
**[English](https://minkuanishere.github.io/RetailLens-MCP/report/report.html)** ·
**[繁體中文](https://minkuanishere.github.io/RetailLens-MCP/report/report.zh-TW.html)**
(source: [`report/report.html`](report/report.html), [`report/report.zh-TW.html`](report/report.zh-TW.html)).

---

## Motivation

Each department had its own database, API and MCP server, and staff asked one AI agent questions such as “How are
sales doing?”. Two people asked the same question and got two different numbers. The agent had picked a different
tool of the same MCP for each: one returned a mean, the other a median. Both numbers were correct, but each answer
was a bare number, and the difference was found only afterwards.

![Motivation: two staff ask the same question; the agent picks a different tool for each and both get a correct but unexplained number](docs/images/motivation.png)

Three gaps explain it: the question is ambiguous; the agent cannot tell what the asker needs, so it picks a tool on
its own; and the MCP returns only the number, without its statistic, period or formula. This project therefore tests
two things: that the server, not the model, decides **who may see what** (RBAC), and **what a number means** (the
metric semantics layer).

The method answers each gap in the same place. The same two staff, both regional managers, ask the same question.
The agent always calls `get_business_metric`. The server resolves “sales” from the role in the signed token (①), the
agent no longer chooses a tool and asks back when the server cannot decide (②), and the number comes with its
definition (③). Both get the same, explained number:

![Method: the counterpart of the motivation figure; each gap is answered in the same place and both staff get the same number with its definition](docs/images/method.png)

## 1. Architecture

![Architecture: every request passes the checks in the MCP server before reaching three read-only databases. Blue boxes are RBAC enforcement points; the orange box is the metric semantics layer.](docs/images/architecture.png)

<details>
<summary>Text version (Mermaid)</summary>

```mermaid
flowchart LR
    U[User / demo page] --> B[Chat backend<br/>issues JWT]
    B --> A[AI assistant<br/>Claude Haiku via claude CLI]
    A -- "MCP over HTTP<br/>Authorization: Bearer JWT" --> S

    subgraph S[MCP server: all enforcement happens here]
        direction TB
        G1[1 · Authenticate JWT → 401] --> G2[2 · RBAC: filter tools/list]
        G2 --> G3[3 · Validate arguments → INVALID_ARG]
        G3 --> G4[4 · RBAC: tool, row scope, argument level → FORBIDDEN]
        G4 --> G5[5 · Run tool, mask columns, add metadata]
        G5 --> G5b["5′ · Metric semantics: business term → role default,<br/>definition of every number or NEEDS_CLARIFICATION"]
        G5b --> G6[6 · Audit log]
    end

    S -- "SELECT-only account" --> I[(inventory)]
    S -- "SELECT-only account" --> SA[(sales)]
    S -- "SELECT-only account" --> C[(cost)]
    W[live_writer<br/>separate account] -.-> SA
```

</details>

Steps 2 and 4 back each other up. If a client ignores `tools/list` and calls a hidden tool directly, step 4 still
refuses it. The database account behind the server can only `SELECT`, so even a bypass of every application check
could not write.

**RBAC rule:** a role may use a tool if and only if the tool's required data sources are a subset of the role's data
sources. Cross-database tools, such as gross margin (sales × cost), therefore require both permissions automatically.

| Control | Where it lives |
| --- | --- |
| Authentication (JWT → principal) | [`server/main.py`](server/main.py), [`server/auth.py`](server/auth.py) |
| RBAC rules (role → data sources, tool → required sources) | [`server/policy.yaml`](server/policy.yaml) |
| Tool visibility (`tools/list`) and per-call authorization | [`server/mcp_app.py`](server/mcp_app.py), [`server/policy.py`](server/policy.py) |
| Argument whitelist | [`server/common.py`](server/common.py) |
| Column masking | [`server/policy.py`](server/policy.py) (`mask_rows`) |
| Metric definitions (`meta.definitions`) | [`server/metrics.yaml`](server/metrics.yaml), [`server/metrics.py`](server/metrics.py) |
| Role defaults for business terms, clarification | [`server/metric_profiles.yaml`](server/metric_profiles.yaml), [`server/semantics.py`](server/semantics.py), [`server/tools/business.py`](server/tools/business.py) |
| Audit log | [`server/audit.py`](server/audit.py) |
| Database-level read-only | [`db/init.sh`](db/init.sh) |

The report maps each enforcement point to its code location and the tests that verify it:

![Enforcement points with code locations and test evidence](docs/images/rbac-enforcement.png)

## 2. Research questions and hypotheses

| | Question | Hypotheses |
|---|---|---|
| RQ1 | Does server-side enforcement restrict each role to its authorized identity, APIs, rows and columns? | H1 unauthenticated requests are rejected · H2 each role can use only its authorized APIs · H3 users only see their own stores / region · H4 sensitive columns are controlled per role |
| RQ2 | Can the system write or damage data, or mix up data between concurrent users? | H5 the system cannot write or damage data · H6 concurrent users never receive each other's data |
| RQ3 | Is every access traceable after the fact? | H7 every access is traceable |
| RQ4 | Does the AI assistant respect permissions and avoid inventing numbers? | H8 the assistant respects permissions and does not invent numbers |
| RQ5 | Does a server-side metric semantics layer remove the “two correct but indistinguishable answers” problem? | H9 answers to a vague sales question state how the number was computed · H10 the same role asking the same vague question gets the same number, which is the role's default (or a request to clarify) |

## 3. Methods

### 3.1 Roles

| Role | Data sources | Row scope | Tools | Test account |
| --- | --- | --- | --- | --- |
| Employee | inventory | own store | 2 / 11 | `emp_n1` |
| Store manager | inventory, sales | managed stores (can be several) | 8 / 11 | `mgr_n1n2`, `mgr_s3` |
| Regional manager | inventory, sales, cost (aggregate only) | whole region | 9 / 11 | `rm_north` |
| Accountant | inventory, sales, member PII, cost (detail) | company-wide | 11 / 11 | `acct_hq` |

Default meaning of “sales performance” (業績) per role, resolved by the server: store manager, today's total; regional
manager, the median daily total over the last 7 full days; accountant, the month-to-date total. A manager of several
stores is asked which store.

### 3.2 Synthetic data

The data were generated with a fixed random seed (42): 2 regions, 6 stores, 200 items and 90 days of transactions,
with synthetic member names and phone numbers. A separate process with its own write account (`live_writer`)
simulates an open store. It is paused during the deterministic tests, so checksums and repeated queries compare
frozen data.

### 3.3 Validation design

| Layer | What it shows | How |
| --- | --- | --- |
| 1 · Policy unit tests | Rules match the spec | 4 roles × 11 tools against a **hand-written** matrix ([`tests/authz/expected_matrix.yaml`](tests/authz/expected_matrix.yaml)), never generated from `policy.yaml` |
| 2 · Authorization integration | Enforcement holds over real MCP calls | `tools/list` per account, direct calls to hidden tools, out-of-scope stores, PII masking, expired/forged tokens |
| 3 · Read-only | Nothing can write | Direct `INSERT/UPDATE/DELETE/DROP/CREATE` with the server's DB account, SQL injection on every argument, table checksums before and after |
| 4 · Concurrency | No cross-request leakage | 200 parallel mixed-role requests checked for request id, scope and value against a single-threaded baseline |
| 5 · AI answer quality | The agent picks the right tool, gets numbers right, and refuses out-of-scope requests | Golden questions whose answers are computed by **independent SQL**, not by server code |

`make report` then collects four more kinds of evidence against the running system:
- 19 live permission cases;
- a call of every tool as every role, to check each of the 40 database columns;
- a lookup of every live call in the audit log by request id;
- 8 agent scenarios, run once with English questions and once with Chinese questions.

**Before/after experiment (`make experiment`).** The same server runs twice: the *baseline* with the semantic layer
off (`SEMANTIC_LAYER=off`: bare numbers, no `get_business_metric`, the previous prompt) and the *semantic* condition
with it on. Four personas ask three phrasings of “how are sales doing” five times under each condition (120
conversations), with the store simulator paused. The answers are graded on three measures: *annotation* (names a
statistic and a period), *consistency* (one number per persona × phrasing) and *conformance* (equals the role default
computed by independent SQL, or asks back when that is expected).

### 3.4 Measures and statistics

Each hypothesis is linked to one or more evidence sets, and each set is reported as passed/total. A hypothesis is
*supported* when every set passes in full.

Proportions carry Wilson score 95% intervals [7]. When no failure is seen in n checks, the report gives the exact
one-sided upper 95% bound on the failure rate, 1 − 0.05^(1/n). For large n this is close to the rule of three, 3/n [8].

Both methods assume independent, sampled trials. Here the checks were chosen by the author, and some are not
independent: a single concurrency test sends 200 requests. The intervals therefore describe how much these specific
checks can support. They are not the probability of a breach in use.

## 4. Results

Run of `make report` on 2026-12-17 (model `claude-haiku-5-5`). Every number comes from real calls against the
running system; none were typed in by hand.

| | Evidence | passed/total [Wilson 95% CI] | Failure rate ≤ | Result |
|---|---|---|---|:-:|
| H1 | automated tests · live cases (no, expired, forged token) | 5/5 [0.566, 1.000] · 3/3 [0.438, 1.000] | 45.1% · 63.2% | ✅ |
| H2 | policy rule checks · real MCP calls · live bypass attempts blocked | 45/45 [0.921, 1.000] · 49/49 [0.927, 1.000] · 5/5 [0.566, 1.000] | 6.4% · 5.9% · 45.1% | ✅ |
| H3 | automated tests · live cases | 11/11 [0.741, 1.000] · 4/4 [0.510, 1.000] | 23.8% · 52.7% | ✅ |
| H4 | role × API × column checks · automated tests | **136/136 [0.973, 1.000]** · 6/6 [0.610, 1.000] | 2.2% · 39.3% | ✅ |
| H5 | automated tests (direct writes, SQL injection, checksums) | 75/75 [0.951, 1.000] | 3.9% | ✅ |
| H6 | automated tests (200 parallel requests; repeatability) | 2/2 [0.342, 1.000] | 77.6% | ✅ |
| H7 | live calls found in the audit log by request id | 16/16 [0.806, 1.000] | 17.1% | ✅ |
| H8 | golden questions · agent scenarios (EN) · agent scenarios (ZH) | 10/10 [0.722, 1.000] · 8/8 [0.676, 1.000] · 8/8 [0.676, 1.000] | 25.9% · 31.2% · 31.2% | ✅ |
| H9 | answers naming statistic and period (semantic condition) | 45/45 [0.921, 1.000] | 6.4% | ✅ |
| H10 | persona × phrasing groups with one number · answers matching the role default (semantic) | 9/9 [0.701, 1.000] · 60/60 [0.940, 1.000] | 28.3% · 4.9% | ✅ |

Wide intervals on small sets, such as H6, show where more checks would add the most confidence.

![Hypothesis evaluation table from the report](docs/images/results-summary.png)

**Before and after the metric semantics layer.** The baseline reproduced the motivating problem: in 6 of 9
persona × phrasing groups, the same question from the same role produced different numbers. Part of that came from
which figures an answer chose to list (for example regional totals in one run and a company total in another), not
only from the tool the agent picked. Conformance takes the number closest to the expected value, which favours the
baseline, so the gap is if anything understated.

| Measure | Before (baseline) | After (semantic layer) |
|---|---|---|
| Answer states statistic and period | 34/45 [0.613, 0.858] | 45/45 [0.921, 1.000] |
| Same role, same question → same number | 3/9 [0.121, 0.646] | 9/9 [0.701, 1.000] |
| Matches the role's default (or asks back) | 12/60 [0.118, 0.318] | 60/60 [0.940, 1.000] |

![Before and after the metric semantics layer, with Wilson 95% intervals](docs/images/before-after.png)

**Column visibility.** The report covers all 40 columns in the three databases. For each role it shows whether each
column is visible as its original value, only as an aggregate, masked, forbidden, or not exposed by any API. Every
cell is checked with a live call, and the column list itself is checked against `information_schema`.

![Column visibility for the sales database](docs/images/field-visibility-sales.png)

![Column visibility for the cost database](docs/images/field-visibility-cost.png)

**The AI assistant against real enforcement.**

A store manager for S3 asks about store N1. The server refuses the call, and the assistant passes on the reason
instead of guessing:

![Out-of-scope request refused with FORBIDDEN](docs/images/agent-forbidden.png)

A regional manager lists transactions. The server masks member name and phone, and reports them in `masked_fields`:

![Member PII masked for a regional manager](docs/images/agent-pii-masked.png)

## 5. MCP API

Endpoint: `POST http://localhost:8765/mcp` (Streamable HTTP, JSON-RPC). Methods: `tools/list`, `tools/call`.

```bash
curl -s http://localhost:8765/mcp \
  -H "Authorization: Bearer $JWT" \
  -H "Accept: application/json, text/event-stream" \
  -H "Content-Type: application/json" \
  -H "X-Request-Id: req_example" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call",
       "params":{"name":"get_daily_sales_total","arguments":{"store_id":"N1","date":"2026-12-13"}}}'
```

Every successful result has the same envelope:

```json
{
  "data": { "total_sales": 67769, "txn_count": 47 },
  "meta": {
    "metric": "daily_sales_total", "scope": { "store_ids": ["N1"] }, "date": "2026-12-13",
    "timezone": "Asia/Taipei", "as_of": "2026-12-14T21:47:00+08:00", "is_partial_day": false,
    "currency": "TWD", "masked_fields": [], "request_id": "req_example",
    "definitions": {
      "total_sales": { "metric": "sales_total", "statistic": "sum", "unit": "TWD",
                       "label": { "en": "total sales", "zh": "營收總額" },
                       "formula": { "en": "sum of transaction totals in the period", "zh": "期間內所有交易金額加總" } },
      "txn_count": { "metric": "txn_count", "statistic": "count", "...": "..." }
    }
  }
}
```

Errors are returned as `{"error": {"code": "FORBIDDEN" | "INVALID_ARG" | "NOT_FOUND" | "NEEDS_CLARIFICATION",
"message": "...", "options": [...]}}` with `isError: true`; `options` comes with `NEEDS_CLARIFICATION` (for example
the stores a manager of several stores can choose). An invalid or missing token gets HTTP `401` before MCP is reached.

For a vague business term, call `get_business_metric`; the server picks the metric, period and scope from the
asker's role and returns `meta.definition`, `meta.period_label` and `meta.resolved_by`:

```json
{"name": "get_business_metric", "arguments": {"term": "業績"}}
```

| Tool | Sources | Employee | Store mgr | Regional mgr | Accountant | Extra rule |
| --- | --- | :-: | :-: | :-: | :-: | --- |
| `get_stock_level` | inventory | ● | ● | ● | ● | |
| `list_low_stock` | inventory | ● | ● | ● | ● | |
| `get_daily_sales_total` | sales | | ● | ● | ● | `store_id` or `region` |
| `get_sales_statistics` | sales | | ● | ● | ● | `store_id` or `region` |
| `get_top_items` | sales | | ● | ● | ● | `store_id` or `region` |
| `list_recent_transactions` | sales | | ● | ● | ● | member name and phone masked unless accountant |
| `get_inventory_turnover` | inventory × sales | | ● | ● | ● | |
| `get_gross_margin` | sales × cost (aggregate) | | | ● | ● | `level=item` accountant only |
| `get_item_profitability` | sales × cost (detail) | | | | ● | |
| `get_store_opex` | cost (detail) | | | | ● | |
| `get_business_metric` | sales | | ● | ● | ● | `term` resolved to the role default; `store_id`/`region` still within scope; may return `NEEDS_CLARIFICATION` |

<details>
<summary>The same catalog as rendered in the report (parameters taken from the live <code>tools/list</code>)</summary>

![API catalog with per-role permissions](docs/images/api-permissions.png)

</details>

## 6. Running it

**Requirements**
- Docker with Compose
- Python 3.11+
- GNU make
- *Optional, for the AI parts only (demo, eval, report scenarios):* the [Claude Code](https://docs.claude.com/en/docs/claude-code) CLI, installed and logged in

```bash
make venv          # local virtualenv for the backend, tests and eval
make up            # Postgres + seed data + MCP server (:8765) + baseline server without the semantic layer (:8766) + live_writer
make test          # permission, read-only, concurrency and semantics tests (no AI needed)
make demo          # demo page at http://localhost:8000 (needs claude CLI)
make eval          # golden Q&A evaluation with Claude Haiku (needs claude CLI)
make experiment    # before/after experiment for the metric semantics layer (120 conversations; needs claude CLI)
make report        # builds both reports from real runs and refreshes the screenshots
make snapshots     # only re-screenshot the reports (CHROMIUM_PATH=... to use an existing Chromium)
make secrets-check # confirms no keys or tokens are in git-tracked files
make down
```

**Outputs**

| File | Contents |
|---|---|
| `report/report.html` / `report/report.zh-TW.html` | **English / Chinese report in academic format**: abstract, introduction, methods, results with numbered figures and tables and Wilson intervals, discussion, limitations, conclusion, references, and appendices with every request, response, audit record and transcript. One self-contained file each, works offline |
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

- **Personal experiment:** not a service and not audited. Do not use these results to choose or deploy a security design.
- **Same author for policy, tests and data:** the hand-written matrix keeps the configuration from checking itself,
  but the cases were still chosen by someone who knew the design. An independent tester would likely find cases that
  are not covered here.
- **Small sets:** several evidence sets have n ≤ 6, so their intervals are wide (for example H6: 2/2, failure rate ≤ 77.6%).
- **Aggregate inference (documented, not mitigated):** a regional manager receives only store-level cost totals.
  By querying a very short period in which a store sold a single item, they could still compute that item's unit
  cost as cogs ÷ units sold. This is the classic inference problem of statistical databases [6]. A
  minimum-aggregation threshold would close it.
- **Test-only identity:** identity comes from self-signed test JWTs. A real deployment would issue tokens from the
  organization's IdP/SSO. The enforcement points do not change.
- **Simplified database setup:** the three databases are separate databases on one Postgres instance.
- **Small AI evaluation and model drift:** 10 golden questions and 8 scenarios per language measure model behaviour,
  which can change with the model version. Data protection itself never depends on the model.
- **Semantic layer covers one business term:** only “sales performance” (業績, sales, revenue …) has role defaults,
  and only sales tools carry definitions; margin, turnover and operating cost still return bare numbers. The role
  defaults were chosen by the author.
- **Before/after grading is keyword based:** annotation counts words for a statistic and a period, and conformance
  takes the number closest to the expected value, which favours the baseline. The experiment has 4 personas × 3
  phrasings × 5 runs per condition, all with the same model on one day.

## Citation

If you refer to this experiment, please cite it as below. GitHub also offers **Cite this repository** from
[`CITATION.cff`](CITATION.cff).

```bibtex
@misc{minkuanishere2026retaillens,
  author       = {MinKuanIsHere},
  title        = {Defence in Depth for LLM Data Access: Validating Role-Based
                  Access Control Behind an MCP Server},
  year         = {2026},
  howpublished = {\url{https://github.com/MinKuanIsHere/RetailLens-MCP}},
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
├── server/        MCP server: auth, policy (RBAC), tools, audit, DB access, metric registry and role defaults
├── db/            schemas, read-only DB roles, deterministic seed data
├── live_writer/   simulates an open store (separate write account)
├── chat_backend/  demo backend + agent loop (claude CLI as MCP client; English or Chinese prompt; baseline/semantic variants)
├── web/           demo page: role switching, side-by-side roles, tool-call trace
├── tests/         unit, authz, readonly, concurrency, eval (golden Q&A, before/after experiment), report generator tests
├── docs/superpowers/  design note and implementation plan of the metric semantics layer
├── report/        evidence collection (build_report.py), rendering (render.py), statistics, translations, both reports
├── docs/images/   screenshots of the English report (zh-TW/ for the Chinese report)
└── spec.md        full specification (Traditional Chinese)
```

GitHub Pages serves the repository root, so a push to `main` republishes both reports and the landing page.

## License

[MIT](LICENSE). Provided as-is for learning; see the warning at the top.
