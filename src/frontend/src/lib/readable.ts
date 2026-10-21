/** Presentation only: keep the underlying request, diagnostics and decisions unchanged. */
import type { CampaignDetail, ChatMessage, Evidence, Experiment } from '../api/types';

const FIELDS: Record<string, string> = {
  'constraints.execution.max_experiment_duration_sec': 'maximum test duration (seconds)',
  'constraints.execution.max_concurrency': 'maximum simultaneous users',
  'constraints.execution.max_rps': 'maximum requests per second',
  'constraints.budget.max_total_runtime_sec': 'total test duration (seconds)',
  'constraints.budget.max_experiments': 'maximum number of tests',
  'constraints.budget.max_cost_usd': 'test budget ($)',
  'slo.p95_latency_ms': 'response-time target (p95, in milliseconds)',
  'slo.p99_latency_ms': 'response-time target (p99, in milliseconds)',
  'slo.max_error_rate': 'allowed error rate',
  'workload.target_rps': 'requests per second', 'workload.headers': 'request headers',
  'workload.method': 'request method', 'workload.path': 'request path', 'workload.body': 'request body',
  'objective.type': 'test goal', 'target.port': 'service port', 'target.image': 'container image',
  'target.upload': 'uploaded image', 'target.health_path': 'readiness path', 'target.type': 'service type',
  'total_budget_usd': 'total budget ($)',
};
const VALUES: Record<string, string> = {
  capacity_estimation: 'find the highest load the service can handle',
  performance_characterization: 'measure performance at a chosen load',
  bottleneck_diagnosis: 'find what limits performance', docker_image: 'container image',
};
export function redact(text: string): string {
  return text.replace(/(authorization["']?\s*[:=]\s*["']?)([^"'\n,}]+)/gi, '$1[hidden]')
    .replace(/\b(Bearer|token)\s+[A-Za-z0-9._~+\/-]+/gi, '$1 [hidden]')
    .replace(/((?:api[_-]?key|password|secret)["']?\s*[:=]\s*["']?)([^"'\s,}]+)/gi, '$1[hidden]')
    .replace(/(https?:\/\/)[^\s/@]+:[^\s/@]+@/gi, '$1[hidden]@')
    .replace(/([?&](?:token|key|api_key|password|secret)=)[^&\s]+/gi, '$1[hidden]')
    .replace(/AIza[0-9A-Za-z_-]{35}/g, '[hidden]');
}
export function readableText(text: string): string {
  let value = redact(text).replace(/specs\[(\d+)\]\./g, (_, i) => `Test ${Number(i) + 1}: `);
  for (const [field, label] of Object.entries(FIELDS)) value = value.split(field).join(label);
  for (const [code, label] of Object.entries(VALUES)) value = value.split(code).join(label);
  return value.replace(/^(?:Conflict in|Missing required field:)\s*/gm, '').replace(/\bSLOs?\b/g, 'performance targets');
}
export function readableQuestions(questions: string[]): string {
  return [...new Set(questions.map(readableText))].join('\n\n');
}
function userMessage(text: string): string {
  if (/^\s*[{[]/.test(text)) {
    try { JSON.parse(text); return 'I’ve provided the test settings.'; } catch { /* prose with a JSON block */ }
  }
  return text.replace(/\{[^{}]*\}/g, block => {
    try {
      const value = JSON.parse(block);
      return Object.keys(value).some(k => /authorization|content-type|api.?key/i.test(k))
        ? 'I provided request headers (sensitive values hidden).'
        : 'I provided additional request settings.';
    } catch { return block; }
  });
}
export interface ConversationItem { role: 'user' | 'agent'; text: string; time: string }
export function conversationItems(messages: ChatMessage[]): ConversationItem[] {
  return messages.filter(m => m.role !== 'system').map(m => {
    const structured = m.data?.structured_only || /^\(structured (spec only|answer)\)$/.test(m.content);
    let text = structured ? 'I’ve updated the test settings in the form.' : m.content;
    if (m.role === 'agent') text = readableQuestions(m.data?.questions?.length ? m.data.questions : [text]);
    else text = userMessage(text);
    return { role: m.role === 'user' ? 'user' as const : 'agent' as const, text: readableText(text), time: m.created_at };
  });
}
export interface Explanation { title: string; reason: string; next?: string; technical?: string }
export function explainFailure(raw: string | null | undefined, stage = 'Test'): Explanation {
  const text = raw?.trim() || '';
  const base = { title: `${stage} needs attention`, technical: text ? redact(text) : undefined };
  if (/\b401\b|unauthorized/i.test(text)) return { ...base, reason: 'The service rejected the request because authentication was missing or invalid.', next: 'Check the authentication header or token, then run the test again.' };
  if (/\b403\b|forbidden/i.test(text)) return { ...base, reason: 'The service refused access to this request.', next: 'Check that the supplied credentials have permission to use this endpoint.' };
  if (/\b404\b|http.*not found/i.test(text)) return { ...base, reason: 'The requested page or endpoint was not found.', next: 'Check the request path and method.' };
  if (/pull access denied|manifest unknown|no such image/i.test(text)) return { ...base, reason: 'Docker could not find or access the selected image.', next: 'Check the image name and tag, or upload a valid exported image.' };
  if (/cannot connect to the docker daemon|docker daemon.*not running/i.test(text)) return { ...base, reason: 'ATLAS could not connect to Docker.', next: 'Start Docker Desktop and try again.' };
  if (/out of memory|oomkilled/i.test(text)) return { ...base, reason: 'The service ran out of memory.', next: 'Increase the service memory allowance or reduce the load.' };
  if (/did not become ready|readiness.*timed out|deployment command or readiness/i.test(text)) return { ...base, reason: 'The service did not become ready before the time limit.', next: 'Check its startup, container port and readiness path.' };
  if (/checksum|invalid.*archive|dummy.*tar|missing.*layer/i.test(text)) return { ...base, reason: 'The uploaded image is incomplete, corrupted, or has changed.', next: 'Export the image again with docker save, then upload the new file.' };
  if (/timed?[_ ]?out|timeout/i.test(text)) return { ...base, reason: `${stage} did not finish within the allowed time.`, next: 'Try again; if this repeats, check service availability and the time limit.' };
  if (/connection refused|could not connect|network.*unreachable/i.test(text)) return { ...base, reason: 'ATLAS could not reach the service.', next: 'Check that the service is running and that its port is correct.' };
  if (/MODEL_ERROR|provider|Gemini|429|quota/i.test(text)) return { ...base, reason: 'The AI service could not complete this step.', next: 'Try again. If it keeps happening, check the AI service connection and quota.' };
  if (!text || /^(FAILURE|FAILED|run FAILED)$/i.test(text)) return { ...base, reason: 'This step failed, but no detailed reason was recorded.', next: 'Review the technical logs before retrying.' };
  // Keep useful unknown explanations, but put stack traces/commands behind the details disclosure.
  if (/Traceback|\batlas_[a-z]+\b|docker compose|ServiceCallError|\{.*\}/s.test(text)) return { ...base, reason: `${stage} could not be completed.`, next: 'Open Technical details for the recorded error.' };
  return { ...base, reason: readableText(text).replace(/^(?:planner stopped: )?[A-Z_]{4,}:?\s*/, '') || 'The test could not be completed.' };
}
function qualityIssue(value: unknown): string {
  if (typeof value === 'string') return value;
  if (value && typeof value === 'object' && 'message' in value && typeof value.message === 'string') return value.message;
  return '';
}
export function evidenceProblems(e?: Evidence | null): Explanation[] {
  if (!e) return [];
  const problems: Explanation[] = [];
  if (e.quality && e.quality.status !== 'VALID') {
    const shortfall = e.offered_rps != null && e.achieved_rps != null && e.achieved_rps < e.offered_rps * 0.9;
    problems.push({title: 'Measurement incomplete', reason: shortfall
      ? `Requested ${e.offered_rps!.toLocaleString()} requests per second, but measured ${e.achieved_rps!.toLocaleString(undefined, {maximumFractionDigits: 1})}. The requested load was not demonstrated.`
      : 'There is not enough reliable measurement data to judge this test.',
      next: shortfall ? 'Check the load generator’s capacity and available laptop resources before repeating the test.' : 'Review the measurement details and repeat the test.',
      technical: (e.quality.issues ?? []).map(qualityIssue).filter(Boolean).map(redact).join('\n') || undefined});
  }
  for (const slo of e.slo_results ?? []) if (slo.status === 'FAIL' && slo.observed != null) {
    const error = /error/.test(slo.slo);
    const label = error ? 'Error rate' : /p99/.test(slo.slo) ? 'Response time (p99)' : /p95/.test(slo.slo) ? 'Response time (p95)' : readableText(slo.slo);
    const format = (n: number) => error ? `${(n * 100).toLocaleString(undefined, {maximumFractionDigits: 2})}%` : `${n.toLocaleString(undefined, {maximumFractionDigits: 2})} ms`;
    problems.push({title: 'Performance target missed', reason: `${label} was ${format(slo.observed)}; your limit was ${format(slo.limit)}.`, next: 'Review the service’s response at this load before increasing traffic.'});
  }
  return problems;
}
export function experimentProblems(x: Experiment): Explanation[] {
  const run = x.runs?.at(-1);
  const problems = evidenceProblems(x.evidence);
  if (run && ['FAILED', 'TIMED_OUT'].includes(run.status)) problems.unshift(explainFailure(run.reason || (run.status === 'TIMED_OUT' ? 'TIMED_OUT' : run.result?.aborted_by || (run.result?.exit_code != null ? `The load test stopped with exit code ${run.result.exit_code}.` : undefined)), 'Load test'));
  else if (x.status === 'FAILED' && !problems.length) problems.push(explainFailure(null, 'Load test'));
  const policy = x.policy_decisions?.at(-1);
  if (policy?.status === 'REJECTED') problems.push(explainFailure(policy.reason || policy.violations?.join('; '), 'Test limits'));
  if (x.analysis?.status === 'FAILED') problems.push(explainFailure(typeof x.analysis.reason === 'string' ? x.analysis.reason : undefined, 'Results review'));
  return problems;
}
export function campaignProblems(c: CampaignDetail, experiments: Experiment[]): Explanation[] {
  const problems: Explanation[] = [];
  if (c.failure) problems.push(explainFailure(c.failure.reason, c.failure.stage));
  else if (c.status === 'FAILED') problems.push(explainFailure(c.last_error, 'Test'));
  const latest = experiments.at(-1);
  if (latest) problems.push(...experimentProblems(latest));
  if (!problems.length && ['INSUFFICIENT_INFORMATION', 'NO_FEASIBLE_EXPERIMENT', 'REQUEST_REJECTED', 'FAILURE'].includes(c.stop_reason ?? ''))
    problems.push(explainFailure(c.last_stop_decision?.explanation, 'Test conclusion'));
  return problems.filter((p, i) => problems.findIndex(v => v.reason === p.reason) === i);
}
