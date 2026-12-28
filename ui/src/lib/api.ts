export interface SessionInfo {
  kind: 'master' | 'org';
  orgId: string | null;
  tokenId: string | null;
  scopes: string[];
}

export interface PolicyItem {
  id: string;
  version: string;
  base: string;
  display: string;
  policyText?: string;
}

export interface ModelSpecCreatePayload {
  name: string;
  version: string;
  model: {
    id: string;
    runtime: 'endpoint' | 'vllm' | 'ollama' | 'hf-inference';
    endpoint?: string | null;
  };
  format: 'chat' | 'chat-harmony' | 'classifier' | 'systemone';
  policy_argument: boolean;
  input_types: Array<'text' | 'image' | 'audio'>;
  prompt?: {
    system?: string | null;
    user: string;
  };
  parser: {
    type: 'verdict' | 'classifier' | 'json' | 'logprob_yesno';
    response_path?: string | null;
  };
  labels: string[];
  model_card_url?: string | null;
}

export interface InferenceCallConfig {
  timeout_s?: number | null;
  max_retries?: number | null;
  max_concurrency?: number | null;
}

export interface ModelCatalogItem {
  id: string;
  version: string;
  versions?: string[];
  kind: 'classifier' | 'byop' | 'completion';
  modelId: string;
  modelCardUrl: string | null;
  runtime: string;
  inputTypes: string[];
  enabled: boolean;
  endpoint?: string | null;
  credentialRef?: string | null;
  callConfig?: InferenceCallConfig | null;
  labels: string[];
}

export interface TokenItem {
  id: string;
  orgId: string;
  name: string;
  scopes: string[];
  description: string | null;
  createdAt: number;
  expiresAt: number | null;
  lastUsedAt: number | null;
  revokedAt: number | null;
}

export interface TokenCreated extends Omit<TokenItem, 'lastUsedAt' | 'revokedAt'> {
  token: string;
}

export interface CredentialItem {
  name: string;
  description: string | null;
  createdAt: number;
  updatedAt: number;
}

export interface OrgItem {
  id: string;
  displayName: string;
  createdAt: number;
}

export interface ClassifyResultItem {
  label: string;
  score: number;
}

export const ALL_SCOPES = [
  { id: 'classify', label: 'Classify', hint: 'Call /v1/classify and discover models' },
  { id: 'models:read', label: 'Models (read)', hint: 'List and export model specs' },
  { id: 'models:write', label: 'Models (write)', hint: 'Register, import, and enable models' },
  { id: 'policies:read', label: 'Policies (read)', hint: 'List custom policies' },
  { id: 'policies:write', label: 'Policies (write)', hint: 'Create, update, and delete policies' },
  { id: 'credentials:manage', label: 'Credentials', hint: 'Add, rotate, and delete upstream keys' },
  { id: 'tokens:manage', label: 'Tokens', hint: 'List, mint, and revoke org API tokens' },
] as const;

export function hasAnyScope(session: SessionInfo, ...required: string[]): boolean {
  if (!session.orgId) return false;
  if (session.scopes.includes('*')) return true;
  return required.some((s) => session.scopes.includes(s));
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

/** Fired on any 401 so the app can return to the sign-in screen when a session ends. */
export const UNAUTHORIZED_EVENT = 'pigeon:unauthorized';

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set('X-Pigeon-UI', '1');
  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  const res = await fetch(path, {
    ...init,
    headers,
    credentials: 'same-origin',
  });
  if (!res.ok) {
    if (res.status === 401) {
      window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
    }
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data?.detail === 'string') {
        detail = data.detail;
      } else if (Array.isArray(data?.detail) && data.detail[0]?.msg) {
        detail = data.detail[0].msg;
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  getSession: () => request<SessionInfo>('/v1/session'),
  createSession: (token: string) =>
    request<SessionInfo>('/v1/session', {
      method: 'POST',
      body: JSON.stringify({ token }),
    }),
  switchSessionOrg: (orgId: string | null) =>
    request<SessionInfo>('/v1/session/org', {
      method: 'POST',
      body: JSON.stringify({ orgId }),
    }),
  deleteSession: () => request<void>('/v1/session', { method: 'DELETE' }),

  listPolicies: () => request<{ policies: PolicyItem[] }>('/v1/policies'),
  upsertPolicy: (body: {
    name: string;
    base: string;
    policyText: string;
    display?: string;
  }) =>
    request<PolicyItem>('/v1/policies', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  deletePolicy: (name: string) =>
    request<void>(`/v1/policies/${encodeURIComponent(name)}`, { method: 'DELETE' }),

  classify: (model: string, text: string) =>
    request<{ model: string; results: ClassifyResultItem[] }>('/v1/classify', {
      method: 'POST',
      body: JSON.stringify({ model, input: { text } }),
    }),

  listModels: () => request<{ models: ModelCatalogItem[] }>('/v1/models'),
  enableModel: (
    name: string,
    body: {
      version: string;
      endpoint?: string | null;
      credential_ref?: string | null;
      call_config?: InferenceCallConfig;
    },
  ) =>
    request<{ name: string; version: string; enabled: boolean }>(
      `/v1/modelspecs/${encodeURIComponent(name)}/enable`,
      {
        method: 'POST',
        body: JSON.stringify(body),
      },
    ),
  setBindingCallConfig: (name: string, callConfig: InferenceCallConfig) =>
    request<{ call_config: InferenceCallConfig }>(
      `/v1/modelspecs/${encodeURIComponent(name)}/binding/call-config`,
      { method: 'PUT', body: JSON.stringify({ call_config: callConfig }) },
    ),
  importBindingCallConfig: (name: string, text: string, dryRun: boolean) =>
    request<{ call_config: InferenceCallConfig }>(
      `/v1/modelspecs/${encodeURIComponent(name)}/binding/call-config/import`,
      { method: 'POST', body: JSON.stringify({ text, dry_run: dryRun }) },
    ),
  registerModelSpec: (body: ModelSpecCreatePayload) =>
    request<ModelSpecCreatePayload>('/v1/modelspecs', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  getModelSpec: (name: string, version?: string) => {
    const qs = version ? `?version=${encodeURIComponent(version)}` : '';
    return request<ModelSpecCreatePayload>(
      `/v1/modelspecs/${encodeURIComponent(name)}${qs}`,
    );
  },
  importModelSpecs: (body: { text: string; dry_run?: boolean }) =>
    request<{ count: number; dry_run: boolean }>('/v1/modelspecs/import', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  exportModelSpec: async (name: string, version?: string): Promise<string> => {
    const qs = version ? `?version=${encodeURIComponent(version)}` : '';
    const res = await fetch(
      `/v1/modelspecs/${encodeURIComponent(name)}/export${qs}`,
      { credentials: 'same-origin', headers: { 'X-Pigeon-UI': '1' } },
    );
    if (!res.ok) {
      throw new ApiError(res.status, res.statusText || 'Failed to export model spec');
    }
    return await res.text();
  },

  listTokens: () => request<{ tokens: TokenItem[] }>('/v1/tokens'),
  createToken: (body: {
    name: string;
    scopes?: string[];
    description?: string | null;
    expiresAt?: number | null;
  }) =>
    request<TokenCreated>('/v1/tokens', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  revokeToken: (tokenId: string) =>
    request<void>(`/v1/tokens/${encodeURIComponent(tokenId)}`, { method: 'DELETE' }),

  listCredentials: () => request<{ credentials: CredentialItem[] }>('/v1/credentials'),
  upsertCredential: (body: { name: string; secret: string; description?: string | null }) =>
    request<CredentialItem>('/v1/credentials', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  deleteCredential: (name: string) =>
    request<void>(`/v1/credentials/${encodeURIComponent(name)}`, { method: 'DELETE' }),

  listOrgs: () => request<{ orgs: OrgItem[] }>('/v1/admin/orgs'),
  createOrg: (body: { id: string; displayName: string }) =>
    request<OrgItem>('/v1/admin/orgs', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  listAdminOrgTokens: (orgId: string) =>
    request<{ tokens: TokenItem[] }>(`/v1/admin/orgs/${encodeURIComponent(orgId)}/tokens`),
  createAdminOrgToken: (
    orgId: string,
    body: {
      name: string;
      scopes?: string[];
      description?: string | null;
      expiresAt?: number | null;
    },
  ) =>
    request<TokenCreated>(`/v1/admin/orgs/${encodeURIComponent(orgId)}/tokens`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  revokeAdminOrgToken: (orgId: string, tokenId: string) =>
    request<void>(
      `/v1/admin/orgs/${encodeURIComponent(orgId)}/tokens/${encodeURIComponent(tokenId)}`,
      { method: 'DELETE' },
    ),
};

export function formatTimestamp(ts: number | null | undefined): string {
  if (!ts) return '—';
  return new Date(ts * 1000).toLocaleString();
}
