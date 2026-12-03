// Domain helpers shared by screens: health status, stages, evidence readings, capacity parsing.
import type { CampaignSpec, CampaignSummary, Evidence, Experiment, Phase, StopReason } from '../api/types';

export type HealthStatus = 'idle' | 'healthy' | 'warning' | 'failure' | 'running';

export const STATUS_COLOR = { pass: 'var(--atlas-ok)', warn: 'var(--atlas-warn)', fail: 'var(--atlas-bad)' };

/** The mascot's status (docs/design/user-interaction.md §3): health green/amber/red, running while active. */
export function healthFor(c: Pick<CampaignSummary, 'status' | 'health'> | undefined | null): HealthStatus {
  if (!c) return 'idle';
  if (c.status === 'ACTIVE') return c.health === 'red' ? 'failure' : c.health === 'amber' ? 'warning' : 'running';
  return c.health === 'green' ? 'healthy' : c.health === 'amber' ? 'warning' : 'failure';
}

export const isPreApproval = (phase: Phase) =>
  phase === 'UNDERSTANDING' || phase === 'NEEDS_INPUT' || phase === 'VALIDATING' || phase === 'AWAITING_APPROVAL';

/** Route for a campaign: drafts continue in New Test, running ones in Live Run, ended ones in Results. */
export function campaignRoute(c: Pick<CampaignSummary, 'id' | 'status' | 'phase'> & { related_campaign_ids?: string[] }): string {
  if (c.status === 'ACTIVE' && isPreApproval(c.phase)) return `/new/${c.id}`;
  if (c.related_campaign_ids?.length) return `/requests/${c.id}`;
  if (c.status === 'ACTIVE') return `/campaigns/${c.id}/live`;
  return `/campaigns/${c.id}`;
}

export const STOP_REASON_TEXT: Record<StopReason, string> = {
  OBJECTIVE_REACHED: 'Objective reached',
  BUDGET_EXHAUSTED: 'Budget used up',
  NO_FEASIBLE_EXPERIMENT: 'No feasible next experiment',
  INSUFFICIENT_INFORMATION: 'Not enough information',
  CANCELLED: 'Stopped by you',
  FAILURE: 'Campaign failed',
  REQUEST_REJECTED: 'Request rejected',
};

export const PHASE_TEXT: Record<Phase, string> = {
  UNDERSTANDING: 'Understanding the request',
  NEEDS_INPUT: 'Needs your input',
  VALIDATING: 'Validating the request',
  AWAITING_APPROVAL: 'Waiting for your approval',
  PREPARING: 'Planning and provisioning',
  EXECUTING: 'Running the load test',
  CLEANING_UP: 'Cleaning up the sandbox',
  PROCESSING: 'Processing evidence',
  ANALYZING: 'Analyzing results',
  EVALUATING: 'Deciding: stop or continue',
  REPORTING: 'Writing the report',
  DONE: 'Done',
};

/** Live-run stage strip: one entry per working phase of a round (PREPARING runs branches A and B in parallel). */
export const LIVE_STAGES: { label: string; phases: Phase[] }[] = [
  { label: 'Plan + Sandbox', phases: ['PREPARING'] },
  { label: 'Load Test', phases: ['EXECUTING'] },
  { label: 'Clean Up', phases: ['CLEANING_UP'] },
  { label: 'Evidence', phases: ['PROCESSING'] },
  { label: 'Analysis', phases: ['ANALYZING'] },
  { label: 'Decide', phases: ['EVALUATING'] },
  { label: 'Report', phases: ['REPORTING', 'DONE'] },
];

export function stageIndex(phase: Phase): number {
  const i = LIVE_STAGES.findIndex(s => s.phases.includes(phase));
  return i < 0 ? 0 : i;
}

/** "ghcr.io/grafana/quickpizza-local:latest" -> "quickpizza-local"; "http://host:3333/x" -> "host:3333";
 *  a repository "https://github.com/org/app.git" -> "app". */
export function serviceName(target: string | null | undefined): string {
  if (!target) return 'unknown target';
  if (/^https?:\/\//.test(target)) {
    try {
      const url = new URL(target);
      const parts = url.pathname.split('/').filter(Boolean);
      if (url.protocol === 'https:' && parts.length >= 2) return parts[parts.length - 1].replace(/\.git$/, '');
      return url.host;
    } catch {
      return target;
    }
  }
  const noTag = target.split('@')[0].replace(/:[^/:]+$/, '');
  return noTag.split('/').pop() || target;
}

export function imageTag(target: string | null | undefined): string {
  if (!target || /^https?:\/\//.test(target)) return 'endpoint';
  const m = target.match(/:([^/:]+)$/);
  return m ? m[1] : 'latest';
}

/** Point capacity from the summary headline ("≈ 312.5 rps (between …)" or "at least 200 rps"). */
export function parseCapacity(headline: string | null | undefined): number | null {
  if (!headline) return null;
  const m = headline.match(/([\d.,]+)\s*rps/);
  return m ? Number(m[1].replace(/,/g, '')) : null;
}

export function sloObserved(e: Evidence | null | undefined, name: string): number | null {
  const r = e?.slo_results?.find(s => s.slo === name);
  if (r) return r.observed;
  if (name === 'p95_latency_ms') return e?.metrics?.find(m => m.name === 'LATENCY' && m.type === 'p95')?.value ?? null;
  return null;
}

export const p95Of = (e: Evidence | null | undefined) => sloObserved(e, 'p95_latency_ms');
export const errorRateOf = (e: Evidence | null | undefined) => sloObserved(e, 'max_error_rate');

export function evidenceUsable(e: Evidence | null | undefined): boolean {
  return e?.quality?.status === 'VALID' && (e.achieved_rps == null ||
    (e.offered_rps != null && e.offered_rps > 0 && e.achieved_rps >= 0.9 * e.offered_rps));
}

export function sloVerdict(e: Evidence | null | undefined): 'PASS' | 'FAIL' | null {
  const slos = e?.slo_results ?? [];
  if (!slos.length) return null;
  return slos.every(s => s.status === 'PASS') ? 'PASS' : 'FAIL';
}

/** The highest-rate experiment that passed every SLO (the "at capacity" reading). */
export function atCapacity(experiments: Experiment[] | undefined): Experiment | undefined {
  return (experiments ?? [])
    .filter(x => evidenceUsable(x.evidence) && sloVerdict(x.evidence) === 'PASS')
    .sort((a, b) => (b.evidence?.offered_rps ?? 0) - (a.evidence?.offered_rps ?? 0))[0];
}

export const rateOf = (x: Experiment) => x.evidence?.offered_rps ?? x.spec.load?.rate_rps ?? null;

/** The campaign's CampaignSpec, or undefined before the request is resolved (the coordinator sends {}). */
export function specOf(d: { spec?: unknown } | null | undefined): CampaignSpec | undefined {
  const s = d?.spec as CampaignSpec | undefined;
  return s && typeof s === 'object' && 'target' in s ? s : undefined;
}
