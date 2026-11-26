// Owner: Saumya. Flow Drafting (api/routers/flows.py): draft or repair a user flow for review. Creates nothing.
import { http } from './client';
import type { FlowDraftBody, FlowDraftResult } from './types';

export const flowsApi = {
  draft: (body: FlowDraftBody) => http.post<FlowDraftResult>('/api/v1/flows/draft', body),
};
