// Live Run: the campaign's rounds as they happen. Polls the campaign detail, experiments and the event stream;
// the per-campaign kill switch posts /stop. Charts show one point per experiment (the planner's search), not a
// per-second k6 time series (that needs the Executor's streaming metrics, not built yet).
import { useEffect, useState } from 'react';
import { useTheme } from '../context/ThemeContext';
import { Atlas } from '../components/Atlas';
import { AgentPanel, type AgentState } from '../components/AgentPanel';
import { EmptyState, ErrorNote, MONO } from '../components/ui';
import { usePoll, useEvents } from '../api/hooks';
import { campaignsApi } from '../api/campaigns';
import { experimentsApi } from '../api/experiments';
import { ExperimentCharts } from '../panels/experiments/ExperimentCharts';
import { PlanningStatus } from '../panels/experiments/PlanningStatus';
import { SandboxStatus } from '../panels/provisioning/SandboxStatus';
import { EstimateCard } from '../panels/analysis/EstimateCard';
import { EventLog } from '../panels/campaigns/EventLog';
import { KillSwitch } from '../panels/campaigns/KillSwitch';
import { eventsToDecisions } from '../panels/campaigns/events';
import { LIVE_STAGES, PHASE_TEXT, STOP_REASON_TEXT, errorRateOf, imageTag, isPreApproval, p95Of, specOf, serviceName, healthFor, sloVerdict, stageIndex } from '../lib/campaign';
import { clock, num, usd } from '../lib/format';
import { navigate, paths } from '../lib/router';

export function LiveRun({ campaignId }: { campaignId: string }) {
  const { colors } = useTheme();
  const [now, setNow] = useState(Date.now());
  const detailPoll = usePoll(() => campaignsApi.get(campaignId), 1500, [campaignId]);
  const detail = detailPoll.data;
  const live = !detail || detail.status === 'ACTIVE';
  const experiments = usePoll(() => experimentsApi.list(campaignId), live ? 2500 : null, [campaignId]);
  const events = useEvents(campaignId, live);

  useEffect(() => {
    if (!live) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [live]);

  useEffect(() => {
    if (detail && detail.status === 'ACTIVE' && isPreApproval(detail.phase)) navigate(paths.draft(detail.id), true);
  }, [detail]);

  if (detailPoll.error && !detail) {
    return (
      <div style={{ padding: 'var(--page-y) var(--page-x)' }}>
        <ErrorNote error={detailPoll.error} prefix="Campaign" />
        <EmptyState title="Campaign not available" body="It may belong to another user, or the coordinator restarted (campaigns are in memory for now)." action={<button className="btn-ghost" onClick={() => navigate(paths.history)}>History</button>} />
      </div>
    );
  }
  if (!detail) return <div style={{ padding: 'var(--page-y) var(--page-x)', color: colors.textMuted }}>Loading…</div>;

  const list = experiments.data ?? [];
  const lastWithEvidence = [...list].reverse().find(x => x.evidence);
  const latest = lastWithEvidence?.evidence;
  const verdict = sloVerdict(latest);
  const spec = specOf(detail);
  const target = spec?.slo?.p95_latency_ms ?? null;
  const p95 = p95Of(latest);
  const err = errorRateOf(latest);
  const round = detail.round;
  const requested = round?.authorized_plan?.experiment_spec?.load?.rate_rps ?? list[list.length - 1]?.spec.load?.rate_rps ?? null;
  const ended = detail.status !== 'ACTIVE';
  const health = detail.stop_requested && !ended ? 'warning' : healthFor(detail);
  const stage = stageIndex(detail.phase);
  const start = new Date(detail.created_at).getTime();
  const end = detail.finished_at ? new Date(detail.finished_at).getTime() : now;

  const statusText = ended
    ? STOP_REASON_TEXT[detail.stop_reason ?? 'FAILURE']
    : detail.stop_requested
      ? 'Stopping'
      : verdict === 'FAIL'
        ? `SLO violated at ${num(latest?.offered_rps)} req/s`
        : verdict === 'PASS'
          ? 'Within target'
          : 'Searching';
  const statusColor = health === 'failure' ? 'var(--atlas-bad)' : health === 'warning' ? 'var(--atlas-warn)' : 'var(--atlas-ok)';
  const latencyColor = p95 == null || target == null ? colors.text : p95 > target ? 'var(--atlas-bad)' : p95 > target * 0.8 ? 'var(--atlas-warn)' : colors.text;
  const runStatus = round?.run_result?.status ?? (round?.run_submitted ? 'RUNNING' : round ? (round.provisioning === 'READY' ? round.planning : round.provisioning) : ended ? 'DONE' : '—');

  let agentState: AgentState = 'calibrating';
  if (ended) agentState = detail.status === 'FINISHED' ? 'ready' : 'error';
  else if (detail.health === 'amber' || detail.stop_requested) agentState = 'needs-input';

  return (
    <div className="with-panel panel-below">
      <div style={{ flex: 1, padding: 'var(--page-y) var(--page-x)', maxWidth: 960, minWidth: 0 }}>
        {detail.related_campaign_ids.length > 0 && <button className="btn-ghost" style={{ marginBottom: 16 }} onClick={() => navigate(paths.group(detail.id))}>All campaigns & progress</button>}
        {!ended && <KillSwitch campaignId={detail.id} disabled={detail.stop_requested} onStopped={detailPoll.refresh} />}

        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', marginBottom: 32 }}>
          {/* The closer the measured p95 gets to the target, the harder the mascot strains */}
          <Atlas status={health} size="xl" pulse={!ended} beams={!ended} strain={!ended && p95 != null && target ? Math.min(1, 0.3 + (0.7 * p95) / target) : undefined} />
          <div style={{ marginTop: 12, textAlign: 'center' }}>
            <div style={{ fontFamily: 'var(--font-display)', fontSize: 13, letterSpacing: '0.02em', color: statusColor, marginBottom: 4 }}>{statusText}</div>
            <div style={{ fontFamily: MONO, fontSize: 12, color: colors.textMuted, overflowWrap: 'anywhere' }}>
              Elapsed {clock((end - start) / 1000)} · {serviceName(detail.target)} @ {imageTag(detail.target)} · round {detail.iteration || '—'}
              {detail.remaining_budget.cost_usd != null && ` · ${usd(detail.remaining_budget.cost_usd)} left`}
            </div>
            <div style={{ fontSize: 12, color: colors.textMuted, marginTop: 4 }}>{PHASE_TEXT[detail.phase]}</div>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', marginBottom: 20, overflowX: 'auto' }}>
          {LIVE_STAGES.map((s, i) => {
            const done = i < stage || (ended && i <= stage);
            return (
              <div key={s.label} style={{ display: 'flex', alignItems: 'center' }}>
                <div
                  style={{
                    padding: '6px 14px', fontSize: 14, letterSpacing: '0.02em', fontFamily: 'var(--font-display)', whiteSpace: 'nowrap',
                    color: i === stage && !ended ? colors.text : done ? 'var(--atlas-ok)' : colors.textMuted,
                    borderBottom: `2px solid ${i === stage && !ended ? colors.text : done ? 'var(--atlas-ok)' : 'transparent'}`,
                  }}
                >
                  {done ? '✓ ' : ''}
                  {s.label}
                </div>
                {i < LIVE_STAGES.length - 1 && <div style={{ width: 16, height: 1, background: colors.border }} />}
              </div>
            );
          })}
        </div>

        {round && (
          <div className="atlas-card" style={{ padding: '12px 18px', marginBottom: 24, display: 'flex', flexDirection: 'column', gap: 8 }}>
            <PlanningStatus round={round} />
            <SandboxStatus round={round} />
          </div>
        )}

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))', gap: 1, marginBottom: 24, border: `1px solid ${colors.border}`, background: colors.border, borderRadius: 4, overflow: 'hidden' }}>
          {[
            { label: 'Requested RPS', value: num(requested), unit: 'req/s', color: colors.text },
            { label: 'Achieved RPS', value: num(latest?.achieved_rps, 1), unit: 'req/s', color: colors.text },
            { label: 'p95 Latency', value: num(p95), unit: 'ms', color: latencyColor },
            { label: 'Error Rate', value: err == null ? '—' : (err * 100).toFixed(2), unit: '%', color: err != null && spec?.slo.max_error_rate != null && err > spec.slo.max_error_rate ? 'var(--atlas-bad)' : colors.text },
            { label: 'Run Status', value: runStatus, unit: '', color: /FAIL|TIMED/.test(runStatus) ? 'var(--atlas-bad)' : colors.text },
          ].map(kpi => (
            <div key={kpi.label} style={{ background: colors.surface, padding: '14px 18px', minWidth: 0 }}>
              <div style={{ fontSize: 13, letterSpacing: '0.02em', color: colors.textMuted, fontFamily: 'var(--font-display)', marginBottom: 6 }}>{kpi.label}</div>
              <div style={{ fontFamily: MONO, fontSize: kpi.label === 'Run Status' ? 13 : 18, color: kpi.color, fontWeight: 500, overflow: 'hidden', textOverflow: 'ellipsis' }}>
                {kpi.value}
                {kpi.unit && <span style={{ fontSize: 11, color: colors.textMuted, marginLeft: 4 }}>{kpi.unit}</span>}
              </div>
            </div>
          ))}
        </div>

        {spec?.objective.type === 'capacity_estimation' && (
          <div style={{ marginBottom: 16 }}>
            <EstimateCard estimate={detail.estimate} compact />
          </div>
        )}

        {list.length > 0 ? (
          <ExperimentCharts experiments={list} spec={spec} />
        ) : (
          <div className="atlas-card" style={{ padding: '28px', marginBottom: 24, textAlign: 'center', fontSize: 13, color: colors.textMuted }}>
            The first experiment is being planned and the sandbox provisioned…
          </div>
        )}

        <EventLog events={events} start={detail.created_at} live={!ended} />

        <div style={{ marginTop: 20, textAlign: 'center' }}>
          <button className={ended ? 'btn-primary' : 'btn-ghost'} onClick={() => navigate(paths.results(detail.id))} style={{ fontSize: 12 }}>
            {ended ? 'View Results →' : 'Results so far →'}
          </button>
        </div>
      </div>

      <AgentPanel
        state={agentState}
        label={ended ? STOP_REASON_TEXT[detail.stop_reason ?? 'FAILURE'] : PHASE_TEXT[detail.phase]}
        detail={ended && detail.status !== 'FINISHED' ? detail.last_error ?? STOP_REASON_TEXT[detail.stop_reason ?? 'FAILURE'] : detail.last_stop_decision?.explanation}
        decisions={eventsToDecisions(events, detail.created_at)}
        question={
          ended
            ? {
                text: `Campaign ${detail.status.toLowerCase()}. ${detail.headline ?? ''}`.trim(),
                chips: ['View results', 'Run another test'],
                onAnswer: a => navigate(a === 'View results' ? paths.results(detail.id) : paths.newTest(detail.target ?? undefined)),
              }
            : undefined
        }
      />
    </div>
  );
}
