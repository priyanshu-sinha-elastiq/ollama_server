const TOKEN_KEY = "ollama_admin_token";
const USER_KEY = "ollama_admin_user";

export interface AdminUser {
  id: string;
  username: string;
  role: string;
  permissions: string[];
  active: boolean;
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(t: string | null) {
  if (t) localStorage.setItem(TOKEN_KEY, t);
  else localStorage.removeItem(TOKEN_KEY);
}

export function getUser(): AdminUser | null {
  const raw = localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as AdminUser;
  } catch {
    return null;
  }
}

export function setUser(u: AdminUser | null) {
  if (u) localStorage.setItem(USER_KEY, JSON.stringify(u));
  else localStorage.removeItem(USER_KEY);
}

/** Mirrors backend has_permission: "*", exact, or "resource:*". */
export function hasPerm(perm: string): boolean {
  const perms = getUser()?.permissions ?? [];
  if (perms.includes("*") || perms.includes(perm)) return true;
  const resource = perm.split(":", 1)[0];
  return perms.includes(`${resource}:*`);
}

export async function api<T = any>(
  path: string,
  init: RequestInit = {}
): Promise<T> {
  const token = getToken();
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const resp = await fetch(path, { ...init, headers });
  if (resp.status === 401) {
    setToken(null);
    setUser(null);
    window.location.href = "/login";
    throw new Error("unauthenticated");
  }
  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(text || `HTTP ${resp.status}`);
  }
  if (resp.status === 204) return undefined as unknown as T;
  return (await resp.json()) as T;
}

export const fetcher = (url: string) => api(url);
