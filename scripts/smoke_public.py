"""One bounded, real cloud campaign through the public frontend (standard library only).

ATLAS_SMOKE_ID_TOKEN=$(gcloud auth print-identity-token \
    --impersonate-service-account=SMOKE_SERVICE_ACCOUNT_EMAIL --audiences=OAUTH_CLIENT_ID --include-email) \
python scripts/smoke_public.py --base https://atlas-frontend-137413154615.europe-west1.run.app \
    --output /tmp/atlas-public-smoke

Creates and approves one pinned QuickPizza campaign: 10 RPS, one experiment,
20 seconds maximum per experiment, 60 seconds total runtime, $1 campaign budget.
Cloud infrastructure charges are separate from that application budget.

Sign-in: the deployment must report Google sign-in (/readyz auth_mode). The script signs in with the Google ID
token in ATLAS_SMOKE_ID_TOKEN, minted for a service account listed in the coordinator's ATLAS_SERVICE_SIGN_IN,
and sends the public Origin on every request. The token is read from the environment, not the command line, so it
does not show in the process list. --allow-dev-mode runs against a deployment that still uses development sign-in.
"""

import argparse
import http.cookiejar
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--check', help='Verify an existing completed campaign without creating a new one')
    parser.add_argument('--allow-dev-mode', action='store_true',
                        help='Accept a deployment that uses development sign-in (no Google sign-in)')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    base = args.base.rstrip('/')
    parts = urllib.parse.urlsplit(base)
    origin = parts.scheme + '://' + parts.netloc
    # The session cookie (__Host-atlas_session) comes back from /auth/google and is sent on later requests.
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        # Origin: the coordinator refuses writes without the public origin in google mode.
        request = urllib.request.Request(base + path, data=data, method=method,
                                         headers={'Content-Type': 'application/json', 'Origin': origin})
        with opener.open(request, timeout=45) as response:
            text = response.read()
            return json.loads(text) if text else None

    def save(name, value):
        (args.output / (name + '.json')).write_text(json.dumps(value, indent=2) + '\n')

    ready = call('GET', '/readyz')
    assert ready['status'] == 'ready' and ready['stubbed_services'] == [] and ready['workflow'], ready
    save('readiness', ready)
    mode = ready.get('auth_mode', 'dev')
    if mode == 'google':
        token = os.environ.get('ATLAS_SMOKE_ID_TOKEN', '').strip()
        assert token, 'Set ATLAS_SMOKE_ID_TOKEN to a Google ID token for the smoke-test service account'
        try:
            user = call('POST', '/api/v1/auth/google', {'credential': token})
        except urllib.error.HTTPError as error:
            raise SystemExit('Sign-in refused: %s %s' % (error.code, error.read().decode(errors='replace')[:300]))
        print('Signed in:', user['email'], flush=True)
    else:
        assert args.allow_dev_mode, ('The deployment reports auth_mode=%r, not google: anyone can act as any user. '
                                     'Pass --allow-dev-mode to run anyway.' % mode)
    try:
        run(args, base, call, save)
    finally:
        if mode == 'google':
            call('POST', '/api/v1/auth/logout')  # ends the session; it would otherwise last up to 12 hours


def run(args, base, call, save):
    def verify(campaign_id):
        prefix = '/api/v1/campaigns/' + campaign_id
        campaign = call('GET', prefix)
        save('campaign', campaign)
        for route in ('report', 'history', 'events', 'experiments', 'deployments'):
            save(route, call('GET', prefix + '/' + route))
        assert campaign['status'] == 'FINISHED' and campaign['stop_reason'] == 'OBJECTIVE_REACHED', campaign
        history = call('GET', prefix + '/history')
        assert len(history) == 1 and history[0]['status'] == 'FINISHED' and history[0]['quality'] == 'VALID', history
        print('PASS:', base + '/#/campaigns/' + campaign_id, flush=True)

    if args.check:
        verify(args.check)
        return
    body = json.loads((Path(__file__).resolve().parents[1] / 'docs/ms3/evidence/cloud-request.json').read_text())
    body['title'] = 'Public Cloud Run end-to-end verification 2026-11-14'
    save('request', body)
    campaign = call('POST', '/api/v1/campaigns', body)
    campaign_id = campaign['id']
    prefix = '/api/v1/campaigns/' + campaign_id
    save('created', campaign)
    print('Campaign:', campaign_id, flush=True)
    finished = False
    try:
        deadline = time.monotonic() + 300
        while campaign['phase'] not in ('AWAITING_APPROVAL', 'NEEDS_INPUT', 'DONE'):
            if time.monotonic() > deadline:
                raise TimeoutError('Request understanding exceeded 300 seconds')
            time.sleep(3)
            campaign = call('GET', prefix)
        save('before-approval', campaign)
        assert campaign['phase'] == 'AWAITING_APPROVAL', campaign
        assert len(campaign['specs']) == 1, 'Unexpected multiple campaign specs'
        spec = campaign['specs'][0]
        assert spec['objective']['type'] == 'performance_characterization', spec
        assert spec['workload']['target_rps'] == 10 and spec['workload']['path'] == '/', spec
        limits = spec['constraints']
        assert 0 < limits['execution']['max_rps'] <= 10, limits
        assert 0 < limits['execution']['max_concurrency'] <= 5, limits
        assert 0 < limits['execution']['max_experiment_duration_sec'] <= 20, limits
        assert limits['budget']['max_experiments'] == 1, limits
        assert 0 < limits['budget']['max_total_runtime_sec'] <= 60, limits
        assert 0 < limits['budget']['max_cost_usd'] <= 1, limits
        call('POST', prefix + '/approve', {'spec_version': campaign['spec_version']})
        deadline, last = time.monotonic() + 600, None
        while True:
            campaign = call('GET', prefix)
            progress = (campaign['status'], campaign['phase'])
            if progress != last:
                print(progress, flush=True)
                last = progress
            if campaign['status'] != 'ACTIVE':
                finished = True
                break
            if time.monotonic() > deadline:
                raise TimeoutError('Campaign exceeded 600 seconds')
            time.sleep(3)
        verify(campaign_id)
    finally:
        if not finished:
            call('POST', prefix + '/stop', {'reason': 'Public smoke test failed or timed out'})


if __name__ == '__main__':
    main()
