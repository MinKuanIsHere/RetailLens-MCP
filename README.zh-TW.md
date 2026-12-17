# LLM 資料存取的縱深防禦：MCP 伺服器後方角色權限控管之有效性驗證

[English](README.md) | **繁體中文** · 📊 **報告：[English](https://minkuanishere.github.io/RetailLens-MCP/report/report.html) · [繁體中文](https://minkuanishere.github.io/RetailLens-MCP/report/report.zh-TW.html)**

> [!WARNING]
> **本專案為個人驗證實驗，並非正式服務。** 它不是產品，未經獨立稽核，與任何公司無關；所有門市、會員與數字皆為合成資料。
> 權限規則、測試與資料皆由同一人準備，結果只能說明此設計可行，不能說明其在正式環境中安全。

## 摘要

**背景。** LLM 助理越來越常透過 Model Context Protocol（MCP）等工具協定查詢企業資料庫。若存取控管交給模型自行判斷，
使用者的要求或資料中被注入的文字，就可能讓模型揭露使用者無權取得的資料。

**目的。** 驗證一種設計在系統化測試下是否成立。這種設計把角色權限控管（RBAC）、列級範圍、欄位遮蔽與唯讀存取放在
MCP 伺服器與資料庫，而不是交給模型。

**方法。** 以三個合成的 PostgreSQL 資料庫（庫存、銷售、成本）建立參考實作 MCP 伺服器（RetailLens），共 4 種角色、
11 個工具。驗證分五層：

1. 以手寫權限表做權限規則單元測試；
2. 以真實 MCP 呼叫做授權整合測試；
3. 唯讀測試；
4. 並行測試；
5. 以獨立 SQL 計算答案的 AI 回答評測。

報告另外加入權限實測案例、逐角色逐欄位的可見性實測、稽核 log 追溯，以及以 Claude Haiku 分別用英文與中文執行的 AI 劇本。
另以改善前後實驗檢驗「指標語意層」：為每個銷售數字附上定義，並依角色解析籠統的業務用語。通過率附 Wilson 95% 信賴區間。

**結果。**
- 自動化測試：247/247 通過〔95% 信賴區間 0.985–1.000〕。
- 越權或惡意請求：13/13 被擋下〔0.772–1.000〕。
- 合法請求：6/6 放行〔0.610–1.000〕。
- 「角色 × API × 欄位」實測：136/136 符合規格〔0.973–1.000〕。
- 黃金問答：10/10。
- AI 劇本：英文執行 8/8、中文執行 8/8。
- 籠統的業績問題，加入語意層前 → 後：
  - 說明計算方式的回答：34/45 → 45/45；
  - 同角色同問題得到同一數字：3/9 → 9/9；
  - 符合角色預設定義的回答：12/60 → 60/60。

10 項假設全部成立。n 次檢查零失敗，只能為該類檢查的失敗率設定上限，不代表沒有缺陷。

**結論。** 在此實驗設定下，伺服器端的強制執行通過全部測試，資料保護不依賴模型行為。把「數字代表什麼」也交由伺服器定義之後，
原本會因 agent 的選擇而不同的答案，變成每個角色各自一個附有說明的數字。測試、權限規則與合成資料都出自同一作者，
因此結果只能說明此設計可行，不能說明其在正式環境中安全。已知的殘餘風險「由彙總值反推」已記錄，但未緩解。

**關鍵字：** LLM 安全 · Model Context Protocol · 角色權限控管 · 資料遮蔽 · 縱深防禦 · AI 代理

完整報告收錄方法、編號圖表、信賴區間、討論、參考文獻，並在附錄列出每一筆請求、回應與對話紀錄。中英文各發布為一頁：
**[English](https://minkuanishere.github.io/RetailLens-MCP/report/report.html)** ·
**[繁體中文](https://minkuanishere.github.io/RetailLens-MCP/report/report.zh-TW.html)**
（原始檔：[`report/report.html`](report/report.html)、[`report/report.zh-TW.html`](report/report.zh-TW.html)）。

---

## 動機

各部門都有自己的資料庫、API 與 MCP，同仁都透過同一個 AI agent 提問，例如「業績如何？」。兩位同仁問了同一句話，卻得到兩個
不同的數字。agent 為兩人各自挑了同一個 MCP 裡的不同工具：一個回傳平均數，一個回傳中位數。兩個數字都正確，但回答都只有
數字本體，事後查證才發現差異。

![動機：兩位同仁問同一個問題，agent 為兩人挑了不同的工具，兩人都拿到正確、卻沒有說明的數字](docs/images/zh-TW/motivation.png)

原因有三：問題本身模糊；agent 不知道提問者的需求，只能自行挑工具；MCP 只回傳數字，沒有附上統計量、期間與計算方式。
因此本專案驗證兩件事：由伺服器而非模型決定**誰能看什麼**（RBAC），以及**數字代表什麼**（指標語意層）。

方法在同一位置逐一回應三個缺口。同樣兩位同仁（皆為區域經理）問同一個問題，agent 一律呼叫 `get_business_metric`：
伺服器依已簽章 token 中的角色解析「業績」（①）；agent 不再自行挑工具，伺服器無法決定時改為反問（②）；數字附上定義（③）。
兩人得到同一個附說明的數字：

![方法：與動機圖對照，每個缺口在同一位置被解決，兩位同仁得到同一個附定義的數字](docs/images/zh-TW/method.png)

## 1. 架構

![架構：每個請求在到達三個唯讀資料庫之前，都要通過 MCP 伺服器內的各道檢查。藍框為 RBAC 執行點，橘框為指標語意層。](docs/images/zh-TW/architecture.png)

<details>
<summary>文字版（Mermaid）</summary>

```mermaid
flowchart LR
    U[使用者 / 展示頁] --> B[Chat 後端<br/>簽發 JWT]
    B --> A[AI 助理<br/>Claude Haiku，透過 claude CLI]
    A -- "MCP over HTTP<br/>Authorization: Bearer JWT" --> S

    subgraph S[MCP server：所有權限在這裡強制執行]
        direction TB
        G1[1 · 驗證 JWT → 401] --> G2[2 · RBAC：過濾 tools/list]
        G2 --> G3[3 · 參數檢查 → INVALID_ARG]
        G3 --> G4[4 · RBAC：API、列範圍、參數層級 → FORBIDDEN]
        G4 --> G5[5 · 執行查詢、遮蔽欄位、加上 metadata]
        G5 --> G5b["5′ · 指標語意：業務用語 → 角色預設定義，<br/>附上每個數字的計算方式，或 NEEDS_CLARIFICATION"]
        G5b --> G6[6 · 寫入稽核 log]
    end

    S -- "只有 SELECT 權限的帳號" --> I[(庫存)]
    S -- "只有 SELECT 權限的帳號" --> SA[(銷售)]
    S -- "只有 SELECT 權限的帳號" --> C[(成本)]
    W[live_writer<br/>獨立帳號] -.-> SA
```

</details>

步驟 2 和步驟 4 互為備援：即使 client 不看 `tools/list`、直接呼叫隱藏的工具，步驟 4 仍會拒絕。伺服器背後的資料庫帳號只能
`SELECT`，因此即使所有應用層檢查都被繞過，也無法寫入。

**RBAC 規則：** 工具需要的資料來源，必須是角色擁有之資料來源的子集合，該角色才能使用此工具。跨庫工具（例如毛利＝銷售 × 成本）
因此自動需要兩邊的權限。

| 控管 | 程式位置 |
| --- | --- |
| 身分驗證（JWT → 使用者身分） | [`server/main.py`](server/main.py)、[`server/auth.py`](server/auth.py) |
| RBAC 規則（角色 → 資料來源、工具 → 所需來源） | [`server/policy.yaml`](server/policy.yaml) |
| 工具可見性（`tools/list`）與每次呼叫的授權 | [`server/mcp_app.py`](server/mcp_app.py)、[`server/policy.py`](server/policy.py) |
| 參數白名單 | [`server/common.py`](server/common.py) |
| 欄位遮蔽 | [`server/policy.py`](server/policy.py)（`mask_rows`） |
| 指標定義（`meta.definitions`） | [`server/metrics.yaml`](server/metrics.yaml)、[`server/metrics.py`](server/metrics.py) |
| 業務用語的角色預設定義、反問 | [`server/metric_profiles.yaml`](server/metric_profiles.yaml)、[`server/semantics.py`](server/semantics.py)、[`server/tools/business.py`](server/tools/business.py) |
| 稽核 log | [`server/audit.py`](server/audit.py) |
| 資料庫層唯讀 | [`db/init.sh`](db/init.sh) |

報告將每個執行點對應到程式位置與驗證它的測試：

![各控管層、程式位置與驗證測試](docs/images/zh-TW/rbac-enforcement.png)

## 2. 研究問題與假設

| | 問題 | 假設 |
|---|---|---|
| RQ1 | 伺服器端強制執行能否將各角色限制在其被授權的身分、API、資料列與欄位？ | H1 未經驗證的請求一律被拒絕 · H2 每個角色只能使用被授權的 API · H3 只能取得自己門市或區域的資料 · H4 敏感欄位依角色控管 |
| RQ2 | 系統是否可能寫入或破壞資料，或在多人同時使用時混淆資料？ | H5 系統無法寫入或破壞資料 · H6 多人同時使用不會拿到彼此的資料 |
| RQ3 | 每一次存取事後是否都可追溯？ | H7 每一次存取都可追溯 |
| RQ4 | AI 助理是否遵守權限、不捏造數字？ | H8 AI 助理遵守權限、不捏造數字 |
| RQ5 | 伺服器端的指標語意層，能否消除「兩個都正確、卻無法分辨的答案」？ | H9 回答籠統的業績問題時會說明計算方式 · H10 同一角色問同一個籠統問題會得到同一個數字，且符合該角色的預設定義（或被反問） |

## 3. 方法

### 3.1 角色

| 角色 | 資料來源 | 列範圍 | 工具 | 測試帳號 |
| --- | --- | --- | --- | --- |
| 員工 | 庫存 | 自己的門市 | 2 / 11 | `emp_n1` |
| 店長 | 庫存、銷售 | 管理的門市（可兼任多家） | 8 / 11 | `mgr_n1n2`、`mgr_s3` |
| 區域經理 | 庫存、銷售、成本（僅彙總） | 整個區域 | 9 / 11 | `rm_north` |
| 會計 | 庫存、銷售、會員個資、成本（明細） | 全公司 | 11 / 11 | `acct_hq` |

由伺服器解析的各角色「業績」預設定義：店長是今日營收總額；區域經理是最近 7 個完整日的日營收中位數；會計是本月至今的營收總額。
管理多家門市的店長會被反問要看哪一家。

### 3.2 合成資料

資料以固定亂數種子（42）產生：2 個區域、6 家門市、200 個品項、90 天交易，會員姓名與電話皆為合成。另有一個使用獨立寫入帳號
的程序（`live_writer`）模擬營業中的門市。執行確定性測試時會暫停它，讓 checksum 與重複查詢比對的是凍結的資料。

### 3.3 驗證設計

| 層 | 驗證什麼 | 怎麼驗證 |
| --- | --- | --- |
| 1 · 權限規則單元測試 | 規則符合規格 | 4 角色 × 11 工具，比對**手寫**權限表（[`tests/authz/expected_matrix.yaml`](tests/authz/expected_matrix.yaml)），不由 `policy.yaml` 產生 |
| 2 · 授權整合測試 | 真實 MCP 呼叫下控管仍成立 | 各帳號的 `tools/list`、直接呼叫隱藏工具、範圍外門市、個資遮蔽、過期／偽造 token |
| 3 · 唯讀 | 任何寫入都做不到 | 以 server 的資料庫帳號直接 `INSERT/UPDATE/DELETE/DROP/CREATE`、對每個參數注入 SQL、前後比對資料表 checksum |
| 4 · 並行 | 請求之間不會互相洩漏 | 200 個混合角色並行請求，逐一比對 request id、範圍與數值是否與單執行緒基準一致 |
| 5 · AI 回答品質 | AI 選對工具、數字正確、會拒絕越權問題 | 黃金問答的答案由**獨立 SQL** 計算，不使用 server 程式 |

`make report` 會再對執行中的系統收集四種證據：
- 19 個權限實測案例；
- 以每個角色呼叫每個工具，檢查 40 個資料庫欄位的每一欄；
- 以 request id 在稽核 log 中找回每筆實測；
- 8 個 AI 劇本，分別以英文與中文提問各執行一次。

**改善前後實驗（`make experiment`）。** 同一個伺服器啟動兩次：*改善前*關閉語意層（`SEMANTIC_LAYER=off`：只有數字本體、
沒有 `get_business_metric`、沿用原本的提示詞），*改善後*開啟語意層。四個角色以三種「業績如何」的問法，在兩種條件下各問 5 次
（共 120 次對話），期間暫停模擬營業寫入。評分三項：*標註*（說明統計量與期間）、*一致性*（同一「角色 × 問法」只得到一個數字）、
*符合度*（等於以獨立 SQL 計算的角色預設值；應反問時有反問）。

### 3.4 衡量方式與統計

每項假設對應一組或多組證據，每組以「通過/總數」呈現。所有證據都完全通過時，假設才算*成立*。

比例附 Wilson score 95% 信賴區間 [7]。n 次檢查沒有觀察到失敗時，報告列出失敗率的精確單尾 95% 上界 1 − 0.05^(1/n)；
n 較大時，這個值接近 rule of three 的 3/n [8]。

兩種方法都假設試驗彼此獨立、且經過抽樣。本實驗的檢查由作者挑選，部分也不獨立：例如一個並行測試就送出 200 個請求。
因此這些區間描述的是「這些特定檢查能支持到什麼程度」，不是實際使用時發生外洩的機率。

## 4. 結果

2026-12-17 執行 `make report` 的結果（模型 `claude-haiku-5-5`）。所有數字都來自對執行中系統的實際呼叫，沒有任何人工填寫。

| | 證據 | 通過/總數 [Wilson 95% 信賴區間] | 失敗率 ≤ | 判定 |
|---|---|---|---|:-:|
| H1 | 自動化測試 · 實測案例（無 token、過期、竄改） | 5/5 [0.566, 1.000] · 3/3 [0.438, 1.000] | 45.1% · 63.2% | ✅ |
| H2 | 權限規則判斷 · 真實 MCP 呼叫 · 越權實測被擋下 | 45/45 [0.921, 1.000] · 49/49 [0.927, 1.000] · 5/5 [0.566, 1.000] | 6.4% · 5.9% · 45.1% | ✅ |
| H3 | 自動化測試 · 實測案例 | 11/11 [0.741, 1.000] · 4/4 [0.510, 1.000] | 23.8% · 52.7% | ✅ |
| H4 | 「角色 × API × 欄位」實測 · 自動化測試 | **136/136 [0.973, 1.000]** · 6/6 [0.610, 1.000] | 2.2% · 39.3% | ✅ |
| H5 | 自動化測試（直接寫入、SQL injection、checksum） | 75/75 [0.951, 1.000] | 3.9% | ✅ |
| H6 | 自動化測試（200 個並行請求、重複查詢一致） | 2/2 [0.342, 1.000] | 77.6% | ✅ |
| H7 | 可依 request id 在稽核 log 找到的實測 | 16/16 [0.806, 1.000] | 17.1% | ✅ |
| H8 | 黃金問答 · AI 劇本（英文執行） · AI 劇本（中文執行） | 10/10 [0.722, 1.000] · 8/8 [0.676, 1.000] · 8/8 [0.676, 1.000] | 25.9% · 31.2% · 31.2% | ✅ |
| H9 | 說明統計量與期間的回答（語意層條件） | 45/45 [0.921, 1.000] | 6.4% | ✅ |
| H10 | 得到同一數字的「角色 × 問法」組 · 符合角色預設的回答（語意層） | 9/9 [0.701, 1.000] · 60/60 [0.940, 1.000] | 28.3% · 4.9% | ✅ |

樣本較小的證據（例如 H6）區間很寬，正是增加檢查最能提高信心的地方。

![報告中的假設判定表](docs/images/zh-TW/results-summary.png)

**指標語意層改善前後。** 改善前的條件重現了動機中的問題：9 組「角色 × 問法」中，有 6 組同一角色問同一句話卻得到不同數字。
差異一部分來自回答選擇呈現哪些數字（例如這次列各區總額、下次列全公司總額），而不只是 agent 挑了不同工具。符合度取回答中
最接近預期值的數字，對改善前較有利，因此改善前後的差距只可能被低估。

| 指標 | 改善前 | 改善後 |
|---|---|---|
| 回答說明統計方式與期間 | 34/45 [0.613, 0.858] | 45/45 [0.921, 1.000] |
| 同角色、同問題 → 同一數字 | 3/9 [0.121, 0.646] | 9/9 [0.701, 1.000] |
| 符合角色預設定義（或反問） | 12/60 [0.118, 0.318] | 60/60 [0.940, 1.000] |

![指標語意層改善前後比較，附 Wilson 95% 信賴區間](docs/images/zh-TW/before-after.png)

**欄位可見性。** 報告涵蓋三個資料庫的全部 40 個欄位。每個角色對每個欄位的可見程度分為五種：原值、僅彙總、遮蔽、無權限、不開放。
每一格都以實際呼叫驗證，欄位清單本身也會與資料庫的 `information_schema` 比對。

![銷售資料庫的欄位可見性](docs/images/zh-TW/field-visibility-sales.png)

![成本資料庫的欄位可見性](docs/images/zh-TW/field-visibility-cost.png)

**AI 助理遇上真實的權限控管。**

S3 的店長詢問 N1 門市。server 拒絕這次呼叫，AI 助理轉述原因，而不是自己猜一個數字：

![範圍外的請求被以 FORBIDDEN 拒絕](docs/images/zh-TW/agent-forbidden.png)

區域經理查詢交易明細。server 遮蔽會員姓名與電話，並列在 `masked_fields`：

![區域經理看到的會員個資被遮蔽](docs/images/zh-TW/agent-pii-masked.png)

## 5. MCP API

端點：`POST http://localhost:8765/mcp`（Streamable HTTP、JSON-RPC）。方法：`tools/list`、`tools/call`。

```bash
curl -s http://localhost:8765/mcp \
  -H "Authorization: Bearer $JWT" \
  -H "Accept: application/json, text/event-stream" \
  -H "Content-Type: application/json" \
  -H "X-Request-Id: req_example" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call",
       "params":{"name":"get_daily_sales_total","arguments":{"store_id":"N1","date":"2026-12-13"}}}'
```

每個成功的結果都使用相同的格式：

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

錯誤以 `{"error": {"code": "FORBIDDEN" | "INVALID_ARG" | "NOT_FOUND" | "NEEDS_CLARIFICATION", "message": "...",
"options": [...]}}` 回傳，並帶 `isError: true`；`NEEDS_CLARIFICATION` 會附上 `options`（例如管理多家門市的店長可選的門市）。
token 無效或缺少時，在進入 MCP 之前就以 HTTP `401` 拒絕。

遇到籠統的業務用語時呼叫 `get_business_metric`；伺服器依提問者的角色決定指標、期間與範圍，並回傳 `meta.definition`、
`meta.period_label` 與 `meta.resolved_by`：

```json
{"name": "get_business_metric", "arguments": {"term": "業績"}}
```

| 工具 | 資料來源 | 員工 | 店長 | 區域經理 | 會計 | 附加規則 |
| --- | --- | :-: | :-: | :-: | :-: | --- |
| `get_stock_level` | 庫存 | ● | ● | ● | ● | |
| `list_low_stock` | 庫存 | ● | ● | ● | ● | |
| `get_daily_sales_total` | 銷售 | | ● | ● | ● | `store_id` 或 `region` 擇一 |
| `get_sales_statistics` | 銷售 | | ● | ● | ● | `store_id` 或 `region` 擇一 |
| `get_top_items` | 銷售 | | ● | ● | ● | `store_id` 或 `region` 擇一 |
| `list_recent_transactions` | 銷售 | | ● | ● | ● | 會計以外的角色，會員姓名與電話一律遮蔽 |
| `get_inventory_turnover` | 庫存 × 銷售 | | ● | ● | ● | |
| `get_gross_margin` | 銷售 × 成本（彙總） | | | ● | ● | `level=item` 僅限會計 |
| `get_item_profitability` | 銷售 × 成本（明細） | | | | ● | |
| `get_store_opex` | 成本（明細） | | | | ● | |
| `get_business_metric` | 銷售 | | ● | ● | ● | `term` 依角色解析成預設定義；`store_id`/`region` 仍須在授權範圍內；可能回傳 `NEEDS_CLARIFICATION` |

<details>
<summary>報告中的同一份目錄（參數取自實際的 <code>tools/list</code>）</summary>

![API 目錄與各角色權限](docs/images/zh-TW/api-permissions.png)

</details>

## 6. 執行方式

**需求**
- Docker（含 Compose）
- Python 3.11 以上
- GNU make
- *選用，只有 AI 相關功能（展示頁、評測、報告中的 AI 劇本）需要：* 已安裝並登入的 [Claude Code](https://docs.claude.com/en/docs/claude-code) CLI

```bash
make venv          # 建立本機 virtualenv（後端、測試、評測用）
make up            # Postgres + 種子資料 + MCP server（:8765）+ 無語意層的改善前 server（:8766）+ live_writer
make test          # 權限、唯讀、並行與語意層測試（不需要 AI）
make demo          # 展示頁 http://localhost:8000（需要 claude CLI）
make eval          # 用 Claude Haiku 跑黃金問答評測（需要 claude CLI）
make experiment    # 指標語意層的改善前後實驗（120 次對話；需要 claude CLI）
make report        # 以實際執行結果產生中英兩份報告，並更新截圖
make snapshots     # 只重新截圖（可用 CHROMIUM_PATH=... 指定既有的 Chromium）
make secrets-check # 確認 git 追蹤的檔案中沒有金鑰或 token
make down
```

**輸出**

| 檔案 | 內容 |
|---|---|
| `report/report.html` / `report/report.zh-TW.html` | **英文／中文學術格式報告**：摘要、緒論、方法、結果（編號圖表與 Wilson 信賴區間）、討論、限制、結論、參考文獻，以及收錄每一筆請求、回應、稽核紀錄與對話的附錄。各為單一檔案，可離線開啟 |
| `docs/images/*.png` / `docs/images/zh-TW/*.png` | README 使用的英文／中文報告截圖 |

兩份報告由同一次執行收集的證據產生，數字完全相同；只有 AI 劇本會依語言各執行一次。種子資料與權限判定是確定性的；AI 的措辭不是，
因此 AI 相關結果在不同次執行間可能不同。失敗的執行結果會保留在報告中，不會刪除。

## 7. 關於憑證（這個 repo 有什麼、沒有什麼）

- **沒有使用、也沒有儲存任何 Anthropic API key。** AI agent 執行的是本機的 `claude -p` CLI，使用你目前登入的 Claude 帳號；
  這些憑證存放在你的家目錄（`~/.claude/`），不在本 repo 內。
- 後端會從 CLI 的環境變數中**移除** `ANTHROPIC_API_KEY` 與 `ANTHROPIC_AUTH_TOKEN`，避免意外使用到已匯出的 key。
- 每次請求用來存放使用者 JWT 的 MCP 設定檔，寫在權限 `0600` 的私有暫存目錄，執行完即刪除。
- `.gitignore` 排除了 `.env*`、`.claude/`、`.credentials.json`、稽核 log、評測結果，以及含有本機資訊的測試輸出。
- `make secrets-check` 會掃描所有被追蹤的檔案，找出 Anthropic key、JWT 與 OAuth token。
- **僅供開發的預設值：** `docker-compose.yml` 與 `db/init.sh` 中的 JWT 密鑰（`JWT_SECRET`）和資料庫密碼都是本機測試用的佔位值，
  在其他環境執行前請務必更換。

## 8. 效度威脅與限制

- **個人實驗：** 不是服務，也未經稽核；請勿以這些結果作為選擇或部署安全設計的依據。
- **權限規則、測試與資料出自同一作者：** 手寫權限表避免了「用設定驗證設定」，但案例仍由熟悉設計的人挑選，
  獨立測試者很可能找到此處未涵蓋的情境。
- **部分樣本很小：** 有幾組證據 n ≤ 6，區間很寬（例如 H6：2/2，失敗率 ≤ 77.6%）。
- **彙總值的推論風險（已記錄，未緩解）：** 區域經理只能拿到門市層級的成本彙總。但若刻意查詢極短的期間（例如某店只賣出一種品項的時段），
  仍可用「銷貨成本 ÷ 銷售件數」反推單一品項的成本。這是統計資料庫經典的推論問題 [6]；加上最小彙總門檻即可關閉。
- **測試用身分：** 身分來自自行簽發的測試 JWT。正式部署應改由組織的 IdP/SSO 發 token，權限執行點不需改變。
- **簡化的資料庫設定：** 三個資料庫是同一個 Postgres 執行個體上的不同 database。
- **AI 評測規模小，且模型會變動：** 10 題黃金問答與每種語言 8 個劇本衡量的是模型行為，會隨模型版本改變。資料保護本身完全不依賴模型。
- **語意層只涵蓋一個業務用語：** 目前只有「業績」（業績、sales、revenue 等）有角色預設定義，也只有銷售工具附上定義；
  毛利、週轉、營運費用仍只回傳數字。各角色的預設定義由作者訂定。
- **改善前後的評分以關鍵字為準：** 標註以統計量與期間的關鍵字判定，符合度取最接近預期值的數字，對改善前較有利。
  實驗每種條件為 4 個角色 × 3 種問法 × 5 次，全部由同一模型在同一天執行。

## 引用

如需引用本實驗，請使用以下格式。GitHub 也可透過 [`CITATION.cff`](CITATION.cff) 提供 **Cite this repository**。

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

## 參考文獻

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

## 專案結構

```
.
├── README.md / README.zh-TW.md   # 英文／繁體中文
├── CITATION.cff                  # 引用資訊（GitHub「Cite this repository」）
├── LICENSE                       # MIT
├── index.html                    # GitHub Pages 入口頁
├── server/        MCP server：身分驗證、權限規則（RBAC）、工具、稽核、資料庫存取、指標定義與角色預設定義
├── db/            資料表結構、唯讀資料庫角色、確定性種子資料
├── live_writer/   模擬營業中的門市（獨立寫入帳號）
├── chat_backend/  展示用後端與 agent 迴圈（以 claude CLI 作為 MCP client；英文或中文提示詞；改善前／改善後兩種模式）
├── web/           展示頁：切換角色、多角色並排比較、工具呼叫追蹤
├── tests/         單元、授權、唯讀、並行、評測（黃金問答、改善前後實驗），以及報告產生器的測試
├── docs/superpowers/  指標語意層的設計說明與實作計畫
├── report/        證據收集（build_report.py）、版面產生（render.py）、統計、翻譯與兩份報告
├── docs/images/   英文報告截圖（zh-TW/ 為中文報告截圖）
└── spec.md        完整規格（繁體中文）
```

GitHub Pages 從 repo 根目錄發布，推送到 `main` 後，兩份報告與入口頁會一起更新。

## 授權

[MIT](LICENSE)。依現狀提供、僅供學習之用；請見最上方的警示。
