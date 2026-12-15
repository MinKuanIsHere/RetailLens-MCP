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


def test_failure_not_supported():
    en = build_html(make_d(fail_case=True), "en")
    assert "Not supported" in en and "fixture failing case" in en


def test_all_pass_supported():
    en = build_html(make_d(), "en")
    assert "Not supported" not in en
