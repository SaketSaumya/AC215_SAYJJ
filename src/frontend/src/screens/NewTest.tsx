// New Test: Source → Describe → Test Plan → Review, driving the real request flow:
//   POST /campaigns (intent + partial spec) → Request Understanding (NEEDS_INPUT questions answered via /messages)
//   → Request Validator → AWAITING_APPROVAL (spec + field_sources) → POST /approve → Live Run.
// The campaign id lives in the URL (#/new/<id>) so a refresh resumes the conversation.
import { useEffect, useMemo, useRef, useState } from 'react';
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, XAxis, YAxis } from 'recharts';
import { useTheme } from '../context/ThemeContext';
import { useToast } from '../context/ToastContext';
import { Atlas } from '../components/Atlas';
import { AgentPanel, type AgentQuestion, type AgentState } from '../components/AgentPanel';
import { ErrorNote, MethodBadge, MockTag, SectionLabel, SourceBadge, chartAxis, type Source } from '../components/ui';
import { usePoll, useEvents } from '../api/hooks';
import { campaignsApi } from '../api/campaigns';
import { provisioningApi } from '../api/provisioning';
import { EMPTY_TARGETS, FIELD_PATHS, descriptionTargets, mergeDescription, reviewedRequest, type UserTargets, type PreviewSpec } from '../panels/clarification/descriptionForm';
import { clarificationApi } from '../api/clarification';
import { ApiError } from '../api/client';
import type { CampaignDetail, CampaignSpec, ChatMessage, Target } from '../api/types';
import { PlanTable } from '../panels/clarification/PlanTable';
import { UnderstoodCard } from '../panels/clarification/UnderstoodCard';
import { ValidationCard } from '../panels/clarification/ValidationCard';
import { buildPlanParams, deepMerge, editsPatch, userSpecFrom, type PlanParam } from '../panels/clarification/plan';
import { TargetPicker } from '../panels/provisioning/TargetPicker';
import { FlowEditor } from '../panels/flow/FlowEditor';
import { FlowPlan } from '../panels/flow/FlowViews';
import { EMPTY_ASSIST, EMPTY_FLOW, flowCampaignSpec, flowProblems, trialSpec, type FlowAssist, type FlowDraft } from '../panels/flow/flowModel';
import { FlowDrafter, FlowTrial, requestDraft, type TrialState } from '../panels/flow/FlowAssistant';
import { eventsToDecisions } from '../panels/campaigns/events';
import { MOCK_CALIBRATION } from '../lib/mocks';
import { imageReference, splitImageRef } from '../lib/imageRef';
import { isPreApproval, specOf } from '../lib/campaign';
import { navigate, paths } from '../lib/router';
import { usd } from '../lib/format';
import { endpointOrigin } from '../lib/endpoints';

type Mode = 'atlas' | 'user' | 'flow' | null;
type SourceTab = 'git' | 'image' | 'endpoint' | 'upload';

const STEPS = ['Source', 'Describe', 'Test Plan', 'Review'];

interface TargetForm {
  tab: SourceTab;
  gitUrl: string;
  branch: string;
  image: string;
  tag: string;
  port: string;
  healthPath: string;
  url: string;
  targetId?: string;
  uploadId?: string;
  uploadName?: string;
}

// One-click requests for the approved sample target. The token is QuickPizza's public demo token, not a secret.
const QUICKPIZZA_PRESETS: { label: string; patch: Partial<UserTargets> }[] = [
  { label: 'Home page · GET /', patch: { method: 'GET', path: '/', headers: '', body: '' } },
  {
    label: 'Pizza recommendation · POST /api/pizza',
    patch: {
      method: 'POST',
      path: '/api/pizza',
      headers: JSON.stringify({ 'Content-Type': 'application/json', Authorization: 'token abcdef0123456789' }, null, 2),
      body: JSON.stringify({ maxCaloriesPerSlice: 1000, mustBeVegetarian: false, excludedIngredients: [], excludedTools: [], maxNumberOfToppings: 5, minNumberOfToppings: 2 }, null, 2),
    },
  },
];

function parseJson(text: string): { value?: unknown; error?: string } {
  if (!text.trim()) return {};
  try {
    return { value: JSON.parse(text) };
  } catch {
    return { error: 'not valid JSON' };
  }
}

/** Why the request headers or body cannot be sent, or null. */
function requestError(t: UserTargets): string | null {
  const headers = parseJson(t.headers);
  if (headers.error) return `Headers: ${headers.error}`;
  const h = headers.value;
  if (h !== undefined && (typeof h !== 'object' || h === null || Array.isArray(h) || Object.values(h).some(v => typeof v !== 'string')))
    return 'Headers: must be an object of strings, e.g. {"Content-Type": "application/json"}';
  const body = parseJson(t.body);
  return body.error ? `Body: ${body.error}` : null;
}

function formFromQuery(target: string | null): TargetForm {
  const base: TargetForm = { tab: 'image', gitUrl: '', branch: '', image: '', tag: 'latest', port: '', healthPath: '/', url: '' };
  if (!target) return base;
  if (GIT_URL.test(target) && new URL(target).pathname.split('/').filter(Boolean).length >= 2) return { ...base, tab: 'git', gitUrl: target };
  if (/^https?:\/\//.test(target)) return { ...base, tab: 'endpoint', url: target };
  const m = target.match(/^(.*?)(?::([^/:]+))?$/);
  return { ...base, image: m?.[1] ?? target, tag: m?.[2] ?? 'latest' };
}

// Public https repositories only (the GitSource contract); "/org/repo" with an optional ".git".
const GIT_URL = /^https:\/\/[A-Za-z0-9.-]+(:\d{1,5})?\/[A-Za-z0-9._~/-]+$/;

function targetFromForm(f: TargetForm): Target | null {
  if (f.tab === 'image' && f.image.trim()) {
    const port = Number(f.port);
    return {
      type: 'docker_image',
      image: imageReference(f.image, f.tag),
      ...(port ? { port } : {}),
      ...(f.healthPath.trim() ? { health_path: f.healthPath.trim() } : {}),
    };
  }
  if (f.tab === 'git' && GIT_URL.test(f.gitUrl.trim())) {
    const port = Number(f.port);
    return {
      type: 'docker_image',
      git: { url: f.gitUrl.trim().replace(/\/+$/, ''), ...(f.branch.trim() ? { ref: f.branch.trim() } : {}) },
      ...(port ? { port } : {}),
      ...(f.healthPath.trim() ? { health_path: f.healthPath.trim() } : {}),
    };
  }
  if (f.tab === 'endpoint') {
    const origin = endpointOrigin(f.url);
    if (origin) return { type: 'endpoint', url: origin, ...(f.healthPath.trim() ? { health_path: f.healthPath.trim() } : {}) };
  }
  if (f.tab === 'upload' && f.uploadId) return { type: 'docker_image', ...(Number(f.port) ? { port: Number(f.port) } : {}), health_path: f.healthPath.trim() || '/' };
  return null;
}

function partialFromTargets(t: UserTargets): Record<string, unknown> {
  const n = (s: string) => (s.trim() === '' || Number.isNaN(Number(s)) ? undefined : Number(s));
  const clean = (o: Record<string, unknown>) => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined && v !== ''));
  const slo = clean({ p95_latency_ms: n(t.p95), max_error_rate: n(t.errPct) != null ? n(t.errPct)! / 100 : undefined });
  const workload = clean({
    method: t.method,
    path: t.path.trim() || undefined,
    headers: parseJson(t.headers).value,
    body: parseJson(t.body).value,
    target_rps: t.objective === 'performance_characterization' ? n(t.targetRps) : undefined,
  });
  const budget = clean({ max_experiments: n(t.maxExperiments) });
  const execution = clean({ max_rps: n(t.maxRps) });
  return clean({
    objective: t.objective ? { type: t.objective } : undefined,
    slo: Object.keys(slo).length ? slo : undefined,
    workload: Object.keys(workload).length ? workload : undefined,
    constraints: Object.keys(budget).length || Object.keys(execution).length ? clean({ budget: Object.keys(budget).length ? budget : undefined, execution: Object.keys(execution).length ? execution : undefined }) : undefined,
  });
}

function defaultIntent(target: Target, t: UserTargets, mode: Mode): string {
  const name = target.image ?? target.url ?? 'my service';
  if (mode === 'user' && t.objective === 'performance_characterization' && t.targetRps) return `Characterize ${name} at ${t.targetRps} requests per second.`;
  return `Find the capacity of ${name}: the highest request rate it handles within its latency and error SLOs.`;
}

// ── Small pieces from the design ─────────────────────────────────────────────

function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  const { colors } = useTheme();
  return (
    <div>
      <label className="atlas-label">{label}</label>
      {children}
      {hint && <div style={{ fontSize: 11, color: colors.textMuted, marginTop: 4 }}>{hint}</div>}
    </div>
  );
}

function CompletenessMeter({ items }: { items: { label: string; known: boolean; src: string }[] }) {
  const { colors } = useTheme();
  const known = items.filter(i => i.known).length;
  const pctDone = Math.round((known / items.length) * 100);
  return (
    <div className="atlas-card" style={{ padding: '16px 18px', marginTop: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
        <SectionLabel style={{ fontSize: 10 }}>Plan Completeness</SectionLabel>
        <span style={{ fontFamily: 'var(--font-mono)', fontSize: 12, color: colors.text }}>{pctDone}%</span>
      </div>
      <div style={{ height: 3, background: colors.border, borderRadius: 2, marginBottom: 14, overflow: 'hidden' }}>
        <div style={{ height: '100%', width: `${pctDone}%`, background: pctDone === 100 ? 'var(--atlas-ok)' : pctDone > 50 ? 'var(--atlas-warn)' : colors.text, borderRadius: 2, transition: 'width 0.4s' }} />
      </div>
      {items.map((item, i) => (
        <div key={i} style={{ display: 'flex', alignItems: 'center', padding: '5px 0', borderBottom: i < items.length - 1 ? `1px solid ${colors.border}` : 'none', gap: 8 }}>
          <span style={{ fontSize: 12, color: item.known ? 'var(--atlas-ok)' : colors.textMuted }}>{item.known ? '✓' : '○'}</span>
          <span style={{ flex: 1, fontSize: 12, color: item.known ? colors.text : colors.textMuted }}>{item.label}</span>
          <span style={{ fontSize: 10, color: colors.textMuted, fontFamily: 'var(--font-mono)' }}>{item.src}</span>
        </div>
      ))}
    </div>
  );
}

function CalibrationPreview() {
  const { colors } = useTheme();
  const [shown, setShown] = useState(false);
  return (
    <div className="atlas-card" style={{ padding: '20px 22px', marginBottom: 24, borderStyle: 'dashed' }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 16, marginBottom: shown ? 16 : 0 }}>
        <div>
          <SectionLabel style={{ marginBottom: 6, display: 'flex', gap: 8, alignItems: 'center' }}>
            Find the Limits for Me <MockTag label="preview" title="No calibration run exists yet; the Planning Agent finds the limits by bisection during the campaign" />
          </SectionLabel>
          <div style={{ fontSize: 13, color: colors.text, lineHeight: 1.55, maxWidth: 520 }}>
            A gentle capped ramp to measure baseline latency before the campaign. Not built yet: today the Planning Agent finds the limits by bisection during the campaign itself.
          </div>
        </div>
        <button className="btn-ghost" style={{ fontSize: 11, padding: '6px 14px', flexShrink: 0 }} onClick={() => setShown(s => !s)}>
          {shown ? 'Hide' : 'Show example'}
        </button>
      </div>
      {shown && (
        <ResponsiveContainer width="100%" height={120}>
          <LineChart data={MOCK_CALIBRATION} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
            <CartesianGrid strokeDasharray="2 4" stroke={colors.border} />
            <XAxis dataKey="rps" {...chartAxis(colors)} />
            <YAxis {...chartAxis(colors)} width={32} domain={[0, 450]} />
            <ReferenceLine y={300} stroke="var(--atlas-bad)" strokeDasharray="4 4" strokeWidth={1} />
            <Line type="monotone" dataKey="p95" stroke={colors.text} strokeWidth={1.5} dot={false} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      )}
    </div>
  );
}

// ── Steps ─────────────────────────────────────────────────────────────────────

function ImageUpload({ form, setForm, locked }: { form: TargetForm; setForm: (f: TargetForm) => void; locked: boolean }) {
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState('');
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const upload = async (file?: File) => {
    if (!file) return;
    setUploading(true); setError('');
    setForm({ ...form, uploadId: undefined, uploadName: undefined });
    try {
      const reply = await campaignsApi.upload(file);
      if (mounted.current) setForm({ ...form, uploadId: reply.upload_id, uploadName: file.name });
    } catch (e) { if (mounted.current) setError((e as Error).message); }
    finally { if (mounted.current) setUploading(false); }
  };
  return <fieldset disabled={locked || uploading} style={{ border: 0, padding: 0 }}>
    <Field label="Docker image archive (.tar)">
      <input type="file" accept=".tar" onChange={e => void upload(e.target.files?.[0])} />
    </Field>
    <p style={{ fontSize: 12 }}>Export one Linux image using <code>docker save -o service.tar your-image:tag</code>. Maximum 2 GiB. Source-code archives and Dockerfile ZIPs are not supported.</p>
    {uploading && <p role="status">Uploading and checking image…</p>}
    {form.uploadId && <p role="status">✓ {form.uploadName} — image validated</p>}
    {error && <p role="alert" style={{ color: 'var(--atlas-warn)' }}>{error}</p>}
    <Field label="Container port"><input className="atlas-input" type="number" min="1" max="65535" value={form.port} onChange={e => setForm({ ...form, port: e.target.value })} placeholder="80" /></Field>
    <Field label="Readiness path"><input className="atlas-input" value={form.healthPath} onChange={e => setForm({ ...form, healthPath: e.target.value })} placeholder="/" /></Field>
  </fieldset>;
}

function AllowedEndpoints({ selected, onPick }: { selected: string | null; onPick: (url: string) => void }) {
  const { colors } = useTheme();
  const allowed = usePoll(provisioningApi.allowedEndpoints, null, []);
  if (allowed.error) return <ErrorNote error={allowed.error} prefix="Endpoint allowlist" />;
  const items = allowed.data?.items ?? [];
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
      <span style={{ fontSize: 14, color: colors.textMuted, letterSpacing: '0.02em', fontFamily: 'var(--font-display)' }}>
        Allowed endpoints
      </span>
      {allowed.loading && !items.length && <span style={{ fontSize: 12, color: colors.textMuted }}>Loading…</span>}
      {!allowed.loading && !items.length && <span style={{ fontSize: 12, color: colors.textMuted }}>None yet: ask an administrator.</span>}
      {items.map(url => {
        const on = selected === endpointOrigin(url);
        return (
          <button key={url} onClick={() => onPick(url)} style={{
            all: 'unset', cursor: 'pointer', fontSize: 12, fontFamily: 'var(--font-mono)', padding: '4px 12px', borderRadius: 3,
            color: on ? 'var(--atlas-ok)' : colors.text, background: on ? 'color-mix(in srgb, var(--atlas-ok) 8%, transparent)' : colors.surface,
            border: `1px solid ${on ? 'color-mix(in srgb, var(--atlas-ok) 35%, transparent)' : colors.borderStrong}`,
          }}>
            {on ? '✓ ' : ''}{url}
          </button>
        );
      })}
    </div>
  );
}

function StepSource({ form, setForm, locked }: { form: TargetForm; setForm: (f: TargetForm) => void; locked: boolean }) {
  const { colors } = useTheme();
  const tabs: { id: SourceTab; label: string }[] = [
    { id: 'git', label: 'Git Repository' },
    { id: 'image', label: 'Container Image' },
    { id: 'endpoint', label: 'Running Endpoint' },
    { id: 'upload', label: 'Upload Image' },
  ];
  const set = (patch: Partial<TargetForm>) => setForm({ ...form, ...patch, targetId: patch.targetId ?? (patch.image || patch.url ? undefined : form.targetId) });
  const target = targetFromForm(form);

  return (
    <div style={{ opacity: locked ? 0.6 : 1, pointerEvents: locked ? 'none' : undefined }}>
      <div className="tab-row" style={{ borderBottom: `1px solid ${colors.border}`, marginBottom: 28 }}>
        {tabs.map(t => (
          <button key={t.id} className={`tab-btn ${form.tab === t.id ? 'active' : ''}`} onClick={() => set({ tab: t.id })}>
            {t.label}
          </button>
        ))}
      </div>

      {form.tab === 'git' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 180px), 1fr))', gap: 14 }}>
            <Field label="Repository URL"><input className="atlas-input" value={form.gitUrl} onChange={e => set({ gitUrl: e.target.value })} placeholder="https://github.com/org/repo" /></Field>
            <Field label="Branch / Tag / Commit"><input className="atlas-input" value={form.branch} onChange={e => set({ branch: e.target.value })} placeholder="default branch" /></Field>
          </div>
          {form.gitUrl.trim() && !target && (
            <p role="alert" style={{ margin: 0, fontSize: 12, color: 'var(--atlas-warn)' }}>Use the repository's https link, e.g. https://github.com/org/repo (no credentials, SSH or http).</p>
          )}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 280px), 1fr))', gap: 14 }}>
            <Field label="Container Port" hint="The port the built container listens on. Optional: the agent asks if it can't tell."><input className="atlas-input" value={form.port} onChange={e => set({ port: e.target.value.replace(/\D/g, '') })} placeholder="8080" /></Field>
            <Field label="Health Path"><input className="atlas-input" value={form.healthPath} onChange={e => set({ healthPath: e.target.value })} placeholder="/" /></Field>
          </div>
          <div className="atlas-card" style={{ padding: '12px 16px', fontSize: 12, color: colors.textMuted, lineHeight: 1.6 }}>
            ATLAS clones this branch, tag or commit from an allowed Git host (GitHub, GitLab, Bitbucket and Codeberg unless an administrator adds others) and builds the <span style={{ fontFamily: 'var(--font-mono)' }}>Dockerfile</span> at its top level before each deployment. The first build can take a few minutes; later rounds reuse Docker's layer cache.
          </div>
          {target?.git && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
              {['docker_image · built from source', target.git.url.replace(/^https:\/\//, ''), target.git.ref ? `ref ${target.git.ref}` : 'default branch', target.port ? `port ${target.port}` : 'port: agent decides'].map((label, i) => (
                <span key={i} style={{ fontSize: 12, color: 'var(--atlas-ok)', background: 'color-mix(in srgb, var(--atlas-ok) 8%, transparent)', border: '1px solid color-mix(in srgb, var(--atlas-ok) 25%, transparent)', padding: '4px 12px', borderRadius: 3, fontFamily: 'var(--font-mono)' }}>
                  ✓ {label}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {form.tab === 'image' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
          <TargetPicker
            selected={form.targetId}
            onPick={(t, id) => {
              const m = (t.image ?? '').match(/^(.*?)(?::([^/:]+))?$/);
              setForm({ ...form, tab: 'image', image: m?.[1] ?? '', tag: m?.[2] ?? 'latest', port: t.port ? String(t.port) : '', healthPath: t.health_path ?? '/', targetId: id });
            }}
          />
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 180px), 1fr))', gap: 14 }}>
            <Field label="Registry Image URL"><input className="atlas-input" value={form.image} onChange={e => set({ image: e.target.value })} onBlur={() => { const ref = splitImageRef(form.image); if (ref.tag && !ref.digest) set({ image: ref.image, tag: ref.tag }); }} placeholder="ghcr.io/grafana/quickpizza-local" /></Field>
            <Field label="Tag"><input className="atlas-input" value={form.tag} onChange={e => set({ tag: e.target.value })} placeholder="latest" /></Field>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 280px), 1fr))', gap: 14 }}>
            <Field label="Container Port" hint="Optional: the agent asks if it can't tell."><input className="atlas-input" value={form.port} onChange={e => set({ port: e.target.value.replace(/\D/g, '') })} placeholder="3333" /></Field>
            <Field label="Health Path"><input className="atlas-input" value={form.healthPath} onChange={e => set({ healthPath: e.target.value })} placeholder="/" /></Field>
          </div>
          {target && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
              {[`docker_image`, target.image!, target.port ? `port ${target.port}` : 'port: agent decides', form.targetId ? 'approved target' : 'ownership check: placeholder'].map((label, i) => (
                <span key={i} style={{ fontSize: 12, color: i === 3 && !form.targetId ? 'var(--atlas-warn)' : 'var(--atlas-ok)', background: i === 3 && !form.targetId ? 'color-mix(in srgb, var(--atlas-warn) 8%, transparent)' : 'color-mix(in srgb, var(--atlas-ok) 8%, transparent)', border: `1px solid ${i === 3 && !form.targetId ? 'color-mix(in srgb, var(--atlas-warn) 30%, transparent)' : 'color-mix(in srgb, var(--atlas-ok) 25%, transparent)'}`, padding: '4px 12px', borderRadius: 3, fontFamily: 'var(--font-mono)' }}>
                  ✓ {label}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {form.tab === 'endpoint' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <AllowedEndpoints selected={target?.url ?? null} onPick={url => set({ url })} />
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 180px), 1fr))', gap: 14 }}>
            <Field label="Endpoint URL" hint="The service's origin (scheme, host and port); the request path is set in Describe.">
              <input className="atlas-input" value={form.url} onChange={e => set({ url: e.target.value })} placeholder="http://quickpizza:3333" />
            </Field>
            <Field label="Health Path"><input className="atlas-input" value={form.healthPath} onChange={e => set({ healthPath: e.target.value })} placeholder="/" /></Field>
          </div>
          {form.url.trim() && !target && (
            <p role="alert" style={{ margin: 0, fontSize: 12, color: 'var(--atlas-warn)' }}>Give only the origin, e.g. http://quickpizza:3333, without a path.</p>
          )}
          <div className="atlas-card" style={{ padding: '12px 16px', fontSize: 12, color: colors.textMuted, lineHeight: 1.6 }}>
            ATLAS sends load only to endpoints an administrator has allowlisted, so it cannot be pointed at a service you do not run. Nothing is deployed: the endpoint is health-checked before each round and stays running afterwards. To add one, ask an administrator (Settings → Allowed endpoints).
          </div>
        </div>
      )}

      {form.tab === 'upload' && <ImageUpload form={form} setForm={setForm} locked={locked} />}
    </div>
  );
}

function StepDescribe(props: {
  mode: Mode;
  setMode: (m: Mode) => void;
  description: string;
  setDescription: (s: string) => void;
  targets: UserTargets;
  setTargets: (t: UserTargets) => void;
  locked: boolean;
  quickPizza: boolean;
  completeness: { label: string; known: boolean; src: string }[];
  understood: React.ReactNode;
  fillDescription: () => void;
  filling: boolean;
  previewContent: React.ReactNode;
  multipleCampaigns: boolean;
  flowEditor: React.ReactNode; // shown instead of the description and targets in User flow mode
}) {
  const { colors } = useTheme();
  const { mode, setMode, targets: t, setTargets, locked } = props;
  const set = (patch: Partial<UserTargets>) => setTargets({ ...t, ...patch });
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div style={{ opacity: locked ? 0.6 : 1, pointerEvents: locked ? 'none' : undefined }}>
        <SectionLabel style={{ marginBottom: 12 }}>How would you like to set test parameters?</SectionLabel>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 220px), 1fr))', gap: 10 }}>
          {[
            { value: 'atlas' as Mode, title: 'Let ATLAS decide', desc: 'The Request Understanding Agent reads your description and proposes targets. You approve or edit each one.' },
            { value: 'user' as Mode, title: "I'll set the targets", desc: 'Fill the form from your description, then review and edit the targets before continuing.' },
            { value: 'flow' as Mode, title: 'User flow', desc: 'Check that a journey across several requests works end to end: log in, search, add to cart, check out.' },
          ].map(opt => (
            <button
              key={opt.value!}
              onClick={() => setMode(opt.value)}
              style={{
                all: 'unset', cursor: 'pointer', padding: '14px 18px', borderRadius: 4,
                border: `1px solid ${mode === opt.value ? colors.text : colors.border}`,
                background: mode === opt.value ? `${colors.text}0D` : colors.surface, textAlign: 'left',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
                <span style={{ fontSize: 13, color: colors.text, fontFamily: 'var(--font-display)', letterSpacing: '0.05em' }}>{opt.title}</span>
                <span style={{ fontSize: 11, color: mode === opt.value ? 'var(--atlas-ok)' : colors.textMuted }}>{mode === opt.value ? '●' : '○'}</span>
              </div>
              <span style={{ fontSize: 12, color: colors.textMuted, lineHeight: 1.5 }}>{opt.desc}</span>
            </button>
          ))}
        </div>
      </div>

      {mode === 'flow' ? props.flowEditor : <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 380px), 1fr))', gap: 24 }}>
        <div>
          <div style={{ opacity: locked ? 0.6 : 1, pointerEvents: locked ? 'none' : undefined }}>
            <label className="atlas-label">
              Describe Your Service <span style={{ fontStyle: 'italic', fontSize: 10, textTransform: 'none' }}>(optional)</span>
            </label>
            <textarea
              className="atlas-input"
              style={{ height: 130, resize: 'vertical', lineHeight: 1.6 }}
              value={props.description}
              onChange={e => props.setDescription(e.target.value)}
              placeholder="e.g. QuickPizza serves pizza recommendations. Find the highest request rate it handles with p95 under 300 ms."
            />
            {mode !== 'atlas' && <>
              <button type="button" className="btn-ghost" style={{ marginTop: 10 }} onClick={props.fillDescription} disabled={locked || props.filling || !props.description.trim()}>
                {props.filling ? 'Reading description…' : 'Fill from description'}
              </button>
              {props.previewContent}
            </>}
            {mode === 'user' && (
              <div className="atlas-card" style={{ padding: '16px 18px', marginTop: 14 }}>
                <SectionLabel style={{ fontSize: 10, marginBottom: 12 }}>Shared targets — apply to every campaign</SectionLabel>
                {props.quickPizza && (
                  <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8, marginBottom: 12 }}>
                    <span style={{ fontSize: 11, color: colors.textMuted }}>QuickPizza requests:</span>
                    {QUICKPIZZA_PRESETS.map(p => (
                      <button key={p.label} type="button" className="btn-ghost" style={{ fontSize: 11, padding: '4px 10px' }} onClick={() => set(p.patch)}>
                        {p.label}
                      </button>
                    ))}
                  </div>
                )}
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 12 }}>
                  <Field label="Objective">
                    <select className="atlas-input" value={t.objective} onChange={e => set({ objective: e.target.value as UserTargets['objective'] })}>
                      <option value="">Per campaign / not specified</option>
                      <option value="capacity_estimation">Capacity search</option>
                      <option value="performance_characterization">Characterize at a rate</option>
                    </select>
                  </Field>
                  <Field label="p95 target (ms)"><input className="atlas-input" value={t.p95} onChange={e => set({ p95: e.target.value })} /></Field>
                  <Field label="Error budget (%)"><input className="atlas-input" value={t.errPct} onChange={e => set({ errPct: e.target.value })} /></Field>
                  <Field label="Method">
                    <select className="atlas-input" value={t.method} onChange={e => set({ method: e.target.value })}>
                      <option value="">Per campaign / not specified</option>
                      {['GET', 'POST', 'PUT', 'PATCH', 'DELETE'].map(m => <option key={m}>{m}</option>)}
                    </select>
                  </Field>
                  <Field label="Path"><input className="atlas-input" value={t.path} onChange={e => set({ path: e.target.value })} /></Field>
                  {t.objective === 'performance_characterization' && !props.multipleCampaigns && (
                    <Field label="Target requests / second"><input className="atlas-input" value={t.targetRps} onChange={e => set({ targetRps: e.target.value })} placeholder="150" /></Field>
                  )}
                  <Field label="Max req/s"><input className="atlas-input" value={t.maxRps} onChange={e => set({ maxRps: e.target.value })} placeholder="default" /></Field>
                  <Field label="Total request budget (USD)"><input className="atlas-input" value={t.maxCost} onChange={e => set({ maxCost: e.target.value })} placeholder="default" /></Field>
                  <Field label="Max experiments per campaign"><input className="atlas-input" value={t.maxExperiments} onChange={e => set({ maxExperiments: e.target.value })} placeholder="default" /></Field>
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 280px), 1fr))', gap: 12, marginTop: 12 }}>
                  <Field label="Request headers (JSON, optional)">
                    <textarea className="atlas-input" style={{ height: 84, fontSize: 11, fontFamily: 'var(--font-mono)', resize: 'vertical' }} value={t.headers} onChange={e => set({ headers: e.target.value })} placeholder='{"Content-Type": "application/json"}' />
                  </Field>
                  <Field label="Request body (JSON, optional)">
                    <textarea className="atlas-input" style={{ height: 84, fontSize: 11, fontFamily: 'var(--font-mono)', resize: 'vertical' }} value={t.body} onChange={e => set({ body: e.target.value })} placeholder='{"key": "value"}' />
                  </Field>
                </div>
                {requestError(t) && <div style={{ fontSize: 11, color: 'var(--atlas-bad)', marginTop: 6 }}>{requestError(t)}</div>}
              </div>
            )}
          </div>
          <CompletenessMeter items={props.completeness} />
        </div>
        {props.understood}
      </div>}
    </div>
  );
}

function StepReview({ params, detail, specIndex }: { params: PlanParam[]; detail: CampaignDetail; specIndex: number }) {
  const { colors } = useTheme();
  const groups: { label: string; src: Source }[] = [
    { label: 'Set by you', src: 'YOU' },
    { label: 'Measured in calibration', src: 'MEASURED' },
    { label: 'Detected from the target', src: 'DETECTED' },
    { label: 'Proposed by agent', src: 'AGENT' },
    { label: 'Safe defaults', src: 'DEFAULT' },
  ];
  const assumptions = params.filter(p => p.confidence === 'low' || (p.source === 'DEFAULT' && p.id !== 'sandbox'));
  const spec = detail.specs[specIndex];
  return (
    <div style={{ maxWidth: 720 }}>
      <div className="atlas-card" style={{ padding: '22px 26px', marginBottom: 20 }}>
        <SectionLabel style={{ marginBottom: 18 }}>Plan Summary</SectionLabel>
        {groups.map(group => {
          const items = params.filter(p => p.source === group.src);
          if (!items.length) return null;
          return (
            <div key={group.src} style={{ marginBottom: 20 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
                <span style={{ fontSize: 11, color: colors.textMuted, fontFamily: 'var(--font-display)' }}>{group.label}</span>
                <SourceBadge source={group.src} />
              </div>
              {items.map(p => (
                <div key={p.id} style={{ display: 'flex', padding: '7px 0', borderBottom: `1px solid ${colors.border}` }}>
                  <span style={{ width: 220, fontSize: 12, color: colors.textMuted, flexShrink: 0 }}>{p.name}</span>
                  <span style={{ fontSize: 13, color: colors.text, fontFamily: 'var(--font-mono)', flex: 1, wordBreak: 'break-all' }}>{p.value}</span>
                </div>
              ))}
            </div>
          );
        })}
      </div>

      {assumptions.length > 0 && (
        <div className="atlas-card" style={{ padding: '16px 20px', marginBottom: 20, borderColor: 'color-mix(in srgb, var(--atlas-warn) 30%, transparent)' }}>
          <SectionLabel style={{ color: 'var(--atlas-warn)', marginBottom: 12 }}>⚠ Assumptions: defaults and low confidence</SectionLabel>
          {assumptions.map((p, i) => (
            <div key={p.id} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '7px 0', borderBottom: i < assumptions.length - 1 ? `1px solid ${colors.border}` : 'none' }}>
              <span style={{ flex: 1, fontSize: 12, color: colors.text }}>
                {p.name}: <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--atlas-warn)' }}>{p.value}</span>
              </span>
              <span style={{ fontSize: 11, color: colors.textMuted, flex: 2 }}>{p.issue ?? p.why}</span>
            </div>
          ))}
        </div>
      )}

      <div className="atlas-card" style={{ padding: '12px 20px', marginBottom: 32, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <span style={{ fontSize: 12, color: colors.textMuted }}>Budget cap {detail.specs.length > 1 ? `(this campaign · request total ${usd(detail.total_budget_usd)})` : ''}</span>
        <span style={{ fontFamily: 'var(--font-mono)', fontSize: 16, color: colors.text }}>
          {usd(spec?.constraints?.budget?.max_cost_usd)}
          <span style={{ fontSize: 11, color: colors.textMuted }}> · ≤ {spec?.constraints?.budget?.max_experiments ?? '—'} experiments</span>
        </span>
      </div>
    </div>
  );
}

// ── Main ──────────────────────────────────────────────────────────────────────

export function NewTest({ campaignId, initialTarget }: { campaignId?: string; initialTarget?: string | null }) {
  const { colors } = useTheme();
  const toast = useToast();
  const [step, setStep] = useState(0);
  const [form, setForm] = useState<TargetForm>(() => formFromQuery(initialTarget ?? null));
  const [mode, setMode] = useState<Mode>(null);
  const [description, setDescription] = useState('');
  const typing = useTyping(description); // the agent's eyes follow along while you write
  const [flowDraft, setFlowDraft] = useState<FlowDraft>(EMPTY_FLOW);
  const [flowHow, setFlowHow] = useState<'atlas' | 'manual'>('atlas');
  const [flowAssist, setFlowAssist] = useState<FlowAssist>(EMPTY_ASSIST);
  const [trial, setTrial] = useState<TrialState | null>(null);
  const [targets, setTargets] = useState<UserTargets>(EMPTY_TARGETS);
  const [preview, setPreview] = useState<{ specs: PreviewSpec[]; description: string; target: string; uploadId?: string; questions: string[] } | null>(null);
  const [rates, setRates] = useState<string[]>([]);
  const [touched, setTouched] = useState<Set<keyof UserTargets>>(new Set());
  const [fillConflicts, setFillConflicts] = useState<{ fields: (keyof UserTargets)[]; incoming: UserTargets; descriptionRates?: string[] } | null>(null);
  const latestDescription = useRef(description);
  latestDescription.current = description;
  const [edits, setEdits] = useState<Record<string, unknown>>({});
  const [specIndex, setSpecIndex] = useState(0);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<ApiError | null>(null);

  const poll = usePoll<{ detail: CampaignDetail; messages: ChatMessage[] } | null>(
    async () => {
      if (!campaignId) return null;
      const [detail, messages] = await Promise.all([campaignsApi.get(campaignId), clarificationApi.messages(campaignId)]);
      return { detail, messages };
    },
    campaignId ? 1500 : null,
    [campaignId],
  );
  const detail = poll.data?.detail;
  const events = useEvents(campaignId, !!detail && detail.status === 'ACTIVE' && isPreApproval(detail.phase));
  const phase = detail?.phase;
  const ended = !!detail && detail.status !== 'ACTIVE';

  // Resume: put the stepper where the campaign is; leave once it is past approval.
  const lastPhase = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (!detail) return;
    if (detail.status === 'ACTIVE' && !isPreApproval(detail.phase)) {
      navigate(paths.live(detail.id), true);
      return;
    }
    if (lastPhase.current === undefined) {
      setStep(s => (detail.phase === 'AWAITING_APPROVAL' ? Math.max(s, 2) : Math.max(s, 1)));
      const resolved = specOf(detail);
      if (resolved) setForm(f => (f.image || f.url ? f : formFromQuery(resolved.target.image ?? resolved.target.url ?? null)));
      if (!description) setDescription(poll.data?.messages.find(m => m.role === 'user')?.content.replace('(structured spec only)', '') ?? '');
      if (!mode) setMode(resolved?.objective?.type === 'flow_verification' ? 'flow' : 'atlas');
    } else if (lastPhase.current !== 'AWAITING_APPROVAL' && detail.phase === 'AWAITING_APPROVAL') {
      setStep(s => Math.max(s, 2));
      toast('Plan ready: the request was validated', 'var(--atlas-ok)');
    }
    lastPhase.current = detail.phase;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detail?.phase, detail?.status]);

  // Reset local state when starting a fresh test.
  useEffect(() => {
    if (campaignId) return;
    lastPhase.current = undefined;
    setStep(0);
    setEdits({});
    setSpecIndex(0);
    setMode(null);
    setDescription('');
    setTargets(EMPTY_TARGETS);
    setFlowDraft(EMPTY_FLOW);
    setFlowHow('atlas');
    setFlowAssist(EMPTY_ASSIST);
    setTrial(null);
    setPreview(null);
    setRates([]);
    setTouched(new Set());
    setFillConflicts(null);
    setActionError(null);
    setForm(formFromQuery(initialTarget ?? null));
  }, [campaignId, initialTarget]);

  const target = targetFromForm(form);
  const userSpec = useMemo(() => userSpecFrom(poll.data?.messages), [poll.data?.messages]);
  const spec: CampaignSpec | undefined = detail?.specs?.[specIndex] ?? specOf(detail);
  const params = useMemo(
    () => (spec && detail ? buildPlanParams({ spec, index: specIndex, fieldSources: detail.field_sources, userSpec, validation: detail.validation, service: undefined, edits }) : []),
    [spec, detail, specIndex, userSpec, edits],
  );
  const sectionSources = useMemo(() => {
    const src = (id: string) => params.find(p => p.id === id)?.source ?? 'AGENT';
    return { target: src('target'), slo: src('p95'), workload: src('endpoint'), constraints: src('max-rps') } as Record<string, Source>;
  }, [params]);

  const completeness = useMemo(() => {
    if (params.length) {
      const pick = (id: string, label: string) => {
        const p = params.find(x => x.id === id);
        return { label, known: !!p && p.value !== '—', src: p ? p.source.toLowerCase() : 'agent will decide' };
      };
      return [pick('target', 'Target'), pick('objective', 'Objective'), pick('p95', 'p95 latency target'), pick('error-budget', 'Error budget'), pick('endpoint', 'Endpoint'), pick('max-rps', 'Load limits'), pick('max-cost', 'Budget')];
    }
    const user = mode === 'user';
    return [
      { label: 'Target', known: !!target, src: target ? 'you' : 'step 1' },
      { label: 'Objective', known: user, src: user ? 'you' : 'agent will infer' },
      { label: 'p95 latency target', known: user && !!targets.p95, src: user && targets.p95 ? 'you' : 'agent or default' },
      { label: 'Error budget', known: user && !!targets.errPct, src: user && targets.errPct ? 'you' : 'default' },
      { label: 'Endpoint', known: user && !!targets.path, src: user ? 'you' : 'agent will infer' },
      { label: 'Load limits', known: user && !!targets.maxRps, src: user && targets.maxRps ? 'you' : 'default' },
      { label: 'Budget', known: user && !!targets.maxCost, src: user && targets.maxCost ? 'you' : 'default' },
    ];
  }, [params, mode, target, targets]);

  const previewStale = !!preview && (description !== preview.description || JSON.stringify(target) !== preview.target || (form.tab === 'upload' ? form.uploadId : undefined) !== preview.uploadId);
  const editTargets = (value: UserTargets) => {
    setTouched(previous => new Set([...previous, ...Object.keys(value).filter(k => value[k as keyof UserTargets] !== targets[k as keyof UserTargets]) as (keyof UserTargets)[]]));
    setTargets(value);
  };
  const fillDescription = async () => {
    if (!target || !description.trim()) return;
    setBusy(true);
    setActionError(null);
    const text = description;
    try {
      const reply = await campaignsApi.preview(text, target, form.tab === 'upload' ? form.uploadId : undefined);
      if (latestDescription.current !== text) return;
      if (reply.status === 'UNSUPPORTED') throw new ApiError(422, 'UNSUPPORTED', reply.reason || 'Please clarify your description.');
      const specs: PreviewSpec[] = reply.status === 'RESOLVED' ? reply.specs : reply.draft?.specs ?? [];
      if (!specs.length) specs.push({});
      const incoming = descriptionTargets(specs, reply.total_budget_usd ?? reply.draft?.total_budget_usd);
      const { merged, conflicts } = mergeDescription(targets, incoming, touched);
      setTargets(merged);
      const sources = reply.status === 'RESOLVED' ? reply.field_sources : reply.draft?.field_sources ?? {};
      const explicitConflicts = conflicts.filter(k => k === 'maxCost'
        ? sources.total_budget_usd !== 'default' && incoming.maxCost !== ''
        : specs.some((_, i) => sources[`specs[${i}].${FIELD_PATHS[k]}`] && sources[`specs[${i}].${FIELD_PATHS[k]}`] !== 'default'));
      const descriptionRates = specs.map(s => String(s.workload?.target_rps ?? ''));
      const manualSharedRate = specs.length > 1 && touched.has('targetRps') && targets.targetRps.trim() !== '';
      if (manualSharedRate && descriptionRates.some(r => r !== targets.targetRps)) explicitConflicts.push('targetRps');
      setFillConflicts(explicitConflicts.length ? { fields: explicitConflicts, incoming, descriptionRates } : null);
      setRates(manualSharedRate ? specs.map(() => targets.targetRps) : descriptionRates);
      setPreview({ specs, description: text, target: JSON.stringify(target), uploadId: form.tab === 'upload' ? form.uploadId : undefined, questions: reply.clarification_questions });
      setMode('user');
    } catch (e) { setActionError(e as ApiError); }
    finally { setBusy(false); }
  };

  const submit = async () => {
    // A form filled from the description counts only in "I'll set the targets". "Let ATLAS decide" sends
    // the description as written, even if the form was filled before switching modes.
    const reviewed = mode === 'user' ? preview : null;
    if (!target || (reviewed && (previewStale || fillConflicts))) return;
    setBusy(true);
    setActionError(null);
    try {
      if (mode === 'flow') {
        // A user flow goes straight to validation: no description to read, and the flow never reaches a model.
        const created = await campaignsApi.create({
          intent: '',
          spec: { target, specs: [flowCampaignSpec(flowDraft)] },
          ...(form.targetId ? { target_id: form.targetId } : {}),
          ...(form.tab === 'upload' ? { upload_id: form.uploadId } : {}),
        });
        navigate(paths.draft(created.id), true);
        return;
      }
      const partial = mode === 'user' ? partialFromTargets(targets) : null;
      const created = await campaignsApi.create({
        intent: reviewed ? '' : description.trim() || defaultIntent(target, targets, mode),
        spec: reviewed ? reviewedRequest(reviewed.specs, targets, rates, target) : { target, ...(partial ? { shared_settings: partial, ...(targets.maxCost.trim() ? { total_budget_usd: Number(targets.maxCost.replace(/,/g, '')) } : {}) } : {}) },
        ...(form.targetId ? { target_id: form.targetId } : {}),
        ...(form.tab === 'upload' ? { upload_id: form.uploadId } : {}),
      });
      navigate(paths.draft(created.id), true);
    } catch (e) {
      setActionError(e as ApiError);
    } finally {
      setBusy(false);
    }
  };

  /** Try it once: a 1 × 1 flow campaign, approved by the FlowTrial panel (the click is the approval). */
  const createTrial = async () => {
    if (!target) throw new ApiError(422, 'NO_TARGET', 'Choose a source first.');
    const created = await campaignsApi.create({
      intent: '',
      title: `Trial · ${flowDraft.name.trim() || 'User flow'}`,
      spec: { target, specs: [trialSpec(flowDraft)] },
      ...(form.targetId ? { target_id: form.targetId } : {}),
      ...(form.tab === 'upload' ? { upload_id: form.uploadId } : {}),
    });
    return created.id;
  };
  const repairFlow = async (failure: import('../api/types').FlowFailure) => {
    const next = await requestDraft(flowAssist, flowDraft, failure);
    setFlowDraft(next.flow);
    setFlowAssist(next.assist);
  };

  const answer = async (text: string) => {
    if (!campaignId) return;
    setBusy(true);
    try {
      await clarificationApi.answer(campaignId, text);
      await poll.refresh();
    } catch (e) {
      setActionError(e as ApiError);
    } finally {
      setBusy(false);
    }
  };

  const discard = async () => {
    if (campaignId && detail?.status === 'ACTIVE') {
      try {
        if (detail.phase === 'AWAITING_APPROVAL') await campaignsApi.decline(campaignId, 'discarded in New Test');
        else await campaignsApi.stop(campaignId, 'discarded in New Test');
      } catch {
        /* already ended */
      }
    }
    navigate(paths.newTest(), true);
  };

  /** Edits after validation: decline this spec and resubmit the request with the edited spec. */
  const revalidate = async () => {
    if (!detail || !spec) return;
    setBusy(true);
    setActionError(null);
    try {
      // Submit the reviewed plan with explicit edits. Re-parsing the original prose would
      // reintroduce conflicts that the user has already resolved.
      const patch = editsPatch(spec, params, edits);
      const specs = detail.specs.map((value, i) => {
        const { target: _target, ...campaign } = value;
        return i === specIndex ? deepMerge(campaign, patch) : campaign;
      });
      if (detail.phase === 'AWAITING_APPROVAL') await campaignsApi.decline(detail.id, 'edited before approval');
      const created = await campaignsApi.create({
        intent: '',
        ...(detail.upload_id ? { upload_id: detail.upload_id } : {}),
        spec: { target: userSpec?.target ?? spec.target, specs,
          ...(detail.total_budget_usd != null ? { total_budget_usd: detail.total_budget_usd } : {}),
        },
      });
      setEdits({});
      lastPhase.current = undefined;
      toast('Edits sent: re-running understanding and validation', 'var(--atlas-text-muted)');
      navigate(paths.draft(created.id), true);
    } catch (e) {
      setActionError(e as ApiError);
    } finally {
      setBusy(false);
    }
  };

  const launch = async () => {
    if (!detail?.spec_version) return;
    setBusy(true);
    setActionError(null);
    try {
      const approved = await campaignsApi.approve(detail.id, detail.spec_version);
      const extra = approved.related_campaign_ids.length;
      toast(extra ? `Approved: ${extra + 1} linked campaigns started` : 'Approved: provisioning the sandbox', 'var(--atlas-ok)');
      navigate(extra ? paths.group(detail.id) : paths.live(detail.id));
    } catch (e) {
      setActionError(e as ApiError);
    } finally {
      setBusy(false);
    }
  };

  // Agent panel
  const rejected = ended && (detail?.stop_reason === 'REQUEST_REJECTED' || detail?.status === 'FAILED' || detail?.status === 'CANCELLED');
  const systemNote = poll.data?.messages.filter(m => m.role === 'system').pop()?.content;
  let agentState: AgentState = 'idle';
  let agentLabel: string | undefined = campaignId ? undefined : busy ? 'Reading your description' : preview ? 'Targets filled — review and edit' : typing ? 'Reading along…' : 'Waiting for your request';
  if (!detail && (busy || typing)) agentState = 'reading';
  else if (!detail && preview) agentState = 'ready';
  let question: AgentQuestion | undefined;
  if (detail) {
    if (rejected) {
      agentState = 'error';
      agentLabel = detail.stop_reason === 'REQUEST_REJECTED' ? 'Request not accepted' : `Campaign ${detail.status.toLowerCase()}`;
    } else if (phase === 'UNDERSTANDING') agentState = 'reading';
    else if (phase === 'VALIDATING') {
      agentState = 'calibrating';
      agentLabel = 'Validating the request';
    } else if (phase === 'NEEDS_INPUT') {
      agentState = 'needs-input';
      question = {
        text: detail.pending_questions.join('\n') || 'The agent needs more information.',
        freeText: true,
        busy,
        chips: detail.pending_questions.some(q => /image|endpoint|target/i.test(q)) ? ['ghcr.io/grafana/quickpizza-local:latest on port 3333'] : undefined,
        onAnswer: answer,
      };
    } else if (phase === 'AWAITING_APPROVAL') {
      agentState = 'ready';
      agentLabel = 'Plan ready: review and approve';
    }
  }
  const decisions = eventsToDecisions(events, detail?.created_at);

  // Navigation
  const working = phase === 'UNDERSTANDING' || phase === 'VALIDATING';
  const sourceOk = !!target && (form.tab === 'image' || form.tab === 'upload' || form.tab === 'git' || form.tab === 'endpoint');
  const hasEdits = Object.keys(edits).length > 0;
  let next: { label: string; onClick: () => void; disabled?: boolean } | null = null;
  if (step === 0) next = { label: 'Continue →', onClick: () => setStep(1), disabled: !sourceOk };
  else if (step === 1) {
    if (!campaignId && mode === 'flow') {
      // In "Let ATLAS draft it", nothing to validate until there is a draft the user has seen.
      const undrafted = flowHow === 'atlas' && flowDraft === EMPTY_FLOW;
      next = { label: busy ? 'Working…' : 'Validate flow →', onClick: submit, disabled: busy || !sourceOk || undrafted || Object.keys(flowProblems(flowDraft)).length > 0 };
    }
    else if (!campaignId) {
      // "Let ATLAS decide" sends the description to the agent as written. Filling the form from it (which switches
      // to "I'll set the targets") applies only in that mode or before a mode is chosen.
      const userMode = mode === 'user';
      const needsFill = mode !== 'atlas' && !!description.trim() && (!preview || previewStale);
      const invalidRates = userMode && preview && preview.specs.some((s, i) =>
        (targets.objective || s.objective?.type) === 'performance_characterization' &&
        (!Number.isInteger(Number(preview.specs.length === 1 ? targets.targetRps : rates[i])) || Number(preview.specs.length === 1 ? targets.targetRps : rates[i]) <= 0));
      next = { label: busy ? 'Working…' : needsFill ? 'Fill from description →' : userMode && preview ? 'Validate reviewed targets →' : 'Ask ATLAS →',
        onClick: needsFill ? fillDescription : submit,
        disabled: busy || !sourceOk || (!needsFill && (!mode || (userMode && (previewStale || !!fillConflicts || !!invalidRates || !!requestError(targets))))) };
    }
    else if (rejected) next = { label: 'Start Over', onClick: discard };
    else if (phase === 'AWAITING_APPROVAL') next = { label: 'Continue →', onClick: () => setStep(2) };
    else next = { label: working ? 'Working…' : 'Answer the agent →', onClick: () => {}, disabled: true };
  } else if (step === 2) next = { label: 'Review →', onClick: () => setStep(3), disabled: hasEdits || phase !== 'AWAITING_APPROVAL' };

  return (
    <div className="with-panel">
      <div style={{ flex: 1, padding: 'var(--page-y) var(--page-x)', minWidth: 0 }}>
        <div style={{ marginBottom: 32, display: 'flex', alignItems: 'flex-end', gap: 16 }}>
          <div>
            <h1 style={{ fontFamily: 'var(--font-display)', fontSize: 26, fontWeight: 600, letterSpacing: '0.02em', color: colors.text, margin: 0 }}>New Test</h1>
            <p style={{ fontSize: 13, color: colors.textMuted, marginTop: 6, marginBottom: 0 }}>
              {campaignId ? <>Request <span style={{ fontFamily: 'var(--font-mono)' }}>{campaignId.slice(0, 8)}</span> · {detail ? detail.phase : 'loading…'}</> : 'Configure a performance test for your service'}
            </p>
          </div>
          {campaignId && (
            <button className="btn-ghost" style={{ marginLeft: 'auto', fontSize: 11, padding: '6px 14px' }} onClick={discard}>
              Discard &amp; start over
            </button>
          )}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', marginBottom: 36, flexWrap: 'wrap', rowGap: 12 }}>
          {STEPS.map((s, i) => {
            const reachable = i <= step || (i === 2 && phase === 'AWAITING_APPROVAL') || (i === 1 && !!campaignId);
            return (
              <div key={s} style={{ display: 'flex', alignItems: 'center' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, cursor: reachable ? 'pointer' : 'default' }} onClick={() => reachable && setStep(i)}>
                  <div
                    style={{
                      width: 28, height: 28, borderRadius: '50%',
                      border: `1px solid ${i < step ? 'var(--atlas-ok)' : i === step ? colors.text : colors.borderStrong}`,
                      background: i < step ? 'var(--atlas-ok)18' : 'transparent', display: 'flex', alignItems: 'center', justifyContent: 'center',
                      fontSize: 12, color: i < step ? 'var(--atlas-ok)' : i === step ? colors.text : colors.textMuted, fontFamily: 'var(--font-mono)',
                    }}
                  >
                    {i < step ? '✓' : i + 1}
                  </div>
                  <span style={{ fontSize: 12, letterSpacing: '0.02em', fontFamily: 'var(--font-display)', color: i === step ? colors.text : colors.textMuted }}>{s}</span>
                </div>
                {i < STEPS.length - 1 && <div style={{ width: 40, height: 1, background: colors.border, margin: '0 14px' }} />}
              </div>
            );
          })}
        </div>

        <ErrorNote error={actionError} />
        <ErrorNote error={poll.error && !poll.data ? poll.error : undefined} prefix="Campaign" />

        <div style={{ marginBottom: 36 }}>
          {step === 0 && <StepSource form={form} setForm={setForm} locked={!!campaignId} />}
          {step === 1 && (
            <>
              {rejected && (
                <div className="atlas-card" style={{ padding: '14px 18px', marginBottom: 20, borderColor: 'color-mix(in srgb, var(--atlas-bad) 35%, transparent)', fontSize: 13, color: 'var(--atlas-bad)', lineHeight: 1.6 }}>
                  {systemNote ?? detail?.last_error ?? 'The request ended before approval.'}
                </div>
              )}
              <StepDescribe
                mode={mode}
                setMode={setMode}
                description={description}
                setDescription={setDescription}
                targets={targets}
                setTargets={editTargets}
                locked={!!campaignId || busy}
                fillDescription={fillDescription}
                filling={busy}
                multipleCampaigns={(preview?.specs.length ?? 0) > 1}
                flowEditor={campaignId && spec?.flow
                  ? <FlowPlan flow={spec.flow} />
                  : <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                    <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }} role="radiogroup" aria-label="How to write the flow">
                      {([['atlas', 'Let ATLAS draft it'], ['manual', "I'll write the steps"]] as const).map(([value, label]) => (
                        <button key={value} type="button" role="radio" aria-checked={flowHow === value} className={`tab-btn ${flowHow === value ? 'active' : ''}`}
                          disabled={!!campaignId || busy} onClick={() => setFlowHow(value)}>{label}</button>
                      ))}
                    </div>
                    {flowHow === 'atlas' && <FlowDrafter assist={flowAssist} setAssist={setFlowAssist} flow={flowDraft} setFlow={setFlowDraft} locked={!!campaignId || busy} />}
                    {(flowHow === 'manual' || flowDraft !== EMPTY_FLOW) && <>
                      <FlowEditor flow={flowDraft} setFlow={setFlowDraft} locked={!!campaignId || busy} quickPizza={!!target?.image?.includes('quickpizza') || !!target?.url?.includes('quickpizza')} />
                      <FlowTrial flow={flowDraft} trial={trial} setTrial={setTrial} createTrial={createTrial} locked={!!campaignId || busy}
                        canRepair={!!flowAssist.docText && !!flowAssist.description.trim()} onRepair={repairFlow} />
                    </>}
                  </div>}
                previewContent={preview && <div className="atlas-card" style={{ marginTop: 12, padding: 16 }}>
                  <strong>{previewStale ? 'Description changed — fill the form again before continuing.' : 'Form populated — review and edit below.'}</strong>
                  <p style={{ fontSize: 12 }}>Common values apply to every campaign. Blank shared fields retain each campaign’s own value. Unspecified settings use platform defaults. Filling again refreshes the campaign list.</p>
                  {preview.questions.length > 0 && <div role="status">{preview.questions.map((q, i) => <p key={i}>{q}</p>)}</div>}
                  {fillConflicts && <div role="alert" style={{ border: '1px solid var(--atlas-warn)', padding: 12, marginBottom: 12 }}>
                    <p>Your manual edits differ from the description for: {fillConflicts.fields.join(', ')}. Your edits have been kept until you choose.</p>
                    <button type="button" className="btn-ghost" onClick={() => setFillConflicts(null)}>Keep my edits</button>{' '}
                    <button type="button" className="btn-ghost" onClick={() => {
                      const incoming = fillConflicts.incoming;
                      if (fillConflicts.fields.includes('targetRps') && fillConflicts.descriptionRates) setRates(fillConflicts.descriptionRates);
                      setTargets(t => ({ ...t, ...Object.fromEntries(fillConflicts.fields.map(k => [k, incoming[k]])) }));
                      setTouched(t => new Set([...t].filter(k => !fillConflicts.fields.includes(k))));
                      setFillConflicts(null);
                    }}>Use description for these fields</button>
                  </div>}
                  {preview.specs.length > 1 && <div>
                    <SectionLabel>Campaigns ({preview.specs.length})</SectionLabel>
                    {preview.specs.map((s, i) => <div key={i} style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center', marginTop: 8 }}>
                      <span>Campaign {i + 1} · {targets.method || s.workload?.method || 'GET'} {targets.path || s.workload?.path || 'endpoint needed'}</span>
                      {(targets.objective || s.objective?.type) === 'performance_characterization'
                        ? <label style={{ marginLeft: 'auto' }}>Requests / second <input className="atlas-input" aria-label={`Campaign ${i + 1} requests per second`} style={{ width: 130, marginLeft: 10 }} value={rates[i] ?? ''} onChange={e => setRates(r => r.map((v, j) => j === i ? e.target.value : v))} /></label>
                        : <span>{s.objective?.type || 'Objective needed'}</span>}
                    </div>)}
                  </div>}
                </div>}

                quickPizza={!!target?.image?.includes('quickpizza')}
                completeness={completeness}
                understood={preview && !campaignId ? <div className="atlas-card" style={{ padding: 18, alignSelf: 'start' }}>
                  <SectionLabel>What ATLAS understood</SectionLabel>
                  <p>{preview.specs.length} campaign{preview.specs.length === 1 ? '' : 's'} extracted. Review the populated fields and rates, then validate your targets.</p>
                  <p style={{ fontSize: 12 }}>No campaigns or containers have been created by this preview.</p>
                </div> : <UnderstoodCard spec={phase === 'AWAITING_APPROVAL' || ended ? spec : undefined} sources={sectionSources} pending={working} missing={phase === 'NEEDS_INPUT' ? ['see the agent panel'] : undefined} />}
              />
            </>
          )}
          {step === 2 && detail && (
            <div>
              <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginBottom: 20, flexWrap: 'wrap' }}>
                <SectionLabel>{spec?.flow ? 'Your user flow, checked by the Request Validator' : mode === 'user' ? 'Your plan, with agent-filled values marked' : 'Agent-proposed plan: review and edit any value'}</SectionLabel>
                <div style={{ marginLeft: 'auto', display: 'flex', gap: 8 }}>
                  {!spec?.flow && <button className="btn-ghost" style={{ fontSize: 11, padding: '5px 14px' }} disabled={!hasEdits} onClick={() => setEdits({})}>Reset to agent values</button>}
                  <button className="btn-ghost" style={{ fontSize: 11, padding: '5px 14px' }} disabled={hasEdits || phase !== 'AWAITING_APPROVAL'} onClick={() => setStep(3)}>Accept all</button>
                </div>
              </div>
              {detail.specs.length > 1 && (
                <div style={{ display: 'flex', gap: 8, marginBottom: 16, alignItems: 'center', flexWrap: 'wrap' }}>
                  <span style={{ fontSize: 12, color: colors.textMuted }}>This request resolved into {detail.specs.length} campaigns:</span>
                  {detail.specs.map((s, i) => (
                    <button key={i} className={`tab-btn ${i === specIndex ? 'active' : ''}`} onClick={() => { setSpecIndex(i); setEdits({}); }}>
                      {i + 1}. {s.objective.type === 'capacity_estimation' ? 'Capacity' : `${s.workload.target_rps?.toLocaleString() ?? '—'} req/s`}
                    </button>
                  ))}
                </div>
              )}
              <ValidationCard validation={detail.validation} />
              {spec?.flow && <FlowPlan flow={spec.flow} />}
              {!spec?.flow && mode !== 'user' && <CalibrationPreview />}
              {!spec?.flow && <PlanTable params={params} editable={phase === 'AWAITING_APPROVAL'} onEdit={(id, value) => setEdits(e => ({ ...e, [id]: value }))} />}
              {hasEdits && (
                <div className="atlas-card" style={{ marginTop: 14, padding: '12px 16px', display: 'flex', alignItems: 'center', gap: 12, borderColor: colors.borderStrong }}>
                  <span style={{ fontSize: 12, color: colors.textMuted, flex: 1 }}>
                    {Object.keys(edits).length} edit{Object.keys(edits).length === 1 ? '' : 's'}. Edited values go back through understanding and validation as a new request.
                  </span>
                  <button className="btn-primary" style={{ fontSize: 11, padding: '7px 16px' }} disabled={busy} onClick={revalidate}>
                    {busy ? 'Sending…' : 'Re-validate with my edits'}
                  </button>
                </div>
              )}
              {spec && !spec.flow && (
                <div style={{ marginTop: 20 }}>
                  <SectionLabel style={{ marginBottom: 12, display: 'flex', gap: 8, alignItems: 'center' }}>
                    Endpoints <MockTag label="one per campaign" title="Traffic mixes across several endpoints are not in the contract yet" />
                  </SectionLabel>
                  <div className="atlas-card" style={{ overflow: 'hidden' }}>
                    <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                      <tbody>
                        <tr>
                          <td style={{ padding: '10px 16px', width: 90 }}><MethodBadge method={spec.workload.method} /></td>
                          <td style={{ padding: '10px 16px', fontFamily: 'var(--font-mono)', fontSize: 13, color: colors.text }}>{spec.workload.path}</td>
                          <td style={{ padding: '10px 16px', fontFamily: 'var(--font-mono)', fontSize: 12, color: colors.textMuted }}>100%</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          )}
          {step === 3 && detail && (
            <>
              {spec?.flow ? <div style={{ maxWidth: 760, marginBottom: 24 }}><FlowPlan flow={spec.flow} /></div> : <StepReview params={params} detail={detail} specIndex={specIndex} />}
              <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 18 }}>
                <Atlas status={busy ? 'running' : 'healthy'} size="lg" pulse={busy} />
                <button
                  className="btn-primary"
                  style={{ padding: '14px 64px', fontSize: 15, letterSpacing: '0.2em' }}
                  disabled={busy || phase !== 'AWAITING_APPROVAL' || detail.validation?.status !== 'ACCEPTED'}
                  onClick={launch}
                >
                  {busy ? 'Approving…' : 'Run Test with This Plan'}
                </button>
                <p style={{ fontSize: 12, color: colors.textMuted, textAlign: 'center', margin: 0 }}>
                  Approves spec v{detail.spec_version}
                  {detail.specs.length > 1 ? ` (${detail.specs.length} linked campaigns)` : ''}: {spec?.flow ? 'ATLAS prepares the service and runs the journeys once.' : 'ATLAS provisions an isolated sandbox each round and starts the load-test loop.'}
                </p>
              </div>
            </>
          )}
        </div>

        {next && step < 3 && (
          <div style={{ display: 'flex', gap: 12, borderTop: `1px solid ${colors.border}`, paddingTop: 24 }}>
            {step > 0 && <button className="btn-ghost" onClick={() => setStep(s => s - 1)}>Back</button>}
            <button className="btn-primary" style={{ marginLeft: 'auto' }} onClick={next.onClick} disabled={next.disabled}>
              {next.label}
            </button>
          </div>
        )}
        {step === 3 && (
          <div style={{ display: 'flex', gap: 12, borderTop: `1px solid ${colors.border}`, paddingTop: 24, marginTop: 24 }}>
            <button className="btn-ghost" onClick={() => setStep(2)}>Back</button>
          </div>
        )}
      </div>

      {step < 3 && <AgentPanel state={agentState} label={agentLabel} detail={rejected ? systemNote : undefined} decisions={decisions} question={question} />}
    </div>
  );
}

/** True for a moment after each change to `value` (not on the first render). */
function useTyping(value: string, ms = 1200) {
  const [typing, setTyping] = useState(false);
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    setTyping(true);
    const id = setTimeout(() => setTyping(false), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return typing;
}
