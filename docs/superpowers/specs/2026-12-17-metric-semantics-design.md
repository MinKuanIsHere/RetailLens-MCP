# Metric semantics layer (A + B + C): design

Date: 2026-12-17 · Status: agreed with the user in conversation; role defaults in §3 are proposals to confirm in plan review.

## 1. Motivation

Two staff ask the same AI agent "業績如何？". The agent picks different tools/fields of the same MCP. One answer is a mean, one is a median; both are correct, both are bare numbers, and the difference is found only afterwards. Three gaps (numbered as in Figure 1, `motivation_svg()` in `report/render.py`):

1. The question is ambiguous ("業績" = which metric, statistic, period?).
2. The agent can't tell the asker's needs, so it picks a tool on its own.
3. The MCP returns only the bare number, without statistic, period or formula.

## 2. Decisions (from the user)

| Topic | Decision |
| --- | --- |
| Scope | A + B + C |
| "Department" | Reuse the existing 4 roles (no new identity dimension) |
| Unclear request | Server returns NEEDS_CLARIFICATION; the agent asks the user |
| Figures | Fig. 1 motivation (problem only, done); architecture figure gains the semantic layer; a separate before/after results figure from experiment C |

## 3. Design

**A. Metric definitions in metadata.**
- `server/metrics.yaml` is a registry: metric id → statistic (`sum` | `mean` | `median` | `count` | `max` | `min`), unit, label and formula in en and zh.
- Every tool that answers a sales-performance question attaches `meta.definitions`, which maps each numeric output field to its registry entry.
- `get_sales_statistics` returns `median_daily_sales` next to `avg_daily_sales`. Days without sales count as 0 in both.
- The agent prompt gains a rule: state the statistic and period of every number that has a definition.

**B. Role default definitions, resolved on the server.**
- `server/metric_profiles.yaml` maps business terms (aliases such as 業績, 營業額, sales, performance) to a per-role default.
- New tool: `get_business_metric(term, store_id?, region?, start_date?, end_date?)`. The server chooses the metric, period and scope, so the agent no longer picks tools for vague terms.
- Proposed defaults (to confirm):
  - store_manager → `sales_total` for `today` (partial day)
  - regional_manager → `median_daily_sales` over `last_7_full_days`
  - accountant → `sales_total` for `month_to_date`
- Default scope:
  - exactly one authorized store → that store
  - regional_manager → their region
  - accountant → all stores
  - a manager of several stores → NEEDS_CLARIFICATION, listing the stores as options
- An unknown term also returns NEEDS_CLARIFICATION, listing the known terms.
- The tool requires the `sales` source, so it is available to store managers, regional managers and accountants. RBAC still applies to explicit `store_id`/`region`.

**C. Before/after experiment.**
- **Baseline** is a second MCP instance with `SEMANTIC_LAYER=off` (no `meta.definitions`, no `get_business_metric`) and the current agent prompt. It keeps both the avg and median fields: the "two fields" situation of the motivation.
- **Semantic** is the default instance plus the new prompt rule.
- Design: 4 personas (mgr_s3, mgr_n1n2, rm_north, acct_hq) × 3 phrasings (業績如何？ / 最近業績怎麼樣？ / How are sales doing?) × N runs (default 5) × 2 conditions. live_writer is paused so expected values are fixed.
- Expected values come from independent SQL.
- Measures, each with a Wilson 95% CI:
  - **Definition annotation:** the answer names a statistic and a period.
  - **Consistency:** all runs in a persona × phrasing group give the same number.
  - **Conformance:** the answer matches the role's default value (±1 TWD), or asks for clarification when that is expected.
- Report: new RQ5 with H9 (annotation) and H10 (consistency + conformance) for the semantic condition; the baseline is reported descriptively. If the baseline does not reproduce the inconsistency, the report says so.

## 4. Out of scope

- Definitions for non-sales tools (margin, turnover, opex).
- A new department dimension in identity.
- Any metric beyond sales performance.
