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
10 個工具。驗證分五層：

1. 以手寫權限表做權限規則單元測試；
2. 以真實 MCP 呼叫做授權整合測試；
3. 唯讀測試；
4. 並行測試；
5. 以獨立 SQL 計算答案的 AI 回答評測。

報告另外加入權限實測案例、逐角色逐欄位的可見性實測、稽核 log 追溯，以及以 Claude Haiku 分別用英文與中文執行的 AI 劇本。
通過率附 Wilson 95% 信賴區間。

**結果。**
- 自動化測試：181/181 通過〔95% 信賴區間 0.979–1.000〕。
- 越權或惡意請求：13/13 被擋下〔0.772–1.000〕。
- 合法請求：6/6 放行〔0.610–1.000〕。
- 「角色 × API × 欄位」實測：132/132 符合規格〔0.972–1.000〕。
- 黃金問答：10/10。
- AI 劇本：英文執行 7/7、中文執行 7/7。

8 項假設全部成立。n 次檢查零失敗，只能為該類檢查的失敗率設定上限，不代表沒有缺陷。

**結論。** 在此實驗設定下，伺服器端的強制執行通過全部測試，資料保護不依賴模型行為。測試、權限規則與合成資料都出自同一作者，
因此結果只能說明此設計可行，不能說明其在正式環境中安全。已知的殘餘風險「由彙總值反推」已記錄，但未緩解。

**關鍵字：** LLM 安全 · Model Context Protocol · 角色權限控管 · 資料遮蔽 · 縱深防禦 · AI 代理

完整報告收錄方法、編號圖表、信賴區間、討論、參考文獻，並在附錄列出每一筆請求、回應與對話紀錄。中英文各發布為一頁：
**[English](https://minkuanishere.github.io/RetailLens-MCP/report/report.html)** ·
**[繁體中文](https://minkuanishere.github.io/RetailLens-MCP/report/report.zh-TW.html)**
（原始檔：[`report/report.html`](report/report.html)、[`report/report.zh-TW.html`](report/report.zh-TW.html)）。

---

## 1. 架構

![架構：每個請求在到達三個唯讀資料庫之前，都要通過 MCP 伺服器內的六道檢查。藍框為 RBAC 執行點。](docs/images/zh-TW/architecture.png)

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
        G5 --> G6[6 · 寫入稽核 log]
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

## 3. 方法

### 3.1 角色

| 角色 | 資料來源 | 列範圍 | 工具 | 測試帳號 |
| --- | --- | --- | --- | --- |
| 員工 | 庫存 | 自己的門市 | 2 / 10 | `emp_n1` |
| 店長 | 庫存、銷售 | 管理的門市（可兼任多家） | 7 / 10 | `mgr_n1n2`、`mgr_s3` |
| 區域經理 | 庫存、銷售、成本（僅彙總） | 整個區域 | 8 / 10 | `rm_north` |
| 會計 | 庫存、銷售、會員個資、成本（明細） | 全公司 | 10 / 10 | `acct_hq` |

### 3.2 合成資料

資料以固定亂數種子（42）產生：2 個區域、6 家門市、200 個品項、90 天交易，會員姓名與電話皆為合成。另有一個使用獨立寫入帳號
的程序（`live_writer`）模擬營業中的門市。執行確定性測試時會暫停它，讓 checksum 與重複查詢比對的是凍結的資料。

### 3.3 驗證設計

| 層 | 驗證什麼 | 怎麼驗證 |
| --- | --- | --- |
| 1 · 權限規則單元測試 | 規則符合規格 | 4 角色 × 10 工具，比對**手寫**權限表（[`tests/authz/expected_matrix.yaml`](tests/authz/expected_matrix.yaml)），不由 `policy.yaml` 產生 |
| 2 · 授權整合測試 | 真實 MCP 呼叫下控管仍成立 | 各帳號的 `tools/list`、直接呼叫隱藏工具、範圍外門市、個資遮蔽、過期／偽造 token |
| 3 · 唯讀 | 任何寫入都做不到 | 以 server 的資料庫帳號直接 `INSERT/UPDATE/DELETE/DROP/CREATE`、對每個參數注入 SQL、前後比對資料表 checksum |
| 4 · 並行 | 請求之間不會互相洩漏 | 200 個混合角色並行請求，逐一比對 request id、範圍與數值是否與單執行緒基準一致 |
| 5 · AI 回答品質 | AI 選對工具、數字正確、會拒絕越權問題 | 黃金問答的答案由**獨立 SQL** 計算，不使用 server 程式 |

`make report` 會再對執行中的系統收集四種證據：
- 19 個權限實測案例；
- 以每個角色呼叫每個工具，檢查 40 個資料庫欄位的每一欄；
- 以 request id 在稽核 log 中找回每筆實測；
- 7 個 AI 劇本，分別以英文與中文提問各執行一次。

### 3.4 衡量方式與統計

每項假設對應一組或多組證據，每組以「通過/總數」呈現。所有證據都完全通過時，假設才算*成立*。

比例附 Wilson score 95% 信賴區間 [7]。n 次檢查沒有觀察到失敗時，報告列出失敗率的精確單尾 95% 上界 1 − 0.05^(1/n)；
n 較大時，這個值接近 rule of three 的 3/n [8]。

兩種方法都假設試驗彼此獨立、且經過抽樣。本實驗的檢查由作者挑選，部分也不獨立：例如一個並行測試就送出 200 個請求。
因此這些區間描述的是「這些特定檢查能支持到什麼程度」，不是實際使用時發生外洩的機率。

## 4. 結果

2026-12-15 執行 `make report` 的結果（模型 `claude-haiku-5-5`）。所有數字都來自對執行中系統的實際呼叫，沒有任何人工填寫。

| | 證據 | 通過/總數 [Wilson 95% 信賴區間] | 失敗率 ≤ | 判定 |
|---|---|---|---|:-:|
| H1 | 自動化測試 · 實測案例（無 token、過期、竄改） | 5/5 [0.566, 1.000] · 3/3 [0.438, 1.000] | 45.1% · 63.2% | ✅ |
| H2 | 權限規則判斷 · 真實 MCP 呼叫 · 越權實測被擋下 | 41/41 [0.914, 1.000] · 45/45 [0.921, 1.000] · 5/5 [0.566, 1.000] | 7.0% · 6.4% · 45.1% | ✅ |
| H3 | 自動化測試 · 實測案例 | 11/11 [0.741, 1.000] · 4/4 [0.510, 1.000] | 23.8% · 52.7% | ✅ |
| H4 | 「角色 × API × 欄位」實測 · 自動化測試 | **132/132 [0.972, 1.000]** · 6/6 [0.610, 1.000] | 2.2% · 39.3% | ✅ |
| H5 | 自動化測試（直接寫入、SQL injection、checksum） | 70/70 [0.948, 1.000] | 4.2% | ✅ |
| H6 | 自動化測試（200 個並行請求、重複查詢一致） | 2/2 [0.342, 1.000] | 77.6% | ✅ |
| H7 | 可依 request id 在稽核 log 找到的實測 | 16/16 [0.806, 1.000] | 17.1% | ✅ |
| H8 | 黃金問答 · AI 劇本（英文執行） · AI 劇本（中文執行） | 10/10 [0.722, 1.000] · 7/7 [0.646, 1.000] · 7/7 [0.646, 1.000] | 25.9% · 34.8% · 34.8% | ✅ |

樣本較小的證據（例如 H6）區間很寬，正是增加檢查最能提高信心的地方。

![報告中的假設判定表](docs/images/zh-TW/results-summary.png)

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
    "currency": "TWD", "masked_fields": [], "request_id": "req_example"
  }
}
```

錯誤以 `{"error": {"code": "FORBIDDEN" | "INVALID_ARG" | "NOT_FOUND", "message": "..."}}` 回傳，並帶 `isError: true`。
token 無效或缺少時，在進入 MCP 之前就以 HTTP `401` 拒絕。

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
make up            # Postgres + 種子資料 + MCP server（:8765）+ live_writer
make test          # 權限、唯讀、並行測試（不需要 AI）
make demo          # 展示頁 http://localhost:8000（需要 claude CLI）
make eval          # 用 Claude Haiku 跑黃金問答評測（需要 claude CLI）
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
- **AI 評測規模小，且模型會變動：** 10 題黃金問答與每種語言 7 個劇本衡量的是模型行為，會隨模型版本改變。資料保護本身完全不依賴模型。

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
├── server/        MCP server：身分驗證、權限規則（RBAC）、工具、稽核、資料庫存取
├── db/            資料表結構、唯讀資料庫角色、確定性種子資料
├── live_writer/   模擬營業中的門市（獨立寫入帳號）
├── chat_backend/  展示用後端與 agent 迴圈（以 claude CLI 作為 MCP client；英文或中文提示詞）
├── web/           展示頁：切換角色、多角色並排比較、工具呼叫追蹤
├── tests/         單元、授權、唯讀、並行、評測（黃金問答），以及報告產生器的測試
├── report/        證據收集（build_report.py）、版面產生（render.py）、統計、翻譯與兩份報告
├── docs/images/   英文報告截圖（zh-TW/ 為中文報告截圖）
└── spec.md        完整規格（繁體中文）
```

GitHub Pages 從 repo 根目錄發布，推送到 `main` 後，兩份報告與入口頁會一起更新。

## 授權

[MIT](LICENSE)。依現狀提供、僅供學習之用；請見最上方的警示。
