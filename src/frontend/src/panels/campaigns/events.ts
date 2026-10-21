// Owner: Saumya. Maps the coordinator's event stream onto the design's agent "Decisions" list.
import type { AtlasEvent } from '../../api/types';
import type { AgentDecision } from '../../components/AgentPanel';
import { readableText, redact, explainFailure } from '../../lib/readable';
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

const EVENT_TEXT: Record<string, string> = {
  'request.incomplete': 'A few details are still needed before we can start.',
  'request.resolved': 'Your test plan is ready to check.', 'request.rejected': 'This request could not be accepted.',
  'validation.accepted': 'Your settings passed the checks. Review the plan when you’re ready.',
  'validation.blocked': 'Some settings need your attention.', 'approval.granted': 'You approved the plan.',
  'campaigns.created': 'Your tests have been created.', 'round.started': 'Preparing the next test.',
  'planning.proposed': 'The next test has been planned.', 'planning.stopped': 'Test planning has finished.',
  'planning.failed': 'The next test could not be planned.', 'policy.approved': 'The test is within the allowed limits.',
  'policy.deferred': 'Waiting for enough resources to run the test.', 'policy.rejected': 'The test exceeds an allowed limit.',
  'provisioning.proposed': 'The service setup is prepared.', 'manifests.approved': 'The service setup passed its checks.',
  'provisioning.failed': 'The service could not be started.', 'deployment.ready': 'Your service is ready.',
  'round.joined': 'The service and test are ready to run.', 'run.finished': 'The test run has finished.',
  'run.retry': 'Trying the test again.', 'experiment.failed': 'The test run failed.',
  'evidence.recorded': 'The measurements have been saved.', 'analysis.completed': 'The results have been reviewed.',
  'stop.continue': 'Preparing another test to learn more.', 'stop.stop': 'Testing has finished.',
  'stop.requested': 'Stopping your test.', 'campaign.error': 'The test could not continue.',
  'report.generated': 'Your results are ready.',
};

export function eventsToDecisions(events: AtlasEvent[], start: string | undefined, limit = 30): AgentDecision[] {
  return events.filter(e => AGENT_EVENTS.has(e.type)).slice(-limit).reverse().map(e => {
    const raw = typeof e.data?.reason === 'string' ? e.data.reason : e.message;
    const failure = ['planning.failed', 'provisioning.failed', 'campaign.error', 'policy.rejected'].includes(e.type);
    const missing = Array.isArray(e.data?.missing_fields) ? e.data.missing_fields.filter(x => typeof x === 'string').map(x => readableText(x as string)) : [];
    return {
      time: elapsed(e, start) ? `${elapsed(e, start)} after starting` : '',
      text: EVENT_TEXT[e.type] ?? 'The test has been updated.',
      evidence: failure ? explainFailure(raw).reason : missing.length ? `Still needed: ${[...new Set(missing)].join(', ')}` : undefined,
      technical: redact(raw),
      tone: e.level === 'error' ? 'error' as const : e.level === 'warning' ? 'warn' as const : undefined,
    };
  });
}
