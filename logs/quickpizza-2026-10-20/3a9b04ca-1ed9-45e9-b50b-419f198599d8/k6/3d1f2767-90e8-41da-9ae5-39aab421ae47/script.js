import http from 'k6/http';
import exec from 'k6/execution';

export const options = {"discardResponseBodies": true, "maxRedirects": 0, "summaryTrendStats": ["avg", "min", "med", "max", "p(90)", "p(95)", "p(99)"], "scenarios": {"experiment": {"executor": "constant-arrival-rate", "rate": 4000, "timeUnit": "1s", "duration": "25s", "preAllocatedVUs": 1000, "maxVUs": 1000, "gracefulStop": "0s"}}};
const config = {"url": "http://target-0a3bf366ca533a602f5e0866:3333/api/doughs", "method": "GET", "headers": {"Authorization": "[REDACTED]"}, "body": null, "warmup_ms": 5000, "request_timeout": "10s"};

export default function () {
    const elapsed = Date.now() - exec.scenario.startTime;
    const phase = elapsed < config.warmup_ms
        ? 'warmup'
        : 'measurement';

    http.request(
        config.method,
        config.url,
        config.body,
        {
            headers: config.headers,
            redirects: 0,
            timeout: config.request_timeout,
            tags: { phase: phase },
        }
    );
}
