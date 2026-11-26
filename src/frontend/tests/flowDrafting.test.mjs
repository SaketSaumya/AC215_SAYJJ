// Drafting helpers in flowModel.ts: a drafted UserFlow back in the editor, what may reach the agent, the trial spec.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import ts from 'typescript';
import { readFileSync } from 'node:fs';
const source = readFileSync(new URL('../src/panels/flow/flowModel.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ES2022 } }).outputText;
const {
  EMPTY_FLOW, blankFlow, draftInputs, emptyInputs, firstFailure, flowKey, flowProblems, fromUserFlow, leakedSecrets, quickPizzaFlow,
  toUserFlow, trialSpec,
} = await import('data:text/javascript;base64,' + Buffer.from(compiled).toString('base64'));

const drafted = {
  name: 'Adopt a pet',
  inputs: [{ name: 'password', value: '', secret: true }, { name: 'api_key', value: '', secret: true }],
  steps: [
    { name: 'Add a pet', method: 'POST', path: '/api/v3/pet', headers: { api_key: '{{api_key}}' }, body: { id: '{{$id}}', name: 'Rex' },
      expect: { status: 200, checks: [{ path: '$.status', op: 'equals', value: 'available' }], max_latency_ms: null }, extract: { pet_id: '$.id' } },
    { name: 'See it', method: 'GET', path: '/api/v3/pet/{{pet_id}}', headers: {}, body: null, expect: { status: null, checks: [] }, extract: {} },
  ],
  run: { users: 1, journeys_per_user: 3, pass_threshold: 1, max_duration_sec: 300 },
};

test('a drafted flow fills the editor, keeping the user\'s input values and run size', () => {
  const current = { ...EMPTY_FLOW, users: '20', journeys: '50', inputs: [{ name: 'password', value: 'hunter22', secret: false }] };
  const flow = fromUserFlow(drafted, current, ['POST /pet (addPet)', 'GET /pet/{petId}']);
  assert.deepEqual(flow.inputs, [{ name: 'password', value: 'hunter22', secret: false }, { name: 'api_key', value: '', secret: true }]);
  assert.equal(flow.users, '20');
  assert.equal(flow.journeys, '50');
  assert.equal(flow.steps[0].note, 'POST /pet (addPet)');
  assert.equal(flow.steps[0].status, '200');
  assert.equal(flow.steps[1].status, '');
  assert.equal(flow.steps[1].body, '');
  assert.deepEqual(flow.steps[0].checks, [{ path: '$.status', op: 'equals', value: 'available' }]);
  assert.deepEqual(flowProblems({ ...flow, inputs: flow.inputs.map(i => ({ ...i, value: 'x' })) }), {});
  // and back: the same steps as the agent drafted
  const api = toUserFlow(flow);
  assert.deepEqual(api.steps[0].body, { id: '{{$id}}', name: 'Rex' });
  assert.deepEqual(api.steps[0].extract, { pet_id: '$.id' });
  assert.deepEqual(emptyInputs(flow), ['api_key']);
});

test('only input names and secret flags go to the agent, and a repair blanks values', () => {
  const flow = quickPizzaFlow();
  assert.deepEqual(draftInputs(flow), [{ name: 'username', secret: false }, { name: 'password', secret: true }]);
  const blank = blankFlow(flow);
  assert.ok(blank.inputs.every(i => i.value === ''));
  assert.ok(!JSON.stringify(blank).includes('12345678'));
});

test('a secret value typed into the description, document or a step is caught', () => {
  const flow = quickPizzaFlow(); // password 12345678 is secret
  assert.deepEqual(leakedSecrets(flow, ['log in with 12345678', '']), ['password']);
  assert.deepEqual(leakedSecrets(flow, ['log in', '{"openapi": "3.0.0"}']), []);
  const literal = { ...flow, steps: flow.steps.map((s, i) => (i === 0 ? { ...s, body: '{"password": "12345678"}' } : s)) };
  assert.deepEqual(leakedSecrets(literal, ['', '']), ['password']);
  const short = { ...flow, inputs: [{ name: 'pin', value: '12', secret: true }] };
  assert.deepEqual(leakedSecrets(short, ['order 12 pizzas']), []);
});

test('the trial is one user and one journey, and keeps the steps', () => {
  const spec = trialSpec(quickPizzaFlow());
  assert.deepEqual(spec.flow.run, { users: 1, journeys_per_user: 1, pass_threshold: 1, max_duration_sec: 60 });
  assert.equal(spec.flow.steps.length, 4);
  assert.equal(spec.constraints.execution.max_concurrency, 1);
});

test('the first failing step becomes the repair request', () => {
  const result = { steps: [
    { index: 0, failed: 0, failures: [] },
    { index: 1, failed: 3, failures: [{ reason: 'HTTP 404 (expected 200)', count: 3, sample: '{"error":"not found"}' }] },
  ] };
  assert.deepEqual(firstFailure(result), { step_index: 1, reason: 'HTTP 404 (expected 200)', sample: '{"error":"not found"}' });
  assert.equal(firstFailure({ steps: [{ index: 0, failed: 0, failures: [] }] }), null);
});

test('a trial stays current until the flow itself changes', () => {
  const flow = fromUserFlow(drafted, EMPTY_FLOW, ['note']);
  const again = fromUserFlow(drafted, EMPTY_FLOW, ['another note']);
  assert.equal(flowKey(flow), flowKey(again)); // new step ids and notes do not count
  assert.notEqual(flowKey(flow), flowKey({ ...flow, steps: [{ ...flow.steps[0], path: '/api/v3/pets' }, flow.steps[1]] }));
});
