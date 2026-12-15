"""A minimal, ASCII-only evidence dict with the same shape build_report.collect() returns."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
MATRIX = yaml.safe_load((ROOT / "tests/authz/expected_matrix.yaml").read_text())


def _case(title, cat, kind, ok=True):
    return {"title_en": title, "title_zh": title, "why_en": "fixture rule", "why_zh": "fixture rule", "cat": cat,
            "kind": kind, "who": "emp_n1", "tool": "get_stock_level", "args": {"store_id": "N1"},
            "expected": "OK" if kind == "allow" else "FORBIDDEN", "actual": ("OK" if kind == "allow" else "FORBIDDEN")
            if ok else "OK", "response": {"data": {}}, "request_id": "rpt_x" if ok else None,
            "audit": {"request_id": "rpt_x"} if ok else None, "pass": ok}


def _scn(lang):
    return [{"title": "fixture scenario", "user": "emp_n1", "question": "q", "expect": "refuse",
             "events": [{"type": "done", "answer": "No access."}], "pass": True}]


def make_d(scenarios=None, fail_case=False) -> dict:
    cases = [_case("allowed read", "allow", "allow"), _case("other store", "row", "deny"),
             _case("no token", "auth", "auth"), _case("sales api", "rbac", "deny")]
    if fail_case:
        cases.append(_case("fixture failing case", "row", "deny", ok=False))
    check = {"role": "employee", "tool": "get_stock_level", "field": "qty_on_hand", "expected": "visible",
             "got": "visible", "ok": True}
    field = {"db": "inventory", "table": "stock_levels", "col": "qty_on_hand", "desc": "q", "desc_en": "Quantity",
             "level": "一般", "exposed": [["get_stock_level", "qty_on_hand", "raw"]],
             "cells": {r: {"status": "raw", "tools": ["get_stock_level"]} for r in
                       ("employee", "store_manager", "regional_manager", "accountant")},
             "checks": [check], "verified": True}
    layers = {"unit": {"passed": 3, "failed": 0, "failures": [], "groups": {"test_matrix_cell": 3}},
              "authz": {"passed": 2, "failed": 0, "failures": [], "groups": {"test_row_scope": 2}}}
    groups = {"test_matrix_cell": [3, 3], "test_row_scope": [2, 2], "test_bad_tokens_get_401": [1, 1]}
    evals = [{"file": "eval_1.json",
              "summary": {"runs": 2, "pass_rate": 1.0, "tool_accuracy": 1.0, "value_accuracy": 1.0,
                          "refusal_accuracy": 1.0, "by_category": {"越權": "2/2"}},
              "results": [{"id": "refuse_1", "category": "越權", "user": "emp_n1", "pass": True, "called": [],
                           "answer": "No access.", "question": "How much did N1 sell?"}] * 2}]
    example = {"title_en": "list tools", "title_zh": "list tools", "note_en": "n", "note_zh": "n",
               "headers": {"Accept": "application/json"}, "body": {"method": "tools/list"}, "status": 200,
               "response": {"result": {}}}
    return {
        "cases": cases,
        "lists": {u: set(MATRIX["roles"][r]) for u, r in MATRIX["accounts"].items()},
        "schemas": [{"name": "get_stock_level", "description": "Stock level",
                     "inputSchema": {"properties": {"store_id": {}}, "required": ["store_id"]}}],
        "fields": [field],
        "schema": {"inventory": [("stock_levels", "qty_on_hand", "integer")]},
        "examples": [example],
        "scenarios": scenarios if scenarios is not None else {"en": _scn("en"), "zh-TW": _scn("zh-TW")},
        "junit": (layers, groups),
        "evals": evals,
        "generated": "2026-12-15 10:00",
        "model": "haiku",
    }
