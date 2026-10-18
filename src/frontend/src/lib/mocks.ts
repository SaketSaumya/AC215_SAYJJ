// MOCK data for screens the backend does not serve yet. Everything here is shown with a "mock" tag in the UI.
// Replace each block with a real API call when its endpoint exists.

export interface Workspace {
  id: string;
  name: string;
  plan: string;
  status: 'active' | 'idle';
}

export const MOCK_WORKSPACES: Workspace[] = [
  { id: 'atlas-dev', name: 'ATLAS Dev', plan: 'Student', status: 'active' },
  { id: 'atlas-staging', name: 'ATLAS Staging', plan: 'Student', status: 'idle' },
  { id: 'personal', name: 'Personal', plan: 'Free', status: 'idle' },
];

export const MOCK_SECRETS = [
  { key: 'GEMINI_API_KEY', usedBy: ['agents-service'], updated: '2d ago', sample: 'AIza••••••••••••' },
  { key: 'REGISTRY_TOKEN', usedBy: ['provisioning worker'], updated: '5d ago', sample: 'ghp_••••••••' },
  { key: 'TARGET_ENV_DATABASE_URL', usedBy: ['quickpizza-local'], updated: '1w ago', sample: 'postgres://••••' },
];

export const MOCK_EXTERNAL_ENDPOINTS = [
  { url: 'quickpizza:3333', verified: true },
  { url: 'staging.example.internal', verified: false },
];

export const MOCK_MEMBERS = [
  { name: 'Remi (Jiaqing)', email: 'remi@atlas.local', role: 'Editor', joined: '2026-09-01' },
  { name: 'Akul', email: 'akul@atlas.local', role: 'Editor', joined: '2026-09-01' },
  { name: 'Lareina (Jiayu)', email: 'lareina@atlas.local', role: 'Editor', joined: '2026-09-01' },
  { name: 'Yuanke', email: 'yuanke@atlas.local', role: 'Editor', joined: '2026-09-01' },
];

/** Calibration ramp preview (the coordinator has no calibration run; the planner bisects instead). */
export const MOCK_CALIBRATION = [
  { rps: 10, p95: 42 },
  { rps: 40, p95: 46 },
  { rps: 70, p95: 55 },
  { rps: 100, p95: 112 },
  { rps: 120, p95: 289 },
  { rps: 130, p95: 412 },
];
