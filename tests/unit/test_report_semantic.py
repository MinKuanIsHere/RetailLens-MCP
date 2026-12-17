"""Report pieces for the metric-semantics experiment: summary, H9/H10 status, before/after figure."""
from report.render import before_after_svg, semantic_hypotheses, semantic_summary

SEM = {"summary": {
    "baseline": {"annotation": [21, 45], "consistency": [6, 9], "conformance": [15, 60]},
    "semantic": {"annotation": [45, 45], "consistency": [9, 9], "conformance": [60, 60]},
}}


def test_semantic_summary_reads_counts():
    s = semantic_summary(SEM)
    assert s["baseline"]["annotation"] == (21, 45) and s["semantic"]["conformance"] == (60, 60)


def test_semantic_summary_none_without_results():
    assert semantic_summary(None) is None


def test_h9_h10_supported_when_semantic_passes_everything():
    h9, h10 = semantic_hypotheses(semantic_summary(SEM))
    assert (h9["id"], h9["status"], h10["id"], h10["status"]) == ("H9", "yes", "H10", "yes")


def test_h9_not_supported_on_a_single_miss():
    sem = {"summary": {**SEM["summary"], "semantic": {**SEM["summary"]["semantic"], "annotation": [44, 45]}}}
    h9, _ = semantic_hypotheses(semantic_summary(sem))
    assert h9["status"] == "no"


def test_h9_h10_inconclusive_without_results():
    h9, h10 = semantic_hypotheses(None)
    assert h9["status"] == "partial" and h10["status"] == "partial"


def test_before_after_figure_labels_every_bar():
    svg = before_after_svg(semantic_summary(SEM), "en")
    for label in ("21/45", "45/45", "6/9", "9/9", "15/60", "60/60"):
        assert label in svg
    assert "Before" in svg and "After" in svg


def test_before_after_figure_in_chinese():
    svg = before_after_svg(semantic_summary(SEM), "zh-TW")
    assert "改善前" in svg and "改善後" in svg
