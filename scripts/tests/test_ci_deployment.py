"""Release safety checks: no cloud access, application rollouts or new workload tests."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

from alembic.script import ScriptDirectory
import pytest

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = ROOT / "shared/persistence/atlas_persistence/migrations"
HEADS = list(ScriptDirectory(str(MIGRATIONS)).get_heads())
spec = importlib.util.spec_from_file_location("check_release", ROOT / "scripts/ci/check_release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)
READY = {"status": "ready", "auth_mode": "google", "stubbed_services": []}


@pytest.mark.parametrize("count", [-1, True, "0", None, 1])
def test_campaign_count_must_be_a_nonnegative_integer_equal_to_zero(count):
    with pytest.raises(ValueError):
        release.check(READY, {"active_campaigns": count}, {"revisions": HEADS}, MIGRATIONS)


@pytest.mark.parametrize("revisions", [[], None, "0002_google_sign_in", ["0001_initial"], ["future_revision"]])
def test_missing_behind_and_ahead_database_revisions_are_rejected(revisions):
    with pytest.raises(ValueError):
        release.check(READY, {"active_campaigns": 0}, {"revisions": revisions}, MIGRATIONS)


def test_guard_uses_incoming_migrations_instead_of_running_image_head(tmp_path):
    versions = tmp_path / "versions"
    versions.mkdir()
    (versions / "a.py").write_text("revision = 'a'\ndown_revision = None\n")
    (versions / "b.py").write_text("revision = 'b'\ndown_revision = 'a'\n")
    with pytest.raises(ValueError, match="do not match"):
        release.check(READY, {"active_campaigns": 0}, {"revisions": ["a"]}, tmp_path)
    release.check(READY, {"active_campaigns": 0}, {"revisions": ["b"]}, tmp_path)


@pytest.mark.parametrize(
    "scenario",
    [
        "success",
        "active",
        "dev_auth",
        "stale_schema",
        "missing_schema_endpoint",
        "invalid_json",
        "invalid_digest",
        "rollout_failure",
        "health_failure",
    ],
)
def test_rollout_preflights_fail_before_mutation_and_rollbacks_restore_images(tmp_path, scenario):
    """Exercise the actual shell entrypoint with a fake API server CLI, including command ordering."""
    binary = tmp_path / "bin"
    binary.mkdir()
    kubectl = binary / "kubectl"
    kubectl.write_text(f"#!{sys.executable}\n" + """
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
scenario = os.environ['SCENARIO']
with open('calls.jsonl', 'a') as f:
    f.write(json.dumps(args) + '\\n')
if 'exec' in args:
    raise SystemExit('pod exec must never be used')
if '--raw' in args:
    path = args[-1]
    if path.endswith('/readyz/campaigns'):
        print('broken' if scenario == 'invalid_json' else json.dumps(
            {'active_campaigns': 1 if scenario == 'active' else 0}))
    elif path.endswith('/readyz/schema'):
        if scenario == 'missing_schema_endpoint': sys.exit(1)
        print(json.dumps({'revisions': ['old'] if scenario == 'stale_schema'
            else json.loads(os.environ['SCHEMA_HEADS'])}))
    elif path.endswith('/healthz'):
        print(json.dumps({'status': 'bad' if scenario == 'health_failure' else 'ok'}))
    else:
        print(json.dumps({'status': 'ready', 'auth_mode': 'dev' if scenario == 'dev_auth' else 'google',
            'stubbed_services': []}))
elif 'get' in args and 'deployment' in args:
    print('registry/previous@sha256:' + 'b' * 64)
elif 'rollout' in args and scenario == 'rollout_failure' and not Path('failed-once').exists():
    Path('failed-once').touch()
    sys.exit(1)
""")
    kubectl.chmod(0o755)
    images = [
        {"name": f"us-east1-docker.pkg.dev/project/images/atlas-{name}:commit", "digest": "sha256:" + "a" * 64}
        for name in ("harness", "agents", "coordinator", "frontend")
    ]
    if scenario == "invalid_digest":
        images[0]["digest"] = "invalid"
    build = tmp_path / "build.json"
    build.write_text(json.dumps({"status": "SUCCESS", "results": {"images": images}}))
    env = {
        **os.environ,
        "PATH": str(binary) + os.pathsep + os.environ["PATH"],
        "SCENARIO": scenario,
        "SCHEMA_HEADS": json.dumps(HEADS),
        "GCP_REGION": "us-east1",
        "GCP_PROJECT": "project",
        "IMAGE_REPOSITORY": "images",
        "GITHUB_SHA": "commit",
        "ATLAS_DEPLOY_PYTHON": sys.executable,
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
    }
    result = subprocess.run(
        ["bash", str(ROOT / "scripts/ci/deploy_gke.sh"), str(build)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    log = tmp_path / "calls.jsonl"
    calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    updates = [c for c in calls if "set" in c and "image" in c]
    assert not any("exec" in c for c in calls)
    if scenario == "success":
        assert result.returncode == 0, result.stderr
        assert len(updates) == 4
        schema_index = next(i for i, c in enumerate(calls) if c[-1].endswith("/readyz/schema"))
        assert schema_index < calls.index(updates[0])
    else:
        assert result.returncode != 0
        if scenario in ("rollout_failure", "health_failure"):
            assert any("registry/previous@sha256:" in c[-1] for c in updates)
        else:
            assert not updates
