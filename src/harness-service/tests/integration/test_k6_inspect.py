"""Opt-in validation by real k6; does not run the HTTP workload."""

import json
import os
import subprocess
import uuid

import pytest

from atlas_harness.executor.k6.renderer import render_script


pytestmark = [
    pytest.mark.docker,
    pytest.mark.skipif(
        os.environ.get("ATLAS_K6_TESTS") != "1",
        reason="Set ATLAS_K6_TESTS=1 to inspect generated scripts with Docker/k6",
    ),
]


def test_real_k6_accepts_generated_script(execution_input):
    # Keep the validation runtime reproducible. Override explicitly when testing
    # another version; production execution must use an agreed pinned image too.
    image = os.environ.get("ATLAS_K6_IMAGE", "grafana/k6:1.0.0")
    name = "atlas-k6-inspect-" + uuid.uuid4().hex
    try:
        completed = subprocess.run(
            [
                "docker", "run", "--rm", "--interactive", "--name", name,
                "--network", "none", image,
                "inspect", "--execution-requirements", "-",
            ],
            input=render_script(execution_input),
            capture_output=True,
            text=True,
            timeout=180,
        )
        assert completed.returncode == 0, completed.stderr
        inspected = json.loads(completed.stdout)
        scenario = inspected["scenarios"]["experiment"]
        assert scenario["executor"] == "constant-arrival-rate"
        assert scenario["rate"] == 100
        assert scenario["maxVUs"] == 20
    finally:
        # Also clean up this test's container after an assertion or CLI timeout.
        subprocess.run(
            ["docker", "rm", "--force", name],
            capture_output=True,
            timeout=15,
        )
