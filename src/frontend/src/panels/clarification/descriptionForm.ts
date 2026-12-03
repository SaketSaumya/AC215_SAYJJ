import type { CampaignSpec } from '../../api/types';

/** Description previews retain per-campaign differences; only common values fill shared inputs. */
export interface UserTargets {
  objective: '' | 'capacity_estimation' | 'performance_characterization';
  p95: string; errPct: string; method: string; path: string; targetRps: string;
  maxRps: string; maxCost: string; maxExperiments: string; headers: string; body: string;
}
export const EMPTY_TARGETS: UserTargets = {
  objective: 'capacity_estimation', p95: '300', errPct: '1', method: 'GET', path: '/',
  targetRps: '', maxRps: '', maxCost: '', maxExperiments: '', headers: '', body: '',
};
export const FIELD_PATHS: Record<keyof UserTargets, string> = {
  objective: 'objective.type', p95: 'slo.p95_latency_ms', errPct: 'slo.max_error_rate',
  method: 'workload.method', path: 'workload.path', targetRps: 'workload.target_rps',
  maxRps: 'constraints.execution.max_rps', maxCost: 'total_budget_usd',
  maxExperiments: 'constraints.budget.max_experiments', headers: 'workload.headers', body: 'workload.body',
};
export interface PreviewSpec {
  target?: unknown;
  objective?: Partial<CampaignSpec['objective']>;
  workload?: Partial<CampaignSpec['workload']>;
  constraints?: { budget?: Partial<CampaignSpec['constraints']['budget']> };
}
export const readPath = (obj: PreviewSpec, path: string): unknown => path.split('.').reduce<unknown>(
  (v, k) => v !== null && typeof v === 'object' ? (v as Record<string, unknown>)[k] : undefined, obj,
);
export function setPath(obj: PreviewSpec, path: string, value: unknown) {
  const keys = path.split('.');
  const last = keys.pop()!;
  let node = obj as Record<string, unknown>;
  for (const key of keys) {
    const child = node[key] ??= {};
    node = child as Record<string, unknown>;
  }
  node[last] = value;
}
export function descriptionTargets(specs: PreviewSpec[], total?: number | null): UserTargets {
  const result = Object.fromEntries(Object.keys(EMPTY_TARGETS).map(k => [k, ''])) as unknown as UserTargets;
  for (const [key, path] of Object.entries(FIELD_PATHS)) {
    const values = specs.map(s => readPath(s, path));
    const value = values[0];
    if (value == null || !values.every(v => JSON.stringify(v) === JSON.stringify(value))) continue;
    (result as Record<keyof UserTargets, string>)[key as keyof UserTargets] = key === 'headers' || key === 'body' ? JSON.stringify(value, null, 2)
      : String(key === 'errPct' ? Math.round(Number(value) * 100 * 1e8) / 1e8 : value);
  }
  if (specs.length > 1) result.targetRps = '';
  if (total != null) result.maxCost = String(total);
  return result;
}
export function mergeDescription(current: UserTargets, incoming: UserTargets, touched: Set<keyof UserTargets>) {
  const merged = { ...incoming };
  const conflicts: (keyof UserTargets)[] = [];
  for (const key of touched) {
    (merged as Record<keyof UserTargets, string>)[key] = current[key];
    if (incoming[key] !== '' && incoming[key] !== current[key]) conflicts.push(key);
  }
  return { merged, conflicts };
}
/** Only reviewed nonblank fields override every campaign; differing fields stay in each spec. */
export function reviewedRequest(specs: PreviewSpec[], targets: UserTargets, rates: string[], target: unknown) {
  const result = structuredClone(specs);
  for (let i = 0; i < result.length; i++) {
    delete result[i].target;
    for (const [key, path] of Object.entries(FIELD_PATHS)) {
      if (key === 'maxCost' || key === 'targetRps') continue;
      const value = targets[key as keyof UserTargets];
      if (value === '') continue;
      const parsed = key === 'headers' || key === 'body' ? JSON.parse(value)
        : ['p95', 'errPct', 'maxRps', 'maxExperiments'].includes(key) ? Number(value) / (key === 'errPct' ? 100 : 1) : value;
      setPath(result[i], path, parsed);
    }
    const spec = result[i];
    if (spec.objective?.type === 'performance_characterization') {
      const rate = result.length === 1 ? targets.targetRps : rates[i];
      if (rate?.trim()) setPath(result[i], 'workload.target_rps', Number(rate));
    } else if (spec.workload) delete spec.workload.target_rps;
    if (targets.maxCost.trim() && spec.constraints?.budget) delete spec.constraints.budget.max_cost_usd;
  }
  return { target, specs: result, shared_settings: {},
    ...(targets.maxCost.trim() ? { total_budget_usd: Number(targets.maxCost) } : {}) };
}
