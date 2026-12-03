// ATLAS drafts the user flow (New Test → Describe → User flow → "Let ATLAS draft it"):
//   FlowDrafter: the journey in words plus the service's API document → Flow Drafting agent → the step-by-step form.
//   FlowTrial:   "Try it once" runs one journey (a 1 × 1 flow campaign, approved by that click), and a failing step
//                can be sent back to the agent ("Ask ATLAS to fix step N") with its reason and masked sample.
// Input values never go to the agent: only names and secret flags, and a repair sends the flow with values blank.
import { useEffect, useRef, useState } from 'react';
import { useTheme } from '../../context/ThemeContext';
import { SectionLabel } from '../../components/ui';
import { ApiError } from '../../api/client';
import { campaignsApi } from '../../api/campaigns';
import { flowsApi } from '../../api/flows';
import { usePoll } from '../../api/hooks';
import type { CampaignDetail, FlowFailure, Report } from '../../api/types';
import { FlowResultCard } from './FlowViews';
import {
  MAX_API_DOCUMENT_CHARS, MAX_DESCRIPTION_CHARS, blankFlow, draftInputs, emptyInputs, firstFailure, flowKey, flowProblems,
  fromUserFlow, leakedSecrets, type FlowAssist, type FlowDraft,
} from './flowModel';

const AMBER = 'var(--atlas-warn)';
const GREEN = 'var(--atlas-ok)';

/** Draft (no failure) or repair (with the trial's failure). Returns the new flow and drafting state. */
export async function requestDraft(assist: FlowAssist, flow: FlowDraft, failure?: FlowFailure): Promise<{ flow: FlowDraft; assist: FlowAssist }> {
  const leaks = leakedSecrets(flow, [assist.description, assist.docText]);
  if (leaks.length) {
    throw new ApiError(422, 'SECRET_IN_TEXT', `The value of the secret input ${leaks.join(', ')} appears in the description, the API document or a step. Remove it (use {{${leaks[0]}}} in steps) before asking ATLAS.`);
  }
  const reply = await flowsApi.draft({
    description: assist.description.trim(),
    api_document: assist.docText,
    api_document_name: assist.docName || undefined,
    inputs: draftInputs(flow),
    ...(failure ? { current_flow: blankFlow(flow), failure } : {}),
  });
  if (reply.status !== 'DRAFTED' || !reply.flow) throw new ApiError(422, 'FLOW_DRAFT_FAILED', reply.reason || 'ATLAS could not draft the flow.');
  return {
    flow: fromUserFlow(reply.flow, flow, reply.step_notes),
    assist: { ...assist, notes: reply.notes, added: [...new Set([...(failure ? assist.added : []), ...reply.added_inputs])], previous: flow },
  };
}

export function FlowDrafter({ assist, setAssist, flow, setFlow, locked }: {
  assist: FlowAssist; setAssist: (a: FlowAssist) => void; flow: FlowDraft; setFlow: (f: FlowDraft) => void; locked: boolean;
}) {
  const { colors } = useTheme();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const ready = !!assist.description.trim() && !!assist.docText;

  const pick = async (file: File | undefined) => {
    setError(null);
    if (!file) return;
    if (file.size > MAX_API_DOCUMENT_CHARS) {
      setError(`${file.name} is ${(file.size / 1e6).toFixed(1)} MB; the limit is 2 MB. Upload the OpenAPI document of this service only.`);
      return;
    }
    const text = await file.text();
    if (!text.trim()) {
      setError(`${file.name} is empty.`);
      return;
    }
    setAssist({ ...assist, docName: file.name, docText: text });
  };

  const draft = async () => {
    setBusy(true);
    setError(null);
    try {
      const next = await requestDraft(assist, flow);
      setFlow(next.flow);
      setAssist(next.assist);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="atlas-card" style={{ padding: '16px 18px', opacity: locked ? 0.6 : 1, pointerEvents: locked ? 'none' : undefined }}>
      <SectionLabel style={{ fontSize: 10, marginBottom: 6 }}>Let ATLAS draft the flow</SectionLabel>
      <div style={{ fontSize: 12, color: colors.textMuted, marginBottom: 12, lineHeight: 1.6 }}>
        Describe the journey and upload the service's API document. ATLAS writes the steps from the operations the document lists; you review every step below before anything runs.
      </div>
      <label style={{ display: 'block' }}>
        <span className="atlas-label" style={{ display: 'block', fontSize: 10 }}>The journey</span>
        <textarea className="atlas-input" aria-label="Describe the journey" maxLength={MAX_DESCRIPTION_CHARS} style={{ height: 96, resize: 'vertical', fontSize: 13 }}
          placeholder="Log in, search for “basil”, add the first result to the cart, check out, and check that the order appears in my orders."
          value={assist.description} onChange={e => setAssist({ ...assist, description: e.target.value })} />
      </label>
      <div style={{ fontSize: 11, color: colors.textMuted, marginTop: 4 }}>
        Don't type passwords here: ATLAS adds an input for each credential the journey needs, and you fill in its value. Values are never sent to the AI model.
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center', marginTop: 12 }}>
        <span className="atlas-label" style={{ fontSize: 10 }}>API document</span>
        <input ref={fileInput} type="file" accept=".json,.yaml,.yml,.md,.txt,application/json,application/yaml,text/plain,text/markdown" style={{ display: 'none' }}
          aria-label="API document file" onChange={e => { void pick(e.target.files?.[0]); e.target.value = ''; }} />
        <button type="button" className="btn-ghost" style={{ fontSize: 11, padding: '4px 12px' }} onClick={() => fileInput.current?.click()}>
          {assist.docName ? 'Replace…' : 'Upload…'}
        </button>
        {assist.docName
          ? <span style={{ fontSize: 12, color: colors.text, fontFamily: 'var(--font-mono)' }}>{assist.docName} · {(assist.docText.length / 1024).toFixed(0)} KB</span>
          : <span style={{ fontSize: 12, color: colors.textMuted }}>OpenAPI 3 or Swagger 2 (JSON or YAML), or a text API reference. Required.</span>}
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center', marginTop: 14 }}>
        <button type="button" className="btn-primary" style={{ fontSize: 12 }} disabled={!ready || busy} onClick={draft}>
          {busy ? 'Drafting… (up to a minute)' : flow.steps.some(s => s.note) ? 'Draft again' : 'Draft the flow'}
        </button>
        {assist.previous && !busy && (
          <button type="button" className="btn-ghost" style={{ fontSize: 11 }} onClick={() => { setFlow(assist.previous!); setAssist({ ...assist, previous: null, notes: [] }); }}>
            Undo the last draft
          </button>
        )}
        {!ready && <span style={{ fontSize: 11, color: colors.textMuted }}>{!assist.description.trim() ? 'Describe the journey' : 'Upload the API document'} to draft.</span>}
      </div>
      {error && <div role="alert" style={{ fontSize: 12, color: AMBER, marginTop: 10 }}>{error}</div>}
      {assist.notes.length > 0 && (
        <div style={{ marginTop: 12, fontSize: 12, color: colors.text }}>
          <span className="atlas-label" style={{ fontSize: 10 }}>ATLAS's notes: check these</span>
          <ul style={{ margin: '4px 0 0', paddingLeft: 18, color: colors.textMuted, lineHeight: 1.6 }}>
            {assist.notes.map((n, i) => <li key={i}>{n}</li>)}
          </ul>
        </div>
      )}
      {assist.added.length > 0 && emptyInputs(flow).some(n => assist.added.includes(n)) && (
        <div style={{ fontSize: 12, color: AMBER, marginTop: 10 }}>
          Fill in the value of {emptyInputs(flow).filter(n => assist.added.includes(n)).map(n => `{{${n}}}`).join(', ')} under Inputs.
        </div>
      )}
    </div>
  );
}

export interface TrialState {
  id: string;
  key: string; // flowKey() of the flow that was tried
  approved: boolean;
}

/** "Try it once": a 1 user × 1 journey flow campaign. Clicking the button is the approval for that run. */
export function FlowTrial({ flow, trial, setTrial, createTrial, canRepair, onRepair, locked }: {
  flow: FlowDraft;
  trial: TrialState | null;
  setTrial: (t: TrialState | null) => void;
  createTrial: () => Promise<string>;
  canRepair: boolean;
  onRepair: (failure: FlowFailure) => Promise<void>;
  locked: boolean;
}) {
  const { colors } = useTheme();
  const [busy, setBusy] = useState<'start' | 'repair' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const approving = useRef(false);
  const [done, setDone] = useState(false);

  useEffect(() => { setDone(false); approving.current = false; }, [trial?.id]);

  const poll = usePoll<{ detail: CampaignDetail; report: Report | null } | null>(
    async () => {
      if (!trial) return null;
      let detail = await campaignsApi.get(trial.id);
      if (detail.status === 'ACTIVE' && detail.phase === 'AWAITING_APPROVAL' && !trial.approved && !approving.current && detail.spec_version != null) {
        approving.current = true;
        try {
          detail = await campaignsApi.approve(trial.id, detail.spec_version);
          setTrial({ ...trial, approved: true });
        } finally {
          approving.current = false;
        }
      }
      if (detail.status === 'ACTIVE') return { detail, report: null };
      const report = await campaignsApi.report(trial.id).catch(() => null);
      setDone(true);
      return { detail, report };
    },
    trial && !done ? 1500 : null,
    [trial?.id],
  );

  const problems = Object.keys(flowProblems(flow)).length > 0;
  const missing = emptyInputs(flow);
  const start = async () => {
    setBusy('start');
    setError(null);
    try {
      const id = await createTrial();
      setTrial({ id, key: flowKey(flow), approved: false });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  };

  const detail = poll.data?.detail;
  const result = poll.data?.report?.flow ?? null;
  const running = !!trial && (!detail || detail.status === 'ACTIVE');
  const stale = !!trial && trial.key !== flowKey(flow);
  const failure = result && result.verdict === 'FAIL' ? firstFailure(result) : null;
  const repair = async () => {
    if (!failure) return;
    setBusy('repair');
    setError(null);
    try {
      await onRepair(failure);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="atlas-card" style={{ padding: '16px 18px', opacity: locked ? 0.6 : 1, pointerEvents: locked ? 'none' : undefined }}>
      <SectionLabel style={{ fontSize: 10, marginBottom: 6 }}>Try it once</SectionLabel>
      <div style={{ fontSize: 12, color: colors.textMuted, marginBottom: 12, lineHeight: 1.6 }}>
        Deploys the target and runs the journey once (1 user × 1 journey) to check the steps before the real run. It appears in History as its own test.
        {flow.steps.some(s => ['POST', 'PUT', 'PATCH', 'DELETE'].includes(s.method)) && <> Steps marked “changes data” will change it once.</>}
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
        <button type="button" className="btn-ghost" style={{ fontSize: 12 }} disabled={problems || missing.length > 0 || running || busy !== null} onClick={start}>
          {busy === 'start' ? 'Starting…' : running ? 'Running…' : trial ? 'Try again' : 'Try it once'}
        </button>
        {problems && <span style={{ fontSize: 11, color: colors.textMuted }}>Fix the problems marked in the steps first.</span>}
        {!problems && missing.length > 0 && <span style={{ fontSize: 11, color: AMBER }}>Fill in {missing.map(n => `{{${n}}}`).join(', ')} first.</span>}
        {running && detail && <span style={{ fontSize: 12, color: colors.textMuted }}>{phaseText(detail.phase)}</span>}
        {stale && !running && result && <span style={{ fontSize: 11, color: AMBER }}>You changed the flow after this trial.</span>}
      </div>
      {error && <div role="alert" style={{ fontSize: 12, color: AMBER, marginTop: 10 }}>{error}</div>}
      {poll.error && running && <div role="alert" style={{ fontSize: 12, color: AMBER, marginTop: 10 }}>{poll.error.message}</div>}

      {trial && detail && !running && (
        <div style={{ marginTop: 14 }}>
          {result ? <FlowResultCard result={result} /> : (
            <div style={{ fontSize: 12, color: AMBER }}>
              The trial ended before the journey ran{detail.last_error ? `: ${detail.last_error}` : detail.stop_reason ? ` (${detail.stop_reason})` : '.'}
            </div>
          )}
          {result?.verdict === 'PASS' && (
            <div style={{ fontSize: 12, color: GREEN }}>The journey works. Set the run size below, then validate the flow.</div>
          )}
          {failure && canRepair && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
              <button type="button" className="btn-primary" style={{ fontSize: 12 }} disabled={busy !== null} onClick={repair}>
                {busy === 'repair' ? 'ATLAS is fixing it…' : `Ask ATLAS to fix step ${failure.step_index + 1}`}
              </button>
              <span style={{ fontSize: 11, color: colors.textMuted }}>Sends the step, its failure and the masked response sample; you review the change, then try again.</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function phaseText(phase: string): string {
  switch (phase) {
    case 'UNDERSTANDING':
    case 'VALIDATING': return 'Checking the flow…';
    case 'AWAITING_APPROVAL': return 'Starting the run…';
    case 'PREPARING': return 'Deploying the target…';
    case 'EXECUTING': return 'Running the journey…';
    default: return 'Reading the result…';
  }
}
