import re

from report.render import build_html
from tests.unit.report_fixture import make_d

CJK = re.compile(r"[一-鿿]")
SECTIONS = ("abstract", "intro", "methods", "results", "discussion", "limits", "conclusion", "refs", "app-a", "app-f")


def nums(html: str) -> list[str]:
    return sorted(re.findall(r"\d+/\d+|\[\d\.\d{3}, \d\.\d{3}\]", html))


def test_both_langs_render():
    d = make_d()
    en, zh = build_html(d, "en"), build_html(d, "zh-TW")
    assert '<html lang="en"' in en and '<html lang="zh-Hant"' in zh
    for sid in SECTIONS:
        assert f'id="{sid}"' in en and f'id="{sid}"' in zh


def test_en_has_no_untranslated_text():
    # The language switch is the one place the English page names the other language in its own script.
    html = re.sub(r'<a class="lang"[^>]*>.*?</a>', "", build_html(make_d(), "en"))
    m = CJK.search(html)
    assert m is None, html[max(0, m.start() - 80):m.start() + 40]


def test_numbers_identical_across_langs():
    d = make_d()
    assert nums(build_html(d, "en")) == nums(build_html(d, "zh-TW"))


def test_no_agent_run_renders():
    d = make_d(scenarios={"en": [], "zh-TW": []})
    assert "skipped" in build_html(d, "en") and "略過" in build_html(d, "zh-TW")


def section(html: str, sid: str) -> str:
    start = html.index(f'id="{sid}"')
    return html[start:html.index("</section>", start)]


def test_failure_not_supported():
    en = build_html(make_d(fail_case=True), "en")
    assert "Not supported" in en and "fixture failing case" in section(en, "limits")


FAILURES = {"fail_case": "fixture failing case", "zh_scn_fail": "fixture zh-TW scenario",
            "field_fail": "qty_on_hand", "eval_fail": "value_9", "audit_missing": "allowed read"}


def test_every_failure_kind_is_listed_in_limits_in_both_languages():
    for flag, marker in FAILURES.items():
        d = make_d(**{flag: True})
        for lang in ("en", "zh-TW"):
            lim = section(build_html(d, lang), "limits")
            assert marker in lim, (flag, lang)
            assert "every check in this run passed" not in lim and "本次執行的所有檢查皆通過" not in lim, (flag, lang)


def test_summary_does_not_claim_success_when_a_hypothesis_fails():
    for flag in FAILURES:
        en = build_html(make_d(**{flag: True}), "en")
        assert "held under every test" not in en and "in every test run here" not in en, flag
        zh = build_html(make_d(**{flag: True}), "zh-TW")
        assert "通過全部測試" not in zh and "在本實驗所有測試中" not in zh, flag


def test_summary_claims_success_only_when_all_supported():
    assert "held under every test" in build_html(make_d(), "en")


def test_all_pass_supported():
    en = build_html(make_d(), "en")
    assert "Not supported" not in en
