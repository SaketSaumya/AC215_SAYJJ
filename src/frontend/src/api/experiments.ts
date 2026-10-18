// Owner: Lareina (Jiayu). Planning results, experiments and runs (api/routers/experiments.py). DRAFT shapes.
import { campaignPath, http } from './client';
import type { Experiment, ExperimentSummary, PlanningResult, RunResult } from './types';

export const experimentsApi = {
  planning: (id: string) => http.get<PlanningResult[]>(`${campaignPath(id)}/planning`),
  list: (id: string) => http.get<Experiment[]>(`${campaignPath(id)}/experiments`),
  /** What the Planning Agent receives as PlanningContext.history (from the MongoDB evidence store). */
  history: (id: string) => http.get<ExperimentSummary[]>(`${campaignPath(id)}/history`),
  run: (id: string, runId: string) =>
    http.get<RunResult & { experiment_id: string }>(`${campaignPath(id)}/runs/${encodeURIComponent(runId)}`),
};
