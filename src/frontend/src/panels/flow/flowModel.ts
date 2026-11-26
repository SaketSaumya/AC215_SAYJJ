// User flow editor state (text fields, as typed) and its conversion to the API's UserFlow.
// The problems found here mirror the Request Validator (atlas_contracts.flow) so mistakes show while typing;
// the validator stays the authority.
import type { FlowCheckOp, FlowFailure, FlowResult, FlowStep, UserFlow } from '../../api/types';

export interface HeaderRow { key: string; value: string }
export interface CheckRow { path: string; op: FlowCheckOp; value: string }
export interface ExtractRow { name: string; path: string }
export interface InputRow { name: string; value: string; secret: boolean }

export interface StepDraft {
  id: string;
  name: string;
  method: string;
  path: string;
  headers: HeaderRow[];
  body: string; // JSON text, or empty
  status: string; // empty = any 2xx
  maxLatency: string;
  checks: CheckRow[];
  extract: ExtractRow[];
  note?: string; // ATLAS's note on a drafted step: which API operation it calls, what it assumed
}

export interface FlowDraft {
  name: string;
  inputs: InputRow[];
  steps: StepDraft[];
  users: string;
  journeys: string;
  threshold: string; // percent
  maxDuration: string; // seconds
}

export const MAX_STEPS = 10;
export const METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'];
export const CHECK_OPS: { op: FlowCheckOp; label: string; needsValue: boolean }[] = [
  { op: 'exists', label: 'exists', needsValue: false },
  { op: 'not_empty', label: 'is not empty', needsValue: false },
  { op: 'equals', label: 'equals', needsValue: true },
  { op: 'contains', label: 'contains', needsValue: true },
];
const VARIABLE = /\{\{\s*(\$?[A-Za-z_][A-Za-z0-9_]*)\s*\}\}/g;
/** Set by the load generator for every journey, so each journey can use its own test data. */
export const BUILT_IN: { name: string; meaning: string }[] = [
  { name: '$id', meaning: 'an integer unique to this journey (e.g. a new pet or order id)' },
  { name: '$uuid', meaning: 'a random UUID' },
  { name: '$user', meaning: 'the simulated user number (1…users)' },
  { name: '$journey', meaning: "this user's journey number (1…journeys)" },
];
export const NAME = /^[A-Za-z_][A-Za-z0-9_]{0,39}$/;
export const JSON_PATH = /^\$(\.[A-Za-z_][A-Za-z0-9_-]*|\[\d{1,4}\])*$/;

let counter = 0;
const newId = () => `step-${Date.now().toString(36)}-${(counter++).toString(36)}`;

export const isMutating = (method: string) => ['POST', 'PUT', 'PATCH', 'DELETE'].includes(method);

export function emptyStep(n: number): StepDraft {
  return { id: newId(), name: `Step ${n}`, method: 'GET', path: '/', headers: [], body: '', status: '', maxLatency: '', checks: [], extract: [] };
}

export const EMPTY_FLOW: FlowDraft = {
  name: 'User flow', inputs: [], steps: [emptyStep(1)], users: '1', journeys: '3', threshold: '100', maxDuration: '300',
};

/** QuickPizza's journey: log in, get a recommendation, rate it, see the rating. The password is QuickPizza's
 *  public demo password, marked secret to show how credentials are handled. */
export function quickPizzaFlow(): FlowDraft {
  const auth = [{ key: 'Authorization', value: 'token {{token}}' }];
  return {
    name: 'Rate a recommended pizza',
    inputs: [{ name: 'username', value: 'default', secret: false }, { name: 'password', value: '12345678', secret: true }],
    steps: [
      { ...emptyStep(1), name: 'Log in', method: 'POST', path: '/api/users/token/login',
        body: '{\n  "username": "{{username}}",\n  "password": "{{password}}"\n}', status: '200',
        checks: [{ path: '$.token', op: 'not_empty', value: '' }], extract: [{ name: 'token', path: '$.token' }] },
      { ...emptyStep(2), name: 'Get a recommendation', method: 'POST', path: '/api/pizza', headers: auth,
        body: '{\n  "maxCaloriesPerSlice": 1000,\n  "mustBeVegetarian": false\n}', status: '200',
        checks: [{ path: '$.pizza.name', op: 'not_empty', value: '' }], extract: [{ name: 'pizza_id', path: '$.pizza.id' }] },
      { ...emptyStep(3), name: 'Rate it', method: 'POST', path: '/api/ratings', headers: auth,
        body: '{\n  "pizza_id": "{{pizza_id}}",\n  "stars": 5\n}', status: '201' },
      { ...emptyStep(4), name: 'See my ratings', method: 'GET', path: '/api/ratings', headers: auth, status: '200',
        maxLatency: '2000', checks: [{ path: '$.ratings', op: 'not_empty', value: '' }] },
    ],
    users: '2', journeys: '5', threshold: '100', maxDuration: '120',
  };
}

/** Variables a step can use: the inputs plus what earlier steps saved. */
export function availableAt(flow: FlowDraft, index: number): string[] {
  const names = flow.inputs.map(i => i.name).filter(n => NAME.test(n));
  for (const step of flow.steps.slice(0, index)) names.push(...step.extract.map(e => e.name).filter(n => NAME.test(n)));
  return [...new Set(names)];
}

function used(step: StepDraft): string[] {
  const text = [step.path, ...step.headers.map(h => h.value), step.body, ...step.checks.map(c => c.value)].join('\n');
  return [...text.matchAll(VARIABLE)].map(m => m[1]);
}

function parseBody(text: string): { value?: unknown; error?: string } {
  if (!text.trim()) return {};
  try {
    return { value: JSON.parse(text) };
  } catch {
    return { error: 'not valid JSON' };
  }
}

function int(text: string): number | null {
  return /^\d+$/.test(text.trim()) ? Number(text.trim()) : null;
}

/** Problems keyed by field ("steps.0.path", "run.users", ...); empty when the flow can be submitted. */
export function flowProblems(flow: FlowDraft): Record<string, string> {
  const out: Record<string, string> = {};
  if (!flow.name.trim()) out.name = 'Give the flow a name';
  const seen = new Set<string>();
  flow.inputs.forEach((input, i) => {
    if (!NAME.test(input.name)) out[`inputs.${i}.name`] = 'Letters, digits and _ only, not starting with a digit';
    else if (seen.has(input.name)) out[`inputs.${i}.name`] = `${input.name} is defined twice`;
    seen.add(input.name);
  });
  if (!flow.steps.length) out.steps = 'Add at least one step';
  if (flow.steps.length > MAX_STEPS) out.steps = `At most ${MAX_STEPS} steps`;
  flow.steps.forEach((step, i) => {
    const p = `steps.${i}`;
    if (!step.name.trim()) out[`${p}.name`] = 'Name the step';
    if (!step.path.startsWith('/') || step.path.startsWith('//')) out[`${p}.path`] = 'Start with a single "/": the flow runs against the target';
    if (parseBody(step.body).error) out[`${p}.body`] = 'The body is not valid JSON';
    if (step.status.trim() && !(int(step.status) && int(step.status)! >= 100 && int(step.status)! <= 599)) out[`${p}.status`] = '100–599';
    if (step.maxLatency.trim() && !int(step.maxLatency)) out[`${p}.maxLatency`] = 'Milliseconds';
    step.headers.forEach((h, j) => { if (!h.key.trim()) out[`${p}.headers.${j}`] = 'Header name needed'; });
    step.checks.forEach((c, j) => {
      if (!JSON_PATH.test(c.path)) out[`${p}.checks.${j}`] = 'Use a path like $.token or $.items[0].id';
      else if (CHECK_OPS.find(o => o.op === c.op)?.needsValue && !c.value.trim()) out[`${p}.checks.${j}`] = 'Give a value';
    });
    step.extract.forEach((e, j) => {
      if (!NAME.test(e.name)) out[`${p}.extract.${j}`] = 'Variable name: letters, digits and _';
      else if (!JSON_PATH.test(e.path)) out[`${p}.extract.${j}`] = 'Use a path like $.token';
    });
    const known = new Set([...availableAt(flow, i), ...BUILT_IN.map(b => b.name)]);
    const missing = [...new Set(used(step).filter(v => !known.has(v)))];
    const unknownBuiltIn = missing.filter(v => v.startsWith('$'));
    const unsaved = missing.filter(v => !v.startsWith('$'));
    if (unsaved.length) out[`${p}.vars`] = `Uses ${unsaved.map(v => `{{${v}}}`).join(', ')} before an input or earlier step saves it`;
    else if (unknownBuiltIn.length) out[`${p}.vars`] = `${unknownBuiltIn.map(v => `{{${v}}}`).join(', ')} is not built in; use ${BUILT_IN.map(b => `{{${b.name}}}`).join(', ')}`;
  });
  const users = int(flow.users);
  const journeys = int(flow.journeys);
  const threshold = int(flow.threshold);
  const duration = int(flow.maxDuration);
  if (!users || users > 1000) out['run.users'] = '1–1,000 users';
  if (!journeys || journeys > 1000) out['run.journeys'] = '1–1,000 journeys per user';
  if (threshold == null || threshold < 50 || threshold > 100) out['run.threshold'] = '50–100%';
  if (!duration || duration < 10 || duration > 1800) out['run.maxDuration'] = '10–1,800 seconds';
  return out;
}

function checkValue(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

/** The API's UserFlow; call only when flowProblems() is empty. */
export function toUserFlow(flow: FlowDraft): UserFlow {
  const steps: FlowStep[] = flow.steps.map(step => ({
    name: step.name.trim(),
    method: step.method,
    path: step.path.trim(),
    headers: Object.fromEntries(step.headers.map(h => [h.key.trim(), h.value])),
    body: parseBody(step.body).value ?? null,
    expect: {
      status: int(step.status),
      checks: step.checks.map(c => ({ path: c.path, op: c.op, ...(CHECK_OPS.find(o => o.op === c.op)?.needsValue ? { value: checkValue(c.value) } : {}) })),
      max_latency_ms: int(step.maxLatency),
    },
    extract: Object.fromEntries(step.extract.map(e => [e.name, e.path])),
  }));
  return {
    name: flow.name.trim(),
    inputs: flow.inputs.map(i => ({ name: i.name, value: i.value, secret: i.secret })),
    steps,
    run: {
      users: int(flow.users)!,
      journeys_per_user: int(flow.journeys)!,
      pass_threshold: int(flow.threshold)! / 100,
      max_duration_sec: int(flow.maxDuration)!,
    },
  };
}

/** The campaign request for a flow: objective, the first request as the workload, and limits that fit the run. */
export function flowCampaignSpec(flow: FlowDraft): Record<string, unknown> {
  const userFlow = toUserFlow(flow);
  const first = userFlow.steps[0];
  return {
    objective: { type: 'flow_verification' },
    workload: { method: first.method, path: first.path.replace(/\{\{[^}]*\}\}/g, 'x') },
    flow: userFlow,
    constraints: {
      execution: { max_concurrency: Math.max(userFlow.run.users, 1), max_experiment_duration_sec: userFlow.run.max_duration_sec },
      budget: { max_experiments: 3, max_total_runtime_sec: userFlow.run.max_duration_sec * 3 },
    },
  };
}

// ── ATLAS drafting (Flow Drafting agent) ─────────────────────────────────────────────────────────────────────────

export const MAX_DESCRIPTION_CHARS = 4000;
export const MAX_API_DOCUMENT_CHARS = 2_000_000;

/** The drafting side of the editor: what the user described and uploaded, and what the last draft said. */
export interface FlowAssist {
  description: string;
  docName: string;
  docText: string;
  notes: string[];
  added: string[]; // inputs the draft added: the user fills in their values
  previous: FlowDraft | null; // the flow before the last draft or repair, for Undo
}

export const EMPTY_ASSIST: FlowAssist = { description: '', docName: '', docText: '', notes: [], added: [], previous: null };

function textOf(value: unknown): string {
  return value === undefined || value === null ? '' : typeof value === 'string' ? value : JSON.stringify(value);
}

/** A drafted UserFlow back in the editor. Input values (and secret flags) the user already set are kept by name,
 *  and so is the run size: the draft never changes how much load runs. */
export function fromUserFlow(flow: UserFlow, current: FlowDraft, stepNotes: string[] = []): FlowDraft {
  const known = new Map(current.inputs.map(i => [i.name, i]));
  return {
    ...current,
    name: flow.name,
    inputs: flow.inputs.map(i => ({ name: i.name, value: known.get(i.name)?.value ?? '', secret: known.get(i.name)?.secret ?? !!i.secret })),
    steps: flow.steps.map((s, n) => ({
      ...emptyStep(n + 1),
      name: s.name,
      method: s.method,
      path: s.path,
      headers: Object.entries(s.headers ?? {}).map(([key, value]) => ({ key, value })),
      body: s.body === undefined || s.body === null ? '' : JSON.stringify(s.body, null, 2),
      status: s.expect?.status ? String(s.expect.status) : '',
      maxLatency: s.expect?.max_latency_ms ? String(s.expect.max_latency_ms) : '',
      checks: (s.expect?.checks ?? []).map(c => ({ path: c.path, op: c.op, value: textOf(c.value) })),
      extract: Object.entries(s.extract ?? {}).map(([name, path]) => ({ name, path })),
      note: stepNotes[n] || undefined,
    })),
  };
}

/** Input names and secret flags, never values: what the agent may know about the inputs. */
export const draftInputs = (flow: FlowDraft) => flow.inputs.filter(i => NAME.test(i.name)).map(i => ({ name: i.name, secret: i.secret }));

/** The flow as the agent sees it for a repair: input values blank. Call only when flowProblems() is empty. */
export function blankFlow(flow: FlowDraft): UserFlow {
  const out = toUserFlow(flow);
  return { ...out, inputs: out.inputs.map(i => ({ ...i, value: '' })) };
}

/** Names of secret inputs whose value appears in text bound for the model. Values under 4 characters are not
 *  searched for: they would match ordinary text. */
export function leakedSecrets(flow: FlowDraft, texts: string[]): string[] {
  const haystack = [...texts, JSON.stringify(flow.steps)].join('\n');
  return flow.inputs.filter(i => i.secret && i.value.length >= 4 && haystack.includes(i.value)).map(i => i.name);
}

/** Inputs without a value yet (the draft adds inputs blank). */
export const emptyInputs = (flow: FlowDraft) => flow.inputs.filter(i => NAME.test(i.name) && !i.value).map(i => i.name);

/** One journey by one user: the trial run that checks the steps before the real run. */
export function trialSpec(flow: FlowDraft): Record<string, unknown> {
  return flowCampaignSpec({ ...flow, users: '1', journeys: '1', threshold: '100', maxDuration: '60' });
}

/** The first failing step of a flow result, as the repair request needs it. */
export function firstFailure(result: FlowResult): FlowFailure | null {
  const step = result.steps.find(s => s.failed > 0);
  if (!step) return null;
  const failure = step.failures[0];
  return { step_index: step.index, reason: (failure?.reason || 'the step failed').slice(0, 300), sample: failure?.sample?.slice(0, 500) ?? null };
}

/** Compare flows ignoring ATLAS's notes: a trial is current while this key is unchanged. */
export const flowKey = (flow: FlowDraft) => JSON.stringify({ ...flow, steps: flow.steps.map(({ id: _id, note: _note, ...rest }) => rest) });
