// Owner: Saumya. Maps the coordinator's event stream onto the design's agent "Decisions" list.
import type { AtlasEvent } from '../../api/types';
import type { AgentDecision } from '../../components/AgentPanel';
import { clock } from '../../lib/format';

const AGENT_EVENTS = new Set([
  'request.incomplete', 'request.resolved', 'request.rejected', 'validation.accepted', 'validation.blocked',
  'approval.granted', 'campaigns.created', 'round.started', 'planning.proposed', 'planning.stopped', 'planning.failed',
  'policy.approved', 'policy.deferred', 'policy.rejected', 'provisioning.proposed', 'manifests.approved',
  'provisioning.failed', 'deployment.ready', 'round.joined', 'run.finished', 'run.retry', 'experiment.failed',
  'evidence.recorded', 'analysis.completed', 'stop.continue', 'stop.stop', 'stop.requested', 'campaign.error',
  'report.generated',
]);

export function elapsed(event: AtlasEvent, start: string | undefined) {
  if (!start) return '';
  return clock((new Date(event.ts).getTime() - new Date(start).getTime()) / 1000);
}

function evidenceOf(e: AtlasEvent): string | undefined {
  const d = e.data ?? {};
  if (typeof d.endpoint === 'string') return d.endpoint;
  if (typeof d.run_id === 'string') return `run ${d.run_id.slice(0, 8)}`;
  if (typeof d.experiment_id === 'string') return `experiment ${d.experiment_id.slice(0, 8)}`;
  if (Array.isArray(d.missing_fields)) return `missing: ${d.missing_fields.join(', ')}`;
  if (typeof d.reason === 'string') return d.reason;
  return undefined;
}

export function eventsToDecisions(events: AtlasEvent[], start: string | undefined, limit = 30): AgentDecision[] {
  return events
    .filter(e => AGENT_EVENTS.has(e.type))
    .slice(-limit)
    .reverse()
    .map(e => ({
      time: `${elapsed(e, start)} · ${e.type}`,
      text: e.message,
      evidence: evidenceOf(e),
      tone: e.level === 'error' ? 'error' : e.level === 'warning' ? 'warn' : undefined,
    }));
}
