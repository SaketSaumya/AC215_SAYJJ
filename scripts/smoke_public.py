"""One bounded, real cloud campaign through the public frontend (standard library only).

python scripts/smoke_public.py --base https://atlas-frontend-137413154615.europe-west1.run.app \
    --output /tmp/atlas-public-smoke

Creates and approves one pinned QuickPizza campaign: 10 RPS, one experiment,
20 seconds maximum per experiment, 60 seconds total runtime, $1 campaign budget.
Cloud infrastructure charges are separate from that application budget.
"""

import argparse
import json
import time
import urllib.request
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--check', help='Verify an existing completed campaign without creating a new one')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    base = args.base.rstrip('/')

    def call(method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(base + path, data=data, method=method,
                                         headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=45) as response:
            return json.load(response)

    def save(name, value):
        (args.output / (name + '.json')).write_text(json.dumps(value, indent=2) + '\n')

    ready = call('GET', '/readyz')
    assert ready['status'] == 'ready' and ready['stubbed_services'] == [] and ready['workflow'], ready
    save('readiness', ready)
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
