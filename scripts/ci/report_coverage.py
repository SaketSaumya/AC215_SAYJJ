"""Turn pytest-cov JSON into a job summary and a record of remaining coverage gaps."""

import json
import os
from pathlib import Path


def main() -> None:
    source = Path("reports/coverage.json")
    if not source.exists():
        raise SystemExit("No coverage report was produced; inspect the test failure above.")
    report = json.loads(source.read_text())
    total = report["totals"]
    line_percent = 100 * total["covered_lines"] / total["num_statements"] if total["num_statements"] else 100
    metric = "line + branch" if report.get("meta", {}).get("branch_coverage") else "line"
    summary = (
        f"Backend {metric} coverage: **{total['percent_covered']:.2f}%** (required: 70%).\n"
        f"Line coverage: **{line_percent:.2f}%** "
        f"({total['covered_lines']}/{total['num_statements']} lines).\n\n"
        "Download backend-reports for JUnit results, HTML coverage and coverage-gaps.md.\n"
    )
    gaps = [
        "# Backend coverage gaps\n",
        summary,
        "These functions have unexecuted lines in this run. External services may be mocked even in covered code.\n",
        "| Module | Coverage | Functions with missing lines |",
        "| --- | --- | --- |",
    ]
    for name, data in sorted(report["files"].items()):
        if not data["missing_lines"]:
            continue
        functions = [
            f"`{function or '<module>'}`"
            for function, detail in data.get("functions", {}).items()
            if detail["missing_lines"]
        ]
        gaps.append(f"| `{name}` | {data['summary']['percent_covered']:.2f}% | {', '.join(functions)} |")
    Path("reports/coverage-gaps.md").write_text("\n".join(gaps) + "\n")
    if destination := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(destination, "a") as output:
            output.write(summary)
    print(summary)


if __name__ == "__main__":
    main()
