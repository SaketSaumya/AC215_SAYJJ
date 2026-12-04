"""Exercise Cloud Run promotion/recovery with fake cloud and public HTTP responses."""

import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import urllib.error

import pytest


ROOT = Path(__file__).resolve().parents[2]
IMAGE = 'us-east1-docker.pkg.dev/project/images/atlas-frontend@sha256:' + 'a' * 64
OLD = 'atlas-frontend-old'
HTML = '<title>ATLAS</title><script src="/assets/index-new.js"></script><link href="/assets/index-new.css">'
OLD_HTML = HTML.replace('new', 'old')


@pytest.fixture
def release(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(ROOT / 'scripts/ci'))
    spec = importlib.util.spec_from_file_location('cloud_release', ROOT / 'scripts/ci/deploy_cloud_run.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for key, value in {'GCP_PROJECT': 'project', 'GCP_REGION': 'us-east1', 'IMAGE_REPOSITORY': 'images',
                       'CLOUD_RUN_REGION': 'europe-west1', 'CLOUD_RUN_SERVICE': 'atlas-frontend',
                       'CLOUD_RUN_RUNTIME_ACCOUNT': 'runtime@project.iam.gserviceaccount.com',
                       'ATLAS_PUBLIC_URL': 'https://atlas-frontend.run.app', 'GITHUB_RUN_ID': '123',
                       'GITHUB_RUN_ATTEMPT': '1', 'GITHUB_SHA': 'commit'}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv('ATLAS_DEPLOY_DEADLINE', raising=False)
    Path('reports').mkdir()
    Path('reports/deploy-images.tsv').write_text('atlas-frontend\t' + IMAGE + '\n')
    state = {'metadata': {'generation': 1}, 'spec': {'traffic': [{'revisionName': OLD, 'percent': 100}]},
             'status': {'observedGeneration': 1, 'conditions': [{'type': 'Ready', 'status': 'True'}],
                        'latestReadyRevisionName': OLD, 'latestCreatedRevisionName': OLD,
                        'traffic': [{'revisionName': OLD, 'percent': 100}]}}
    calls = []
    failures = {}

    def command(args, **kwargs):
        calls.append(args)
        if args[0] == 'kubectl':
            return failures.get('gke_image', IMAGE) if 'deployment' in args else HTML
        if args[2] == 'revisions':
            return json.dumps({'status': {'imageDigest': failures.get('revision_image', IMAGE),
                                          'conditions': [{'type': 'Ready', 'status': 'True'}]}})
        operation = args[3]
        if operation == 'describe':
            return json.dumps(state)
        # Checkpoint must exist before any mutation, including the first ambiguous request.
        assert Path('reports/cloud-run-release.json').exists()
        assert '--async' in args
        if operation == 'update':
            assert '--no-traffic' in args
            assert '--service-account' in args
            assert not any('env' in argument or 'network' in argument for argument in args)
            state['status']['latestCreatedRevisionName'] = 'atlas-frontend-ci-123-1'
            # A no-traffic revision may be Ready/Retired while latestReady still names the old route.
            if failures.get('ambiguous_create'):
                raise subprocess.TimeoutExpired(args, 30)
        elif operation == 'update-traffic':
            mapping = args[args.index('--to-revisions') + 1]
            entries = [{'revisionName': name, 'percent': int(percent)}
                       for name, percent in (row.split('=') for row in mapping.split(','))]
            if failures.get('restore_rejected') and entries[0]['revisionName'] == OLD:
                raise subprocess.CalledProcessError(1, args, stderr='Forbidden')
            state['status']['traffic'] = entries
            state['spec']['traffic'] = copy.deepcopy(entries)
            if failures.get('ambiguous_traffic'):
                raise subprocess.TimeoutExpired(args, 30)
        return '{}'

    def fetch(self, path):
        current = state['status']['traffic'][0]['revisionName']
        new = current != OLD
        if path == '/':
            return OLD_HTML if failures.get('old_assets') or not new else HTML
        if path.startswith('/assets/'):
            return 'body {}' if path.endswith('.css') else 'console.log("frontend");'
        if path == '/api/healthz':
            return '{"status":"ok"}'
        if failures.get('unsafe_auth') and new:
            return '{"status":"ready","auth_mode":"dev","stubbed_services":[]}'
        return '{"status":"ready","auth_mode":"google","stubbed_services":[]}'

    monkeypatch.setattr(module, 'run', command)
    monkeypatch.setattr(module.Release, 'fetch', fetch)
    monkeypatch.setattr(module.time, 'sleep', lambda seconds: None)
    return module, module.Release(), state, calls, failures


@pytest.mark.parametrize('ambiguous', [None, 'ambiguous_create', 'ambiguous_traffic'])
def test_promotes_exact_digest_without_repeating_ambiguous_writes(release, ambiguous):
    module, instance, state, calls, failures = release
    if ambiguous:
        failures[ambiguous] = True
    instance.deploy()
    assert module.traffic(state) == {instance.candidate: 100}
    updates = [args for args in calls if args[0] == 'gcloud' and args[3] == 'update']
    promotions = [args for args in calls if args[0] == 'gcloud' and args[3] == 'update-traffic']
    assert len(updates) == len(promotions) == 1
    assert updates[0][updates[0].index('--image') + 1] == IMAGE


@pytest.mark.parametrize('failure', ['old_assets', 'unsafe_auth', 'revision_image'])
def test_failed_public_release_restores_exact_previous_traffic_and_assets(release, failure):
    module, instance, state, calls, failures = release
    failures[failure] = 'wrong-image' if failure == 'revision_image' else True
    with pytest.raises(ValueError):
        instance.deploy()
    instance.rollback()
    instance.verify_rollback()
    assert module.traffic(state) == {OLD: 100}
    assert state['spec']['traffic'] == [{'revisionName': OLD, 'percent': 100}]


def test_failed_traffic_restore_is_not_reported_as_recovered(release):
    _, instance, _, _, failures = release
    instance.deploy()
    failures['restore_rejected'] = True
    with pytest.raises(subprocess.CalledProcessError):
        instance.rollback()
    with pytest.raises(ValueError, match='rollback traffic'):
        instance.verify_rollback()


def test_preflight_rejects_different_gke_image_before_cloud_mutation(release):
    _, instance, _, calls, failures = release
    failures['gke_image'] = 'registry/old@sha256:' + 'b' * 64
    with pytest.raises(ValueError, match='GKE frontend'):
        instance.deploy()
    assert not Path('reports/cloud-run-release.json').exists()
    assert not any(args[0] == 'gcloud' and args[3] == 'update' for args in calls)


def test_preexisting_traffic_split_requires_operator_coordination(release):
    _, instance, state, calls, _ = release
    state['status']['traffic'] = [{'revisionName': OLD, 'percent': 90}, {'revisionName': 'other', 'percent': 10}]
    with pytest.raises(ValueError, match='one healthy revision'):
        instance.deploy()
    assert not Path('reports/cloud-run-release.json').exists()


def test_checkpoint_from_another_run_is_not_used_for_rollback(release, monkeypatch):
    module, instance, _, _, _ = release
    instance.deploy()
    monkeypatch.setenv('GITHUB_RUN_ID', '124')
    with pytest.raises(ValueError, match='different release'):
        module.Release().rollback()


@pytest.mark.parametrize('status,expected', [(503, 4), (429, 4), (403, 1), (404, 1)])
def test_public_transport_retry_budget_excludes_permanent_errors(release, monkeypatch, status, expected):
    module, instance, _, _, _ = release
    calls = []

    def fail(path):
        calls.append(path)
        raise urllib.error.HTTPError(instance.url, status, 'unavailable', {}, None)

    monkeypatch.setattr(instance, 'fetch', fail)
    with pytest.raises(urllib.error.HTTPError):
        instance.check_public(module.assets(HTML))
    assert len(calls) == expected


def test_readiness_deadline_is_bounded(release, monkeypatch):
    module, instance, _, _, _ = release
    now = [0.0]
    instance.deadline = 5
    monkeypatch.setattr(module.time, 'time', lambda: now[0])
    monkeypatch.setattr(module.time, 'sleep', lambda seconds: now.__setitem__(0, now[0] + seconds))
    with pytest.raises(TimeoutError):
        instance.wait(lambda state: False, 'readiness')
    assert now[0] == 5


def test_gke_proxy_asset_rewriting_does_not_hide_old_frontend(release):
    module, _, _, _, _ = release
    proxy_html = HTML.replace('/assets/', '/api/v1/namespaces/atlas/services/frontend:3000/proxy/assets/')
    assert module.assets(proxy_html) == module.assets(HTML)
    assert module.assets(OLD_HTML) != module.assets(HTML)


def test_restore_verifies_routes_even_when_unused_candidate_is_not_ready(release):
    _, instance, state, _, _ = release
    instance.deploy()
    state['status']['conditions'] = [{'type': 'Ready', 'status': 'False'},
                                     {'type': 'RoutesReady', 'status': 'True'}]
    instance.rollback()
    instance.verify_rollback()
