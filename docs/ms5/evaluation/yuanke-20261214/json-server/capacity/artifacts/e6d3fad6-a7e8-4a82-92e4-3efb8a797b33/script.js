import http from 'k6/http';
import exec from 'k6/execution';

export const options = {"discardResponseBodies": true, "maxRedirects": 0, "summaryTrendStats": ["avg", "min", "med", "max", "p(90)", "p(95)", "p(99)"], "scenarios": {"experiment": {"executor": "constant-arrival-rate", "rate": 1000, "timeUnit": "1s", "duration": "12s", "preAllocatedVUs": 100, "maxVUs": 100, "gracefulStop": "0s"}}};
const config = {"url": "http://json-server:80/", "method": "GET", "headers": {}, "body": null, "warmup_ms": 2000, "request_timeout": "10s"};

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
