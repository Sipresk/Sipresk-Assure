// Small API client. In development the X-User header picks the demo user; in production the
// platform runs with OIDC and the gateway adds a bearer token instead.
const BASE = (import.meta as any).env?.VITE_API ?? "/api";

// The demo opens read-only. Any other role needs the demo password, which the server checks
// on every request; this is only what the browser remembers between visits.
export const READONLY_USER = "auditor";

export function currentUser(): string {
  try { return localStorage.getItem("aigov.user") ?? READONLY_USER; } catch { return READONLY_USER; }
}
export function setCurrentUser(u: string) {
  try { localStorage.setItem("aigov.user", u); } catch { /* storage not available */ }
}
export function demoPassword(): string {
  try { return sessionStorage.getItem("aigov.demoPassword") ?? ""; } catch { return ""; }
}
export function setDemoPassword(p: string) {
  // sessionStorage, not localStorage: the unlock lasts for the tab, not forever.
  try { p ? sessionStorage.setItem("aigov.demoPassword", p) : sessionStorage.removeItem("aigov.demoPassword"); }
  catch { /* storage not available */ }
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T = any>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json", "X-User": currentUser() };
  const demo = demoPassword();
  if (demo) headers["X-Demo-Password"] = demo;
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
