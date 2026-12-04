"""Small deployment helpers: bounded reads, structured evidence and safe diagnostics."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import time


REPORTS = Path('reports')


def redact(value):
    text = str(value)
    text = re.sub(r'(?i)(bearer\s+)\S+', r'\1[REDACTED]', text)
    text = re.sub(r'(?i)((?:password|token|secret|authorization|api[_-]?key)["\s:=]+)[^\s,}]+',
                  r'\1[REDACTED]', text)
    text = re.sub(r'(://[^:/\s]+:)[^@\s]+@', r'\1[REDACTED]@', text)
    text = re.sub(r'eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', '[REDACTED]', text)
    return text


def sanitized(value):
    if isinstance(value, dict):
        return {key: sanitized(item) for key, item in value.items()}
    if isinstance(value, list):
        return [sanitized(item) for item in value]
    return redact(value) if isinstance(value, str) else value


def event(phase, **fields):
    record = {'timestamp': datetime.now(timezone.utc).isoformat(), 'phase': phase,
              'commit': os.getenv('GITHUB_SHA', ''), 'run_id': os.getenv('GITHUB_RUN_ID', ''),
              'run_attempt': os.getenv('GITHUB_RUN_ATTEMPT', ''), **fields}
    line = json.dumps(sanitized(record))
    REPORTS.mkdir(parents=True, exist_ok=True)
    with (REPORTS / 'deploy-events.jsonl').open('a') as output:
        output.write(line + '\n')
    print(line, file=sys.stderr, flush=True)


def classify(error):
    """Return an allowlisted reason, without persisting raw command errors."""
    text = str(error).lower()
    for category, terms in (
        ('permanent', ('forbidden', 'unauthorized', 'notfound', 'not found', 'badrequest',
                       'invalid', 'permission denied')),
        ('transient', ('timeout', 'timed out', 'connection reset', 'connection refused',
                       'temporarily unavailable', 'serviceunavailable', 'too many requests',
                       'toomanyrequests', 'unexpected eof')),
    ):
        for term in terms:
            if re.search(r'(?<!\w)' + re.escape(term) + r'(?!\w)', text):
                return category, term.replace(' ', '_')
    # Match an HTTP/status context or a leading status code, not digits inside ports/IDs.
    code = re.search(r'(?:\bhttp(?:error|/\d(?:\.\d)?)?\s*[:=]?\s+|'
                     r'\bstatus(?: code)?\s*[:=]?\s+|^\s*)(401|403|404|429|500|502|503|504)\b', text)
    if code:
        status = int(code.group(1))
        return ('transient' if status == 429 or status >= 500 else 'permanent'), f'http_{status}'
    return 'permanent', 'unclassified'


def transient(error):
    return classify(error)[0] == 'transient'


def remaining(limit):
    return min(limit, float(os.getenv('ATLAS_DEPLOY_DEADLINE', 'inf')) - time.time())


def run(command, *, read=False, timeout=20):
    started = time.monotonic()
    for attempt in range(1, (4 if read else 1) + 1):
        duration = remaining(timeout)
        if duration <= 0:
            raise TimeoutError('Deployment phase deadline reached')
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=duration)
            if result.returncode:
                raise subprocess.CalledProcessError(result.returncode, command, result.stdout, result.stderr)
        except (subprocess.SubprocessError, OSError) as exc:
            category, reason = ('transient', 'command_timeout') if isinstance(
                exc, subprocess.TimeoutExpired) else classify(getattr(exc, 'stderr', '') or str(exc))
            retry = read and attempt < 4 and category == 'transient'
            # Do not persist raw command output: Kubernetes errors may contain application data.
            event('command', operation=command[0], attempt=attempt, result='retry' if retry else 'failed',
                  error_type=type(exc).__name__, error_category=category, reason=reason,
                  exit_code=getattr(exc, 'returncode', None),
                  elapsed_seconds=round(time.monotonic() - started, 3))
            if not retry:
                raise
            delay = min(2 ** (attempt - 1) + random.uniform(0, 0.5), remaining(timeout))
            if delay > 0:
                time.sleep(delay)
        else:
            event('command', operation=command[0], attempt=attempt, result='success',
                  elapsed_seconds=round(time.monotonic() - started, 3))
            return result.stdout
    raise TimeoutError('Deployment phase deadline reached')


def diagnostics(namespace, label):
    """Allowlisted status only; never collect pod specs, environment, secrets or raw logs."""
    target = REPORTS / label
    target.mkdir(parents=True, exist_ok=True)
    services = ['atlas-' + name for name in ('harness', 'agents', 'coordinator', 'frontend')]
    for kind, names in (('deployments', services), ('pods', []), ('events', [])):
        try:
            payload = json.loads(run(['kubectl', '-n', namespace, 'get', kind, *names, '-o', 'json'], timeout=10))
            records = []
            for item in payload.get('items', []):
                metadata, status = item.get('metadata', {}), item.get('status', {})
                name = metadata.get('name', '')
                related = item.get('involvedObject', {}).get('name', name)
                if not any(related == service or related.startswith(service + '-') for service in services):
                    continue
                record = {'name': name}
                if kind == 'events':
                    record.update({key: item.get(key) for key in ('type', 'reason', 'count', 'lastTimestamp')})
                    record['object'] = related
                else:
                    record.update({key: status[key] for key in ('phase', 'replicas', 'readyReplicas',
                                  'availableReplicas', 'updatedReplicas', 'observedGeneration') if key in status})
                    record['conditions'] = [{key: condition.get(key) for key in ('type', 'status', 'reason')}
                                            for condition in status.get('conditions', [])]
                    record['containers'] = [
                        {'name': container.get('name'), 'ready': container.get('ready'),
                         'restartCount': container.get('restartCount'),
                         'state': {state: {key: details.get(key) for key in ('reason', 'exitCode')}
                                   for state, details in container.get('state', {}).items()}}
                        for container in status.get('containerStatuses', [])]
                records.append(record)
            (target / f'{kind}.json').write_text(json.dumps(sanitized(records), indent=2) + '\n')
        except (ValueError, OSError, subprocess.SubprocessError, TimeoutError) as exc:
            event('diagnostics', resource=kind, result='unavailable', error_type=type(exc).__name__)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    command = sub.add_parser('run')
    command.add_argument('--read', action='store_true')
    command.add_argument('--timeout', type=float, default=20)
    command.add_argument('command', nargs=argparse.REMAINDER)
    log = sub.add_parser('event')
    log.add_argument('phase')
    log.add_argument('result')
    diag = sub.add_parser('diagnostics')
    diag.add_argument('namespace')
    diag.add_argument('label')
    args = parser.parse_args()
    try:
        if args.action == 'run':
            print(run(args.command, read=args.read, timeout=args.timeout), end='')
        elif args.action == 'event':
            event(args.phase, result=args.result)
        else:
            diagnostics(args.namespace, args.label)
    except (OSError, subprocess.SubprocessError, TimeoutError) as exc:
        print(f'Deployment command failed: {type(exc).__name__}; see structured evidence.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
