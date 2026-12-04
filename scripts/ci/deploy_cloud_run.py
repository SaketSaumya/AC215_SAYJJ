"""Promote the verified GKE frontend digest to the public Cloud Run service."""

import argparse
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

from deployment_support import event, run, transient


STATE = Path('reports/cloud-run-release.json')


class PublicNotReady(ValueError):
    """A reachable public endpoint has not converged to the intended release."""


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = set()

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        value = attributes.get('src' if tag == 'script' else 'href', '')
        if tag not in ('script', 'link'):
            return
        # Kubernetes' service proxy prefixes root-relative URLs in HTML responses.
        path = urllib.parse.urlsplit(value).path
        match = re.search(r'/assets/[A-Za-z0-9_.-]+\.(?:js|css)$', path)
        if match:
            self.paths.add(match.group())


def assets(html):
    parser = Assets()
    parser.feed(html)
    if not any(path.endswith('.js') for path in parser.paths) or not any(
            path.endswith('.css') for path in parser.paths):
        raise ValueError('Homepage has no versioned JS/CSS assets')
    return sorted(parser.paths)


def traffic(service):
    result = {}
    for entry in service.get('status', {}).get('traffic', []):
        if entry.get('percent', 0):
            revision = entry.get('revisionName')
            if not revision:
                raise ValueError('Cloud Run traffic has no resolved revision')
            result[revision] = result.get(revision, 0) + entry['percent']
    if sum(result.values()) != 100:
        raise ValueError('Cloud Run traffic does not total 100 percent')
    return result


def ready(service):
    return (str(service.get('status', {}).get('observedGeneration')) == str(service['metadata']['generation'])
            and any(c.get('type') == 'Ready' and c.get('status') == 'True'
                    for c in service.get('status', {}).get('conditions', [])))


def routes_ready(service):
    # A failed unused candidate must not prevent recovery to a healthy older revision.
    return (str(service.get('status', {}).get('observedGeneration')) == str(service['metadata']['generation'])
            and any(c.get('type') in ('RoutesReady', 'Ready') and c.get('status') == 'True'
                    for c in service.get('status', {}).get('conditions', [])))


class Release:
    def __init__(self, duration=600):
        self.project = os.environ['GCP_PROJECT']
        self.region = os.environ['CLOUD_RUN_REGION']
        self.service = os.environ['CLOUD_RUN_SERVICE']
        self.runtime = os.environ['CLOUD_RUN_RUNTIME_ACCOUNT']
        self.url = os.environ['ATLAS_PUBLIC_URL'].rstrip('/')
        parsed = urllib.parse.urlsplit(self.url)
        if (parsed.scheme != 'https' or not parsed.hostname or not parsed.hostname.endswith('.run.app')
                or parsed.username or parsed.query or parsed.fragment or parsed.path or parsed.port):
            raise ValueError('Public URL must be an HTTPS Cloud Run origin')
        self.owner = f"{os.environ['GITHUB_RUN_ID']}-{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}"
        if not re.fullmatch(r'[0-9]+-[0-9]+', self.owner):
            raise ValueError('Invalid workflow run/attempt')
        self.candidate = f'{self.service}-ci-{self.owner}'
        if len(self.candidate) > 63:
            raise ValueError('Cloud Run revision name is too long')
        self.deadline = min(time.time() + duration, float(os.getenv('ATLAS_DEPLOY_DEADLINE', 'inf')))
        os.environ['ATLAS_DEPLOY_DEADLINE'] = str(self.deadline)
        self.state = None

    def call(self, resource, args, read=True):
        return run(['gcloud', 'run', resource, *args, '--project', self.project,
                    '--region', self.region, '--format=json', '--quiet'], read=read, timeout=30)

    def describe(self):
        return json.loads(self.call('services', ['describe', self.service]))

    def wait(self, predicate, phase):
        while time.time() < self.deadline:
            state = self.describe()
            if predicate(state):
                return state
            time.sleep(max(0, min(3, self.deadline - time.time())))
        raise TimeoutError(f'Cloud Run {phase} deadline exceeded')

    def mutate(self, args):
        try:
            self.call('services', args + ['--async'], read=False)
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as exc:
            if isinstance(exc, subprocess.CalledProcessError) and not transient(exc.stderr or ''):
                raise
            # Never submit the mutation twice. Read the named revision/traffic to reconcile it.
            event('cloud_run', result='reconciling_ambiguous_update', error_type=type(exc).__name__)

    def fetch(self, path):
        remaining = self.deadline - time.time()
        if remaining <= 0:
            raise TimeoutError('Public HTTP check deadline exceeded')
        request = urllib.request.Request(self.url + path, headers={'Cache-Control': 'no-cache'})
        with urllib.request.urlopen(request, timeout=min(10, remaining)) as response:
            if response.status != 200:
                raise ValueError('Public endpoint did not return 200')
            body = response.read(2 * 1024 * 1024 + 1)
            if len(body) > 2 * 1024 * 1024:
                raise ValueError('Public response exceeds check size limit')
            return body.decode('utf-8')

    def check_public(self, expected_assets):
        self.deadline = min(self.deadline, time.time() + 60)
        for attempt in range(1, 5):
            try:
                if assets(self.fetch('/')) != expected_assets:
                    raise PublicNotReady('Public frontend assets differ from the expected revision')
                for path in expected_assets:
                    if '<html' in self.fetch(path)[:200].lower():
                        raise ValueError('An asset URL returned an HTML fallback')
                health = json.loads(self.fetch('/api/healthz'))
                readiness = json.loads(self.fetch('/readyz'))
                if readiness.get('auth_mode') != 'google' or readiness.get('stubbed_services') != []:
                    raise ValueError('Public authentication/service configuration is unsafe')
                if health.get('status') != 'ok' or readiness.get('status') != 'ready':
                    raise PublicNotReady('Public API health/readiness has not converged')
            except (urllib.error.URLError, TimeoutError, PublicNotReady) as exc:
                retryable = (exc.code == 429 or 500 <= exc.code < 600) if isinstance(
                    exc, urllib.error.HTTPError) else (
                        isinstance(exc, (TimeoutError, PublicNotReady)) or transient(str(exc)))
                event('cloud_run_public_check', result='retry' if retryable else 'failed', attempt=attempt,
                      error_type=type(exc).__name__, http_status=getattr(exc, 'code', None))
                if not retryable or attempt == 4:
                    raise
                time.sleep(max(0, min(2 ** (attempt - 1), self.deadline - time.time())))
            else:
                event('cloud_run_public_check', result='success', attempt=attempt, assets=expected_assets)
                return

    def load(self):
        self.state = json.loads(STATE.read_text())
        expected = (self.owner, self.project, self.region, self.service, self.url, os.environ['GITHUB_SHA'])
        actual = tuple(self.state[key] for key in ('owner', 'project', 'region', 'service', 'url', 'commit'))
        if actual != expected:
            raise ValueError('Cloud Run rollback checkpoint belongs to a different release')

    def set_traffic(self, target):
        mapping = ','.join(f'{revision}={percent}' for revision, percent in sorted(target.items()))
        self.mutate(['update-traffic', self.service, '--to-revisions', mapping])
        self.wait(lambda state: routes_ready(state) and traffic(state) == target and not any(
            t.get('latestRevision') and t.get('percent', 0) for t in state['spec'].get('traffic', [])), 'traffic')

    def plan(self):
        if STATE.exists():
            raise ValueError('Existing Cloud Run checkpoint requires a fresh reports directory')
        rows = [line.split('\t') for line in Path('reports/deploy-images.tsv').read_text().splitlines()]
        images = [image for name, image in rows if name == 'atlas-frontend']
        prefix = (f"{os.environ['GCP_REGION']}-docker.pkg.dev/{self.project}/"
                  f"{os.environ['IMAGE_REPOSITORY']}/atlas-frontend@")
        if len(images) != 1 or not re.fullmatch(re.escape(prefix) + r'sha256:[0-9a-f]{64}', images[0]):
            raise ValueError('Missing immutable frontend image from the verified build')
        image = images[0]
        namespace = os.getenv('GKE_NAMESPACE', 'atlas')
        live_image = run(
            ['kubectl', '-n', namespace, 'get', 'deployment', 'atlas-frontend', '-o',
             "jsonpath={.spec.template.spec.containers[?(@.name=='atlas-frontend')].image}"], read=True).strip()
        if live_image != image:
            raise ValueError('GKE frontend does not use the build digest being promoted')
        html = run(['kubectl', '--request-timeout=20s', 'get', '--raw',
                    f'/api/v1/namespaces/{namespace}/services/frontend:3000/proxy/'], read=True)
        expected_assets = assets(html)
        before = self.describe()
        previous = traffic(before)
        if len(previous) != 1 or not routes_ready(before):
            raise ValueError('Cloud Run must have one healthy revision serving 100 percent before release')
        previous_assets = assets(self.fetch('/'))
        self.state = {'owner': self.owner, 'project': self.project, 'region': self.region, 'service': self.service,
                      'url': self.url, 'commit': os.environ['GITHUB_SHA'], 'candidate': self.candidate, 'image': image,
                      'previous_traffic': previous, 'previous_assets': previous_assets,
                      'expected_assets': expected_assets}
        return self.state

    def deploy(self):
        self.plan()
        image = self.state['image']
        previous = self.state['previous_traffic']
        # Save the resolved old revision before any request which could change traffic.
        STATE.write_text(json.dumps(self.state, indent=2) + '\n')
        event('cloud_run', result='creating_revision', revision=self.candidate, image=image)
        self.mutate(['update', self.service, '--image', image, '--service-account', self.runtime,
                     '--revision-suffix', 'ci-' + self.owner, '--no-traffic'])
        candidate = self.wait(lambda state: ready(state)
                              and state['status'].get('latestCreatedRevisionName') == self.candidate,
                              'candidate creation')
        if traffic(candidate) != previous:
            raise ValueError('Cloud Run traffic changed before explicit promotion')
        revision = json.loads(self.call('revisions', ['describe', self.candidate]))
        if not any(c.get('type') == 'Ready' and c.get('status') == 'True'
                   for c in revision.get('status', {}).get('conditions', [])):
            raise ValueError('Cloud Run candidate revision is not ready')
        if revision.get('status', {}).get('imageDigest') != image:
            raise ValueError('Cloud Run candidate image digest differs from the build')
        self.set_traffic({self.candidate: 100})
        self.check_public(self.state['expected_assets'])
        event('cloud_run', result='success', revision=self.candidate, image=image)

    def rollback(self):
        self.load()
        self.set_traffic(self.state['previous_traffic'])
        event('cloud_run_rollback', result='traffic_restored', traffic=self.state['previous_traffic'])

    def verify_rollback(self):
        self.load()
        current = self.describe()
        if not routes_ready(current) or traffic(current) != self.state['previous_traffic']:
            raise ValueError('Cloud Run rollback traffic is not ready')
        self.check_public(self.state['previous_assets'])
        event('cloud_run_rollback', result='verified')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('plan', 'deploy', 'rollback', 'verify-rollback'))
    args = parser.parse_args()
    duration = {'plan': 120, 'deploy': 600, 'rollback': 240, 'verify-rollback': 60}[args.action]
    try:
        release = Release(duration)
        result = getattr(release, args.action.replace('-', '_'))()
        if args.action == 'plan':
            Path('reports/cloud-run-plan.json').write_text(json.dumps(result, indent=2) + '\n')
            event('cloud_run', result='plan_verified', image=result['image'], assets=result['expected_assets'])
    except (OSError, ValueError, TimeoutError, subprocess.SubprocessError) as exc:
        event('cloud_run', result='failed', action=args.action, error_type=type(exc).__name__)
        # No raw HTTP response, environment, or CLI stderr is persisted.
        raise SystemExit(f'Cloud Run {args.action} failed: {type(exc).__name__}') from None


if __name__ == '__main__':
    main()
