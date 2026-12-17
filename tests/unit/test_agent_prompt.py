"""The guided variant tells the agent to follow role guidance, ask back, and state tool, source and
meaning; the baseline keeps rules 1-7 only. Tool events keep the department server they went to."""
import pytest

from chat_backend.agent import _translate, mcp_config, system_prompt


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_guided_prompt_has_rule_8(lang):
    guided = system_prompt("rm_north", lang, variant="guided")
    baseline = system_prompt("rm_north", lang, variant="baseline")
    assert "meta.source" in guided and "meta.definitions" in guided
    assert "meta.source" not in baseline and "\n8." not in baseline


def test_rule_8_never_names_a_tool():
    """Tool choice stays with the agent: the prompt points at guidance, not at a tool."""
    assert "get_business_metric" not in system_prompt("rm_north", "zh", variant="guided")


def test_default_variant_is_guided():
    assert "meta.source" in system_prompt("rm_north")


def test_unknown_variant_rejected():
    with pytest.raises(ValueError):
        system_prompt("rm_north", "zh", variant="semantic")


def test_translate_keeps_department():
    ev = {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "t1", "name": "mcp__fin__get_gross_margin", "input": {}}]}}
    names = {}
    (out,) = _translate(ev, names)
    assert (out["name"], out["department"]) == ("get_gross_margin", "fin")
    res = {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": "t1", "content": '{"data": 1}'}]}}
    (r,) = _translate(res, names)
    assert (r["name"], r["department"]) == ("get_gross_margin", "fin")


def test_init_lists_tools_of_all_three_servers():
    ev = {"type": "system", "subtype": "init", "model": "m",
          "mcp_servers": [{"name": d, "status": "connected"} for d in ("ops", "sales", "fin")],
          "tools": ["mcp__ops__get_stock_level", "mcp__fin__get_store_opex", "Bash"]}
    (out,) = _translate(ev, {})
    assert out["tools"] == ["get_stock_level", "get_store_opex"]
    assert out["mcp_status"] == {"ops": "connected", "sales": "connected", "fin": "connected"}


@pytest.mark.parametrize("variant", ["guided", "baseline"])
def test_mcp_config_has_three_department_servers(variant):
    servers = mcp_config("tok", variant)["mcpServers"]
    assert set(servers) == {"ops", "sales", "fin"}
    assert all(s["headers"]["Authorization"] == "Bearer tok" for s in servers.values())
    assert len({s["url"] for s in servers.values()}) == 3
