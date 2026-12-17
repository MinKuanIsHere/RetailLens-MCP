"""Report pieces for the role-guided experiment: summary, H1–H4 status, P1–P8 prerequisites, figures."""
import re

from report.render import before_after_svg, build_html, experiment_hypotheses, experiment_summary, hypotheses
from tests.unit.report_fixture import make_d

SEM = {"summary": {
    "baseline": {"fit": [6, 20], "consistency": [2, 3], "explanation": [0, 20], "ask_back": [0, 5]},
    "guided": {"fit": [20, 20], "consistency": [3, 3], "explanation": [20, 20], "ask_back": [5, 5]},
}}


def test_experiment_summary_reads_counts():
    s = experiment_summary(SEM)
    assert s["baseline"]["fit"] == (6, 20) and s["guided"]["ask_back"] == (5, 5)


def test_experiment_summary_none_without_results():
    assert experiment_summary(None) is None


def test_h1_to_h4_supported_when_guided_passes_everything():
    hs = experiment_hypotheses(experiment_summary(SEM))
    assert [(h["id"], h["status"]) for h in hs] == [("H1", "yes"), ("H2", "yes"), ("H3", "yes"), ("H4", "yes")]


def test_h4_not_supported_on_a_single_unexplained_answer():
    sem = {"summary": {**SEM["summary"], "guided": {**SEM["summary"]["guided"], "explanation": [10, 20]}}}
    h4 = experiment_hypotheses(experiment_summary(sem))[3]
    assert (h4["id"], h4["status"]) == ("H4", "no")


def test_hypotheses_inconclusive_without_results():
    assert {h["status"] for h in experiment_hypotheses(None)} == {"partial"}


def test_hypotheses_are_h1_h4_then_p1_p8():
    ids = [h["id"] for h in hypotheses(make_d())]
    assert ids == ["H1", "H2", "H3", "H4"] + [f"P{i}" for i in range(1, 9)]


def test_prerequisite_table_renders_in_both_languages():
    for lang, cap in (("en", "Prerequisites"), ("zh-TW", "前提")):
        html = build_html(make_d(), lang)
        assert cap in html
        for i in range(1, 9):
            assert f"<b>P{i}</b>" in html, (lang, i)


def test_before_after_figure_labels_every_bar():
    svg = before_after_svg(experiment_summary(SEM), "en")
    for label in ("6/20", "20/20", "2/3", "3/3", "0/20", "0/5", "5/5"):
        assert label in svg
    assert "Before" in svg and "After" in svg


def test_before_after_figure_in_chinese():
    svg = before_after_svg(experiment_summary(SEM), "zh-TW")
    assert "改善前" in svg and "改善後" in svg


def test_figures_are_numbered_in_reading_order():
    html = build_html(make_d(), "en")
    order = [html.find(f"Figure {n}.") for n in (1, 2, 3, 4)]
    assert -1 not in order and order == sorted(order)
    for cap in ("Figure 1. Motivation", "Figure 2. Method", "Figure 3. Architecture", "Figure 4. Before and after"):
        assert cap in html


def test_report_uses_the_five_person_figures():
    html = build_html(make_d(), "en")
    assert len(re.findall(r'<svg[^>]*class="v2"', html)) == 3   # motivation, method, architecture
    assert "get_business_metric" not in html
