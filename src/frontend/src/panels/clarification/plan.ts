// Owner: Jiaqing (Remi). Turns a resolved CampaignSpec + field_sources into the design's plan rows (value, source,
// confidence, "why"), and turns edits back into a spec patch.
import type { CampaignSpec, ServiceResources, Validation } from '../../api/types';
import type { Confidence, Source } from '../../components/ui';

export type ParamKind = 'number' | 'percent' | 'endpoint' | 'readonly';

export interface PlanParam {
  id: string;
  path: string; // inside one CampaignSpec, e.g. "slo.p95_latency_ms"
  name: string;
  value: string;
  raw: unknown;
  kind: ParamKind;
  unit?: string;
  source: Source;
  confidence: Confidence;
  why: string;
  issue?: string;
  edited?: boolean;
}

interface FieldDef {
  id: string;
  path: string;
  name: string;
  kind: ParamKind;
  unit?: string;
  show?: (spec: CampaignSpec) => boolean;
  format?: (value: unknown, spec: CampaignSpec) => string;
}

const FIELDS: FieldDef[] = [
  { id: 'target', path: 'target', name: 'Target', kind: 'readonly', format: (_, s) => s.target?.image || s.target?.url || (s.target?.upload ? 'Uploaded Docker image' : '—') },
  {
    id: 'objective', path: 'objective.type', name: 'Objective', kind: 'readonly',
    format: v => (v === 'capacity_estimation' ? 'Capacity search' : v === 'performance_characterization' ? 'Characterize at a rate' : String(v ?? '—')),
  },
  { id: 'p95', path: 'slo.p95_latency_ms', name: 'p95 Latency Target', kind: 'number', unit: 'ms' },
  { id: 'error-budget', path: 'slo.max_error_rate', name: 'Error Budget', kind: 'percent' },
  { id: 'endpoint', path: 'workload', name: 'Endpoint', kind: 'endpoint', format: (_, s) => (s.workload ? `${s.workload.method} ${s.workload.path}` : '—') },
  {
    id: 'target-rps', path: 'workload.target_rps', name: 'Target Requests / s', kind: 'number', unit: 'req/s',
    show: s => s.objective?.type === 'performance_characterization' || s.workload?.target_rps != null,
  },
  { id: 'max-rps', path: 'constraints.execution.max_rps', name: 'Max Requests / s', kind: 'number', unit: 'req/s' },
  { id: 'max-concurrency', path: 'constraints.execution.max_concurrency', name: 'Max Concurrency', kind: 'number', unit: 'VUs' },
  { id: 'max-duration', path: 'constraints.execution.max_experiment_duration_sec', name: 'Max Experiment Duration', kind: 'number', unit: 's' },
  { id: 'max-experiments', path: 'constraints.budget.max_experiments', name: 'Max Experiments', kind: 'number' },
  { id: 'max-runtime', path: 'constraints.budget.max_total_runtime_sec', name: 'Max Total Runtime', kind: 'number', unit: 's' },
  { id: 'max-cost', path: 'constraints.budget.max_cost_usd', name: 'Budget', kind: 'number', unit: 'USD' },
];

function record(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' ? value as Record<string, unknown> : {};
}

export function dig(obj: unknown, path: string): unknown {
  return path.split('.').reduce<unknown>((acc, key) => record(acc)[key], obj);
}

export function setPath(obj: Record<string, unknown>, path: string, value: unknown): Record<string, unknown> {
  const keys = path.split('.');
  const out = { ...obj };
  let cur: Record<string, unknown> = out;
  keys.forEach((key, i) => {
    if (i === keys.length - 1) cur[key] = value;
    else {
      const child = { ...record(cur[key]) };
      cur[key] = child;
      cur = child;
    }
  });
  return out;
}

export function deepMerge<T extends object>(base: T, patch: Record<string, unknown>): T {
  const out: Record<string, unknown> = { ...record(base) };
  for (const [k, v] of Object.entries(patch)) {
    out[k] = v && typeof v === 'object' && !Array.isArray(v) && out[k] && typeof out[k] === 'object' ? deepMerge(record(out[k]), record(v)) : v;
  }
  return out as T;
}

function fmtValue(def: FieldDef, value: unknown, spec: CampaignSpec): string {
  if (def.format) return def.format(value, spec);
  if (value === null || value === undefined) return '—';
  if (def.kind === 'percent') return `${+(Number(value) * 100).toFixed(3)}%`;
  if (def.id === 'max-cost') return `$${Number(value).toFixed(2)}`;
  if (def.id === 'max-runtime') return `${Math.round(Number(value) / 60)} min`;
  return `${Number(value).toLocaleString()}${def.unit ? ` ${def.unit === 'req/s' ? 'req/s' : def.unit}` : ''}`;
}

/** Source of a spec path from field_sources ("user" | "default"), then from what the user typed, else the agent. */
function sourceOf(path: string, index: number, fieldSources: Record<string, string>, userSpec: Record<string, unknown> | null): Source {
  const prefixes = path === 'target' ? ['target.'] : [`specs[${index}].${path}`];
  const hits = Object.entries(fieldSources).filter(([key]) => prefixes.some(p => key === p || key.startsWith(p.endsWith('.') ? p : `${p}.`)));
  const typed = path === 'target' ? userSpec?.target : dig(userSpec, `specs.${index}.${path}`);
  if (hits.some(([, v]) => v === 'user') || (typed !== undefined && typed !== null && typed !== '')) return 'YOU';
  if (hits.some(([, v]) => v === 'default')) return 'DEFAULT';
  return 'AGENT';
}

const WHY: Record<Source, string> = {
  YOU: 'You set this value.',
  DEFAULT: "You didn't give this, so the platform default was applied. Edit it if your service needs something else.",
  AGENT: 'The Request Understanding Agent filled this in from your description.',
  DETECTED: 'Detected from the target.',
  MEASURED: 'Measured by a calibration run.',
};

export function buildPlanParams(args: {
  spec: CampaignSpec;
  index?: number;
  fieldSources: Record<string, string>;
  userSpec: Record<string, unknown> | null;
  validation?: Validation | null;
  service?: ServiceResources;
  edits?: Record<string, unknown>;
}): PlanParam[] {
  const { spec, index = 0, fieldSources, userSpec, validation, service, edits = {} } = args;
  const rows: PlanParam[] = [];
  for (const def of FIELDS) {
    if (def.show && !def.show(spec)) continue;
    const edited = def.id in edits;
    const raw = edited ? edits[def.id] : dig(spec, def.path);
    const source = edited ? 'YOU' : sourceOf(def.path, index, fieldSources, userSpec);
    // An issue on "specs[0].slo" flags every SLO row; one on "specs[0].slo.p95_latency_ms" flags just that row.
    const full = def.path === 'target' ? 'target' : `specs[${index}].${def.path}`;
    const issue = validation?.issues?.find(i => !!i.field && (full.startsWith(i.field) || i.field.startsWith(full)))?.message;
    rows.push({
      id: def.id,
      path: def.path,
      name: def.name,
      raw,
      value: fmtValue(def, raw, spec),
      kind: def.kind,
      unit: def.unit,
      source,
      confidence: issue ? 'low' : source === 'YOU' ? 'high' : 'medium',
      why: edited ? 'You edited this value. Re-validate to apply it.' : WHY[source],
      issue,
      edited,
    });
  }
  rows.push({
    id: 'sandbox', path: '(service)', name: 'Sandbox Resources', kind: 'readonly', raw: service,
    value: `${service?.cpu ?? 0.5} vCPU · ${service?.memory_mb ?? 256} MB · 1×`,
    source: 'DEFAULT', confidence: 'high',
    why: 'Platform default for the service under test (ATLAS_SERVICE_CPU / ATLAS_SERVICE_MEMORY_MB). The planner may propose a change between rounds.',
  });
  return rows;
}

/** Parse an edited cell; returns undefined when the text is not valid for the field. */
export function parseEdit(param: PlanParam, text: string): unknown {
  const t = text.trim();
  if (param.kind === 'endpoint') {
    const m = t.match(/^(GET|POST|PUT|PATCH|DELETE|HEAD)\s+(\/\S*)$/i);
    return m ? { method: m[1].toUpperCase(), path: m[2] } : undefined;
  }
  const n = Number(t.replace(/[^0-9.]/g, ''));
  if (!t || Number.isNaN(n)) return undefined;
  if (param.kind === 'percent') return n / 100;
  if (param.id === 'max-runtime' && /min/i.test(t)) return Math.round(n * 60);
  return n;
}

export function editText(param: PlanParam): string {
  if (param.raw === null || param.raw === undefined) return '';
  if (param.kind === 'endpoint') return param.value;
  if (param.kind === 'percent') return String(+(Number(param.raw) * 100).toFixed(3));
  return String(param.raw);
}

/** The edits as a partial spec ({slo: {p95_latency_ms: 250}, ...}), for re-submitting the request. */
export function editsPatch(spec: CampaignSpec, params: PlanParam[], edits: Record<string, unknown>): Record<string, unknown> {
  let out: Record<string, unknown> = {};
  for (const p of params) {
    if (!(p.id in edits)) continue;
    out = p.kind === 'endpoint' ? setPath(out, 'workload', { ...spec.workload, ...(edits[p.id] as object) }) : setPath(out, p.path, edits[p.id]);
  }
  return out;
}

/** Everything the user typed as structured JSON across the conversation (later messages win). */
export function userSpecFrom(messages: { role: string; data: { spec?: Record<string, unknown> | null } }[] | undefined): Record<string, unknown> | null {
  const specs = (messages ?? []).filter(m => m.role === 'user' && m.data?.spec).map(m => m.data.spec as Record<string, unknown>);
  return specs.length ? specs.reduce((acc, s) => deepMerge(acc, s), {} as Record<string, unknown>) : null;
}
