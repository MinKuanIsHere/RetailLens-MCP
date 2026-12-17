"""Metric registry: every number the sales tools return can be explained."""
import pytest

from server.metrics import REGISTRY, definitions


def test_every_metric_has_bilingual_label_and_formula():
    assert REGISTRY
    for mid, m in REGISTRY.items():
        assert m["statistic"] in {"sum", "mean", "median", "count", "max", "min", "ratio"}, mid
        assert m["label"]["en"] and m["label"]["zh"] and m["formula"]["en"] and m["formula"]["zh"], mid


def test_definitions_maps_fields():
    d = definitions({"avg_daily_sales": "avg_daily_sales", "period_total": "sales_total"})
    assert d["avg_daily_sales"]["statistic"] == "mean"
    assert d["period_total"]["metric"] == "sales_total"


def test_unknown_metric_raises():
    with pytest.raises(KeyError):
        definitions({"x": "nope"})
