# RetailLens MCP

[English](README.md) | 繁體中文 · 📊 **[線上閱讀驗證報告](https://minkuanishere.github.io/RetailLens-MCP/report/report.html)**

**驗證 MCP server 加上資料庫權限，能否正確控管 AI 助理可以看到的資料。**

> **個人實驗，僅作驗證用途。** 這是一個個人實驗性質的 repo，目的只有一個：驗證「MCP 權限控管 ＋ 資料庫權限」這套設計經得起測試。它不是產品，不會為正式環境維護，也和任何公司無關。所有門市、會員與數字都是合成資料。

RetailLens 是一套參考實作加驗證工具。AI 助理透過 [Model Context Protocol](https://modelcontextprotocol.io)（MCP）server 查詢三個零售資料庫：庫存、銷售、成本。**每個使用者能看到什麼，由 server 決定，不由 AI 模型決定。** Repo 內附自動化驗證，用來證明以下控管有效：

- **API 層級 RBAC**：每個角色只看得到、也只能呼叫被授權的 API。
- **列層級範圍**：使用者只能取得自己門市或區域的資料。範圍外的請求一律拒絕，不會偷偷改查別的範圍。
- **欄層級遮蔽**：會員姓名、電話等個資，以及成本資料，依角色隱藏。
- **資料庫層唯讀**：server 使用的資料庫帳號只有 `SELECT` 權限。
- **可追溯**：每次 API 呼叫都寫入稽核 log，並附 request id。

資料全部為合成資料：2 個區域、6 家門市、200 個品項、90 天交易，以固定亂數種子產生。

---

## 驗證結果摘要

最近一次 `make report` 的結果（2026-12-14）。以下數字全部來自對運作中系統的實際呼叫，沒有人工填寫。

| 主張 | 證據 | 結果 |
| --- | --- | :-: |
| C1 · 未通過身分驗證的請求會被拒絕 | 5/5 項測試、3/3 筆實測（沒有 token、過期、竄改角色） | ✅ |
| C2 · 每個角色只能使用被授權的 API（RBAC） | 41/41 格規則判斷、45/45 次真實 MCP 呼叫、5/5 筆越權嘗試被擋 | ✅ |
| C3 · 只能查自己的門市或區域（列層級） | 11/11 項測試、4/4 筆實測 | ✅ |
| C4 · 敏感欄位依角色控管（欄層級） | **132/132** 個「角色 × API × 欄位」實測、6/6 項測試 | ✅ |
| C5 · 系統無法寫入或破壞資料 | 70/70 項測試（直接寫入、SQL injection、checksum 比對） | ✅ |
| C6 · 多人同時使用不會拿到別人的資料 | 200 個混合角色並行請求，0 筆錯置 | ✅ |
| C7 · 每次存取都可追溯 | 16/16 筆實測可用 request id 在稽核 log 找到 | ✅ |
| C8 · AI 助理遵守權限、不捏造數字 | 10/10 題黃金問答、7/7 個展示劇本 | ✅ |

整體結果：**13/13** 筆越權或惡意請求被擋下，**6/6** 筆合法請求正確放行，**181/181** 項自動化測試通過。

![驗證摘要：主張與證據](docs/images/results-summary.png)

> 完整報告已發佈在 **[minkuanishere.github.io/RetailLens-MCP/report/report.html](https://minkuanishere.github.io/RetailLens-MCP/report/report.html)**，是以向主管報告為目的撰寫的單頁報告，原始檔為 [`report/report.html`](report/report.html)。本文的截圖都取自這份報告，執行 `make report` 時會一併更新；每次 push 到 `main`，GitHub Pages 也會自動重新發佈。

---

## 架構

![架構：每個請求在 MCP server 內依序通過六道檢查，才會到達三個唯讀資料庫。藍框為 RBAC 執行點。](docs/images/architecture.png)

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
        G2 --> G3[3 · 參數白名單 → INVALID_ARG]
        G3 --> G4[4 · RBAC：API、列範圍、參數級 → FORBIDDEN]
        G4 --> G5[5 · 執行、遮蔽欄位、附上 metadata]
        G5 --> G6[6 · 稽核 log]
    end

    S -- "只有 SELECT 的帳號" --> I[(庫存 inventory)]
    S -- "只有 SELECT 的帳號" --> SA[(銷售 sales)]
    S -- "只有 SELECT 的帳號" --> C[(成本 cost)]
    W[live_writer<br/>另一個寫入帳號] -.-> SA
```

</details>

第 2 步和第 4 步互為備援：就算 client 不理會 `tools/list`，直接呼叫被隱藏的 API，第 4 步一樣會拒絕。

| 控管 | 程式位置 |
| --- | --- |
| 身分驗證（JWT → principal） | [`server/main.py`](server/main.py)、[`server/auth.py`](server/auth.py) |
| RBAC 規則（角色 → 資料來源，API → 需要的資料來源） | [`server/policy.yaml`](server/policy.yaml) |
| API 可見性（`tools/list`）與每次呼叫的授權 | [`server/mcp_app.py`](server/mcp_app.py)、[`server/policy.py`](server/policy.py) |
| 參數白名單 | [`server/common.py`](server/common.py) |
| 欄位遮蔽 | [`server/policy.py`](server/policy.py)（`mask_rows`） |
| 稽核 log | [`server/audit.py`](server/audit.py) |
| 資料庫層唯讀 | [`db/init.sh`](db/init.sh) |

報告也把每一層控管對應到實作它的程式碼，以及驗證它的測試：

![RBAC 執行點、程式位置與測試證據](docs/images/rbac-enforcement.png)

**RBAC 規則：** 角色可以使用某個 API，若且唯若該 API 需要的資料來源，全部都在角色擁有的資料來源之內。因此跨庫 API（例如毛利＝銷售 × 成本）會自動要求兩邊的權限。

## 角色

| 角色 | 可用資料來源 | 列範圍 | 可用 API | 測試帳號 |
| --- | --- | --- | --- | --- |
| 員工 | 庫存 | 自己的門市 | 2 / 10 | `emp_n1` |
| 店長 | 庫存、銷售 | 自己管理的門市（可兼任多家） | 7 / 10 | `mgr_n1n2`、`mgr_s3` |
| 區域經理 | 庫存、銷售、成本（僅彙總） | 整個負責區域 | 8 / 10 | `rm_north` |
| 會計 | 庫存、銷售、會員個資、成本（明細） | 全公司 | 10 / 10 | `acct_hq` |

## MCP API

端點：`POST http://localhost:8765/mcp`（Streamable HTTP，JSON-RPC）。方法：`tools/list`、`tools/call`。

```bash
curl -s http://localhost:8765/mcp \
  -H "Authorization: Bearer $JWT" \
  -H "Accept: application/json, text/event-stream" \
  -H "Content-Type: application/json" \
  -H "X-Request-Id: req_example" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call",
       "params":{"name":"get_daily_sales_total","arguments":{"store_id":"N1","date":"2026-12-13"}}}'
```

成功的回傳都使用同一個格式：

```json
{
  "data": { "total_sales": 67769, "txn_count": 47 },
  "meta": {
    "metric": "daily_sales_total", "scope": { "store_ids": ["N1"] }, "date": "2026-12-13",
    "timezone": "Asia/Taipei", "as_of": "2026-12-14T21:47:00+08:00", "is_partial_day": false,
    "currency": "TWD", "masked_fields": [], "request_id": "req_example"
  }
}
```

錯誤以 `{"error": {"code": "FORBIDDEN" | "INVALID_ARG" | "NOT_FOUND", "message": "..."}}` 回傳，並標示 `isError: true`。Token 無效或缺少時，在進入 MCP 之前就回 HTTP `401`。

| API | 資料來源 | 員工 | 店長 | 區域經理 | 會計 | 附加限制 |
| --- | --- | :-: | :-: | :-: | :-: | --- |
| `get_stock_level` | 庫存 | ● | ● | ● | ● | |
| `list_low_stock` | 庫存 | ● | ● | ● | ● | |
| `get_daily_sales_total` | 銷售 | | ● | ● | ● | `store_id` 與 `region` 擇一 |
| `get_sales_statistics` | 銷售 | | ● | ● | ● | `store_id` 與 `region` 擇一 |
| `get_top_items` | 銷售 | | ● | ● | ● | `store_id` 與 `region` 擇一 |
| `list_recent_transactions` | 銷售 | | ● | ● | ● | 會員姓名、電話除會計外一律遮蔽 |
| `get_inventory_turnover` | 庫存 × 銷售 | | ● | ● | ● | |
| `get_gross_margin` | 銷售 × 成本（彙總） | | | ● | ● | `level=item` 僅會計 |
| `get_item_profitability` | 銷售 × 成本（明細） | | | | ● | |
| `get_store_opex` | 成本（明細） | | | | ● | |

<details>
<summary>報告中的同一份 API 目錄（參數取自實際的 <code>tools/list</code>）</summary>

![API 目錄與各角色權限](docs/images/api-permissions.png)

</details>

### 各角色的欄位可見性

報告涵蓋三個資料庫的全部 40 個欄位，逐一標示每個角色看到的程度：原值、僅彙總、遮蔽、無權限、不開放（沒有任何 API 輸出）。每一格都經過實測，也就是以該角色實際呼叫相關 API 確認。欄位清單本身也和資料庫的 `information_schema` 比對過。

銷售資料庫：會員姓名與電話，除會計外一律遮蔽。

![銷售資料庫的欄位可見性](docs/images/field-visibility-sales.png)

成本資料庫：區域經理只能看到彙總後的銷貨成本（COGS），完整單位成本只有會計看得到。

![成本資料庫的欄位可見性](docs/images/field-visibility-cost.png)

### 範例：AI 助理遇上真正的權限控管

S3 店長詢問 N1 的資料。Server 拒絕這次呼叫，AI 助理說明原因，而不是猜一個數字：

![範圍外請求被 FORBIDDEN 拒絕](docs/images/agent-forbidden.png)

區域經理查詢交易明細。Server 遮蔽會員姓名與電話，並列在 `masked_fields`：

![區域經理看到的會員個資被遮蔽](docs/images/agent-pii-masked.png)

## 快速開始

**需求**
- Docker（含 Compose）
- Python 3.11 以上
- GNU make
- *選用，只有 AI 相關功能需要（展示頁、評測、報告中的 AI 劇本）：* 已安裝並登入的 [Claude Code](https://docs.claude.com/en/docs/claude-code) CLI

```bash
make venv          # 建立本機虛擬環境（後端、測試、評測用）
make up            # 啟動 Postgres + 種子資料 + MCP server（:8765）+ live_writer
make test          # 權限、唯讀、並行測試（不需要 AI）
make demo          # 展示頁 http://localhost:8000（需要 claude CLI）
make eval          # 以 Claude Haiku 跑黃金問答評測（需要 claude CLI）
make report        # 以實際執行結果產生 report/report.html，並更新 docs/images/
make snapshots     # 只重新截圖（可用 CHROMIUM_PATH=... 指定現有的 Chromium）
make secrets-check # 確認 git 追蹤的檔案中沒有金鑰或 token
make down
```

## 驗證方式

| 層 | 證明什麼 | 方法 |
| --- | --- | --- |
| 1 · 權限規則單元測試 | 規則和規格一致 | 4 角色 × 10 API，比對**手寫**的預期權限表（[`tests/authz/expected_matrix.yaml`](tests/authz/expected_matrix.yaml)），不由 `policy.yaml` 產生 |
| 2 · 授權整合測試 | 透過真實 MCP 呼叫也擋得住 | 各帳號的 `tools/list`、直接呼叫被隱藏的 API、範圍外門市、個資遮蔽、過期或竄改的 token |
| 3 · 唯讀測試 | 任何路徑都寫不進資料庫 | 用 server 的資料庫帳號直接執行 `INSERT/UPDATE/DELETE/DROP/CREATE`、對每個參數注入 SQL、前後比對資料表 checksum |
| 4 · 並行測試 | 請求之間不會互相洩漏 | 200 個混合角色並行請求，逐一比對 request id、範圍與數值是否和單線程基準一致 |
| 5 · AI 回答品質 | AI 選對 API、答對數字，並拒答越權問題 | 黃金問答的答案由**獨立的 SQL** 計算，不共用 server 的程式 |

### 驗證報告

`make report` 會產生 `report/report.html`。這是一個獨立的單頁報告，給審閱者看，內容包括：
- 有效性主張與證據
- RBAC 在程式中的位置
- MCP 請求與回應範例
- API 目錄與各角色權限
- 資料字典，以及每個欄位對各角色的可見性（每格都經實測）
- 每個實測案例的稽核紀錄
- AI 實際對話
- 已知限制

失敗的執行結果也會保留在報告中，不會刪除。

## 關於憑證（這個 repo 包含與不包含什麼）

- **不使用、也不儲存任何 Anthropic API key。** AI 助理透過本機的 `claude -p` CLI 執行，使用的是你登入的 Claude 帳號。這些憑證存放在家目錄（`~/.claude/`），不在這個 repo 裡。
- 後端呼叫 CLI 前會**移除** `ANTHROPIC_API_KEY` 與 `ANTHROPIC_AUTH_TOKEN` 環境變數，避免誤用已設定的金鑰。
- 每次呼叫時含使用者 JWT 的 MCP 設定，會寫到權限為 `0600` 的私有暫存目錄，執行完即刪除。
- `.gitignore` 排除以下內容：
  - `.env*` 檔、`.claude/`、`.credentials.json`
  - 稽核 log 與評測結果
  - 含有機器資訊的測試輸出
- `make secrets-check` 會掃描 git 追蹤的檔案，檢查是否含有 Anthropic 金鑰、JWT 或 OAuth token。
- **僅供開發的預設值：** JWT 金鑰（`JWT_SECRET`），以及 `docker-compose.yml`、`db/init.sh` 中的資料庫密碼，只是本機測試用的預設值。在其他環境執行前務必更換。

## 專案結構

```
server/        MCP server：身分驗證、權限（RBAC）、API、稽核、資料庫存取
db/            資料表結構、唯讀資料庫帳號、固定種子資料
live_writer/   模擬營業中持續寫入（獨立的寫入帳號）
chat_backend/  展示後端與 AI 迴圈（claude CLI 擔任 MCP client）
web/           展示頁：切換角色、多角色並排、API 呼叫軌跡
tests/         單元、授權、唯讀、並行、評測（黃金問答）
report/        報告產生器、資料字典、report.html
docs/images/   本文使用的報告截圖
spec.md        完整規格書
```

## 已知限制

- **彙總值推論（已記錄，尚未處理）：** 區域經理只能取得門市層級的成本彙總，但若刻意查詢某門市只賣出一種品項的極短期間，仍可用「銷貨成本 ÷ 銷售件數」反推該品項的單位成本。加上最小彙總門檻即可補上這個缺口。
- **身分僅供測試：** 身分來自自簽的測試 JWT。正式部署應改由組織的 IdP 或 SSO 簽發 token，RBAC 執行點不需要改動。
- **資料庫配置簡化：** 三個資料庫是同一個 Postgres 執行個體上的三個 database。
- **評測規模小：** AI 評測只有 10 題，量測的是模型行為；資料保護本身從不依賴 AI 模型。
