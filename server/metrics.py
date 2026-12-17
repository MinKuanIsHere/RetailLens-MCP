"""Metric registry lookup: turns output fields into explained definitions for meta.definitions."""
from pathlib import Path

import yaml

REGISTRY: dict[str, dict] = yaml.safe_load((Path(__file__).parent / "metrics.yaml").read_text(encoding="utf-8"))


def definitions(fields: dict[str, str]) -> dict[str, dict]:
    """{output_field: metric_id} → {output_field: {metric, statistic, unit, label, formula}}. Unknown ids raise KeyError."""
    return {field: {"metric": mid, **REGISTRY[mid]} for field, mid in fields.items()}
