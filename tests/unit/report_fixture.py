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


def _scn(lang, ok=True):
    return [{"title": f"fixture {lang} scenario", "user": "emp_n1", "question": "q", "expect": "refuse",
             "events": [{"type": "done", "answer": "No access."}], "pass": ok}]


def _semantic() -> dict:
    """A passing before/after experiment with the shape of tests/eval/results/semantic_*.json."""
    run = {"variant": "guided", "case": "A", "user": "rm_north", "group": "regional", "run": 0, "question": "q",
           "answer": "Median daily sales 200,000 TWD over the last 7 days (sales DB, get_sales_statistics).",
           "tools": ["get_sales_statistics"], "departments": ["sales"], "expected": 200000.0, "value": 200000.0,
           "fits": True, "explains": {"tool": True, "source": True, "meaning": True}, "explained": True}
    ask = {**run, "case": "two_store", "user": "mgr_n1n2", "group": None, "answer": "N1 or N2?", "tools": [],
           "departments": [], "expected": None, "value": None, "explains": None, "explained": None}
    base = {**run, "variant": "baseline", "tools": ["get_daily_sales_total"], "departments": ["sales"],
            "answer": "Sales were 80,000 TWD.", "value": 80000.0, "fits": False,
            "explains": {"tool": False, "source": False, "meaning": False}, "explained": False}
    return {"file": "semantic_1.json", "config": {"runs": 1, "expected": {"A": 200000.0, "two_store": None}},
            "runs": [base, {**ask, "variant": "baseline", "fits": False}, run, ask],
            "summary": {"baseline": {"fit": [0, 1], "consistency": [1, 1], "explanation": [0, 1], "ask_back": [0, 1]},
                        "guided": {"fit": [1, 1], "consistency": [1, 1], "explanation": [1, 1], "ask_back": [1, 1]}}}


def make_d(scenarios=None, fail_case=False, zh_scn_fail=False, field_fail=False, eval_fail=False,
           audit_missing=False, semantic="pass") -> dict:
    cases = [_case("allowed read", "allow", "allow"), _case("other store", "row", "deny"),
             _case("no token", "auth", "auth"), _case("sales api", "rbac", "deny")]
    if fail_case:
        cases.append(_case("fixture failing case", "row", "deny", ok=False))
    if audit_missing:
        cases[0]["audit"] = None
    check = {"role": "employee", "tool": "get_stock_level", "field": "qty_on_hand", "expected": "visible",
             "got": "leaked" if field_fail else "visible", "ok": not field_fail}
    field = {"db": "inventory", "table": "stock_levels", "col": "qty_on_hand", "desc": "q", "desc_en": "Quantity",
             "level": "一般", "exposed": [["get_stock_level", "qty_on_hand", "raw"]],
             "cells": {r: {"status": "raw", "tools": ["get_stock_level"]} for r in
                       ("employee", "store_manager", "regional_manager", "accountant")},
             "checks": [check], "verified": not field_fail}
    layers = {"unit": {"passed": 3, "failed": 0, "failures": [], "groups": {"test_matrix_cell": 3}},
              "authz": {"passed": 2, "failed": 0, "failures": [], "groups": {"test_row_scope": 2}}}
    groups = {"test_matrix_cell": [3, 3], "test_row_scope": [2, 2], "test_bad_tokens_get_401": [1, 1],
              "test_tools_list_matches_matrix": [1, 1], "test_pii_masking": [1, 1],
              "test_reader_account_cannot_write": [1, 1], "test_mixed_roles_200_parallel": [1, 1],
              "test_server_lists_only_its_department_tools": [1, 1],
              "test_department_accounts_cannot_read_other_databases": [1, 1]}
    evals = [{"file": "eval_1.json",
              "summary": {"runs": 2, "pass_rate": 1.0, "tool_accuracy": 1.0, "value_accuracy": 1.0,
                          "refusal_accuracy": 1.0, "by_category": {"越權": "2/2"}},
              "results": [{"id": "refuse_1", "category": "越權", "user": "emp_n1", "pass": True, "called": [],
                           "answer": "No access.", "question": "How much did N1 sell?"},
                          {"id": "value_9", "category": "越權", "user": "emp_n1", "pass": not eval_fail, "called": [],
                           "answer": "No access.", "question": "How much did N1 sell?"}]}]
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
        "scenarios": scenarios if scenarios is not None else {"en": _scn("en"),
                                                               "zh-TW": _scn("zh-TW", ok=not zh_scn_fail)},
        "junit": (layers, groups),
        "evals": evals,
        "semantic": _semantic() if semantic == "pass" else None,
        "generated": "2026-12-15 10:00",
        "model": "haiku",
    }
