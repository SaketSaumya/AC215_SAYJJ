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


@pytest.mark.parametrize("scenario", [
    "success", "active", "dev_auth", "stale_schema", "missing_schema_endpoint",
    "invalid_json", "invalid_digest", "rollout_failure", "health_failure",
    "transient_connection", "transient_json", "transient_readiness", "post_dev_auth", "post_stubs",
    "connection_failure", "rollback_failure", "ambiguous_mutation", "post_forbidden",
    "cloud_failure", "cloud_rollback_failure",
])
def test_rollout_preflights_fail_before_mutation_and_rollbacks_restore_images(tmp_path, scenario):
    """Exercise the actual shell entrypoint with a fake API server CLI, including command ordering."""
    binary = tmp_path / "bin"
    binary.mkdir()
    kubectl = binary / "kubectl"
    kubectl.write_text(f"#!{sys.executable}\n" + '''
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
    if 'frontend:3000' in path:
        if scenario == 'post_forbidden':
            print('Forbidden', file=sys.stderr); sys.exit(1)
        if scenario == 'connection_failure':
            sys.exit(1)
        transient = scenario in ('transient_connection', 'transient_json', 'transient_readiness')
        if transient and not Path('transient').exists():
            if scenario != 'transient_readiness' or path.endswith('/readyz'):
                Path('transient').touch()
                if scenario == 'transient_connection':
                    print('connection refused', file=sys.stderr); sys.exit(1)
                if scenario == 'transient_json': print('not json'); sys.exit(0)
                print(json.dumps({'status': 'starting', 'auth_mode': 'google', 'stubbed_services': []})); sys.exit(0)
        if path.endswith('/readyz') and scenario in ('post_dev_auth', 'post_stubs'):
            print(json.dumps({'status': 'ready', 'auth_mode': 'dev' if scenario == 'post_dev_auth' else 'google',
                              'stubbed_services': ['agents'] if scenario == 'post_stubs' else []}))
            sys.exit(0)
    if path.endswith('/readyz/campaigns'):
        count = 1 if scenario == 'active' else 0
        print('broken' if scenario == 'invalid_json' else json.dumps({'active_campaigns': count}))
    elif path.endswith('/readyz/schema'):
        if scenario == 'missing_schema_endpoint': sys.exit(1)
        heads = ['old'] if scenario == 'stale_schema' else json.loads(os.environ['SCHEMA_HEADS'])
        print(json.dumps({'revisions': heads}))
    elif path.endswith('/healthz'):
        print(json.dumps({'status': 'bad' if scenario == 'health_failure' else 'ok'}))
    else:
        auth = 'dev' if scenario == 'dev_auth' else 'google'
        print(json.dumps({'status': 'ready', 'auth_mode': auth, 'stubbed_services': []}))
elif 'get' in args and 'deployment' in args:
    state = json.loads(Path('images.json').read_text()) if Path('images.json').exists() else {}
    print(state.get(args[args.index('deployment') + 1], 'registry/previous@sha256:' + 'b' * 64))
elif 'set' in args or 'patch' in args:
    state = json.loads(Path('images.json').read_text()) if Path('images.json').exists() else {}
    if 'set' in args:
        name, image = args[-1].split('=', 1)
    else:
        container = json.loads(Path(args[-1]).read_text())['spec']['template']['spec']['containers'][0]
        name, image = container['name'], container['image']
    if scenario == 'rollback_failure' and 'registry/previous' in image and name == 'atlas-harness':
        sys.exit(1)
    state[name] = image
    Path('images.json').write_text(json.dumps(state))
    if scenario == 'ambiguous_mutation' and not Path('failed-once').exists():
        Path('failed-once').touch(); sys.exit(1)
elif ('rollout' in args and not Path('failed-once').exists()
      and (scenario == 'rollout_failure'
           or (scenario == 'rollback_failure' and 'deployment/atlas-frontend' in args))):
    Path('failed-once').touch()
    sys.exit(1)
''')
    kubectl.chmod(0o755)
    if scenario.startswith('cloud_'):
        python = binary / 'python3'
        python.write_text(f"#!{sys.executable}\n" + '''
import json, os, sys
from pathlib import Path
if sys.argv[1].endswith('/deploy_cloud_run.py'):
    action = sys.argv[2]
    with open('calls.jsonl', 'a') as output:
        output.write(json.dumps(['cloud_run', action]) + '\\n')
    if action == 'deploy':
        Path('reports/cloud-run-release.json').write_text('{}')
        sys.exit(1)
    if action == 'rollback' and os.environ['SCENARIO'] == 'cloud_rollback_failure':
        sys.exit(1)
    sys.exit(0)
os.execv(sys.executable, [sys.executable, *sys.argv[1:]])
''')
        python.chmod(0o755)
    images = [{"name": f"us-east1-docker.pkg.dev/project/images/atlas-{name}:commit",
               "digest": "sha256:" + "a" * 64} for name in ("harness", "agents", "coordinator", "frontend")]
    if scenario == "invalid_digest":
        images[0]["digest"] = "invalid"
    build = tmp_path / "build.json"
    build.write_text(json.dumps({"status": "SUCCESS", "results": {"images": images}}))
    env = {**os.environ, "PATH": str(binary) + os.pathsep + os.environ["PATH"],
           "SCENARIO": scenario, "SCHEMA_HEADS": json.dumps(HEADS),
           "CLOUD_RUN_SERVICE": "atlas-frontend" if scenario.startswith("cloud_") else "",
           "GCP_REGION": "us-east1", "GCP_PROJECT": "project", "IMAGE_REPOSITORY": "images",
           "GITHUB_SHA": "commit", "ATLAS_DEPLOY_PYTHON": sys.executable,
           "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
           "ATLAS_POST_ROLLOUT_TIMEOUT_SECONDS": "1", "ATLAS_POST_ROLLOUT_INTERVAL_SECONDS": "0.02"}
    result = subprocess.run(["bash", str(ROOT / "scripts/ci/deploy_gke.sh"), str(build)],
                            cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
    log = tmp_path / "calls.jsonl"
    calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    updates = [c for c in calls if ("set" in c and "image" in c) or "patch" in c]
    assert not any("exec" in c for c in calls)
    if scenario in ("success", "transient_connection", "transient_json", "transient_readiness"):
        assert result.returncode == 0, result.stderr
        assert len(updates) == 4
        patch = json.loads((tmp_path / "reports/frontend-release-patch.json").read_text())
        container = patch["spec"]["template"]["spec"]["containers"][0]
        assert container["name"] == "atlas-frontend"
        assert container["image"].endswith("@sha256:" + "a" * 64)
        assert container["readinessProbe"]["httpGet"] == {"path": "/", "port": 3000}
        attempt_lines = (tmp_path / "reports/post-check-attempts.jsonl").read_text().splitlines()
        attempts = [json.loads(line) for line in attempt_lines]
        assert attempts[-1]["result"] == "success"
        assert len(attempts) == (1 if scenario == "success" else 2)
        schema_index = next(i for i, c in enumerate(calls) if c[-1].endswith('/readyz/schema'))
        assert schema_index < calls.index(updates[0])
    else:
        assert result.returncode != 0
        if scenario in ("rollout_failure", "health_failure", "connection_failure", "post_dev_auth", "post_stubs",
                        "rollback_failure", "ambiguous_mutation", "post_forbidden",
                        "cloud_failure", "cloud_rollback_failure"):
            assert any("registry/previous@sha256:" in c[-1] for c in updates)
        else:
            assert not updates
        if scenario in ("post_dev_auth", "post_stubs", "post_forbidden"):
            attempts = (tmp_path / "reports/post-check-attempts.jsonl").read_text().splitlines()
            assert len(attempts) == 1, "Unsafe production settings must not be retried"

    if scenario.startswith('cloud_'):
        assert [c[1] for c in calls if c[0] == 'cloud_run'] == ['deploy', 'rollback', 'verify-rollback']
        assert len(updates) == 8
        public_restore = calls.index(['cloud_run', 'rollback'])
        gke_restore = next(i for i, c in enumerate(calls) if "set" in c and "registry/previous" in c[-1])
        assert public_restore < gke_restore < calls.index(['cloud_run', 'verify-rollback'])
    if scenario == "rollback_failure":
        assert len(updates) == 8, "All four restores must be attempted after one fails"
        state = json.loads((tmp_path / "images.json").read_text())
        assert 'registry/previous' not in state['atlas-harness']
        assert all('registry/previous' in state['atlas-' + name] for name in ('agents', 'coordinator', 'frontend'))
    outcome = (tmp_path / "reports/deployment-outcome.txt").read_text().strip()
    if result.returncode == 0:
        assert outcome == "success"
    elif scenario in ("rollout_failure", "ambiguous_mutation", "cloud_failure"):
        assert outcome == "failed_but_recovered"
    elif updates:
        assert outcome == "rollback_failed"
    else:
        assert outcome == "failed_before_mutation"
    if updates and result.returncode:
        diagnostic_index = next(i for i, c in enumerate(calls) if "pods" in c)
        restore_index = next(i for i, c in enumerate(calls) if "set" in c and "registry/previous" in c[-1])
        assert diagnostic_index < restore_index


def test_post_rollout_deadline_bounds_hung_requests(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/ci"))
    spec = importlib.util.spec_from_file_location("check_post_rollout", ROOT / "scripts/ci/check_post_rollout.py")
    post = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(post)
    now = [0.0]
    limits = []
    monkeypatch.setattr(post.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(post.time, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds))

    def hung(command, **kwargs):
        limits.append(kwargs["timeout"])
        now[0] += kwargs["timeout"]
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(post.subprocess, "run", hung)
    with pytest.raises(TimeoutError, match="within 25 seconds"):
        post.wait_for_frontend("/proxy", tmp_path, timeout=25, interval=3)
    assert now[0] == 25
    assert limits == [20, 2]


support_spec = importlib.util.spec_from_file_location('deployment_support', ROOT / 'scripts/ci/deployment_support.py')
support = importlib.util.module_from_spec(support_spec)
support_spec.loader.exec_module(support)


@pytest.mark.parametrize('message,retryable', [
    ('TooManyRequests 429', True), ('ServiceUnavailable 503', True), ('connection reset by peer', True),
    ('Forbidden 403', False), ('Unauthorized 401', False), ('NotFound 404', False), ('unknown failure', False),
])
def test_only_transient_read_errors_are_retryable(message, retryable):
    assert support.transient(message) is retryable


@pytest.mark.parametrize('read,message,attempts', [
    (True, '503 ServiceUnavailable', 4), (True, '403 Forbidden', 1), (False, '503 ServiceUnavailable', 1),
])
def test_command_retries_are_bounded_and_never_repeat_mutations(tmp_path, monkeypatch, read, message, attempts):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(support.time, 'sleep', lambda delay: None)
    calls = []

    def fail(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 1, '', message)

    monkeypatch.setattr(support.subprocess, 'run', fail)
    with pytest.raises(subprocess.CalledProcessError):
        support.run(['kubectl', 'get'], read=read)
    assert len(calls) == attempts
    events = [json.loads(line) for line in Path('reports/deploy-events.jsonl').read_text().splitlines()]
    assert events[-1]['result'] == 'failed'
    assert all('timestamp' in event and 'run_attempt' in event for event in events)


def test_diagnostics_exclude_secrets_and_unrelated_workloads(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    payload = {'items': [
        {'metadata': {'name': 'atlas-harness-pod'}, 'spec': {'env': {'SECRET': 'do-not-store'}},
         'status': {'phase': 'Pending', 'conditions': [
             {'type': 'Ready', 'status': 'False', 'message': 'do-not-store'}]}},
        {'metadata': {'name': 'unrelated-pod'}, 'status': {'phase': 'Running'}},
    ]}
    monkeypatch.setattr(support, 'run', lambda *args, **kwargs: json.dumps(payload))
    support.diagnostics('atlas', 'failure')
    contents = Path('reports/failure/pods.json').read_text()
    assert 'atlas-harness-pod' in contents
    assert 'do-not-store' not in contents
    assert 'unrelated-pod' not in contents


def test_phase_deadline_bounds_retries(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('ATLAS_DEPLOY_DEADLINE', '5')
    now = [0.0]
    monkeypatch.setattr(support.time, 'time', lambda: now[0])
    monkeypatch.setattr(support.time, 'sleep', lambda delay: now.__setitem__(0, now[0] + delay))
    limits = []

    def hung(command, **kwargs):
        limits.append(kwargs['timeout'])
        now[0] += kwargs['timeout']
        raise subprocess.TimeoutExpired(command, kwargs['timeout'])

    monkeypatch.setattr(support.subprocess, 'run', hung)
    with pytest.raises(TimeoutError):
        support.run(['kubectl', 'get'], read=True)
    assert limits == [5]


def test_redaction_preserves_structured_json():
    data = {'reason': 'token expires', 'details': ['Authorization: Bearer secret', 'postgres://user:pass@host/db']}
    encoded = json.dumps(support.sanitized(data))
    assert json.loads(encoded)['reason'] == 'token [REDACTED]'
    assert 'secret' not in encoded and 'pass@' not in encoded


@pytest.mark.parametrize('message,category,reason', [
    ('read tcp 10.0.0.2:51404->10.4.0.5:3000: read: connection reset by peer', 'transient', 'connection_reset'),
    ('HTTPError 503: unavailable', 'transient', 'http_503'),
    ('HTTP 403: rejected', 'permanent', 'http_403'),
    ('resource id 150399 returned unknown failure', 'permanent', 'unclassified'),
    ('Error from server (Forbidden)', 'permanent', 'forbidden'),
])
def test_safe_failure_classification_does_not_treat_ids_as_http_status(message, category, reason):
    assert support.classify(message) == (category, reason)
