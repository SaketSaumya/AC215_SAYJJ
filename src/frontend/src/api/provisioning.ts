// Owner: Akul. Approved targets and per-round deployments of the service under test
// (api/routers/targets.py, api/routers/deployments.py).
import { campaignPath, http } from './client';
import type { Deployment, Page, TargetEntry } from './types';

export const provisioningApi = {
  targets: () => http.get<Page<TargetEntry>>('/api/v1/targets'),
  // Running endpoints on the allowlist (configured, or added by an administrator): the only URLs ATLAS will load.
  allowedEndpoints: () => http.get<Page<string>>('/api/v1/targets/endpoints'),
  deployments: (id: string) => http.get<Deployment[]>(`${campaignPath(id)}/deployments`),
};
