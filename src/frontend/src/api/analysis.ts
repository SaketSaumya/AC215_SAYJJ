// Owner: Yuanke. Evidence, capacity estimate, analysis feedback, stop decisions and policy decisions
// (api/routers/analysis.py, api/routers/policy.py). DRAFT shapes.
import { campaignPath, http } from './client';
import type { Estimate, Evidence, FeedbackItem, PolicyDecision, StopDecision } from './types';

export const analysisApi = {
  evidence: (id: string) => http.get<Evidence[]>(`${campaignPath(id)}/evidence`),
  estimate: (id: string) => http.get<Estimate>(`${campaignPath(id)}/estimate`),
  feedback: (id: string) => http.get<FeedbackItem[]>(`${campaignPath(id)}/feedback`),
  stopDecisions: (id: string) => http.get<StopDecision[]>(`${campaignPath(id)}/stop-decisions`),
  policyDecisions: (id: string) => http.get<PolicyDecision[]>(`${campaignPath(id)}/policy-decisions`),
};
