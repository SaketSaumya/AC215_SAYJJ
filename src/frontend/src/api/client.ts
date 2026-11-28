// One fetch wrapper for every coordinator call. The coordinator's error envelope is
// {"error": {"code", "message", "details"}} (api/errors.py); FastAPI validation errors use {"detail": [...]}.

export class ApiError extends Error {
  status: number;
  code: string;
  details?: unknown;

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }

  get offline(): boolean {
    return this.status === 0 || this.status === 502 || this.status === 503 || this.status === 504;
  }
}

// Development sign-in: the coordinator reads X-Dev-User / X-Dev-Role (api/deps.py). Real sessions replace this.
interface ApiIdentity {
  userId?: string;
  role?: string;
}

let identity: ApiIdentity = {};

export function setApiIdentity(next: ApiIdentity) {
  identity = next;
}

// Empty base: the Vite dev server (and nginx in the container) proxy /api to coordinator-service.
const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? '';

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = body instanceof Blob ? 'application/octet-stream' : 'application/json';
  if (identity.userId) headers['X-Dev-User'] = identity.userId;
  if (identity.role) headers['X-Dev-Role'] = identity.role;

  let response: Response;
  try {
    response = await fetch(BASE + path, {
      method,
      headers,
      body: body instanceof Blob ? body : body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, 'NETWORK', 'The coordinator is not reachable.');
  }

  const text = await response.text();
  let data: any = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text.slice(0, 200) };
    }
  }

  if (!response.ok) {
    const envelope = data?.error;
    if (envelope) throw new ApiError(response.status, envelope.code, envelope.message, envelope.details);
    const detail = data?.detail;
    const message = typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map(d => d.msg).join('; ') : response.statusText;
    throw new ApiError(response.status, `HTTP_${response.status}`, message || 'Request failed', detail);
  }
  return data as T;
}

export const http = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body: unknown = {}) => request<T>('POST', path, body),
  put: <T>(path: string, body: unknown = {}) => request<T>('PUT', path, body),
  del: <T>(path: string) => request<T>('DELETE', path),
};

export const campaignPath = (id: string) => `/api/v1/campaigns/${encodeURIComponent(id)}`;
