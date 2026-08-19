/**
 * Typed Control API client — presentation layer only.
 * Authorization is enforced by the backend RBAC.
 */

export type ApiErrorCode =
  | "network_error"
  | "unauthorized"
  | "forbidden"
  | "not_found"
  | "validation_error"
  | "conflict"
  | "server_error"
  | "unknown";

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public code: ApiErrorCode,
    public body?: unknown
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function mapStatus(status: number): ApiErrorCode {
  if (status === 401) return "unauthorized";
  if (status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 422 || status === 400) return "validation_error";
  if (status >= 500) return "server_error";
  return "unknown";
}

export type ClientConfig = {
  baseUrl: string;
  getToken?: () => string | null | undefined;
};

export function createApiClient(config: ClientConfig) {
  const base = config.baseUrl.replace(/\/$/, "");

  async function request<T>(
    path: string,
    init: RequestInit = {}
  ): Promise<T> {
    const headers = new Headers(init.headers);
    if (!headers.has("Content-Type") && init.body) {
      headers.set("Content-Type", "application/json");
    }
    const token = config.getToken?.();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }

    let res: Response;
    try {
      res = await fetch(`${base}${path}`, { ...init, headers });
    } catch {
      throw new ApiError("Network error", 0, "network_error");
    }

    if (!res.ok) {
      let body: unknown;
      try {
        body = await res.json();
      } catch {
        body = undefined;
      }
      const detail =
        typeof body === "object" &&
        body &&
        "detail" in body &&
        typeof (body as { detail: unknown }).detail === "object"
          ? (body as { detail: { message?: string; code?: string } }).detail
          : undefined;
      throw new ApiError(
        detail?.message || res.statusText || "Request failed",
        res.status,
        mapStatus(res.status),
        body
      );
    }

    if (res.status === 204) return undefined as T;
    return (await res.json()) as T;
  }

  return {
    health: () => request<{ status: string }>("/agent/v1/health"),
    listOrgs: () => request<Org[]>("/agent/v1/orgs"),
    getOrg: (id: string) => request<Org>(`/agent/v1/orgs/${id}`),
    createOrg: (name: string) =>
      request<Org>("/agent/v1/orgs", {
        method: "POST",
        body: JSON.stringify({ name }),
      }),
    listProjects: (orgId: string) =>
      request<Project[]>(`/agent/v1/orgs/${orgId}/projects`),
    getProject: (projectId: string, orgId?: string) => {
      const q = orgId ? `?org_id=${encodeURIComponent(orgId)}` : "";
      return request<Project>(`/agent/v1/projects/${projectId}${q}`);
    },
    createProject: (orgId: string, name: string) =>
      request<Project>(`/agent/v1/orgs/${orgId}/projects`, {
        method: "POST",
        body: JSON.stringify({ name }),
      }),
    listTasks: () => request<TaskSummary[]>("/agent/v1/tasks"),
    getTask: (id: string) => request<TaskSummary>(`/agent/v1/tasks/${id}`),
    createTask: (body: { goal: string; project_id?: string; org_id?: string }) =>
      request<TaskSummary>("/agent/v1/tasks", {
        method: "POST",
        body: JSON.stringify(body),
      }),
    startTask: (id: string) =>
      request(`/agent/v1/tasks/${id}/start`, { method: "POST" }),
    pauseTask: (id: string) =>
      request(`/agent/v1/tasks/${id}/pause`, { method: "POST" }),
    resumeTask: (id: string) =>
      request(`/agent/v1/tasks/${id}/resume`, { method: "POST" }),
    cancelTask: (id: string) =>
      request(`/agent/v1/tasks/${id}/cancel`, { method: "POST" }),
    getReport: (taskId: string) =>
      request<unknown>(`/agent/v1/tasks/${taskId}/report`),
    listApprovals: (taskId: string) =>
      request<ApprovalItem[]>(`/agent/v1/tasks/${taskId}/approvals`),
    resolveApproval: (
      taskId: string,
      approvalId: string,
      decision: "approve" | "deny"
    ) =>
      request<{ ok: boolean; approval_id: string; decision: string }>(
        `/agent/v1/tasks/${taskId}/approvals/${encodeURIComponent(approvalId)}`,
        {
          method: "POST",
          body: JSON.stringify({ decision }),
        }
      ),
    // Phase 7 platform resources — may 404 if Control API has not exposed the route yet
    listAudit: (params?: { project_id?: string }) => {
      const q = params?.project_id
        ? `?project_id=${encodeURIComponent(params.project_id)}`
        : "";
      return request<AuditEvent[]>(`/agent/v1/audit${q}`);
    },
    listPolicyPacks: (orgId: string) =>
      request<PolicyPackSummary[]>(`/agent/v1/orgs/${orgId}/policy-packs`),
    listToolPacks: (orgId: string) =>
      request<ToolPackSummary[]>(`/agent/v1/orgs/${orgId}/tool-packs`),
    listEngagements: (projectId: string) =>
      request<EngagementSummary[]>(
        `/agent/v1/projects/${projectId}/engagements`
      ),
    listMembers: (projectId: string) =>
      request<MemberSummary[]>(`/agent/v1/projects/${projectId}/members`),
  };
}

export type ApiClient = ReturnType<typeof createApiClient>;

export type ApprovalItem = {
  approval_id: string;
  tool_call_id: string;
  tool_name: string;
  reason?: string;
  [key: string]: unknown;
};


export type AuditEvent = {
  id?: string;
  timestamp?: string;
  actor?: string;
  action?: string;
  resource?: string;
  result?: string;
  [key: string]: unknown;
};

export type PolicyPackSummary = {
  id: string;
  name?: string;
  mode?: string;
  version?: string;
  status?: string;
  [key: string]: unknown;
};

export type ToolPackSummary = {
  id: string;
  name?: string;
  enabled_tools?: string[];
  version?: string;
  [key: string]: unknown;
};

export type EngagementSummary = {
  id: string;
  name?: string;
  project_id?: string;
  assets?: Record<string, string[]>;
  exclusions?: Record<string, string[]>;
  status?: string;
  [key: string]: unknown;
};

export type MemberSummary = {
  principal_id: string;
  display_name?: string;
  role?: string;
  status?: string;
  [key: string]: unknown;
};


export type Org = {
  id: string;
  name: string;
  status: string;
  created_at?: string;
};

export type Project = {
  id: string;
  org_id: string;
  name: string;
  status: string;
  created_at?: string;
};

export type TaskSummary = {
  id: string;
  goal?: string;
  status?: string;
  project_id?: string | null;
  org_id?: string | null;
  created_at?: string;
  [key: string]: unknown;
};
