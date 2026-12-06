// Small API client. In development the X-User header picks the demo user; in production the
// platform runs with OIDC and the gateway adds a bearer token instead.
const BASE = (import.meta as any).env?.VITE_API ?? "/api";

export function currentUser(): string {
  try { return localStorage.getItem("aigov.user") ?? "owner"; } catch { return "owner"; }
}
export function setCurrentUser(u: string) {
  try { localStorage.setItem("aigov.user", u); } catch { /* storage not available */ }
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T = any>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json", "X-User": currentUser() };
  const token = (window as any).AIGOV_TOKEN;
  if (token) headers.Authorization = `Bearer ${token}`;
  const r = await fetch(BASE + path, { ...init, headers: { ...headers, ...(init.headers as any) } });
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch { /* keep text */ }
    throw new ApiError(r.status, msg);
  }
  return r.json();
}

export const post = <T = any>(path: string, body: unknown = {}) => api<T>(path, { method: "POST", body: JSON.stringify(body) });
