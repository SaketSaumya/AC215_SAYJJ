// Owner: Jiaqing (Remi). Clarification messages and answers, request draft, spec versions
// (api/routers/clarification.py).
import { campaignPath, http } from './client';
import type { CampaignDetail, ChatMessage, RequestDraft, SpecVersion } from './types';

export const clarificationApi = {
  messages: (id: string) => http.get<ChatMessage[]>(`${campaignPath(id)}/messages`),
  answer: (id: string, content: string, spec?: Record<string, unknown> | null) =>
    http.post<CampaignDetail>(`${campaignPath(id)}/messages`, { content, spec: spec ?? null }),
  draft: (id: string) =>
    http.get<{ round: number; draft: RequestDraft | null; questions: string[] }>(`${campaignPath(id)}/draft`),
  specs: (id: string) => http.get<SpecVersion[]>(`${campaignPath(id)}/specs`),
};
