// Step-by-step user flow editor (New Test → Describe → User flow). Each card is one request of the journey:
// method, path, headers, JSON body, what counts as success, and values to save for later steps.
import { useState } from 'react';
import { useTheme } from '../../context/ThemeContext';
import { SectionLabel } from '../../components/ui';
import {
  BUILT_IN, CHECK_OPS, MAX_STEPS, METHODS, NAME, availableAt, emptyStep, flowProblems, isMutating, quickPizzaFlow, toUserFlow,
  type FlowDraft, type StepDraft,
} from './flowModel';

const MONO = 'var(--font-mono)';

function Problem({ text }: { text?: string }) {
  return text ? <div role="alert" style={{ fontSize: 11, color: 'var(--atlas-warn)', marginTop: 4 }}>{text}</div> : null;
}

function Small({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label style={{ display: 'block', minWidth: 0 }}>
      <span className="atlas-label" style={{ display: 'block', fontSize: 10 }}>{label}</span>
      {children}
    </label>
  );
}

export function FlowEditor({ flow, setFlow, locked, quickPizza }: {
  flow: FlowDraft; setFlow: (f: FlowDraft) => void; locked: boolean; quickPizza: boolean;
}) {
  const { colors } = useTheme();
  const [showJson, setShowJson] = useState(false);
  const problems = flowProblems(flow);
  const set = (patch: Partial<FlowDraft>) => setFlow({ ...flow, ...patch });
  const setStep = (i: number, patch: Partial<StepDraft>) => set({ steps: flow.steps.map((s, j) => (j === i ? { ...s, ...patch } : s)) });
  const move = (i: number, by: number) => {
    const steps = [...flow.steps];
    const [step] = steps.splice(i, 1);
    steps.splice(i + by, 0, step);
    set({ steps });
  };
  const users = Number(flow.users) || 0;
  const journeys = Number(flow.journeys) || 0;
  const total = users * journeys;
  const iconButton = { fontSize: 11, padding: '3px 8px' };

  return (
    <div style={{ opacity: locked ? 0.6 : 1, pointerEvents: locked ? 'none' : undefined, display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'flex-end' }}>
        <div style={{ flex: '1 1 260px' }}>
          <Small label="Flow name"><input className="atlas-input" value={flow.name} onChange={e => set({ name: e.target.value })} /></Small>
          <Problem text={problems.name} />
        </div>
        {quickPizza && <button type="button" className="btn-ghost" style={{ fontSize: 11 }} onClick={() => setFlow(quickPizzaFlow())}>Load QuickPizza example</button>}
        <button type="button" className="btn-ghost" style={{ fontSize: 11 }} onClick={() => setShowJson(v => !v)} disabled={Object.keys(problems).length > 0}>
          {showJson ? 'Hide JSON' : 'View as JSON'}
        </button>
      </div>

      {/* Inputs */}
      <div className="atlas-card" style={{ padding: '14px 16px' }}>
        <SectionLabel style={{ fontSize: 10, marginBottom: 8 }}>Inputs: values the steps can use as {'{{name}}'}</SectionLabel>
        {flow.inputs.length === 0 && <div style={{ fontSize: 12, color: colors.textMuted, marginBottom: 8 }}>None yet. Add test credentials or search terms here.</div>}
        {flow.inputs.map((input, i) => (
          <div key={i} style={{ marginBottom: 8 }}>
            <div style={{ display: 'grid', gridTemplateColumns: 'minmax(120px,1fr) minmax(0,2fr) auto auto', gap: 8, alignItems: 'center' }}>
              <input className="atlas-input" aria-label={`Input ${i + 1} name`} placeholder="username" style={{ fontFamily: MONO }}
                value={input.name} onChange={e => set({ inputs: flow.inputs.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)) })} />
              <input className="atlas-input" aria-label={`Input ${i + 1} value`} type={input.secret ? 'password' : 'text'} placeholder="value"
                value={input.value} onChange={e => set({ inputs: flow.inputs.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)) })} />
              <label style={{ fontSize: 11, color: colors.textMuted, display: 'flex', gap: 4, alignItems: 'center' }}>
                <input type="checkbox" checked={input.secret} onChange={e => set({ inputs: flow.inputs.map((x, j) => (j === i ? { ...x, secret: e.target.checked } : x)) })} />
                secret
              </label>
              <button type="button" className="btn-ghost" style={iconButton} aria-label={`Remove input ${i + 1}`} onClick={() => set({ inputs: flow.inputs.filter((_, j) => j !== i) })}>✕</button>
            </div>
            <Problem text={problems[`inputs.${i}.name`]} />
            {!input.value && NAME.test(input.name) && <div style={{ fontSize: 11, color: colors.textMuted, marginTop: 4 }}>No value yet: fill it in before running.</div>}
          </div>
        ))}
        <button type="button" className="btn-ghost" style={{ fontSize: 11, padding: '4px 10px' }} onClick={() => set({ inputs: [...flow.inputs, { name: '', value: '', secret: false }] })}>+ Add input</button>
        <div style={{ fontSize: 11, color: colors.textMuted, marginTop: 8 }}>Secret values are hidden in ATLAS's screens and reports and are never sent to an AI model.
          Built in for every journey: {BUILT_IN.map(b => <span key={b.name} title={b.meaning} style={{ fontFamily: MONO, marginRight: 8 }}>{`{{${b.name}}}`}</span>)}: use <span style={{ fontFamily: MONO }}>{'{{$id}}'}</span> for ids the service expects you to choose, so simulated users don't share records.</div>
      </div>

      {/* Steps */}
      {flow.steps.map((step, i) => {
        const p = `steps.${i}`;
        const vars = availableAt(flow, i);
        const insert = (name: string) => setStep(i, { body: `${step.body}{{${name}}}` });
        return (
          <div key={step.id} className="atlas-card" style={{ padding: '14px 16px', borderColor: Object.keys(problems).some(k => k.startsWith(`${p}.`)) ? 'color-mix(in srgb, var(--atlas-warn) 45%, transparent)' : undefined }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
              <span style={{ fontFamily: MONO, fontSize: 12, color: colors.textMuted }}>{i + 1}</span>
              <input className="atlas-input" aria-label={`Step ${i + 1} name`} style={{ flex: 1 }} value={step.name} onChange={e => setStep(i, { name: e.target.value })} />
              {isMutating(step.method) && <span title="This step can change data in the service" style={{ fontSize: 10, color: 'var(--atlas-warn)', border: '1px solid color-mix(in srgb, var(--atlas-warn) 40%, transparent)', padding: '2px 6px', borderRadius: 3 }}>changes data</span>}
              <button type="button" className="btn-ghost" style={iconButton} aria-label={`Move step ${i + 1} up`} disabled={i === 0} onClick={() => move(i, -1)}>↑</button>
              <button type="button" className="btn-ghost" style={iconButton} aria-label={`Move step ${i + 1} down`} disabled={i === flow.steps.length - 1} onClick={() => move(i, 1)}>↓</button>
              <button type="button" className="btn-ghost" style={iconButton} aria-label={`Duplicate step ${i + 1}`} disabled={flow.steps.length >= MAX_STEPS}
                onClick={() => set({ steps: [...flow.steps.slice(0, i + 1), { ...step, id: emptyStep(0).id, name: `${step.name} (copy)` }, ...flow.steps.slice(i + 1)] })}>⧉</button>
              <button type="button" className="btn-ghost" style={iconButton} aria-label={`Delete step ${i + 1}`} disabled={flow.steps.length === 1} onClick={() => set({ steps: flow.steps.filter((_, j) => j !== i) })}>✕</button>
            </div>
            <Problem text={problems[`${p}.name`]} />
            {step.note && (
              <div style={{ fontSize: 11, color: colors.textMuted, margin: '-2px 0 10px', paddingLeft: 20 }}>
                <span style={{ color: 'var(--atlas-ok)', marginRight: 6 }}>ATLAS</span>{step.note}
              </div>
            )}

            <div style={{ display: 'grid', gridTemplateColumns: '110px minmax(0,1fr)', gap: 8 }}>
              <select className="atlas-input" aria-label={`Step ${i + 1} method`} value={step.method} onChange={e => setStep(i, { method: e.target.value })}>
                {METHODS.map(m => <option key={m}>{m}</option>)}
              </select>
              <input className="atlas-input" aria-label={`Step ${i + 1} path`} style={{ fontFamily: MONO }} placeholder="/api/items?q={{term}}" value={step.path} onChange={e => setStep(i, { path: e.target.value })} />
            </div>
            <Problem text={problems[`${p}.path`]} />

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 260px), 1fr))', gap: 12, marginTop: 10 }}>
              <div>
                <span className="atlas-label" style={{ display: 'block', fontSize: 10 }}>Headers</span>
                {step.headers.map((h, j) => (
                  <div key={j} style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) minmax(0,1.4fr) auto', gap: 6, marginBottom: 6 }}>
                    <input className="atlas-input" aria-label={`Step ${i + 1} header ${j + 1} name`} placeholder="Authorization" value={h.key}
                      onChange={e => setStep(i, { headers: step.headers.map((x, k) => (k === j ? { ...x, key: e.target.value } : x)) })} />
                    <input className="atlas-input" aria-label={`Step ${i + 1} header ${j + 1} value`} style={{ fontFamily: MONO }} placeholder="token {{token}}" value={h.value}
                      onChange={e => setStep(i, { headers: step.headers.map((x, k) => (k === j ? { ...x, value: e.target.value } : x)) })} />
                    <button type="button" className="btn-ghost" style={iconButton} aria-label="Remove header" onClick={() => setStep(i, { headers: step.headers.filter((_, k) => k !== j) })}>✕</button>
                    {problems[`${p}.headers.${j}`] && <div style={{ gridColumn: '1 / -1' }}><Problem text={problems[`${p}.headers.${j}`]} /></div>}
                  </div>
                ))}
                <button type="button" className="btn-ghost" style={{ fontSize: 11, padding: '4px 10px' }} onClick={() => setStep(i, { headers: [...step.headers, { key: '', value: '' }] })}>+ Header</button>
              </div>
              <div>
                <span className="atlas-label" style={{ display: 'block', fontSize: 10 }}>Body (JSON, optional)</span>
                <textarea className="atlas-input" aria-label={`Step ${i + 1} body`} style={{ height: 84, fontSize: 11, fontFamily: MONO, resize: 'vertical' }}
                  placeholder='{"item": "{{item_id}}", "qty": 1}' value={step.body} onChange={e => setStep(i, { body: e.target.value })} />
                <Problem text={problems[`${p}.body`]} />
              </div>
            </div>

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center', marginTop: 8 }}>
              <span style={{ fontSize: 11, color: colors.textMuted }}>Available here (click to add to the body):</span>
              {vars.map(v => (
                <button key={v} type="button" className="btn-ghost" style={{ fontSize: 11, padding: '2px 8px', fontFamily: MONO, textTransform: 'none', letterSpacing: 0 }} onClick={() => insert(v)}>{`{{${v}}}`}</button>
              ))}
              {BUILT_IN.map(b => (
                <button key={b.name} type="button" className="btn-ghost" title={b.meaning} style={{ fontSize: 11, padding: '2px 8px', fontFamily: MONO, textTransform: 'none', letterSpacing: 0, opacity: 0.75 }} onClick={() => insert(b.name)}>{`{{${b.name}}}`}</button>
              ))}
            </div>
            <Problem text={problems[`${p}.vars`]} />

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 260px), 1fr))', gap: 12, marginTop: 12 }}>
              <div>
                <span className="atlas-label" style={{ display: 'block', fontSize: 10 }}>Expect</span>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6, marginBottom: 6 }}>
                  <input className="atlas-input" aria-label={`Step ${i + 1} expected status`} placeholder="status (any 2xx)" value={step.status} onChange={e => setStep(i, { status: e.target.value.replace(/\D/g, '') })} />
                  <input className="atlas-input" aria-label={`Step ${i + 1} max latency`} placeholder="max latency ms" value={step.maxLatency} onChange={e => setStep(i, { maxLatency: e.target.value.replace(/\D/g, '') })} />
                </div>
                <Problem text={problems[`${p}.status`] ?? problems[`${p}.maxLatency`]} />
                {step.checks.map((c, j) => {
                  const needsValue = CHECK_OPS.find(o => o.op === c.op)?.needsValue;
                  return (
                    <div key={j} style={{ marginBottom: 6 }}>
                      <div style={{ display: 'grid', gridTemplateColumns: needsValue ? 'minmax(0,1.2fr) minmax(0,1fr) minmax(0,1fr) auto' : 'minmax(0,1.2fr) minmax(0,1fr) auto', gap: 6 }}>
                        <input className="atlas-input" aria-label={`Step ${i + 1} check ${j + 1} path`} style={{ fontFamily: MONO }} placeholder="$.order_id" value={c.path}
                          onChange={e => setStep(i, { checks: step.checks.map((x, k) => (k === j ? { ...x, path: e.target.value } : x)) })} />
                        <select className="atlas-input" aria-label={`Step ${i + 1} check ${j + 1} rule`} value={c.op}
                          onChange={e => setStep(i, { checks: step.checks.map((x, k) => (k === j ? { ...x, op: e.target.value as typeof c.op } : x)) })}>
                          {CHECK_OPS.map(o => <option key={o.op} value={o.op}>{o.label}</option>)}
                        </select>
                        {needsValue && <input className="atlas-input" aria-label={`Step ${i + 1} check ${j + 1} value`} placeholder="value" value={c.value}
                          onChange={e => setStep(i, { checks: step.checks.map((x, k) => (k === j ? { ...x, value: e.target.value } : x)) })} />}
                        <button type="button" className="btn-ghost" style={iconButton} aria-label="Remove check" onClick={() => setStep(i, { checks: step.checks.filter((_, k) => k !== j) })}>✕</button>
                      </div>
                      <Problem text={problems[`${p}.checks.${j}`]} />
                    </div>
                  );
                })}
                <button type="button" className="btn-ghost" style={{ fontSize: 11, padding: '4px 10px' }} onClick={() => setStep(i, { checks: [...step.checks, { path: '$.', op: 'exists', value: '' }] })}>+ Response check</button>
              </div>
              <div>
                <span className="atlas-label" style={{ display: 'block', fontSize: 10 }}>Save from response</span>
                {step.extract.map((x, j) => (
                  <div key={j} style={{ marginBottom: 6 }}>
                    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) auto minmax(0,1.2fr) auto', gap: 6, alignItems: 'center' }}>
                      <input className="atlas-input" aria-label={`Step ${i + 1} saved variable ${j + 1}`} style={{ fontFamily: MONO }} placeholder="token" value={x.name}
                        onChange={e => setStep(i, { extract: step.extract.map((y, k) => (k === j ? { ...y, name: e.target.value } : y)) })} />
                      <span style={{ fontSize: 12, color: colors.textMuted }}>←</span>
                      <input className="atlas-input" aria-label={`Step ${i + 1} saved variable ${j + 1} path`} style={{ fontFamily: MONO }} placeholder="$.token" value={x.path}
                        onChange={e => setStep(i, { extract: step.extract.map((y, k) => (k === j ? { ...y, path: e.target.value } : y)) })} />
                      <button type="button" className="btn-ghost" style={iconButton} aria-label="Remove saved value" onClick={() => setStep(i, { extract: step.extract.filter((_, k) => k !== j) })}>✕</button>
                    </div>
                    <Problem text={problems[`${p}.extract.${j}`]} />
                  </div>
                ))}
                <button type="button" className="btn-ghost" style={{ fontSize: 11, padding: '4px 10px' }} onClick={() => setStep(i, { extract: [...step.extract, { name: '', path: '$.' }] })}>+ Save a value</button>
              </div>
            </div>
          </div>
        );
      })}
      <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
        <button type="button" className="btn-ghost" disabled={flow.steps.length >= MAX_STEPS} onClick={() => set({ steps: [...flow.steps, emptyStep(flow.steps.length + 1)] })}>+ Add step</button>
        <span style={{ fontSize: 11, color: colors.textMuted }}>{flow.steps.length} of {MAX_STEPS} steps</span>
        <Problem text={problems.steps} />
      </div>

      {/* Run size */}
      <div className="atlas-card" style={{ padding: '14px 16px' }}>
        <SectionLabel style={{ fontSize: 10, marginBottom: 10 }}>Run size</SectionLabel>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 12 }}>
          <div><Small label="Simulated users"><input className="atlas-input" value={flow.users} onChange={e => set({ users: e.target.value.replace(/\D/g, '') })} /></Small><Problem text={problems['run.users']} /></div>
          <div><Small label="Journeys per user"><input className="atlas-input" value={flow.journeys} onChange={e => set({ journeys: e.target.value.replace(/\D/g, '') })} /></Small><Problem text={problems['run.journeys']} /></div>
          <div><Small label="Pass threshold (%)"><input className="atlas-input" value={flow.threshold} onChange={e => set({ threshold: e.target.value.replace(/\D/g, '') })} /></Small><Problem text={problems['run.threshold']} /></div>
          <div><Small label="Max duration (s)"><input className="atlas-input" value={flow.maxDuration} onChange={e => set({ maxDuration: e.target.value.replace(/\D/g, '') })} /></Small><Problem text={problems['run.maxDuration']} /></div>
        </div>
        <div style={{ fontSize: 12, color: colors.textMuted, marginTop: 10 }}>
          {total > 0 ? <>{users.toLocaleString()} user{users === 1 ? '' : 's'} × {journeys.toLocaleString()} journey{journeys === 1 ? '' : 's'} = <strong style={{ color: colors.text }}>{total.toLocaleString()} journeys</strong>, up to {(total * flow.steps.length).toLocaleString()} requests. </> : null}
          Journeys run as fast as the service answers; this checks that the journey works, it is not a capacity test.
        </div>
      </div>

      {showJson && Object.keys(problems).length === 0 && (
        <pre className="atlas-card" style={{ padding: 14, fontSize: 11, fontFamily: MONO, overflowX: 'auto', margin: 0, color: colors.text }}>
          {JSON.stringify({ ...toUserFlow(flow), inputs: toUserFlow(flow).inputs.map(i => (i.secret ? { ...i, value: '••••••' } : i)) }, null, 2)}
        </pre>
      )}
    </div>
  );
}
