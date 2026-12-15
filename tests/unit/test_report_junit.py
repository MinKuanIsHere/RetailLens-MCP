from report.build_report import junit

XML = """<?xml version="1.0"?><testsuites><testsuite>
<testcase classname="tests.unit.test_policy" name="test_matrix_cell[a]"/>
<testcase classname="tests.unit.test_report_stats" name="test_fmt"/>
<testcase classname="tests.authz.test_integration" name="test_row_scope[x]"/>
</testsuite></testsuites>"""


def test_report_generator_tests_are_not_counted_as_validation(tmp_path):
    p = tmp_path / "junit.xml"
    p.write_text(XML)
    layers, groups = junit(p)
    assert layers["unit"]["passed"] == 1
    assert "test_fmt" not in groups
    assert sum(L["passed"] for L in layers.values()) == 2
