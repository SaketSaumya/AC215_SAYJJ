// Owner: Saumya. Campaign lifecycle, events, final report (api/routers/campaigns.py), sign-in, health, kill switch.
import { campaignPath, http } from './client';
import type {
  AllowlistEntry, AuthConfig, CampaignDetail, EndpointAllowlist, Experiment, CampaignSummary, EventPage, Page, Readiness, Report, User,
} from './types';

export interface CreateCampaignBody {
  intent: string;
  spec?: Record<string, unknown> | null;
  title?: string;
  target_id?: string;
  upload_id?: string;
}

export interface DescriptionPreview {
  status: 'RESOLVED' | 'INCOMPLETE' | 'UNSUPPORTED';
  specs: import('./types').CampaignSpec[];
  draft?: import('./types').RequestDraft | null;
  total_budget_usd?: number | null;
  field_sources: Record<string, string>;
  clarification_questions: string[];
  reason?: string | null;
}

export const campaignsApi = {
  upload: (file: File) => http.post<{ upload_id: string }>('/api/v1/uploads', file),
  preview: (description: string, target: import('./types').Target, upload_id?: string) =>
    http.post<DescriptionPreview>('/api/v1/requests/preview', { description, target, upload_id }),
  group: (id: string) => http.get<{ session_id: string; items: { campaign: CampaignDetail; experiments: Experiment[] }[] }>(`${campaignPath(id)}/group`),
  list: (status?: string) =>
    http.get<Page<CampaignSummary>>(`/api/v1/campaigns?limit=100${status ? `&status=${status}` : ''}`),
  get: (id: string) => http.get<CampaignDetail>(campaignPath(id)),
  create: (body: CreateCampaignBody) => http.post<CampaignDetail>('/api/v1/campaigns', body),
  approve: (id: string, specVersion: number) =>
    http.post<CampaignDetail>(`${campaignPath(id)}/approve`, { spec_version: specVersion }),
  decline: (id: string, reason?: string) => http.post<CampaignDetail>(`${campaignPath(id)}/decline`, { reason }),
  stop: (id: string, reason?: string) => http.post<CampaignDetail>(`${campaignPath(id)}/stop`, { reason }),
  events: (id: string, after = 0, limit = 1000) =>
    http.get<EventPage>(`${campaignPath(id)}/events?after=${after}&limit=${limit}`),
  report: (id: string) => http.get<Report>(`${campaignPath(id)}/report`),
};

export const platformApi = {
  ready: () => http.get<Readiness>('/readyz'),
  me: () => http.get<User>('/api/v1/me'),
  devLogin: (email: string) => http.post<User>('/api/v1/auth/dev-login', { email }),
  authConfig: () => http.get<AuthConfig>('/api/v1/auth/config'),
  // google mode: a one-time value for the next sign-in; the coordinator also keeps it in an HttpOnly cookie
  signInNonce: () => http.get<{ nonce: string }>('/api/v1/auth/nonce'),
  googleSignIn: (credential: string) => http.post<User>('/api/v1/auth/google', { credential }),
  logout: () => http.post<null>('/api/v1/auth/logout'),
  getKillSwitch: () => http.get<{ launches_enabled: boolean }>('/api/v1/admin/kill-switch'),
  setKillSwitch: (launchesEnabled: boolean, reason?: string) =>
    http.put<{ launches_enabled: boolean; stopped_campaigns?: number }>('/api/v1/admin/kill-switch', {
      launches_enabled: launchesEnabled,
      reason,
    }),
  // Running endpoints ATLAS may load: configured entries (ATLAS_ALLOWED_ENDPOINTS) and an administrator's additions.
  endpointAllowlist: () => http.get<EndpointAllowlist>('/api/v1/admin/endpoints'),
  allowEndpoint: (url: string, note: string) => http.post<AllowlistEntry>('/api/v1/admin/endpoints', { url, note }),
  removeEndpoint: (origin: string) =>
    http.del<{ removed: string }>(`/api/v1/admin/endpoints?origin=${encodeURIComponent(origin)}`),
};
