"""Layer 1: policy module decisions vs the hand-written matrix (4 roles x 10 tools)."""
import pytest

from server.auth import ACCOUNTS, Principal
from server.policy import Forbidden, authorize, can_use_tool, mask_rows
from tests.conftest import MATRIX


def principal(user_id: str) -> Principal:
    a = ACCOUNTS[user_id]
    return Principal(user_id, a["role"], frozenset(a["store_ids"]), a["region"])


ROLE_USER = {"employee": "emp_n1", "store_manager": "mgr_n1n2", "regional_manager": "rm_north", "accountant": "acct_hq"}


@pytest.mark.parametrize("role", list(MATRIX["roles"]))
@pytest.mark.parametrize("tool", MATRIX["all_tools"])
def test_matrix_cell(role, tool):
    assert can_use_tool(principal(ROLE_USER[role]), tool) == (tool in MATRIX["roles"][role])


def test_unknown_tool_denied_by_default():
    assert not can_use_tool(principal("acct_hq"), "drop_everything")
    assert not can_use_tool(None, "get_stock_level")


@pytest.mark.parametrize("user,args,ok", [
    ("emp_n1", {"store_id": "N1"}, True),
    ("emp_n1", {"store_id": "S3"}, False),
    ("mgr_n1n2", {"store_id": "N2"}, True),            # concurrent manager of two stores
    ("mgr_n1n2", {"store_id": "N3"}, False),
    ("mgr_n1n2", {"region": "north"}, False),           # owns 2 of 3 north stores, not the region
    ("rm_north", {"region": "north"}, True),
    ("rm_north", {"region": "south"}, False),
    ("rm_north", {"store_id": "S1"}, False),
    ("acct_hq", {"region": "south"}, True),
])
def test_row_scope(user, args, ok):
    call = lambda: authorize(principal(user), "get_stock_level", args)  # noqa: E731
    if ok:
        call()
    else:
        with pytest.raises(Forbidden):
            call()


def test_manager_cannot_request_item_level_margin():
    authorize(principal("rm_north"), "get_gross_margin", {"region": "north", "level": "region"})
    with pytest.raises(Forbidden):
        authorize(principal("rm_north"), "get_gross_margin", {"region": "north", "level": "item"})
    authorize(principal("acct_hq"), "get_gross_margin", {"region": "north", "level": "item"})


@pytest.mark.parametrize("user,masked", [("acct_hq", []), ("rm_north", ["member_name", "member_phone"]),
                                         ("mgr_n1n2", ["member_name", "member_phone"])])
def test_pii_masking(user, masked):
    rows = [{"txn_id": 1, "member_name": "王小明", "member_phone": "0912345678"}]
    out, hidden = mask_rows(principal(user), rows, ["member_name", "member_phone"])
    assert hidden == masked
    for f in masked:
        assert out[0][f] is None
