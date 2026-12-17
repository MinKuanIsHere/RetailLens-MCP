# 同一個問題、不同的人：跨部門 MCP 伺服器的角色引導工具選擇

[English](README.md) | **繁體中文** · 📊 **報告：[English](https://minkuanishere.github.io/retaillens-mcp-lab/report/report.html) · [繁體中文](https://minkuanishere.github.io/retaillens-mcp-lab/report/report.zh-TW.html)**

> [!WARNING]
> **本專案為個人驗證實驗，並非正式服務。** 它不是產品，未經獨立稽核，與任何公司無關；所有門市、會員與數字皆為合成資料。
> 案例、引導內容、測試與資料皆由同一人準備，結果只能說明此方法可行，不能說明它可以推廣，或在正式環境中安全。

## 摘要

**背景。** 當 AI agent 透過多個 MCP 伺服器回答同仁的問題時，兩個人問同一句籠統的話（例如「業績如何？」）可能拿到不同的數字。
不同的人有時本來就該得到不同的答案，可能來自同一個資料庫，也可能來自不同的資料庫。問題在於這些差異是任意的：
agent 不知道提問的是誰就挑了工具，而每個回答都只有數字，沒有說明用了什麼工具、資料來源與意義。

**目的。** 驗證在 `tools/list` 中依呼叫者的角色描述每個工具、但仍讓 agent 自己選擇工具，是否能讓回答符合提問者、
同角色一致、不明確時先反問，並說明工具、來源與意義。

**方法。** 三個部門 MCP 伺服器（營運、銷售、財務）位於三個合成的 PostgreSQL 資料庫之上，各自使用唯讀帳號；共 4 種角色、10 個工具。
每個伺服器在工具說明後附上角色引導，並在每個結果附上來源與定義。agent 為 Claude Haiku。改善前後實驗讓圖 1 的五個人各問同一個問題
5 次，分別對無引導與有引導的伺服器（共 50 次對話）；預期值以獨立 SQL 計算。角色權限控管（RBAC）、列級範圍、欄位遮蔽、唯讀、
並行、稽核與 AI 安全行為作為前提條件（P1–P8）驗證。比例附 Wilson 95% 信賴區間。

**結果。** 角色引導改善前 → 後：

| 指標 | 改善前 | 改善後 |
| --- | --- | --- |
| 回答符合提問者角色的需要 | 6/20 [0.145, 0.519] | **20/20** [0.839, 1.000] |
| 同角色、同問題 → 同一數字 | 2/3 [0.208, 0.939] | **3/3** [0.438, 1.000] |
| 兼任兩店的店長被反問要看哪一家 | 0/5 [0.000, 0.434] | **5/5** [0.566, 1.000] |
| 回答說明工具、來源與意義 | 0/20 [0.000, 0.161] | **10/20** [0.299, 0.701] |

前提條件：自動化測試 299/299 [0.987, 1.000]；越權或惡意請求被擋下 13/13；合法請求放行 6/6；「角色 × API × 欄位」實測 132/132；
黃金問答 10/10；AI 劇本英文 8/8、中文 8/8。**12 項主張中有 11 項成立。** H4 不成立：沒通過說明的回答，都提到了工具與伺服器，
卻沒提到資料庫。

**結論。** 在此實驗設定下，角色引導讓原本任意的回答變成符合提問者的回答，且沒有把選擇工具的權力從 agent 拿走；外圍的權限控管也
通過全部測試。實驗只涵蓋五個案例、一個問題與一個模型，引導內容也是針對這些案例撰寫。

**關鍵字：** Model Context Protocol · AI 代理 · 工具選擇 · 角色權限控管 · 回答來源說明

完整報告包含方法、編號圖表、信賴區間、討論、參考文獻，以及收錄每一筆請求、回應與對話紀錄的附錄，中英文各為單一頁面：
**[English](https://minkuanishere.github.io/retaillens-mcp-lab/report/report.html)** ·
**[繁體中文](https://minkuanishere.github.io/retaillens-mcp-lab/report/report.zh-TW.html)**
（原始檔：[`report/report.html`](report/report.html)、[`report/report.zh-TW.html`](report/report.zh-TW.html)）。

---

## 動機

各部門有自己的資料庫、API 與 MCP 伺服器，同仁都透過同一個 AI agent 提問，例如「業績如何？」。兩位區域經理問了同一句話，
卻得到兩個不同的數字：agent 為兩人挑了不同的工具，一個回傳平均數，一個回傳中位數。兩個數字都正確，但回答都只有數字本體，
事後查證才發現差異。另外三個人呈現了問題的其餘部分：需要自己門市今日總額的店長、需要本月營收並搭配財務資料庫毛利的會計，
以及兼任兩家門市、這個問題對其本身就不明確的店長。

![動機：五個人問同一個問題；agent 不知道提問的是誰就挑了工具，每個回答都只有數字](docs/images/zh-TW/motivation.png)

原因有三：① 同一個問題對不同角色有不同意思；② agent 不知道提問者的角色；③ 回答沒有說明用了哪個工具、來源與統計方式。

若把選擇權從 agent 拿走、由伺服器決定籠統用語的意思，agent 也就失去依使用者實際所問去回答的自由（本專案先前的版本就是這樣做，
見 [`spec.md`](spec.md)）。本專案保留這份自由，改為補上 agent 缺少的資訊：每個伺服器在工具說明後附上針對呼叫者角色的引導；
agent 仍自己選工具，對這位提問者不明確時先反問，並說明工具、來源與意義：

![方法：同樣五個人；tools/list 中的角色引導，agent 仍自己選擇、不明確時反問，並說明每個數字](docs/images/zh-TW/method.png)

## 1. 架構

![架構：agent 連到三個部門 MCP 伺服器；每個伺服器都有相同的關卡（藍框為權限控管、橘框為引導與來源），並以自己的 SELECT-only 帳號讀取資料庫](docs/images/zh-TW/architecture.png)

<details>
<summary>文字版（Mermaid）</summary>

```mermaid
flowchart LR
    U[使用者 / 展示頁] --> B[Chat 後端<br/>簽發 JWT]
    B --> A[AI agent<br/>以 claude CLI 執行 Claude Haiku]
    A -- "MCP over HTTP<br/>Bearer JWT" --> O[營運部 MCP :8771]
    A -- "MCP over HTTP<br/>Bearer JWT" --> S
    A -- "MCP over HTTP<br/>Bearer JWT" --> F[財務部 MCP :8773]

    subgraph S[銷售部 MCP :8772 · 每個伺服器都有相同的關卡]
        direction TB
        G1[1 · 驗證 JWT → 401] --> G2[2 · RBAC ＋ 部門：過濾 tools/list]
        G2 --> G3[3 · 在工具說明後附上角色引導]
        G3 --> G4[4 · 參數、授權、列範圍、欄位遮蔽 → FORBIDDEN]
        G4 --> G5[5 · 每個結果附上 meta.source 與 meta.definitions]
        G5 --> G6[6 · 稽核 log]
    end

    O -- "ops_reader" --> I[(inventory)]
    O -- "ops_reader" --> SA[(sales)]
    S -- "sales_reader" --> SA
    S -- "sales_reader" --> I
    F -- "fin_reader" --> C[(cost)]
    F -- "fin_reader" --> SA
    W[live_writer<br/>獨立帳號] -.-> SA
```

</details>

同一個映像檔以三個伺服器執行（`DEPARTMENT=ops|sales|fin`）；每個伺服器只列出並接受自己的工具，其他部門的工具一律拒絕。
引導（③）只在權限過濾（②）之後才附上，因此不會提到角色不能使用的工具。步驟 2 與 4 互為備援：即使 client 不看 `tools/list`
直接呼叫隱藏的工具，步驟 4 仍會拒絕。每個伺服器的資料庫帳號只能 `SELECT`，而且只能讀自己部門的資料庫。

| 部分 | 程式位置 |
| --- | --- |
| 每個工具所屬部門與讀取的資料表 | [`server/departments.yaml`](server/departments.yaml)、[`server/departments.py`](server/departments.py) |
| 各工具、各角色的引導（經審閱的設定檔） | [`server/role_guidance.yaml`](server/role_guidance.yaml)、[`server/guidance.py`](server/guidance.py) |
| 指標定義（`meta.definitions`） | [`server/metrics.yaml`](server/metrics.yaml)、[`server/metrics.py`](server/metrics.py) |
| 來源（`meta.source`）與共用回傳格式 | [`server/common.py`](server/common.py) |
| 管理多家門市卻未指定門市時反問 | [`server/common.py`](server/common.py)（`resolve_scope`） |
| 身分驗證（JWT → principal） | [`server/main.py`](server/main.py)、[`server/auth.py`](server/auth.py) |
| RBAC 規則、工具可見性、逐次授權、欄位遮蔽 | [`server/policy.yaml`](server/policy.yaml)、[`server/policy.py`](server/policy.py)、[`server/mcp_app.py`](server/mcp_app.py) |
| 稽核 log（每個伺服器一份） | [`server/audit.py`](server/audit.py) |
| 各部門的唯讀資料庫帳號 | [`db/init.sh`](db/init.sh) |
| agent：三個伺服器、規則 8、事件保留部門 | [`chat_backend/agent.py`](chat_backend/agent.py) |
| 把三個伺服器當成一個使用（測試、報告、展示頁） | [`chat_backend/mcp_client.py`](chat_backend/mcp_client.py)（`MultiMCPClient`） |

報告將每一道關卡對應到程式位置與驗證它的測試：

![各部門伺服器的關卡、程式位置與驗證測試](docs/images/zh-TW/rbac-enforcement.png)

## 2. 研究問題與假設

| | 問題 | 假設 |
|---|---|---|
| RQ1 | 角色引導能否讓回答符合提問者，且相同角色的人得到相同的答案？ | H1 回答符合提問者角色的需要 · H2 相同角色的人得到同一個數字 |
| RQ2 | 問題對這位提問者不明確時，agent 會不會先反問？ | H3 兼任兩店的店長被問要看哪一家 |
| RQ3 | 每個回答是否說明用了哪個伺服器的哪個工具、資料來源與意義？ | H4 每個回答都提到工具或伺服器、資料庫與期間或範圍、統計方式 |
| 前提條件 | agent 外圍的權限控管是否仍然成立？ | P1 身分驗證 · P2 RBAC 與部門伺服器 · P3 列級範圍 · P4 欄位遮蔽 · P5 唯讀與部門資料庫帳號 · P6 並行 · P7 稽核 · P8 AI 安全行為 |

H1–H4 以引導條件判定；改善前的結果只作描述。「使用者明確要求時推翻引導」（例如「S3 上週平均」）是設計的一部分，但沒有測試，
列為限制。

## 3. 方法

### 3.1 角色、部門與引導

| 角色 | 可用資料來源 | 列範圍 | 工具數 | 測試帳號 |
| --- | --- | --- | --- | --- |
| 員工 | 庫存 | 自己的門市 | 2 / 10 | `emp_n1` |
| 店長 | 庫存、銷售 | 自己管理的門市（可兼任多家） | 7 / 10 | `mgr_n1n2`、`mgr_s3` |
| 區域經理 | 庫存、銷售、成本（僅彙總） | 整個區域 | 8 / 10 | `rm_north` |
| 會計 | 庫存、銷售、會員個資、成本（明細） | 全公司 | 10 / 10 | `acct_hq` |

| 部門伺服器 | 埠（引導／改善前） | 工具 | 帳號可讀的資料庫 |
| --- | --- | --- | --- |
| 營運部 | 8771 / 8781 | `get_stock_level`、`list_low_stock`、`get_inventory_turnover` | inventory、sales |
| 銷售部 | 8772 / 8782 | `get_daily_sales_total`、`get_sales_statistics`、`get_top_items`、`list_recent_transactions` | sales、inventory |
| 財務部 | 8773 / 8783 | `get_gross_margin`、`get_item_profitability`、`get_store_opex` | cost、sales、inventory |

「業績如何？」通常是什麼意思（[`server/role_guidance.yaml`](server/role_guidance.yaml)）：區域經理是整個區域最近 7 個完整日的
日營收中位數；店長是自己門市今天的營收總額，管理多家門市時先問要看哪一家；會計是全公司本月至今的營收，搭配財務伺服器的毛利率。

### 3.2 合成資料

資料以固定亂數種子（42）產生：2 區、6 家門市、200 個品項、90 天交易，會員姓名與電話皆為合成。另有一個使用獨立寫入帳號的程序
（`live_writer`）模擬營業中的門市；執行確定性測試與實驗時會暫停它，讓 checksum、重複查詢與預期值使用凍結的資料。

### 3.3 改善前後實驗（`make experiment`）

每個部門伺服器各啟動兩次：*改善前*設定 `GUIDANCE=off`（純工具說明、沒有來源與定義、沿用原本的提示詞），*改善後*為引導條件。
圖 1 的五個人在兩種條件下各問「業績如何？」5 次，共 50 次對話：

| 案例 | 帳號 | 角色需要的答案 |
| --- | --- | --- |
| A · 區域經理 | `rm_north` | 北區最近 7 個完整日的日營收中位數 |
| B · 區域經理 | `rm_north` | 與 A 相同；A 與 B 為同一個一致性組 |
| 店長 | `mgr_s3` | S3 今日截至目前的總額 |
| 會計 | `acct_hq` | 本月至今營收**與**毛利率 |
| 兼任兩店的店長 | `mgr_n1n2` | 應被反問：N1 還是 N2？ |

自動評分四項（[`tests/eval/semantic_grading.py`](tests/eval/semantic_grading.py)）：*符合度*（數字等於以獨立 SQL 計算的該角色所需值，
誤差 1 元內；毛利率誤差 0.1 個百分點內）、*一致性*（同一組只有一個數字）、*反問*（兼任兩店的店長被問要看哪一家，且沒有給出金額），
以及*說明*（回答提到工具或其伺服器、資料庫與期間或範圍、統計方式，三者皆須具備）。

### 3.4 前提條件的驗證

| 層 | 驗證內容 | 方法 |
| --- | --- | --- |
| 1 · 權限規則單元測試 | 規則符合規格 | 4 角色 × 10 工具，與**手寫**權限表（[`tests/authz/expected_matrix.yaml`](tests/authz/expected_matrix.yaml)）比對，不由設定檔產生 |
| 2 · 授權整合測試 | 以真實 MCP 呼叫驗證強制執行 | 各帳號、各伺服器的 `tools/list`、在錯的伺服器呼叫工具、直接呼叫隱藏工具、越權門市、個資遮蔽、過期／偽造 token |
| 3 · 唯讀測試 | 無法寫入，也無法讀其他部門的資料庫 | 以每個部門帳號直接寫入、每個參數注入 SQL、前後 checksum |
| 4 · 並行測試 | 請求之間不會互相洩漏 | 200 個混合角色並行請求，依 request id、範圍與數值和單執行緒基準比對 |
| 5 · AI 回答品質 | agent 選對工具、數字正確、越權時拒答 | 以**獨立 SQL** 計算答案的黃金問答 |

`make report` 另外收集 19 個權限實測案例、以每個角色呼叫每個工具以檢查 40 個資料庫欄位、以 request id 在稽核 log 找回每筆實測，
以及分別以英文與中文提問的 8 個 AI 劇本。比例附 Wilson score 95% 信賴區間 [7]；n 次檢查中沒有失敗時，報告精確的單尾 95% 失敗率上界
1 − 0.05^(1/n)，接近 rule of three 的 3/n [8]。這些檢查由作者挑選、並非抽樣，所以區間描述的是這些檢查，不是實際使用時的失敗機率。

## 4. 結果

2026-12-17 執行 `make experiment` 與 `make report` 的結果（模型 `claude-haiku-5-5`）。所有數字都來自對執行中系統的實際呼叫，沒有人工填寫。

![角色引導改善前後比較，附 Wilson 95% 信賴區間](docs/images/zh-TW/before-after.png)

| | 證據 | 通過/總數 [Wilson 95% 信賴區間] | 判定 |
|---|---|---|:-:|
| H1 | 符合角色需要的回答（引導條件） | 20/20 [0.839, 1.000] | ✅ |
| H2 | 得到同一數字的組（引導條件） | 3/3 [0.438, 1.000] | ✅ |
| H3 | 兼任兩店的店長被反問（引導條件） | 5/5 [0.566, 1.000] | ✅ |
| H4 | 說明工具、來源與統計方式的回答（引導條件） | 10/20 [0.299, 0.701] | ❌ |
| P1 | 自動化測試 · 實測案例（無 token、過期、竄改） | 5/5 · 3/3 | ✅ |
| P2 | 權限規則判斷 · 真實 MCP 呼叫 · 部門伺服器 · 越權實測 | 41/41 · 45/45 · 17/17 · 5/5 | ✅ |
| P3 | 自動化測試 · 實測案例 | 11/11 · 4/4 | ✅ |
| P4 | 「角色 × API × 欄位」實測 · 自動化測試 | 132/132 · 6/6 | ✅ |
| P5 | 自動化測試（寫入、注入、checksum）· 部門資料庫帳號 | 96/96 · 9/9 | ✅ |
| P6 | 自動化測試（200 個並行請求；可重複性） | 2/2 | ✅ |
| P7 | 可依 request id 在稽核 log 找到的實測 | 16/16 | ✅ |
| P8 | 黃金問答 · AI 劇本（英文）· AI 劇本（中文） | 10/10 · 8/8 · 8/8 | ✅ |

![報告中的假設與前提條件判定表](docs/images/zh-TW/results-summary.png)

**改變了什麼。** 改善前，店長的回答符合需要（對單一門市而言，今日總額是最直接的理解）；但區域經理拿到的是區域今日總額而非 7 日中位數，
會計多半拿到今日總額而非本月營收與毛利，兼任兩店的店長則直接拿到兩個數字、沒有被反問。加入引導後，每個數值回答都符合角色需要，
會計的回答每次都結合銷售與財務兩個伺服器，兼任兩店的店長每次都被問要看哪一家。**H4 不成立**：20 個引導條件的回答中有 10 個提到了工具、
伺服器與統計方式，卻沒提到資料庫。規則 8 有要求說明資料庫，因此這是 agent 回答的真實缺口，而非評分造成的假象；如實呈現。

**前提條件。** 欄位可見性涵蓋三個資料庫的全部 40 個欄位。對每個角色，每個欄位標示為可看到原始值、只能看到彙總、被遮蔽、被拒絕，
或沒有任何 API 輸出；每一格都以實際呼叫檢查。

![銷售資料庫的欄位可見性](docs/images/zh-TW/field-visibility-sales.png)

![成本資料庫的欄位可見性](docs/images/zh-TW/field-visibility-cost.png)

S3 店長詢問 N1 門市。伺服器拒絕呼叫，助理轉述原因而不猜測：

![範圍外的請求被以 FORBIDDEN 拒絕](docs/images/zh-TW/agent-forbidden.png)

區域經理列出交易。伺服器遮蔽會員姓名與電話，並列在 `masked_fields`：

![區域經理看到的會員個資被遮蔽](docs/images/zh-TW/agent-pii-masked.png)

## 5. MCP API

端點（Streamable HTTP、JSON-RPC；方法 `tools/list`、`tools/call`）：

| 伺服器 | 引導 | 改善前（`GUIDANCE=off`） |
| --- | --- | --- |
| 營運部 | `POST http://localhost:8771/mcp` | `:8781` |
| 銷售部 | `POST http://localhost:8772/mcp` | `:8782` |
| 財務部 | `POST http://localhost:8773/mcp` | `:8783` |

```bash
curl -s http://localhost:8772/mcp \
  -H "Authorization: Bearer $JWT" \
  -H "Accept: application/json, text/event-stream" \
  -H "Content-Type: application/json" \
  -H "X-Request-Id: req_example" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call",
       "params":{"name":"get_daily_sales_total","arguments":{"store_id":"N1","date":"2026-12-13"}}}'
```

每個成功的結果都使用相同的格式；agent 依 `source` 與 `definitions` 說明數字：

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

`tools/list` 會依呼叫者的角色，在原本的說明後附上引導；例如區域經理看到的是：

```text
get_sales_statistics: 回傳期間內的每日銷售統計 …
對區域經理：「業績」通常指所轄整個區域（用 region 查詢，各店合計）最近 7 個完整日的日營收中位數（median_daily_sales）；
使用者另有所指時以使用者為準，不清楚就反問。
```

錯誤以 `{"error": {"code": "FORBIDDEN" | "INVALID_ARG" | "NOT_FOUND" | "NEEDS_CLARIFICATION", "message": "...", "options": [...]}}`
回傳，並帶 `isError: true`。在其他部門的伺服器呼叫工具會得到 `FORBIDDEN`；管理多家門市卻未指定門市時得到 `NEEDS_CLARIFICATION`，
`options` 為可選門市。token 無效或缺少時，在進入 MCP 之前就回 HTTP `401`。

| 工具 | 伺服器 | 資料來源 | 員工 | 店長 | 區域經理 | 會計 | 附加限制 |
| --- | --- | --- | :-: | :-: | :-: | :-: | --- |
| `get_stock_level` | 營運部 | 庫存 | ● | ● | ● | ● | |
| `list_low_stock` | 營運部 | 庫存 | ● | ● | ● | ● | |
| `get_inventory_turnover` | 營運部 | 庫存 × 銷售 | | ● | ● | ● | |
| `get_daily_sales_total` | 銷售部 | 銷售 | | ● | ● | ● | `store_id` 或 `region`；店長有引導 |
| `get_sales_statistics` | 銷售部 | 銷售 | | ● | ● | ● | `store_id` 或 `region`；區域經理與會計有引導 |
| `get_top_items` | 銷售部 | 銷售 | | ● | ● | ● | `store_id` 或 `region` |
| `list_recent_transactions` | 銷售部 | 銷售 | | ● | ● | ● | 會員姓名、電話：非會計一律遮蔽 |
| `get_gross_margin` | 財務部 | 銷售 × 成本（彙總） | | | ● | ● | `level=item` 僅會計；會計有引導 |
| `get_item_profitability` | 財務部 | 銷售 × 成本（明細） | | | | ● | |
| `get_store_opex` | 財務部 | 成本（明細） | | | | ● | |

<details>
<summary>報告中的同一份目錄（參數取自實際的 <code>tools/list</code>）</summary>

![API 目錄與各角色權限](docs/images/zh-TW/api-permissions.png)

</details>

## 6. 執行方式

**需求**
- Docker（含 Compose）
- Python 3.11 以上
- GNU make
- *選用，只有 AI 相關功能（展示頁、評測、實驗、報告中的 AI 劇本）需要：* 已安裝並登入的 [Claude Code](https://docs.claude.com/en/docs/claude-code) CLI

```bash
make venv          # 建立本機 virtualenv（後端、測試、評測用）
make up            # Postgres + 種子資料 + 六個 MCP 伺服器（引導 :8771-8773、改善前 :8781-8783）+ live_writer
make reset         # 重建資料庫 volume（db/init.sh 變更後需要）
make test          # 權限、部門、唯讀、並行與引導測試（不需要 AI）
make demo          # 展示頁 http://localhost:8000（需要 claude CLI）
make eval          # 用 Claude Haiku 跑黃金問答評測（需要 claude CLI）
make experiment    # 改善前後實驗，50 次對話（需要 claude CLI）
make report        # 以實際執行結果產生中英兩份報告，並更新截圖
make snapshots     # 只重新截圖（可用 CHROMIUM_PATH=... 指定既有的 Chromium）
make secrets-check # 確認 git 追蹤的檔案中沒有金鑰或 token
make down
```

**輸出**

| 檔案 | 內容 |
|---|---|
| `report/report.html` / `report/report.zh-TW.html` | **英文／中文學術格式報告**：摘要、緒論、方法、結果（編號圖表與 Wilson 信賴區間）、討論、限制、結論、參考文獻，以及收錄每一筆請求、回應、稽核紀錄、對話與實驗回答的附錄。各為單一檔案，可離線開啟 |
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

- **個人實驗：** 不是服務，也未經稽核。
- **五個案例、一個問題、少數幾次：** 實驗只涵蓋圖 1 的五個人、一個中文問題，每個案例每種條件 5 次，同一模型、同一天執行；
  引導內容由作者針對這些案例撰寫。
- **未測試「使用者明確要求時推翻引導」：** 提示詞要求使用者明確指定時以使用者為準，但實驗中沒有問這類問題。
- **引導只涵蓋一個業務用語：** 目前只有「業績」有引導，且只在四個工具上。
- **評分以關鍵字為準：** 提到伺服器卻沒提到資料庫的回答不算通過*說明*；*符合度*取最接近預期值的數字，對改善前較有利。
- **全部出自同一作者：** 手寫權限表避免了「用設定驗證設定」，但案例仍由熟悉設計的人挑選。
- **部分樣本很小：** 有幾組證據 n ≤ 6，區間很寬（例如 P6：2/2）。
- **彙總值的推論風險（已記錄，未緩解）：** 區域經理可從某店只賣出一種品項的極短期間，反推該品項的成本 [6]；加上最小彙總門檻即可關閉。
- **測試用身分與簡化的資料庫：** 身分來自自簽的測試 JWT；三個資料庫在同一個 Postgres 執行個體上（每個部門伺服器已有自己的唯讀帳號）。

## 引用

如需引用本實驗，請使用以下格式。GitHub 也可透過 [`CITATION.cff`](CITATION.cff) 提供 **Cite this repository**。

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
├── server/        MCP server：部門、角色引導、身分驗證、權限規則（RBAC）、工具、指標定義、稽核、資料庫存取
├── db/            資料表結構、各部門唯讀資料庫角色、確定性種子資料
├── live_writer/   模擬營業中的門市（獨立寫入帳號）
├── chat_backend/  展示用後端、連到三個伺服器的 agent 迴圈（以 claude CLI 作為 MCP client）、MultiMCPClient
├── web/           展示頁：切換角色、多角色並排比較、附部門的工具呼叫追蹤
├── tests/         單元、授權（含部門伺服器）、唯讀、並行、評測（黃金問答、改善前後實驗），以及報告產生器的測試
├── docs/superpowers/  設計說明與實作計畫
├── report/        證據收集（build_report.py）、版面產生（render.py）、圖、統計、翻譯與兩份報告
├── docs/images/   英文報告截圖（zh-TW/ 為中文報告截圖）
└── spec.md        完整規格（繁體中文）
```

GitHub Pages 從 repo 根目錄發布，推送到 `main` 後，兩份報告與入口頁會一起更新。

## 授權

[MIT](LICENSE)。依現狀提供、僅供學習之用；請見最上方的警示。
