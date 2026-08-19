/**
 * Web session abstraction — maps to Control API principal.
 * Backend RBAC remains authoritative.
 */

const TOKEN_KEY = "uab.control_token";
const PROJECT_KEY = "uab.project_id";
const ORG_KEY = "uab.org_id";

export type SessionState = {
  token: string | null;
  orgId: string | null;
  projectId: string | null;
};

export function loadSession(): SessionState {
  if (typeof window === "undefined") {
    return { token: null, orgId: null, projectId: null };
  }
  return {
    token: localStorage.getItem(TOKEN_KEY),
    orgId: localStorage.getItem(ORG_KEY),
    projectId: localStorage.getItem(PROJECT_KEY),
  };
}

export function setToken(token: string | null) {
  if (typeof window === "undefined") return;
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export function setProjectContext(orgId: string | null, projectId: string | null) {
  if (typeof window === "undefined") return;
  if (orgId) localStorage.setItem(ORG_KEY, orgId);
  else localStorage.removeItem(ORG_KEY);
  if (projectId) localStorage.setItem(PROJECT_KEY, projectId);
  else localStorage.removeItem(PROJECT_KEY);
}

export function clearSession() {
  setToken(null);
  setProjectContext(null, null);
}
