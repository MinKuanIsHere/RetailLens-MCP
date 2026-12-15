# Academic-style bilingual report and README — design

Date: 2026-12-15 · Status: approved 2026-12-15

## Intent

Rewrite RetailLens MCP's documentation in the academic style of the author's
`litellm-guardrail-lab` project: English first, Traditional Chinese second. No new
experiments: only how the existing experiment is reported changes.

## Decisions (made by the user)

- The report switches from the manager format ("claims → evidence") to an academic one.
- The report comes in two complete versions: English `report/report.html` and Chinese `report/report.zh-TW.html`.
- `make report` may be re-run on this machine (Docker plus the `claude` CLI, with agent scenarios included).
- MIT license.
- The existing URL `/report/report.html` stays the same, and a new landing page is added.

## Goals

1. **README.md (EN) / README.zh-TW.md (zh)** follow the reference structure:
   - a warning box and a structured abstract (Background / Objective / Methods / Results / Conclusions) with keywords
   - 1 Architecture
   - 2 Research questions & hypotheses (C1–C8 rewritten as H1–H8)
   - 3 Methods (system, synthetic dataset, five-layer validation design, measures, statistics)
   - 4 Results (table with Wilson 95% CIs)
   - 5 Running it
   - 6 Threats to validity & limitations
   - Citation, References, Repository layout, License
2. **The report** uses an academic structure:
   - Abstract
   - 1 Introduction (motivation, related work, RQs)
   - 2 Methods (2.1 system & enforcement points, 2.2 roles & policy, 2.3 synthetic data, 2.4 validation design (five layers), 2.5 measures, 2.6 statistical analysis, 2.7 software & reproducibility)
   - 3 Results (3.1–3.8 one per hypothesis, plus a hypothesis evaluation table)
   - 4 Discussion
   - 5 Limitations / threats to validity
   - 6 Conclusion
   - How to cite, References
   - Appendices: API catalog, column-visibility matrices, live case audit trail, agent transcripts, MCP request/response examples, eval history including failures
   - Figures and tables are numbered.
3. **Statistics** are honest about what 100% pass rates mean:
   - Each pass rate gets a Wilson 95% CI (e.g. 132/132 → lower bound ≈ 0.97; 10/10 → ≈ 0.72).
   - The rule of three explains what zero observed failures can and cannot rule out.
   - No hypothesis tests are invented: there is no ablation here.
4. **New files:**
   - `LICENSE` (MIT)
   - `CITATION.cff`
   - root `index.html` landing page with EN/zh cards and a disclaimer. Pages serves `main:/`, so it appears at `https://minkuanishere.github.io/RetailLens-MCP/`
5. **README screenshots** are re-captured from the English report.

## Non-goals and anti-goals

- No mitigation for aggregate inference. It stays documented only (an earlier decision by the user).
- No new tests or eval questions.
- No numbers typed by hand into the reports: every result still comes from a real run, and the generator keeps that rule.
- No overclaiming. A 100% pass rate on author-written tests and synthetic data is evidence of feasibility, not proof of security.

## Approach

**Collect the evidence once and render it twice.** `build_report.py` keeps its single
evidence-collection pass: pytest JUnit, live cases, field matrix, agent scenarios and
the audit log. `build_html(d, lang)` is then called for `en` and `zh-TW`, and every
piece of narrative text and every label comes from a small `t(en, zh)` helper or from
per-language dicts (ROLE_NAME, CELL labels, LIVE_CASES titles, and so on).

Alternatives rejected:

- Two separate generators: duplicated logic that would drift apart.
- Translating the HTML after it is generated: not reproducible.

**Agent transcripts (user decision).** The 7 scenarios run twice: once with English
questions for the English report, and once with Chinese questions for the Chinese
report. Each scenario's pass check (tool calls / FORBIDDEN / masked_fields) is
language-independent and applies to both runs. Each report shows its own language's
transcripts. Results are reported per language (e.g. 7/7 EN, 7/7 zh). A failure in
either language is kept and shown, never removed.

## Statistics details

- Wilson score interval for every k/n reported (tests per layer, live cases, field
  checks, concurrency, audit trace, eval).
- Rule of three: with 0 failures in n trials, the upper 95% bound on the failure rate
  is ≈ 3/n.
- Units: the concurrency test is 200 requests but is reported as a single test, so the
  independence caveat is stated.

## References (planned)

1. MCP specification
2. Sandhu et al. 1996, role-based access control models
3. Ferraiolo et al. 2001, proposed NIST standard for RBAC
4. OWASP Top 10 for LLM Applications 2025
5. Greshake et al. 2023, indirect prompt injection
6. Denning 1980 / Adam & Wortmann 1989, inference control in statistical databases
7. Wilson 1927
8. Hanley & Lippman-Hand 1983, rule of three
9. PostgreSQL GRANT documentation
10. Anthropic Claude Code / Claude Haiku

## Left to the builder

- Exact wording, and the section numbering inside the appendices.
- CSS (keep the existing look, add figure/table captions and dark mode if cheap).
- Which `snapshots.py` selectors map to the new layout.

## Verification

- `make report` succeeds. Both HTML files are produced and contain identical numbers.
- `make secrets-check` passes.
- The snapshots are regenerated.
- The README links resolve (`report/report.html`, `report/report.zh-TW.html`, `index.html`).
- Commit locally. The user pushes, because `git push` is blocked for Claude here.
