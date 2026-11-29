"""Render a user flow (objective flow_verification) into a k6 script.

Each simulated user runs the journey `iterations` times (k6 per-vu-iterations). A journey stops at its first failed
step. Per-step outcomes are written as custom metrics, which the Result Processor turns into the flow evidence:

- flow_journeys / flow_journeys_completed: journeys started and completed
- flow_step_ok / flow_step_fail: tagged `step` (index) and, for failures, `reason`; the first failures of each user
  also carry a short `sample` of the response with secrets masked
- flow_step_duration: latency per step (tag `step`)

Secret inputs are not written into the script: k6 reads them from the ATLAS_FLOW_SECRETS environment variable.
k6 does not record request URLs or error messages (systemTags): a step's filled-in path may contain a secret, so each
request is named by its path template instead.

Built-in variables give each journey its own test data: {{$id}} (an integer unique to the journey within the run),
{{$uuid}}, {{$user}} (1..users) and {{$journey}} (1..journeys per user)."""

import hashlib
import json
from urllib.parse import urlsplit

from atlas_contracts.execution import ExecutionInput
from atlas_contracts.flow import flow_problems, secret_inputs

# Everything k6 tags by default except url and error (both can carry a filled-in secret) and subproto/service.
SYSTEM_TAGS = ["proto", "status", "method", "name", "group", "check", "error_code", "scenario", "expected_response",
               "tls_version"]

SECRETS_ENV = "ATLAS_FLOW_SECRETS"


def flow_environment(request: ExecutionInput) -> dict[str, str]:
    """Environment variables the k6 process needs for this run (empty unless the flow has secret inputs)."""
    secrets = secret_inputs(request.campaign_spec.flow)
    return {SECRETS_ENV: json.dumps(secrets)} if secrets else {}


def render_flow_script(request: ExecutionInput) -> str:
    flow, load = request.campaign_spec.flow, request.experiment_spec.load
    if flow is None or request.campaign_spec.objective.type.value != "flow_verification":
        raise ValueError("per-vu-iterations runs only a flow_verification campaign")
    problems = flow_problems(flow)
    if problems:
        raise ValueError(f"invalid flow: {problems[0][1]}")
    endpoint = urlsplit(request.deployment.service_endpoint or "")
    if endpoint.scheme not in {"http", "https"} or not endpoint.hostname or endpoint.path not in {"", "/"}:
        raise ValueError("Expected an HTTP service origin")

    options = {
        "discardResponseBodies": False,
        "maxRedirects": 0,
        "summaryTrendStats": ["avg", "min", "med", "max", "p(90)", "p(95)", "p(99)"],
        "systemTags": SYSTEM_TAGS,
        "scenarios": {
            "flow": {
                "executor": "per-vu-iterations",
                "vus": load.max_vus,
                "iterations": load.iterations,
                "maxDuration": f"{load.duration_seconds}s",
                "gracefulStop": "10s",
            },
        },
    }
    config = {
        "base": (request.deployment.service_endpoint or "").rstrip("/"),
        "timeout": "10s",
        "inputs": {i.name: i.value for i in flow.inputs if not i.secret},
        # {{$id}} = id_base + a journey's position in the run: unique within the run, and across runs in practice.
        "id_base": (int(hashlib.sha256(request.run_id.encode()).hexdigest(), 16) % 9000 + 1000) * 1_000_000,
        "journeys_per_user": load.iterations,
        "steps": [step.model_dump(mode="json") for step in flow.steps],
    }
    return (
        "import http from 'k6/http';\n"
        "import exec from 'k6/execution';\n"
        "import { Counter, Trend } from 'k6/metrics';\n\n"
        f"export const options = {json.dumps(options, ensure_ascii=True)};\n"
        f"const flow = {json.dumps(config, ensure_ascii=True)};\n"
        + _FLOW_JS
    )


_FLOW_JS = r"""
const secrets = JSON.parse(__ENV.ATLAS_FLOW_SECRETS || '{}');
const journeys = new Counter('flow_journeys');
const completed = new Counter('flow_journeys_completed');
const stepOk = new Counter('flow_step_ok');
const stepFail = new Counter('flow_step_fail');
const stepDuration = new Trend('flow_step_duration', true);
const VAR = /\{\{\s*(\$?[A-Za-z_][A-Za-z0-9_]*)\s*\}\}/g;
const WHOLE = /^\{\{\s*(\$?[A-Za-z_][A-Za-z0-9_]*)\s*\}\}$/;
const SENSITIVE = /token|secret|pass|key|auth|session|cookie|credential|signature/i;
const MASK = '••••';
// Credentials that can be recognised by their shape, wherever they appear: JWTs, and Bearer or Basic values.
const TOKEN_LIKE = new RegExp('eyJ[\\w-]{8,}\\.[\\w-]{8,}\\.[\\w-]*|\\b(?:Bearer|Basic)\\s+[\\w.~+/=-]{12,}', 'g');
// key=value and "key": "value" pairs with a sensitive key, for responses that are not JSON (or not whole JSON).
const SENSITIVE_PAIR = new RegExp(
    '((?:token|secret|pass(?:word)?|api_?key|auth|session|cookie|credential)[A-Za-z_]*' +
    '["\']?\\s*[:=]\\s*["\']?)([^\\s"\'&,;}<]+)', 'gi');
let samples = 0;  // per simulated user: only the first failures carry a response sample

function text(value) {
    return typeof value === 'string' ? value : JSON.stringify(value);
}

function fillString(value, vars, encode) {
    return value.replace(VAR, (_, name) => (encode ? encodeURIComponent(text(vars[name])) : text(vars[name])));
}

function fillBody(value, vars) {
    if (typeof value === 'string') {
        const whole = value.match(WHOLE);
        return whole ? vars[whole[1]] : fillString(value, vars, false);
    }
    if (Array.isArray(value)) return value.map((item) => fillBody(item, vars));
    if (value && typeof value === 'object') {
        const out = {};
        for (const key of Object.keys(value)) out[key] = fillBody(value[key], vars);
        return out;
    }
    return value;
}

function lookup(data, path) {
    const part = /\.([A-Za-z_][A-Za-z0-9_-]*)|\[(\d+)\]/g;
    let current = data;
    let match;
    while ((match = part.exec(path.slice(1))) !== null) {
        if (current === null || current === undefined) return undefined;
        current = match[1] !== undefined ? current[match[1]] : current[Number(match[2])];
    }
    return current;
}

function same(a, b) {
    if (a === b) return true;
    if (a !== null && b !== null && typeof a !== 'object' && typeof b !== 'object') return String(a) === String(b);
    return JSON.stringify(a) === JSON.stringify(b);
}

function passes(check, value, expected) {
    switch (check.op) {
        case 'exists': return value !== undefined && value !== null;
        case 'not_empty':
            if (value === undefined || value === null || value === '') return false;
            if (Array.isArray(value)) return value.length > 0;
            if (typeof value === 'object') return Object.keys(value).length > 0;
            return true;
        case 'equals': return same(value, expected);
        case 'contains':
            if (typeof value === 'string') return value.includes(text(expected));
            if (Array.isArray(value)) return value.some((item) => same(item, expected));
            return false;
        default: return false;
    }
}

function failure(step, res, vars) {
    if (res.status === 0) return 'no response';
    const want = step.expect.status;
    if (want ? res.status !== want : res.status < 200 || res.status >= 300) {
        return want ? `HTTP ${res.status} (expected ${want})` : `HTTP ${res.status}`;
    }
    if (step.expect.max_latency_ms && res.timings.duration > step.expect.max_latency_ms) {
        return `slower than ${step.expect.max_latency_ms} ms`;
    }
    const names = Object.keys(step.extract);
    if (!step.expect.checks.length && !names.length) return null;
    let json;
    try {
        json = JSON.parse(res.body);
    } catch (e) {
        return 'response is not JSON';
    }
    for (const check of step.expect.checks) {
        // Variables are filled in like a body ("{{pet_id}}" keeps its type); the reason shows the template, so a
        // secret used in a check never reaches the metrics.
        if (!passes(check, lookup(json, check.path), fillBody(check.value, vars))) {
            const wanted = check.value === undefined || check.value === null ? '' : ` ${text(check.value)}`;
            return `check failed: ${check.path} ${check.op}${wanted}`.slice(0, 120);
        }
    }
    for (const name of names) {
        const value = lookup(json, step.extract[name]);
        if (value === undefined) return `${step.extract[name]} not found (to save ${name})`;
        vars[name] = value;
    }
    return null;
}

function redactJson(value, depth) {
    if (depth > 20) return MASK;
    if (Array.isArray(value)) return value.map((item) => redactJson(item, depth + 1));
    if (value && typeof value === 'object') {
        const out = {};
        for (const key of Object.keys(value)) out[key] = SENSITIVE.test(key) ? MASK : redactJson(value[key], depth + 1);
        return out;
    }
    return value;
}

// A failure's response sample is stored in k6's metrics and the report, and sent to ATLAS's model when the user
// asks for a repair, so credentials are removed first, whether or not the journey got far enough to save them:
// fields with a sensitive name, values shaped like tokens, and the values of secret inputs and sensitive saved
// variables as sent, JSON-escaped and URL-encoded. If a secret is too short to mask safely, there is no sample.
function sample(body, vars) {
    const raw = String(body || '');
    let out = raw;
    if (raw.length <= 65536) {
        try {
            out = JSON.stringify(redactJson(JSON.parse(raw), 0));
        } catch (e) {
            out = raw;
        }
    }
    out = out.slice(0, 4096);
    for (const name of Object.keys(vars)) {
        const value = vars[name];
        if (!(name in secrets || SENSITIVE.test(name)) || value === undefined || value === null) continue;
        const plain = text(value);
        if (plain.length < 3) {
            if (plain.length > 0) return '(no sample: a secret value is too short to mask)';
            continue;
        }
        for (const form of [plain, JSON.stringify(plain).slice(1, -1), encodeURIComponent(plain)]) {
            out = out.split(form).join(MASK);
        }
    }
    out = out.replace(TOKEN_LIKE, MASK).replace(SENSITIVE_PAIR, (_, key) => key + MASK);
    return out.slice(0, 200);
}

function uuid() {
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
        const r = Math.floor(Math.random() * 16);
        return (c === 'x' ? r : (r % 4) + 8).toString(16);
    });
}

export default function () {
    const user = exec.vu.idInTest;
    const journey = exec.vu.iterationInScenario + 1;
    const vars = Object.assign({}, flow.inputs, secrets, {
        $user: user,
        $journey: journey,
        $id: flow.id_base + (user - 1) * flow.journeys_per_user + journey,
        $uuid: uuid(),
    });
    journeys.add(1);
    for (let i = 0; i < flow.steps.length; i++) {
        const step = flow.steps[i];
        const tags = { step: String(i) };
        const headers = {};
        for (const name of Object.keys(step.headers)) headers[name] = fillString(step.headers[name], vars, false);
        let body = null;
        if (step.body !== null && step.body !== undefined) {
            const filled = fillBody(step.body, vars);
            if (typeof filled === 'string') {
                body = filled;
            } else {
                body = JSON.stringify(filled);
                if (!Object.keys(headers).some((h) => h.toLowerCase() === 'content-type')) {
                    headers['Content-Type'] = 'application/json';
                }
            }
        }
        // Named by the path template: the filled-in URL (which may hold a secret) is never recorded.
        const res = http.request(step.method, flow.base + fillString(step.path, vars, true), body, {
            headers: headers, redirects: 0, timeout: flow.timeout, tags: { step: String(i), name: step.path },
        });
        stepDuration.add(res.timings.duration, tags);
        const reason = failure(step, res, vars);
        if (reason !== null) {
            const failTags = { step: String(i), reason: reason };
            if (samples < 3) {
                samples += 1;
                failTags.sample = sample(res.body, vars);
            }
            stepFail.add(1, failTags);
            return;
        }
        stepOk.add(1, tags);
    }
    completed.add(1);
}
"""
