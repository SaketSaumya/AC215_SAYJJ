// Read-only user flow views: the plan to approve (Test Plan, Review) and the result timeline (Results).
import { useTheme } from '../../context/ThemeContext';
import { MethodBadge, SectionLabel } from '../../components/ui';
import type { FlowResult, UserFlow } from '../../api/types';
import { isMutating } from './flowModel';

const MONO = 'var(--font-mono)';
const GREEN = 'var(--atlas-ok)';
const RED = 'var(--atlas-bad)';
const AMBER = 'var(--atlas-warn)';

export function FlowPlan({ flow }: { flow: UserFlow }) {
  const { colors } = useTheme();
  const { users, journeys_per_user: journeys, pass_threshold: threshold, max_duration_sec: seconds } = flow.run;
  const mutating = flow.steps.filter(s => isMutating(s.method)).length;
  return (
    <div className="atlas-card" style={{ padding: '18px 20px', marginBottom: 20 }}>
      <SectionLabel style={{ marginBottom: 6 }}>User flow · {flow.name}</SectionLabel>
      <div style={{ fontSize: 12, color: colors.textMuted, marginBottom: 14 }}>
        {users} user{users === 1 ? '' : 's'} × {journeys} journey{journeys === 1 ? '' : 's'} = <strong style={{ color: colors.text }}>{users * journeys} journeys</strong>
        {' '}· passes if at least {Math.round(threshold * 100)}% complete · stops after {seconds}s at most
      </div>
      {flow.steps.map((step, i) => {
        const checks = [
          step.expect?.status ? `status ${step.expect.status}` : 'any 2xx',
          ...(step.expect?.checks ?? []).map(c => `${c.path} ${c.op.replace('_', ' ')}${c.value !== undefined && c.value !== null ? ` ${JSON.stringify(c.value)}` : ''}`),
          ...(step.expect?.max_latency_ms ? [`< ${step.expect.max_latency_ms} ms`] : []),
        ];
        const saves = Object.keys(step.extract ?? {});
        return (
          <div key={i} style={{ display: 'grid', gridTemplateColumns: '24px 70px minmax(0,1fr)', gap: 10, alignItems: 'start', padding: '9px 0', borderTop: `1px solid ${colors.border}` }}>
            <span style={{ fontFamily: MONO, fontSize: 12, color: colors.textMuted }}>{i + 1}</span>
            <MethodBadge method={step.method} />
            <div style={{ minWidth: 0 }}>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <span style={{ fontSize: 13, color: colors.text }}>{step.name}</span>
                <span style={{ fontFamily: MONO, fontSize: 12, color: colors.textMuted, wordBreak: 'break-all' }}>{step.path}</span>
                {isMutating(step.method) && <span style={{ fontSize: 10, color: AMBER, border: '1px solid color-mix(in srgb, var(--atlas-warn) 40%, transparent)', padding: '1px 6px', borderRadius: 3 }}>changes data</span>}
              </div>
              <div style={{ fontSize: 11, color: colors.textMuted, marginTop: 3 }}>
                expects {checks.join(' · ')}{saves.length ? <> · saves <span style={{ fontFamily: MONO }}>{saves.map(s => `{{${s}}}`).join(', ')}</span></> : null}
              </div>
            </div>
          </div>
        );
      })}
      {flow.inputs.length > 0 && (
        <div style={{ fontSize: 11, color: colors.textMuted, marginTop: 10 }}>
          Inputs: {flow.inputs.map(i => <span key={i.name} style={{ fontFamily: MONO, marginRight: 10 }}>{i.name} = {i.secret ? '••••••' : i.value}</span>)}
        </div>
      )}
      {mutating > 0 && (
        <div style={{ fontSize: 12, color: AMBER, marginTop: 10 }}>
          ⚠ {mutating} step{mutating === 1 ? '' : 's'} can change data in the service, once per journey. Run flows against a test deployment, never against real payments or customer data.
        </div>
      )}
    </div>
  );
}

export function FlowResultCard({ result, running }: { result: FlowResult | null | undefined; running?: boolean }) {
  const { colors } = useTheme();
  if (!result) {
    return (
      <div className="atlas-card" style={{ padding: '18px 20px', marginBottom: 22, fontSize: 13, color: colors.textMuted }}>
        {running ? 'The journeys are running; per-step results appear when the run finishes.' : 'No flow result was recorded for this campaign.'}
      </div>
    );
  }
  const pass = result.verdict === 'PASS';
  const rate = result.completion_rate == null ? '—' : `${(result.completion_rate * 100).toFixed(result.completion_rate === 1 ? 0 : 1)}%`;
  const firstFailing = result.steps.find(s => s.failed > 0)?.index;
  return (
    <div className="atlas-card" style={{ padding: '20px 22px', marginBottom: 22, borderColor: pass ? 'color-mix(in srgb, var(--atlas-ok) 35%, transparent)' : 'color-mix(in srgb, var(--atlas-bad) 35%, transparent)' }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 14, flexWrap: 'wrap', marginBottom: 6 }}>
        <SectionLabel>User flow · {result.name}</SectionLabel>
        <span style={{ fontFamily: MONO, fontSize: 13, color: pass ? GREEN : RED, border: `1px solid ${pass ? GREEN : RED}`, padding: '2px 10px', borderRadius: 3 }}>{result.verdict}</span>
        <span style={{ fontSize: 13, color: colors.text }}>
          <strong>{result.completed.toLocaleString()}</strong> / {result.journeys.toLocaleString()} journeys completed ({rate}) · threshold {Math.round(result.pass_threshold * 100)}%
        </span>
      </div>
      <div style={{ fontSize: 13, color: colors.textMuted, marginBottom: 16 }}>{result.summary}</div>
      {result.journeys < result.planned_journeys && (
        <div style={{ fontSize: 12, color: AMBER, marginBottom: 12 }}>Only {result.journeys} of {result.planned_journeys} planned journeys ran before the time limit.</div>
      )}
      <div>
        {result.steps.map(step => {
          const reached = step.ok + step.failed;
          const state = step.failed > 0 ? 'fail' : reached === 0 ? 'skipped' : 'ok';
          const color = state === 'fail' ? RED : state === 'ok' ? GREEN : colors.textMuted;
          return (
            <div key={step.index} style={{ display: 'grid', gridTemplateColumns: '28px 70px minmax(0,1fr) auto', gap: 10, alignItems: 'start', padding: '10px 0', borderTop: `1px solid ${colors.border}` }}>
              <span aria-label={state} style={{ width: 20, height: 20, borderRadius: 10, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', fontSize: 11, color: '#FFFFFF', fontWeight: 700, background: color }}>
                {state === 'fail' ? '✕' : state === 'ok' ? '✓' : step.index + 1}
              </span>
              <MethodBadge method={step.method} />
              <div style={{ minWidth: 0 }}>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'baseline' }}>
                  <span style={{ fontSize: 13, color: colors.text }}>{step.index + 1}. {step.name}</span>
                  <span style={{ fontFamily: MONO, fontSize: 12, color: colors.textMuted, wordBreak: 'break-all' }}>{step.path}</span>
                </div>
                {state === 'skipped' && firstFailing !== undefined && (
                  <div style={{ fontSize: 11, color: colors.textMuted, marginTop: 3 }}>Not reached: every journey stopped at step {firstFailing + 1}.</div>
                )}
                {step.failures.map(f => (
                  <div key={f.reason} style={{ marginTop: 6 }}>
                    <div style={{ fontSize: 12, color: RED }}>{f.reason} · {f.count.toLocaleString()} journey{f.count === 1 ? '' : 's'}</div>
                    {f.sample && <pre style={{ margin: '4px 0 0', padding: '6px 8px', fontSize: 11, fontFamily: MONO, background: colors.surface, color: colors.textMuted, whiteSpace: 'pre-wrap', wordBreak: 'break-all', borderRadius: 3 }}>{f.sample}</pre>}
                  </div>
                ))}
              </div>
              <div style={{ textAlign: 'right', fontFamily: MONO, fontSize: 12, color: colors.textMuted, whiteSpace: 'nowrap' }}>
                <div><span style={{ color: GREEN }}>{step.ok.toLocaleString()}</span>{step.failed > 0 && <> / <span style={{ color: RED }}>{step.failed.toLocaleString()}</span></>}</div>
                {step.p95_ms != null && <div>p50 {step.p50_ms} · p95 {step.p95_ms} ms</div>}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
