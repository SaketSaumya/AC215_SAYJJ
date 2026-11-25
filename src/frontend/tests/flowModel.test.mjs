import { test } from 'node:test';
import assert from 'node:assert/strict';
import ts from 'typescript';
import { readFileSync } from 'node:fs';
const source = readFileSync(new URL('../src/panels/flow/flowModel.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ES2022 } }).outputText;
const { EMPTY_FLOW, availableAt, emptyStep, flowCampaignSpec, flowProblems, quickPizzaFlow, toUserFlow } = await import('data:text/javascript;base64,' + Buffer.from(compiled).toString('base64'));

test('the QuickPizza example is a complete flow', () => {
  const flow = quickPizzaFlow();
  assert.deepEqual(flowProblems(flow), {});
  assert.deepEqual(availableAt(flow, 2), ['username', 'password', 'token', 'pizza_id']);
  const api = toUserFlow(flow);
  assert.equal(api.steps.length, 4);
  assert.deepEqual(api.steps[2].body, { pizza_id: '{{pizza_id}}', stars: 5 });
  assert.deepEqual(api.steps[0].expect, { status: 200, checks: [{ path: '$.token', op: 'not_empty' }], max_latency_ms: null });
  assert.deepEqual(api.run, { users: 2, journeys_per_user: 5, pass_threshold: 1, max_duration_sec: 120 });
  assert.equal(api.inputs[1].secret, true);
});

test('a variable used before it is saved, bad JSON and bad paths are reported per field', () => {
  const flow = quickPizzaFlow();
  flow.steps[1].extract = [];
  flow.steps[0].body = '{"username": ';
  flow.steps[3].path = 'api/ratings';
  flow.steps[3].checks = [{ path: 'ratings', op: 'exists', value: '' }];
  const problems = flowProblems(flow);
  assert.match(problems['steps.2.vars'], /\{\{pizza_id\}\}/);
  assert.equal(problems['steps.0.body'], 'The body is not valid JSON');
  assert.ok(problems['steps.3.path'] && problems['steps.3.checks.0']);
});

test('run size limits and the campaign request', () => {
  assert.deepEqual(flowProblems(EMPTY_FLOW), {});
  const big = { ...EMPTY_FLOW, users: '5000', threshold: '40', maxDuration: '5' };
  assert.deepEqual(Object.keys(flowProblems(big)).sort(), ['run.maxDuration', 'run.threshold', 'run.users']);
  const spec = flowCampaignSpec({ ...quickPizzaFlow(), users: '50', maxDuration: '600' });
  assert.equal(spec.objective.type, 'flow_verification');
  assert.deepEqual(spec.workload, { method: 'POST', path: '/api/users/token/login' });
  assert.deepEqual(spec.constraints.execution, { max_concurrency: 50, max_experiment_duration_sec: 600 });
  assert.equal(emptyStep(3).name, 'Step 3');
});

test('built-in variables are always available and unknown ones are named', () => {
  const flow = quickPizzaFlow();
  flow.steps[2].body = '{"pizza_id": "{{pizza_id}}", "ref": "{{$id}}-{{$uuid}}-{{$user}}-{{$journey}}"}';
  assert.deepEqual(flowProblems(flow), {});
  flow.steps[2].body = '{"id": "{{$random}}"}';
  assert.match(flowProblems(flow)['steps.2.vars'], /\{\{\$random\}\} is not built in/);
});
