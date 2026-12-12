import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("report_coverage", Path(__file__).parents[1] / "ci/report_coverage.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_high_overall_coverage_cannot_hide_low_api_coverage():
    report = {"files": {
        "service/logic.py": {"summary": {"num_statements": 900, "covered_lines": 900}},
        "service/api/routes.py": {"summary": {"num_statements": 100, "covered_lines": 60}},
    }}
    assert module.line_gates(report) == {"backend": 96, "API": 60}


def test_missing_api_measurement_fails_closed():
    assert module.line_gates({"files": {}}) == {"backend": 0, "API": 0}
