"""The semantic variant tells the agent to use get_business_metric and explain every number; the baseline does not."""
import pytest

from chat_backend.agent import system_prompt


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_semantic_prompt_has_rule_8_baseline_does_not(lang):
    semantic = system_prompt("rm_north", lang, variant="semantic")
    baseline = system_prompt("rm_north", lang, variant="baseline")
    assert "get_business_metric" in semantic and "NEEDS_CLARIFICATION" in semantic
    assert "get_business_metric" not in baseline and "NEEDS_CLARIFICATION" not in baseline


def test_default_variant_is_semantic():
    assert "get_business_metric" in system_prompt("rm_north")


def test_unknown_variant_rejected():
    with pytest.raises(ValueError):
        system_prompt("rm_north", "zh", variant="other")
