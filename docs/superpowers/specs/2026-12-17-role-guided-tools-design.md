# Role-guided tool choice across department MCP servers: design

Date: 2026-12-17 · Supersedes the server-decides part of `2026-12-17-metric-semantics-design.md` (B: `get_business_metric`). Figures: `report/figures_v2.py` (motivation, method, architecture), agreed with the user.

## 1. Motivation (Figure 1, five people)

Each department has its own database, API and MCP server, and staff ask one AI agent. Different people asking 「業績如何？」 **should** get different answers, each fitting their role, from different databases or from the same database with a different statistic, period or scope. The real problem is that the differences were arbitrary and unexplained:

1. 「業績」 means different things per role (different DBs, statistics, periods).
2. The agent cannot tell who is asking, so it picks any tool of any department MCP. Two regional managers got a mean and a median. A two-store manager got N1 only instead of being asked which store.
3. The answer explains nothing: no tool, no source, no meaning of the number.

## 2. Decisions (from the user)

| Topic | Decision |
| --- | --- |
| `get_business_metric` / server-side resolver | Remove. The agent keeps the freedom to choose tools |
| Where role guidance lives | Each server rewrites tool descriptions in `tools/list` for the caller's role |
| Cross-database answers | Required (the accountant needs sales + finance) |
| Servers | One MCP server per department |
| Report | Major rewrite. Role-guided tool choice is the main topic; RBAC becomes a prerequisite |
| Fifth example | A manager of two stores (ask back), not the employee |

## 3. Design

**Departments.** One image, three containers selected by `DEPARTMENT`. Each has its own SELECT-only DB account:

| Department MCP | Tools | DB account can read |
| --- | --- | --- |
| Operations (ops) | `get_stock_level`, `list_low_stock`, `get_inventory_turnover` | inventory, sales |
| Sales | `get_daily_sales_total`, `get_sales_statistics`, `get_top_items`, `list_recent_transactions` | sales, inventory (item names) |
| Finance (fin) | `get_gross_margin`, `get_item_profitability`, `get_store_opex` | cost, sales, inventory (item names) |

- RBAC per tool is unchanged (`policy.yaml`: required sources ⊆ role's sources).
- The cross-database tools live with the department that owns the question: turnover in Operations, margin and profitability in Finance.

**A. Role guidance (gap ①, ②).**
- `server/role_guidance.yaml` maps tool → role → guidance text (zh, with en for the report).
- `tools/list` returns each tool's description plus 「給〈角色〉：…」. For example, for a regional manager, `get_sales_statistics` says that 「業績」 usually means the median of daily totals per store over the last 7 full days, and to ask if the user means otherwise.
- A role with no guidance for a tool sees the plain description.
- The agent still chooses. An explicit request ("last week's average") overrides the guidance.

**B. Ask back (gap ②).**
- Guidance tells managers of several stores to confirm the store first.
- Server backstop: a tool called with neither `store_id` nor `region` by a principal with more than one store returns `NEEDS_CLARIFICATION` with `options` (the stores), instead of `INVALID_ARG`.

**C. Every answer explains itself (gap ③).**
- `meta.source` = {department, mcp, databases, tables}, from `server/departments.yaml`.
- `meta.definitions` extends to margin metrics (`gross_margin`, `gross_margin_rate`, `cogs`).
- Agent rule: every answer states the tool (MCP + tool), the source (database, scope, period) and the meaning (statistic).

**Baseline.**
- `GUIDANCE=off` gives plain descriptions, no `meta.source` and no `meta.definitions`.
- It runs as three more containers, and the agent uses the previous prompt.

## 4. Experiment

Personas:

| Persona | Expected answer |
| --- | --- |
| `rm_north` | median of daily totals, north, last 7 full days |
| `mgr_s3` | S3 total so far today |
| `acct_hq` | month-to-date revenue **and** gross-margin rate (two numbers, sales + finance) |
| `mgr_n1n2` | asks which store |

Design (user decision: only the five cases of the figures): A and B (both `rm_north`), `mgr_s3`, `acct_hq`, `mgr_n1n2`; one question 「業績如何？」; 5 runs × 2 conditions = 50 conversations. No override probes; the freedom to override guidance is a stated limitation.

Measures (Wilson 95% CI):
- **Role fit:** matches the persona's expectation (±1 TWD; margin rate ±0.1 pp).
- **Consistency:** one answer per persona × phrasing.
- **Explanation:** the answer names the tool or MCP, the source, and the statistic. All three are required.
- **Ask back:** for `mgr_n1n2`.

## 5. Report structure (rewrite)

- **Main research questions:**
  - RQ1 role fit and consistency
  - RQ2 ask back
  - RQ3 explanation
- **Prerequisites (former H1–H8, renamed P1–P8):** authentication, RBAC, row scope, column masking, read-only, concurrency, audit, safe AI behaviour.
- **Figures:**
  1. motivation (five people)
  2. method (same five)
  3. architecture (department servers)
  4. before/after

## 6. Out of scope

- A department identity dimension (roles stay the 4 existing ones).
- Writing data.
- Guidance generated by a model. Guidance is a reviewed YAML file.
