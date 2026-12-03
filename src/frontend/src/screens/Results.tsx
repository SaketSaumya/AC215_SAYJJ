// Results: the final report (GET /report once the campaign ended) plus every owner's view of the campaign:
// experiments (Lareina), deployments (Akul), evidence/estimate/feedback/decisions (Yuanke), events (Saumya).
import { Fragment, useMemo, useState } from 'react';
import { useTheme } from '../context/ThemeContext';
import { useToast } from '../context/ToastContext';
import { Atlas, AtlasBadge } from '../components/Atlas';
import { EmptyState, ErrorNote, KpiCard, MethodBadge, MockTag, MONO, Placeholder, SectionLabel, SourceBadge, Table, td } from '../components/ui';
import { usePoll, useEvents } from '../api/hooks';
import { campaignsApi } from '../api/campaigns';
import { experimentsApi } from '../api/experiments';
import { analysisApi } from '../api/analysis';
import { provisioningApi } from '../api/provisioning';
import { clarificationApi } from '../api/clarification';
import type { CampaignDetail, Experiment, FlowResult } from '../api/types';
import { ExperimentsTable } from '../panels/experiments/ExperimentsTable';
import { HistoryTable } from '../panels/experiments/HistoryTable';
import { DeploymentsTable } from '../panels/provisioning/DeploymentsTable';
import { LatencyVsLoad } from '../panels/analysis/LatencyVsLoad';
import { DiagnosisCard } from '../panels/analysis/DiagnosisCard';
import { RecommendationsCard } from '../panels/analysis/RecommendationsCard';
import { PolicyDecisionsTable, StopDecisionsList } from '../panels/analysis/DecisionsTimeline';
import { EstimateCard } from '../panels/analysis/EstimateCard';
import { EventLog } from '../panels/campaigns/EventLog';
import { buildPlanParams, userSpecFrom } from '../panels/clarification/plan';
import { STOP_REASON_TEXT, atCapacity, evidenceUsable, errorRateOf, imageTag, isPreApproval, p95Of, parseCapacity, serviceName, healthFor, sloVerdict, specOf, type HealthStatus } from '../lib/campaign';
import { duration, num, pct, shortId, usd } from '../lib/format';
import { navigate, paths } from '../lib/router';
import { FlowPlan, FlowResultCard } from '../panels/flow/FlowViews';

const TABS = ['Overview', 'Endpoints', 'Metrics', 'Sandbox', 'Logs', 'History'];

interface Verdict {
  status: HealthStatus;
  color: string;
  title: string;
  body: string;
}

/** The latest user-flow result among the experiments (flow_verification campaigns). */
function latestFlow(experiments: Experiment[]): FlowResult | undefined {
  return [...experiments].sort((a, b) => b.iteration - a.iteration).find(x => x.evidence?.flow)?.evidence?.flow;
}

function verdictFor(d: CampaignDetail, experiments: Experiment[]): Verdict {
  const cap = d.estimate.capacity;
  const spec = specOf(d);
  const name = serviceName(d.target);
  const slo = spec?.slo;
  const sloText = [slo?.p95_latency_ms != null ? `p95 ≤ ${slo.p95_latency_ms} ms` : null, slo?.max_error_rate != null ? `errors ≤ ${pct(slo.max_error_rate, 1)}` : null].filter(Boolean).join(' and ');
  if (d.stop_reason === 'REQUEST_REJECTED') return { status: 'failure', color: 'var(--atlas-bad)', title: 'Request rejected', body: d.last_error ?? 'The Request Validator or the Request Understanding Agent did not accept this request.' };
  if (d.status === 'FAILED') return { status: 'failure', color: 'var(--atlas-bad)', title: 'Campaign failed', body: d.last_error ?? 'An unrecoverable error ended the campaign; the sandbox was cleaned up.' };
  if (spec?.objective.type === 'flow_verification') {
    const flow = latestFlow(experiments);
    if (!flow) return { status: 'warning', color: 'var(--atlas-warn)', title: d.status === 'ACTIVE' ? 'Running the journeys' : 'No flow result', body: `${name}: the user flow's per-step results appear when the run finishes.` };
    return flow.verdict === 'PASS'
      ? { status: 'healthy', color: 'var(--atlas-ok)', title: 'User flow works', body: `${name}: ${flow.summary}` }
      : { status: 'failure', color: 'var(--atlas-bad)', title: 'User flow breaks', body: `${name}: ${flow.summary}` };
  }
  if (spec?.objective.type === 'performance_characterization') {
    const at = experiments.find(x => x.evidence && x.evidence.offered_rps === spec.workload.target_rps) ?? experiments.find(x => x.evidence);
    if (at?.evidence && !evidenceUsable(at.evidence)) {
      const e = at.evidence;
      const shortfall = e.achieved_rps != null && e.offered_rps != null && e.achieved_rps < 0.9 * e.offered_rps;
      return { status: 'warning', color: 'var(--atlas-warn)',
        title: shortfall ? 'Target load not achieved' : 'Measurement incomplete',
        body: `Requested ${num(e.offered_rps)} req/s; measured ${num(e.achieved_rps, 1)} req/s, p95 ${num(p95Of(e), 2)} ms and ${pct(errorRateOf(e), 2)} HTTP errors. This does not establish performance at the requested rate.` };
    }
    const v = sloVerdict(at?.evidence);
    return {
      status: v === 'PASS' ? 'healthy' : v === 'FAIL' ? 'failure' : 'warning',
      color: v === 'PASS' ? 'var(--atlas-ok)' : v === 'FAIL' ? 'var(--atlas-bad)' : 'var(--atlas-warn)',
      title: v ? `At ${num(at?.evidence?.offered_rps)} req/s: ${v === 'PASS' ? 'within target' : 'SLO violated'}` : 'No valid measurement',
      body: `${name} measured p95 ${num(p95Of(at?.evidence))} ms and ${pct(errorRateOf(at?.evidence), 2)} errors${sloText ? ` against ${sloText}` : ''}.`,
    };
  }
  if (cap.lower_rps != null && cap.upper_rps != null) {
    const reached = d.stop_reason === 'OBJECTIVE_REACHED';
    return {
      status: reached ? 'healthy' : 'warning',
      color: reached ? 'var(--atlas-ok)' : 'var(--atlas-warn)',
      title: `Capacity ≈ ${num(cap.point_rps, 1)} req/s${reached ? '' : ', but imprecise'}`,
      body: `${name} handles between ${num(cap.lower_rps)} and ${num(cap.upper_rps)} req/s${sloText ? ` within ${sloText}` : ''} (interval width ${pct(cap.relative_width, 0)}).`,
    };
  }
  if (cap.lower_rps != null)
    return { status: 'warning', color: 'var(--atlas-warn)', title: `At least ${num(cap.lower_rps)} req/s`, body: `No SLO failure was observed, so the upper bound is unknown${d.status === 'CANCELLED' ? '; the campaign was stopped early' : ''}.` };
  return { status: d.status === 'CANCELLED' ? 'warning' : 'failure', color: 'var(--atlas-warn)', title: d.status === 'CANCELLED' ? 'Stopped before a conclusion' : 'No capacity estimate', body: 'There is not enough valid evidence for an estimate.' };
}

function downloadJson(name: string, data: unknown) {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

export function Results({ campaignId }: { campaignId: string }) {
  const { colors } = useTheme();
  const toast = useToast();
  const [activeTab, setActiveTab] = useState('Overview');
  const detailPoll = usePoll(() => campaignsApi.get(campaignId), 3000, [campaignId]);
  const detail = detailPoll.data;
  const live = !detail || detail.status === 'ACTIVE';
  const every = live ? 3000 : null;
  const report = usePoll(() => (detail && detail.status !== 'ACTIVE' ? campaignsApi.report(campaignId) : Promise.resolve(null)), null, [campaignId, detail?.status]);
  const experiments = usePoll(() => experimentsApi.list(campaignId), every, [campaignId]);
  const feedback = usePoll(() => analysisApi.feedback(campaignId), every, [campaignId]);
  const stops = usePoll(() => analysisApi.stopDecisions(campaignId), every, [campaignId]);
  const policy = usePoll(() => analysisApi.policyDecisions(campaignId), every, [campaignId]);
  const deployments = usePoll(() => provisioningApi.deployments(campaignId), every, [campaignId]);
  const plannerHistory = usePoll(() => experimentsApi.history(campaignId), every, [campaignId]);
  const messages = usePoll(() => clarificationApi.messages(campaignId), null, [campaignId]);
  const history = usePoll(() => campaignsApi.list(), null, [campaignId]);
  const events = useEvents(campaignId, live, 3000);

  const list = experiments.data ?? [];
  const spec = specOf(detail);
  const params = useMemo(
    () => (spec && detail ? buildPlanParams({ spec, index: detail.campaign_index, fieldSources: detail.field_sources, userSpec: userSpecFrom(messages.data), service: detail.current_service }) : []),
    [spec, detail, messages.data],
  );

  if (detailPoll.error && !detail) {
    return (
      <div style={{ padding: 'var(--page-y) var(--page-x)' }}>
        <ErrorNote error={detailPoll.error} prefix="Campaign" />
        <EmptyState title="Campaign not available" body="It may belong to another user, or the coordinator restarted (campaigns are in memory for now)." />
      </div>
    );
  }
  if (!detail) return <div style={{ padding: 'var(--page-y) var(--page-x)', color: colors.textMuted }}>Loading…</div>;
  if (detail.status === 'ACTIVE' && isPreApproval(detail.phase)) {
    return (
      <div style={{ padding: 'var(--page-y) var(--page-x)' }}>
        <EmptyState title="Not approved yet" body="This request is still being clarified or waiting for your approval." action={<button className="btn-primary" onClick={() => navigate(paths.draft(detail.id))}>Continue in New Test</button>} />
      </div>
    );
  }

  const verdict = verdictFor(detail, list);
  const cap = detail.estimate.capacity;
  const capExp = atCapacity(list);
  const previous = (history.data?.items ?? [])
    .filter(c => c.target === detail.target && c.endpoint === detail.endpoint && c.id !== detail.id && c.status === 'FINISHED' && c.created_at < detail.created_at && parseCapacity(c.headline) != null)
    .sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
  const prevCap = parseCapacity(previous?.headline);
  const thisCap = cap.point_rps ?? cap.lower_rps;
  const capDelta = prevCap && cap.point_rps != null && detail.status === 'FINISHED' && thisCap ? `${thisCap >= prevCap ? '+' : '-'}${Math.abs(Math.round(((thisCap - prevCap) / prevCap) * 100))}% vs prev` : null;
  const totalBudget = spec?.constraints.budget.max_cost_usd ?? null;
  const used = totalBudget != null && detail.remaining_budget.cost_usd != null ? totalBudget - detail.remaining_budget.cost_usd : null;
  const runtimeUsed = spec?.constraints.budget.max_total_runtime_sec != null && detail.remaining_budget.runtime_seconds != null ? spec.constraints.budget.max_total_runtime_sec - detail.remaining_budget.runtime_seconds : null;
  const elapsed = detail.finished_at ? (new Date(detail.finished_at).getTime() - new Date(detail.created_at).getTime()) / 1000 : null;
  const pick = (id: string) => params.find(p => p.id === id);
  const defined = [
    { label: 'p95 Target', p: pick('p95') },
    spec?.objective.type === 'performance_characterization' ? { label: 'Target Rate', p: pick('target-rps') } : { label: 'Max Requests / s', p: pick('max-rps') },
    { label: 'Error Budget', p: pick('error-budget') },
  ];
  const defaults = report.data?.defaults_applied ?? Object.entries(detail.field_sources).filter(([, v]) => v === 'default').map(([k]) => k);
  const breaking = cap.upper_rps;

  return (
    <div style={{ padding: 'var(--page-y) var(--page-x)', maxWidth: 1200 }}>
      {live && (
        <div className="atlas-card" style={{ padding: '12px 18px', marginBottom: 20, display: 'flex', alignItems: 'center', gap: 12, borderColor: 'color-mix(in srgb, var(--atlas-ok) 30%, transparent)' }}>
          <span className="live-dot" />
          <span style={{ fontSize: 13, color: colors.textMuted }}>Still running: these are results so far. The final report is written when the campaign ends.</span>
          <button className="btn-ghost" style={{ marginLeft: 'auto', fontSize: 11, padding: '5px 14px' }} onClick={() => navigate(paths.live(detail.id))}>Watch Live</button>
        </div>
      )}

      <div className="atlas-card" style={{ padding: 'clamp(18px, 3vw, 28px) clamp(18px, 3.4vw, 32px)', marginBottom: 24, borderColor: `color-mix(in srgb, ${verdict.color} 55%, transparent)`, display: 'flex', alignItems: 'center', gap: '16px 28px', flexWrap: 'wrap' }}>
        <Atlas status={live ? healthFor(detail) : verdict.status} size="lg" pulse={live} />
        <div style={{ flex: '1 1 240px', minWidth: 0 }}>
          <div style={{ fontFamily: 'var(--font-display)', fontSize: 24, fontWeight: 600, color: verdict.color, letterSpacing: '0.05em', marginBottom: 8 }}>{verdict.title}</div>
          <div style={{ fontSize: 14, color: colors.textMuted, marginBottom: 10, lineHeight: 1.5 }}>{verdict.body}</div>
          <div style={{ display: 'flex', gap: 16, fontSize: 12, flexWrap: 'wrap' }}>
            {capDelta && <span style={{ color: capDelta.startsWith('+') ? 'var(--atlas-ok)' : 'var(--atlas-bad)', fontFamily: MONO }}>{capDelta.startsWith('+') ? '▲' : '▼'} {capDelta.slice(1)}</span>}
            <span style={{ color: colors.textMuted, overflowWrap: 'anywhere' }}>
              Campaign {shortId(detail.id)} · {serviceName(detail.target)} @ {imageTag(detail.target)} · {detail.experiments} experiments · {elapsed != null ? duration(elapsed) : 'running'} · {detail.stop_reason ? STOP_REASON_TEXT[detail.stop_reason] : detail.phase}
            </span>
          </div>
          {detail.related_campaign_ids.length > 0 && (
            <div style={{ marginTop: 8, fontSize: 12, color: colors.textMuted }}>
              <button className="btn-ghost" onClick={() => navigate(paths.group(detail.id))}>All campaigns & progress</button>{' '}
              {detail.related_campaign_ids.map(id => (
                <a key={id} className="atlas-link" style={{ marginRight: 8, fontFamily: MONO }} onClick={() => navigate(paths.results(id))}>{shortId(id)}</a>
              ))}
            </div>
          )}
        </div>
        <div className="verdict-actions">
          <button
            className="btn-primary"
            style={{ fontSize: 12 }}
            onClick={() => downloadJson(`atlas-report-${shortId(detail.id)}.json`, report.data ?? { campaign: detail, experiments: list })}
          >
            Download JSON
          </button>
          <button className="btn-ghost" style={{ fontSize: 12 }} onClick={() => navigator.clipboard?.writeText(window.location.href).then(() => toast('Link copied', 'var(--atlas-ok)'))}>
            Copy Link
          </button>
        </div>
      </div>

      <div className="tab-row" style={{ borderBottom: `1px solid ${colors.border}`, marginBottom: 28 }}>
        {TABS.map(tab => (
          <button key={tab} className={`tab-btn ${activeTab === tab ? 'active' : ''}`} onClick={() => setActiveTab(tab)}>{tab}</button>
        ))}
      </div>

      {activeTab === 'Overview' && (
        <>
          {spec?.flow ? (
            <>
              <FlowResultCard result={latestFlow(list) ?? report.data?.flow} running={live} />
              <FlowPlan flow={spec.flow} />
            </>
          ) : <>
          <div className="atlas-card" style={{ padding: '20px 22px', marginBottom: 22 }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 14, gap: 12, flexWrap: 'wrap' }}>
              <SectionLabel>How This Test Was Defined</SectionLabel>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <button className="btn-ghost" style={{ fontSize: 11, padding: '5px 14px' }} onClick={() => navigate(paths.newTest(detail.target ?? undefined))}>Re-run with my own targets</button>
                <button className="btn-ghost" style={{ fontSize: 11, padding: '5px 14px' }} onClick={() => toast('Per-service defaults are not stored yet', 'var(--atlas-warn)')}>
                  Accept as defaults for this service
                </button>
              </div>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 1, borderRadius: 3, overflow: 'hidden', border: `1px solid ${colors.border}`, background: colors.border, marginBottom: 14 }}>
              {defined.map(({ label, p }) => (
                <div key={label} style={{ background: colors.surface, padding: '12px 16px' }}>
                  <SectionLabel style={{ fontSize: 10, marginBottom: 6 }}>{label}</SectionLabel>
                  <div style={{ fontFamily: MONO, fontSize: 16, color: colors.text, marginBottom: 4 }}>{p?.value ?? '—'}</div>
                  {p && <SourceBadge source={p.source} />}
                </div>
              ))}
            </div>
            <div style={{ fontSize: 12, color: colors.textMuted, lineHeight: 1.6 }}>
              Plan origin: <span style={{ color: colors.text }}>{params.some(p => p.source === 'YOU') ? 'you + ATLAS agent' : 'ATLAS agent'}</span>
              {' · '}
              {defaults.length ? <>defaults applied: <span style={{ fontFamily: MONO }}>{defaults.map(d => d.replace(/^specs\[\d+\]\./, '')).join(', ')}</span></> : 'no defaults applied'}
              {cap.point_rps != null && (
                <>
                  {' · '}capacity found at <span style={{ color: 'var(--atlas-warn)', fontFamily: MONO }}>{num(cap.point_rps, 1)} req/s</span>
                </>
              )}
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: 12, marginBottom: 12 }}>
            <KpiCard label="SLO Capacity" value={num(thisCap, 1)} unit="req/s" delta={capDelta} color={verdict.color} source="estimate" />
            <KpiCard label="p95 at Capacity" value={num(p95Of(capExp?.evidence))} unit="ms" source={capExp ? `exp #${capExp.iteration}` : 'k6'} />
            <KpiCard label="Errors at Capacity" value={errorRateOf(capExp?.evidence) == null ? '—' : (errorRateOf(capExp?.evidence)! * 100).toFixed(2)} unit="%" color="var(--atlas-ok)" source="k6" />
            <KpiCard label="Interval Width" value={cap.relative_width == null ? '—' : (cap.relative_width * 100).toFixed(1)} unit="%" source={`${cap.valid_experiments} valid`} />
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: 12, marginBottom: 28 }}>
            <KpiCard label="Budget Used" value={used == null ? '—' : usd(used)} unit={totalBudget != null ? `of ${usd(totalBudget)}` : ''} source="coordinator" />
            <KpiCard label="Load Time Used" value={runtimeUsed == null ? '—' : duration(runtimeUsed)} source="coordinator" />
            <KpiCard label="Sandbox" value={`${detail.current_service.cpu ?? '—'} vCPU`} unit={`${detail.current_service.memory_mb ?? '—'} MB`} source="Peak CPU/memory: not collected" mock />
          </div>

          {list.some(x => x.evidence) ? (
            <LatencyVsLoad experiments={list} target={spec?.slo.p95_latency_ms} breakingRps={breaking} />
          ) : (
            <div style={{ marginBottom: 24 }}>
              <EstimateCard estimate={detail.estimate} />
            </div>
          )}

          </>}

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 280px), 1fr))', gap: 20, marginBottom: 24 }}>
            <DiagnosisCard feedback={feedback.data ?? []} hypotheses={report.data?.hypotheses ?? []} uncertainty={report.data?.uncertainty ?? []} />
            <RecommendationsCard feedback={feedback.data ?? []} onRetest={() => navigate(paths.newTest(detail.target ?? undefined))} />
          </div>

          {(report.data?.limits?.length ?? 0) > 0 && (
            <div className="atlas-card" style={{ padding: '14px 20px', borderColor: 'color-mix(in srgb, var(--atlas-warn) 30%, transparent)' }}>
              <SectionLabel style={{ color: 'var(--atlas-warn)', marginBottom: 8 }}>Limits of this result</SectionLabel>
              {report.data!.limits.map((l, i) => <div key={i} style={{ fontSize: 12, color: colors.textMuted }}>· {l}</div>)}
            </div>
          )}
        </>
      )}

      {activeTab === 'Endpoints' && spec && (
        <>
          <Table columns={['Method', 'Path', 'Capacity', 'p95 at capacity', 'Errors', 'Experiments', 'Status']}>
            <tr>
              <td style={td}><MethodBadge method={spec.workload.method} /></td>
              <td style={{ ...td, fontFamily: MONO, fontSize: 13, color: colors.text }}>{spec.workload.path}</td>
              <td style={{ ...td, fontFamily: MONO, fontSize: 13 }}>{num(thisCap, 1)} <span style={{ fontSize: 10, color: colors.textMuted }}>req/s</span></td>
              <td style={{ ...td, fontFamily: MONO, fontSize: 13, color: colors.text }}>{num(p95Of(capExp?.evidence))}ms</td>
              <td style={{ ...td, fontFamily: MONO, fontSize: 13, color: colors.textMuted }}>{pct(errorRateOf(capExp?.evidence), 2)}</td>
              <td style={{ ...td, fontFamily: MONO, fontSize: 13, color: colors.textMuted }}>{list.length}</td>
              <td style={td}><AtlasBadge status={verdict.status} /></td>
            </tr>
          </Table>
          <Placeholder title="Per-endpoint breakdown" body="A campaign tests one endpoint today (workload.method + path). Traffic mixes across several endpoints need a workload contract change." />
        </>
      )}

      {activeTab === 'Metrics' && (list.length ? <ExperimentsTable experiments={list} /> : <EmptyState title="No experiments yet" />)}

      {activeTab === 'Sandbox' && ((deployments.data?.length ?? 0) ? <DeploymentsTable deployments={deployments.data!} /> : <EmptyState title="No deployments" body="Each round deploys a fresh sandbox; none was created for this campaign." />)}

      {activeTab === 'Logs' && <EventLog events={events} start={detail.created_at} height={480} live={live} />}

      {activeTab === 'History' && (
        <>
          <SectionLabel style={{ marginBottom: 12, display: 'flex', gap: 8, alignItems: 'center' }}>
            Planner history <span style={{ textTransform: 'none', letterSpacing: 0, fontFamily: MONO, fontSize: 10 }}>PlanningContext.history · MongoDB evidence store</span>
          </SectionLabel>
          <div style={{ marginBottom: 28 }}>
            <HistoryTable history={plannerHistory.data ?? []} />
          </div>
          <SectionLabel style={{ marginBottom: 12 }}>Stop Evaluator, round by round</SectionLabel>
          <StopDecisionsList decisions={stops.data ?? []} />
          <PolicyDecisionsTable decisions={policy.data ?? []} />
          {(report.data?.findings?.length ?? 0) > 0 && (
            <>
              <SectionLabel style={{ margin: '24px 0 12px', display: 'flex', gap: 8 }}>Findings <MockTag label="analysis draft" title="Analysis feedback uses the coordinator's draft contract" /></SectionLabel>
              <div className="atlas-card" style={{ padding: '12px 18px' }}>
                {report.data!.findings.map((f, i) => (
                  <Fragment key={i}>
                    <div style={{ fontSize: 12, color: colors.text, padding: '5px 0', borderBottom: i < report.data!.findings.length - 1 ? `1px solid ${colors.border}` : 'none' }}>{f}</div>
                  </Fragment>
                ))}
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
