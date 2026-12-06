/**
 * Minimal typed HTTP layer for the Agora API (/v1). In mock mode (NEXT_PUBLIC_API_MOCK=1) requests are served
 * by the in-memory mock router instead of the network, so every screen renders without a backend.
 */
import { config } from "@/lib/config";
import { authHeader, getSession } from "@/lib/auth/session";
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

export async function request<T>(method: string, path: string, opts: RequestOpts = {}): Promise<T> {
  if (isMock()) return mockHandle<T>(method, path, opts.body, opts.query);
  const headers: Record<string, string> = { Accept: "application/json", ...authHeader(getSession()) };
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(buildUrl(path, opts.query, opts.baseUrl), {
    method,
    headers,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  const data: unknown = text ? safeJson(text) : undefined;
  if (!res.ok) {
    const detail = (data as { detail?: unknown } | undefined)?.detail;
    // Bodies without `detail` (e.g. a 402 with a checkout) are passed through as the error detail.
    throw new ApiError(res.status, typeof detail === "string" ? detail : `Request failed (${res.status})`, detail ?? data);
  }
  return data as T;
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

export const http = {
  get: <T>(path: string, query?: Query, baseUrl?: string) => request<T>("GET", path, { query, baseUrl }),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, { body }),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, { body }),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, { body }),
  del: <T>(path: string) => request<T>("DELETE", path),
};
