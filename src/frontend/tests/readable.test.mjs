import { test } from 'node:test';
import assert from 'node:assert/strict';
import ts from 'typescript';
import { readFileSync } from 'node:fs';
function moduleUrl(path) {
  let code = ts.transpileModule(readFileSync(path, 'utf8'), {compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022}}).outputText;
  code = code.replace(/from ['"](\.[^'"]+)['"]/g, (_, spec) => `from '${moduleUrl(new URL(spec + '.ts', path))}'`);
  return 'data:text/javascript;base64,' + Buffer.from(code).toString('base64');
}
const {readableQuestions, conversationItems, explainFailure, campaignProblems, experimentProblems, evidenceProblems} = await import(moduleUrl(new URL('../src/lib/readable.ts',import.meta.url)));
const {eventsToDecisions} = await import(moduleUrl(new URL('../src/panels/campaigns/events.ts',import.meta.url)));

test('questions name the correct test and explain settings instead of schema paths', () => {
  const text = readableQuestions(['Conflict in specs[2].workload.path: form says "/"; description says "/pizza".', 'specs[0].objective.type: capacity_estimation']);
  assert.match(text,/Test 3: request path/); assert.match(text,/Test 1: test goal/);
  assert.match(text,/highest load/); assert.doesNotMatch(text,/specs\[|workload\.|capacity_estimation/);
});
test('conversation retains question/answer order, omits internal system notes and hides secrets', () => {
  const input = [
    {role:'user',content:'(structured spec only)',data:{structured_only:true},created_at:'2026-10-20T10:00:00Z'},
    {role:'agent',content:'internal',data:{questions:['Which port does the container listen on?']},created_at:'2026-10-20T10:00:01Z'},
    {role:'user',content:'Port 3333. Authorization: Bearer private-token',data:{},created_at:'2026-10-20T10:00:02Z'},
    {role:'system',content:'phase.changed',data:{},created_at:'2026-10-20T10:00:03Z'},
  ];
  const before = JSON.stringify(input); const messages = conversationItems(input);
  assert.deepEqual(messages.map(x=>x.role),['user','agent','user']);
  assert.match(messages[0].text,/settings in the form/); assert.match(messages[1].text,/Which port/);
  assert.match(messages[2].text,/3333/); assert.doesNotMatch(JSON.stringify(messages),/private-token|phase.changed/);
  assert.equal(JSON.stringify(input),before);
});
test('updates hide internal event types and object IDs by default', () => {
  const decisions=eventsToDecisions([{ts:'2026-10-20T10:00:01Z',type:'request.incomplete',message:'more information needed',level:'info',data:{missing_fields:['specs[0].slo.p95_latency_ms'],run_id:'private-id'}}],'2026-10-20T10:00:00Z');
  assert.match(decisions[0].evidence,/response-time target/);
  assert.doesNotMatch(decisions[0].time+decisions[0].text+decisions[0].evidence,/request.incomplete|specs\[|private-id/);
});
test('authentication failure explains what happened and what to do', () => {
  const result=explainFailure('HTTP 401 Authorization: Bearer do-not-show', 'Load test');
  assert.match(result.reason,/authentication/); assert.match(result.next,/header or token/);
  assert.doesNotMatch(JSON.stringify(result),/do-not-show/);
});
test('a timeout is not guessed to be an authentication or memory issue', () => {
  const result=explainFailure('Target did not become ready before the deadline', 'Service setup');
  assert.match(result.reason,/did not become ready/); assert.match(result.next,/port/);
  const unknown=explainFailure(undefined, 'Load test'); assert.match(unknown.reason,/no detailed reason/);
});
test('partial measurements explain achieved load and never claim server overload', () => {
  const problems=evidenceProblems({offered_rps:5000,achieved_rps:3022,quality:{status:'PARTIAL',issues:['iterations dropped']}});
  assert.match(problems[0].reason,/5,000/); assert.match(problems[0].reason,/3,022/);
  assert.doesNotMatch(problems[0].reason,/server.*overload/); assert.match(problems[0].technical,/dropped/);
});
test('failed performance targets show the measured value and limit, including zero', () => {
  const problems=evidenceProblems({quality:{status:'VALID'},slo_results:[{slo:'p95_latency_ms',status:'FAIL',observed:90,limit:50},{slo:'error_rate',status:'FAIL',observed:0.1,limit:0}]});
  assert.match(problems[0].reason,/90 ms.*50 ms/); assert.match(problems[1].reason,/10%.*0%/);
});
test('recovered run errors do not become final failures; individual failed runs remain explained', () => {
  const exp={status:'FINISHED',runs:[{status:'FAILED',reason:'HTTP 401'},{status:'SUCCEEDED'}],evidence:{quality:{status:'VALID'},slo_results:[]}};
  assert.deepEqual(experimentProblems(exp),[]);
  assert.deepEqual(campaignProblems({status:'FINISHED',stop_reason:'OBJECTIVE_REACHED',last_error:'old timeout'},[exp]),[]);
  assert.match(experimentProblems({...exp,status:'FAILED',runs:[{status:'FAILED',reason:'HTTP 401'}]})[0].reason,/authentication/);
});
test('recorded deployment cause is used even when no experiment ran', () => {
  const problems=campaignProblems({status:'FAILED',stop_reason:'FAILURE',failure:{stage:'Service setup',reason:'Cannot connect to the Docker daemon'}},[]);
  assert.match(problems[0].reason,/connect to Docker/);
});

test('JSON inside a user description is summarized and secret URL parameters are hidden', () => {
  const [item] = conversationItems([{role:'user',content:'{"Authorization":"token private"}\nTest at 1000 rps',data:{},created_at:''}]);
  assert.match(item.text,/request headers/); assert.match(item.text,/1000 rps/); assert.doesNotMatch(item.text,/private|[{}]/);
  const error=explainFailure('Cannot open https://name:password@example.com/?token=secretvalue');
  assert.doesNotMatch(JSON.stringify(error),/name:password|secretvalue/);
});
test('failed analysis and rejected test limits have visible causes', () => {
  const problems=experimentProblems({status:'REJECTED',runs:[],policy_decisions:[{status:'REJECTED',reason:'The requested load exceeds the platform limit.'}],analysis:{status:'FAILED',reason:'MODEL_ERROR'}});
  assert.match(problems[0].reason,/platform limit/); assert.match(problems[1].reason,/AI service/);
});
