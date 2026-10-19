import { test } from 'node:test';
import assert from 'node:assert/strict';
import ts from 'typescript';
import { readFileSync } from 'node:fs';
const source = readFileSync(new URL('../src/panels/clarification/descriptionForm.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ES2022 } }).outputText;
const { EMPTY_TARGETS, descriptionTargets, mergeDescription, reviewedRequest } = await import('data:text/javascript;base64,' + Buffer.from(compiled).toString('base64'));
const specs = [1000, 3000, 7000].map(rate => ({objective:{type:'performance_characterization'},slo:{p95_latency_ms:50,max_error_rate:0.01},workload:{method:'GET',path:'/api/doughs',target_rps:rate,headers:{Authorization:'demo'}},constraints:{budget:{max_cost_usd:3,max_experiments:1},execution:{max_rps:10000}}}));
test('fills common fields and retains separate campaign rates', () => {
  const incoming = descriptionTargets(specs, 20);
  assert.equal(incoming.p95, '50');
  assert.equal(incoming.path, '/api/doughs');
  assert.equal(incoming.targetRps, '');
  assert.equal(incoming.errPct, '1');
  const {merged,conflicts} = mergeDescription(EMPTY_TARGETS, incoming, new Set());
  assert.deepEqual(conflicts, []); // untouched defaults are not conflicts
  assert.equal(merged.objective, 'performance_characterization');
  const result = reviewedRequest(specs, {...merged,p95:'75'}, ['1000','4000','7000'], {type:'docker_image'});
  assert.deepEqual(result.specs.map(s=>s.workload.target_rps), [1000,4000,7000]);
  assert.ok(result.specs.every(s=>s.slo.p95_latency_ms===75));
  assert.ok(result.specs.every(s=>s.workload.headers.Authorization==='demo'));
  assert.ok(result.specs.every(s=>s.constraints.budget.max_cost_usd===undefined));
  assert.equal(result.total_budget_usd,20);
  assert.equal(specs[1].workload.target_rps,3000);
});
test('manual edits are preserved and conflicts require a choice', () => {
  const {merged,conflicts} = mergeDescription({...EMPTY_TARGETS,p95:'80'}, descriptionTargets(specs,20), new Set(['p95']));
  assert.equal(merged.p95,'80');
  assert.deepEqual(conflicts,['p95']);
});
test('different per-campaign endpoints are not overwritten by the first one', () => {
  const different=structuredClone(specs);
  different[1].workload.path='/different';
  const incoming=descriptionTargets(different,20);
  assert.equal(incoming.path,'');
  const result=reviewedRequest(different,incoming,['1000','3000','7000'],{});
  assert.deepEqual(result.specs.map(s=>s.workload.path),['/api/doughs','/different','/api/doughs']);
});
test('switching objective removes stale fixed rate and zero budget survives', () => {
  const incoming=descriptionTargets([specs[0]],0);
  const result=reviewedRequest([specs[0]],{...incoming,objective:'capacity_estimation'},[],{});
  assert.equal(result.specs[0].workload.target_rps,undefined);
  assert.equal(result.total_budget_usd,0);
});
test('incomplete extraction does not restore stale default inputs', () => {
  const incoming=descriptionTargets([{slo:{p95_latency_ms:50}}]);
  assert.equal(incoming.p95,'50');
  assert.equal(incoming.objective,'');
  assert.equal(incoming.path,'');
});
