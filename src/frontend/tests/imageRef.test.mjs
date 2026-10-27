import { test } from 'node:test';
import assert from 'node:assert/strict';
import ts from 'typescript';
import { readFileSync } from 'node:fs';
const source = readFileSync(new URL('../src/lib/imageRef.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ES2022 } }).outputText;
const { splitImageRef, imageReference } = await import('data:text/javascript;base64,' + Buffer.from(compiled).toString('base64'));

test('a tag typed into the image field is not appended twice', () => {
  assert.equal(imageReference('mccutchen/go-httpbin:v2.15.0', 'latest'), 'mccutchen/go-httpbin:v2.15.0');
  assert.equal(imageReference('mccutchen/go-httpbin', 'v2.15.0'), 'mccutchen/go-httpbin:v2.15.0');
  assert.equal(imageReference('nginx', ''), 'nginx:latest');
});

test('registry ports and digests are kept intact', () => {
  assert.deepEqual(splitImageRef('localhost:5000/my-api'), { image: 'localhost:5000/my-api', digest: undefined });
  assert.equal(imageReference('localhost:5000/my-api', 'dev'), 'localhost:5000/my-api:dev');
  assert.equal(imageReference('nginx@sha256:abc', 'latest'), 'nginx@sha256:abc');
  assert.deepEqual(splitImageRef(' ghcr.io/grafana/quickpizza-local:latest '), { image: 'ghcr.io/grafana/quickpizza-local', tag: 'latest', digest: undefined });
});
