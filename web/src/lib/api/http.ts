/**
 * Minimal typed HTTP layer for the Agora API (/v1). In mock mode (NEXT_PUBLIC_API_MOCK=1) requests are served
 * by the in-memory mock router instead of the network, so every screen renders without a backend.
 */
import { config } from "@/lib/config";
import { authHeader, isSessionExpired, type Session } from "@/lib/auth/session";
import { endSession, freshSession, refreshSession } from "@/lib/auth/tokens";
import { mockHandle } from "./mock/router";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public detail?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type Query = Record<string, string | number | boolean | undefined>;
export interface RequestOpts {
  query?: Query;
  body?: unknown;
  /** Override the base URL (used for Mastodon). Path is then used as-is. */
  baseUrl?: string;
}

let mockOverride: boolean | null = null;
/** Tests can force mock mode on or off. */
export function setMockMode(v: boolean | null): void {
  mockOverride = v;
}
export function isMock(): boolean {
  return mockOverride ?? config.mock;
}

export function buildUrl(path: string, query?: Query, baseUrl?: string): string {
  const base = baseUrl ?? `${config.apiUrl}/v1`;
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) if (v !== undefined) qs.set(k, String(v));
  const s = qs.toString();
  return `${base}${path}${s ? `?${s}` : ""}`;
}

async function send(method: string, path: string, opts: RequestOpts, session: Session | null): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json", ...authHeader(session) };
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  try {
    return await fetch(buildUrl(path, opts.query, opts.baseUrl), {
      method,
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    });
  } catch {
    // The browser's own "Failed to fetch" tells a member nothing.
    throw new ApiError(0, "Could not reach Agora. Check your connection and try again.");
  }
}

/** Fetch with the member's token (audit H7): refresh before expiry, and on a 401 refresh once and retry once. If the
 * retry is refused too, or Keycloak refuses the refresh, the session ends and the sign-in prompt shows. A 401 from
 * another server (`baseUrl`, e.g. Mastodon) says nothing about the Agora session, so it is passed through as is. */
export async function authedFetch(method: string, path: string, opts: RequestOpts = {}): Promise<Response> {
  if (isSessionExpired()) throw new ApiError(401, errorMessage(401, undefined));
  const session = await freshSession();
  let res = await send(method, path, opts, session);
  if (res.status !== 401 || session?.kind !== "oidc" || opts.baseUrl) return res;
  const next = await refreshSession();
  if (!next) {
    // Keycloak refused (session already ended by refreshSession) or could not be reached: report the 401.
    return res;
  }
  res = await send(method, path, opts, next);
  if (res.status === 401) endSession();
  return res;
}

export async function request<T>(method: string, path: string, opts: RequestOpts = {}): Promise<T> {
  if (isMock()) return mockHandle<T>(method, path, opts.body, opts.query);
  const res = await authedFetch(method, path, opts);
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  const data: unknown = text ? safeJson(text) : undefined;
  if (!res.ok) {
    const detail = (data as { detail?: unknown } | undefined)?.detail;
    // Bodies without `detail` (e.g. a 402 with a checkout) are passed through as the error detail.
    throw new ApiError(res.status, errorMessage(res.status, detail), detail ?? data);
  }
  return data as T;
}

/** A sentence a member can act on: FastAPI's string detail as is, its 422 list as "Field: problem", else by status. */
export function errorMessage(status: number, detail: unknown): string {
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail) && detail.length) {
    const parts = detail.slice(0, 3).map((d) => {
      const o = (d ?? {}) as { loc?: unknown[]; msg?: string };
      const field = (o.loc ?? []).filter((x) => x !== "body" && x !== "query" && typeof x === "string").pop();
      const name = typeof field === "string" ? field.replace(/_/g, " ") : "";
      const msg = (o.msg ?? "is not valid").replace(/^Value error, /, "");
      return name ? `${name[0]!.toUpperCase()}${name.slice(1)}: ${msg.charAt(0).toLowerCase()}${msg.slice(1)}` : msg;
    });
    return parts.join(". ");
  }
  if (status === 401) return "Your session has ended. Sign in again.";
  if (status === 403) return "You do not have access to this.";
  if (status === 404) return "Not found.";
  if (status === 409) return "This changed in the meantime. Reload and try again.";
  if (status === 429) return "Too many tries. Wait a moment and try again.";
  if (status >= 500) return "Agora had a problem on its side. Try again in a moment.";
  return `Request failed (${status})`;
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

/** Multipart upload with progress (fetch cannot report upload progress). Same token handling as `request`: refresh
 * before expiry, and one refresh + retry on a 401. */
export async function upload<T>(path: string, form: FormData, onProgress?: (fraction: number) => void): Promise<T> {
  if (isMock()) {
    onProgress?.(1);
    return mockHandle<T>("POST", path, Object.fromEntries(form.entries()));
  }
  if (isSessionExpired()) throw new ApiError(401, errorMessage(401, undefined));
  const once = (session: Session | null) => new Promise<{ status: number; text: string }>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", buildUrl(path));
    xhr.setRequestHeader("Accept", "application/json");
    for (const [k, v] of Object.entries(authHeader(session))) xhr.setRequestHeader(k, v);
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress?.(e.loaded / e.total); };
    xhr.onload = () => resolve({ status: xhr.status, text: xhr.responseText });
    xhr.onerror = () => reject(new ApiError(0, "Could not reach Agora. Check your connection and try again."));
    xhr.send(form);
  });
  const session = await freshSession();
  let res = await once(session);
  if (res.status === 401 && session?.kind === "oidc") {
    const next = await refreshSession();
    if (next) {
      res = await once(next);
      if (res.status === 401) endSession();
    }
  }
  const data: unknown = res.text ? safeJson(res.text) : undefined;
  if (res.status < 200 || res.status >= 300) {
    const detail = (data as { detail?: unknown } | undefined)?.detail;
    throw new ApiError(res.status, errorMessage(res.status, detail), detail ?? data);
  }
  return data as T;
}

export const http = {
  upload,
  get: <T>(path: string, query?: Query, baseUrl?: string) => request<T>("GET", path, { query, baseUrl }),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, { body }),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, { body }),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, { body }),
  del: <T>(path: string) => request<T>("DELETE", path),
};
