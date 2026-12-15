# Academic-style bilingual report Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the Chinese, manager-facing `report/report.html` into an academic-format
report in two languages (`report/report.html` EN, `report/report.zh-TW.html` zh). Rewrite
both READMEs in the same style, and add `LICENSE`, `CITATION.cff` and a root `index.html`.

**Architecture:** `build_report.py` collects the evidence once (the agent scenarios are run
once per language). A new `report/render.py` renders `build_html(d, lang)` for each language.
All prose and labels go through `t(en, zh)` and the label dicts in `report/i18n.py`, and the
statistics come from `report/stats.py`.

**Tech Stack:** Python 3.11, pytest, Playwright (snapshots), Docker Compose, `claude -p` (Haiku).

**Spec:** `docs/superpowers/specs/2026-12-15-academic-report-design.md`

## Global Constraints

- No numbers typed by hand into either report. Every number comes from `d` (a real run).
- Both reports are rendered from the same `d`, so their numbers must be identical.
- English is primary: the README.md, the report at the unchanged URL `/report/report.html`, and the screenshots. Chinese is secondary: `README.zh-TW.md` and `report/report.zh-TW.html`.
- Agent scenarios run in both languages, and a failure in either is shown, never dropped.
- Aggregate inference is documented only, not mitigated. No new tests or eval questions in the experiment itself.
- No overclaiming. 100% pass rates are framed as feasibility evidence, with Wilson CIs and the rule of three.
- Licensed MIT, with the alias `MinKuanIsHere` as author. The email never appears in any file.
- `git push` is the user's to run. Commit locally only.

## Review Focus

1. A `--no-agent` run: both reports render, and the agent section says "skipped" in that language (Task 4 test).
2. Any failed case, test or scenario: the matching hypothesis renders "not supported" and the failure is listed under Limitations in both languages (Task 4 test).
3. A count with n = 0: `wilson` returns `None` and the rendered cell shows "—" with no exception (Task 1 test).
4. Untranslated text: the English report rendered from an ASCII-only fixture contains no CJK characters (Task 4 test).
5. The English agent actually answers in English: the system prompt carries the language (Task 2 test), and the live output is checked in Task 6.

---

### Task 1: Statistics helpers

**Files:**
- Create: `report/stats.py`, `tests/unit/test_report_stats.py`

**Interfaces:**
- Produces:
  - `wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None` (None when n == 0)
  - `rule_of_three(n: int) -> float | None` (= 3/n, None when n == 0)
  - `fmt_ci(k: int, n: int) -> str`: `"132/132 [0.972, 1.000]"`, or `"0/0 —"`

- [ ] **Step 1: Write the failing tests**

```python
from report.stats import wilson, rule_of_three, fmt_ci

def test_wilson_all_pass():
    lo, hi = wilson(132, 132)
    assert round(lo, 3) == 0.972 and round(hi, 3) == 1.0

def test_wilson_10_of_10():
    assert round(wilson(10, 10)[0], 3) == 0.722

def test_wilson_mid():
    lo, hi = wilson(11, 14)
    assert (round(lo, 3), round(hi, 3)) == (0.524, 0.924)

def test_zero_n():
    assert wilson(0, 0) is None and rule_of_three(0) is None and fmt_ci(0, 0) == "0/0 —"

def test_rule_of_three():
    assert rule_of_three(200) == 0.015

def test_fmt():
    assert fmt_ci(132, 132) == "132/132 [0.972, 1.000]"
```

- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/unit/test_report_stats.py -q`. Expected: ImportError.
- [ ] **Step 3:** Implement `report/stats.py` with the standard Wilson score formula (clamp to [0, 1]).
- [ ] **Step 4:** Re-run. Expected: 6 passed.
- [ ] **Step 5:** Commit: `git commit -m "Add Wilson CI and rule-of-three helpers for the report"`.

### Task 2: Language support (agent prompt, labels, catalog)

**Files:**
- Modify: `chat_backend/agent.py` (`system_prompt`, `run_agent`)
- Create: `report/i18n.py`
- Modify: `report/data_catalog.yaml` (add `desc_en` to every column)
- Test: `tests/unit/test_report_i18n.py`

**Interfaces:**
- Produces:
  - `system_prompt(user_id: str, lang: str = "zh") -> str`
  - `run_agent(user_id: str, question: str, lang: str = "zh")`. The default keeps the demo and the eval unchanged. `lang="en"` gives the same rules written in English plus "Answer in English".
  - `report/i18n.py` exports:
    - `LANGS = ("en", "zh-TW")`
    - `OUT_FILE = {"en": "report.html", "zh-TW": "report.zh-TW.html"}`
    - `tr(lang: str) -> Callable[[str, str], str]`, which picks en or zh
    - `ROLE_NAME[lang][role]`, `SOURCE_NAME[lang][src]`, `CELL[lang][status] -> (label, css)`
    - `LEVEL[lang][level_zh]` (一般 / 個資 / 商業機密 → General / Personal data / Trade secret)
    - `EVAL_CATEGORY[lang][cat_zh]` (the six eval categories)
    - `ACCOUNT_LABEL[lang][user]`

- [ ] **Step 1: Write the failing tests**

```python
import yaml
from chat_backend.agent import system_prompt
from report.i18n import tr, ROLE_NAME, LEVEL, EVAL_CATEGORY

def test_prompt_lang():
    assert "English" in system_prompt("emp_n1", "en")
    assert "繁體中文" in system_prompt("emp_n1")

def test_tr():
    assert tr("en")("a", "甲") == "a" and tr("zh-TW")("a", "甲") == "甲"

def test_labels_cover_all():
    cat = yaml.safe_load(open("report/data_catalog.yaml"))
    cols = [c for t in cat.values() for cs in t.values() for c in cs.values()]
    assert all(c.get("desc_en") for c in cols)
    assert {c["level"] for c in cols} <= set(LEVEL["en"])
    assert set(ROLE_NAME["en"]) == set(ROLE_NAME["zh-TW"]) == {"employee", "store_manager", "regional_manager", "accountant"}
    assert {"單一數值", "統計", "跨庫", "今日未結束", "越權", "語意模糊"} <= set(EVAL_CATEGORY["en"])
```

- [ ] **Step 2:** Run it. Expected: it fails.
- [ ] **Step 3:** Implement. The English prompt mirrors the 7 Chinese rules one for one, and the store and region names are given in English.
- [ ] **Step 4:** Run `pytest tests/unit -q`. Expected: everything passes, including the existing `test_policy.py`.
- [ ] **Step 5:** Commit.

### Task 3: Bilingual evidence collection

**Files:**
- Modify: `report/build_report.py` (evidence only; rendering moves out in Task 4)

**Interfaces:**
- Consumes: `run_agent(..., lang)` and `i18n.LANGS` / `OUT_FILE`.
- Produces the dict `d` with the same keys as today, except:
  - `LIVE_CASES` entries hold `title: (en, zh)` and `why: (en, zh)` instead of plain strings. Rows carry `title_en`/`title_zh` and `why_en`/`why_zh`. The category predicates that used to look at `"列級"` and similar move to an explicit `cat` field: one of `"auth"`, `"rbac"`, `"row"`, `"arg"`, `"default"`, `"input"`, `"allow"`.
  - `SCENARIOS` entries become `(title_en, title_zh, user, q_en, q_zh, expect_en, expect_zh, check)`.
  - `d["scenarios"] = {"en": [...], "zh-TW": [...]}`, where each row is `{"title", "user", "question", "expect", "events", "pass"}` already in its language.
  - `mcp_examples()` titles and notes become `(en, zh)` pairs.
  - `main()` writes both files via `render.build_html(d, lang)` and prints the per-language scenario counts.

- [ ] **Step 1:** Restructure as above. English questions: "How much did N1 sell today?", "What were N1's sales today?", "What was the north region's gross margin last week?", "List the last 5 transactions at N1 yesterday" (×4).
- [ ] **Step 2:** Check with `.venv/bin/python -c "import report.build_report"`. Expected: no error. The full run happens in Task 6.
- [ ] **Step 3:** Commit together with Task 4. The module does not render until `render.py` exists.

### Task 4: Academic renderer

**Files:**
- Create: `report/render.py` (`build_html`, `PAGE`, CSS, `ARCH_SVG(lang)`, rendering helpers moved from `build_report.py`)
- Test: `tests/unit/test_report_render.py`, plus fixture builder `tests/unit/report_fixture.py` (a minimal ASCII-only `d`: 2 cases, 1 field row, junit layers, 1 eval file, scenarios per lang)

**Interfaces:**
- Consumes: `d` from Task 3, `stats.*`, `i18n.*`.
- Produces: `build_html(d: dict, lang: str) -> str`, with `<html lang="en">` or `<html lang="zh-Hant">` and a link to the other language in the header.

The page structure follows the spec. Section ids are what `snapshots.py` uses in Task 5.

| id | Section |
|---|---|
| `abstract` | Abstract: Background / Objective / Methods / Results / Conclusions, plus keywords. The Results sentence is built from `d` |
| `intro` | 1 Introduction: motivation (LLM agents with DB access; OWASP LLM02/LLM06), related work (RBAC [2][3], MCP [1], inference control [6]), RQ1–RQ4 |
| `methods` | 2 Methods: 2.1 System with **Figure 1** architecture SVG and **Table 1** enforcement points (code location + tests), 2.2 Roles & policy (**Table 2**), 2.3 Synthetic data, 2.4 Validation design (five layers; the hand-written matrix is independent of policy.yaml), 2.5 Measures, 2.6 Statistical analysis (Wilson [7], rule of three [8], non-independence caveat), 2.7 Software & reproducibility (generation timestamp, model, `make report`) |
| `results` | 3 Results: 3.1–3.8 = H1–H8 (one subsection each, k/n with CI), with **Table 3** live cases summary and **Table 4** field visibility summary; 3.9 Hypothesis evaluation (**Table 5**: H, evidence, k/n, 95% CI, max failure rate (rule of 3), Supported / Not supported) |
| `discussion` | 4 Discussion: what defence in depth bought (② and ④ as mutual backup, DB read-only as last line), the agent is not trusted, failures found during validation (the existing items, kept) |
| `limits` | 5 Limitations & threats to validity: same author for tests and policy, synthetic data, 10-question eval, model drift, single Postgres, self-signed JWT, aggregate inference (documented, not mitigated), plus any runtime failures |
| `conclusion` | 6 Conclusion |
| `cite` | How to cite (bibtex) |
| `refs` | References [1]–[10] |
| `app-a` | Appendix A: MCP request/response examples |
| `app-b` | Appendix B: API catalog with per-role permissions |
| `app-c` | Appendix C: column visibility per DB (three `.scroll` tables) |
| `app-d` | Appendix D: live cases with responses and audit log |
| `app-e` | Appendix E: agent transcripts (`.scn` blocks) |
| `app-f` | Appendix F: eval history, all runs including failures |

H1–H8 map to the existing claims C1–C8, with the same evidence computations. The Chinese
eval questions and answers in Appendix F stay in their original language. The English
report says so in one sentence.

Figure and table captions: `<figure><figcaption>Figure n. …</figcaption>` and
`<p class="cap">Table n. …</p>`.

- [ ] **Step 1: Write the failing tests**

```python
import re
from report.render import build_html
from tests.unit.report_fixture import make_d

CJK = re.compile(r"[一-鿿]")

def test_both_langs_render():
    d = make_d()
    en, zh = build_html(d, "en"), build_html(d, "zh-TW")
    assert '<html lang="en"' in en and '<html lang="zh-Hant"' in zh
    for sid in ("abstract", "intro", "methods", "results", "discussion", "limits", "conclusion", "refs", "app-a", "app-f"):
        assert f'id="{sid}"' in en and f'id="{sid}"' in zh

def test_en_has_no_untranslated_text():
    assert not CJK.search(build_html(make_d(), "en"))

def test_numbers_identical_across_langs():
    d = make_d()
    nums = lambda s: sorted(re.findall(r"\d+/\d+|\[\d\.\d{3}, \d\.\d{3}\]", s))
    assert nums(build_html(d, "en")) == nums(build_html(d, "zh-TW"))

def test_no_agent_run_renders():
    d = make_d(scenarios={"en": [], "zh-TW": []})
    assert "skipped" in build_html(d, "en") and "略過" in build_html(d, "zh-TW")

def test_failure_not_supported():
    d = make_d(fail_case=True)
    en = build_html(d, "en")
    assert "Not supported" in en and "fixture failing case" in en
```

- [ ] **Step 2:** Run it. Expected: it fails.
- [ ] **Step 3:** Implement `render.py`. Move the helpers and CSS from `build_report.py`, keep the existing look, and add `.cap`, `figcaption` and `.abstract` styles.
- [ ] **Step 4:** Run `pytest tests/unit -q`. Expected: everything passes.
- [ ] **Step 5:** Commit Tasks 3 and 4: `git commit -m "Render report as bilingual academic paper"`.

### Task 5: Snapshots and Makefile

**Files:**
- Modify: `report/snapshots.py` (selectors), `Makefile` (`report` target echo line)

`SHOTS` keeps the same file names so the README links stay valid:

| File | Selector |
|---|---|
| `architecture.png` | `#methods svg.arch` |
| `results-summary.png` | `#results table.hyp` |
| `rbac-enforcement.png` | `#methods table.enf` |
| `api-permissions.png` | `#app-b .scroll` |
| `field-visibility-sales.png` | `#app-c .scroll` [1] |
| `field-visibility-cost.png` | `#app-c .scroll` [2] |
| `agent-forbidden.png` | `#app-e .scn` [1] |
| `agent-pii-masked.png` | `#app-e .scn` [4] |

- [ ] **Step 1:** Update. The Makefile echo becomes "open report/report.html (EN) and report/report.zh-TW.html (zh)".
- [ ] **Step 2:** Commit.

### Task 6: Live run and verification

- [ ] **Step 1:** Run `make up`. Expected: the services are healthy.
- [ ] **Step 2:** Run `make test`. Expected: 181 passed, plus the new unit tests.
- [ ] **Step 3:** Run `make report`. Expected: both files are written, `cases=19/19`, `field_checks=132/132`, scenarios `en=7/7` and `zh-TW=7/7` (any failure stays in the report and is reported to the user), and 8 images are written.
- [ ] **Step 4:** Check that the two languages carry the same number set: run the regex from Task 4 on both generated files and compare. Read `#app-e` in the EN file and confirm the answers are in English.
- [ ] **Step 5:** Look at the EN screenshots (Read the PNGs).
- [ ] **Step 6:** Commit the reports and images: `git commit -m "Regenerate bilingual report and screenshots"`.

### Task 7: READMEs, LICENSE, CITATION, landing page

**Files:**
- Rewrite: `README.md`, `README.zh-TW.md`
- Create: `LICENSE` (MIT, 2026, MinKuanIsHere), `CITATION.cff`, `index.html` (repo root)

README structure (zh mirrors en):
1. Title, language switch and report links (EN `report/report.html`, zh `report/report.zh-TW.html`), then a `> [!WARNING]` personal-experiment notice
2. Abstract (Background / Objective / Methods / Results / Conclusions), plus keywords
3. 1 Architecture (image, Mermaid details, control → code table)
4. 2 Research questions & hypotheses (RQ table; H1–H8)
5. 3 Methods (roles table, synthetic data, five-layer validation, measures and statistics)
6. 4 Results (Table: H, evidence, k/n, 95% CI, result; numbers copied from the Task 6 run with its date; screenshots)
7. 5 MCP API (endpoint, envelope, tool table)
8. 6 Running it (make targets)
9. 7 Credentials
10. 8 Threats to validity & limitations
11. Citation (bibtex plus CITATION.cff)
12. References
13. Repository layout
14. License

`index.html` follows the reference landing page: disclaimer, two cards (EN, zh), architecture image `docs/images/architecture.png`, and a footer linking the repo.

`CITATION.cff` has `title: "Defence in Depth for LLM Data Access: Validating Role-Based Access Control Behind an MCP Server"`. Use the same title in the reports' cite block and the bibtex key `minkuanishere2026retaillens`.

- [ ] **Step 1:** Write the files.
- [ ] **Step 2:** Check the links: every relative link in both READMEs and in `index.html` points to an existing file (`grep -o` the links, then `test -e`).
- [ ] **Step 3:** Run `make secrets-check`. Expected: it passes.
- [ ] **Step 4:** Commit: `git commit -m "Rewrite READMEs in academic style; add LICENSE, CITATION.cff, landing page"`.

### Task 8: Wrap-up

- [ ] Update the memory note `retaillens-status.md` (bilingual academic report, the new URL for zh, the landing page).
- [ ] Tell the user the numbers, any scenario failures, and that they need to run `git push`.

## References to use (both reports and READMEs)

1. Model Context Protocol specification (2025-06-18). https://modelcontextprotocol.io/specification
2. R. S. Sandhu, E. J. Coyne, H. L. Feinstein, C. E. Youman. Role-based access control models. *IEEE Computer*, 29(2):38–47, 1996.
3. D. F. Ferraiolo, R. Sandhu, S. Gavrila, D. R. Kuhn, R. Chandramouli. Proposed NIST standard for role-based access control. *ACM TISSEC*, 4(3):224–274, 2001.
4. OWASP GenAI Security Project. *OWASP Top 10 for LLM Applications 2025*. https://genai.owasp.org/llm-top-10/
5. K. Greshake et al. Not what you've signed up for: Compromising real-world LLM-integrated applications with indirect prompt injection. *AISec '23*, 2023. arXiv:2302.12173
6. D. E. Denning. Secure statistical databases with random sample queries. *ACM TODS*, 5(3):291–315, 1980.
7. E. B. Wilson. Probable inference, the law of succession, and statistical inference. *JASA*, 22(158):209–212, 1927.
8. J. A. Hanley, A. Lippman-Hand. If nothing goes wrong, is everything all right? *JAMA*, 249(13):1743–1745, 1983.
9. PostgreSQL Global Development Group. *PostgreSQL documentation: GRANT; default_transaction_read_only*. https://www.postgresql.org/docs/16/
10. Anthropic. *Claude Code* [software]. https://docs.claude.com/en/docs/claude-code
