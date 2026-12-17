import type { paths } from "./schema";

export type ApiPath = keyof paths;

export interface ApiErrorBody {
  code: string;
  message: string;
  details?: Record<string, unknown> & { fields?: Record<string, string[] | Record<string, unknown>> };
  request_id?: string;
}

export class ApiError extends Error {
  status: number;
  code: string;
  details: ApiErrorBody["details"];
  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.status = status;
    this.code = body.code;
    this.details = body.details ?? {};
  }
  get fieldErrors(): Record<string, string[]> {
    const f = this.details?.fields ?? {};
    const out: Record<string, string[]> = {};
    for (const [k, v] of Object.entries(f)) out[k] = Array.isArray(v) ? v.map(String) : [JSON.stringify(v)];
    return out;
  }
}

let activeOrganizationId: string | null = null;
export function setActiveOrganizationId(id: string | null) {
  activeOrganizationId = id;
}
export function getActiveOrganizationId() {
  return activeOrganizationId;
}

function readCookie(name: string): string | null {
  const m = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return m ? decodeURIComponent(m[1] ?? "") : null;
}

async function csrfToken(): Promise<string> {
  let token = readCookie("csrftoken");
  if (!token) {
    await fetch("/api/v1/auth/csrf", { credentials: "same-origin" });
    token = readCookie("csrftoken");
  }
  return token ?? "";
}

type Params = Record<string, string | number | boolean | null | undefined>;

/** Build a URL from a typed OpenAPI path ("/api/v1/orders/{order_id}") and its parameters. */
export function apiUrl(path: ApiPath, pathParams: Params = {}, query: Params = {}): string {
  let url = String(path).replace(/\{(\w+)\}/g, (_, k: string) => encodeURIComponent(String(pathParams[k] ?? "")));
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  const s = qs.toString();
  if (s) url += `?${s}`;
  return url;
}

export interface RequestOptions {
  body?: unknown;
  form?: FormData;
  idempotencyKey?: string;
  signal?: AbortSignal;
}

export async function request<T>(method: string, url: string, opts: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const unsafe = !["GET", "HEAD"].includes(method);
  if (unsafe) {
    headers["X-CSRFToken"] = await csrfToken();
    if (activeOrganizationId) headers["X-Organization-Id"] = activeOrganizationId;
  }
  if (opts.idempotencyKey) headers["Idempotency-Key"] = opts.idempotencyKey;
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  let res: Response;
  try {
    res = await fetch(url, { method, headers, body, credentials: "same-origin", signal: opts.signal });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, { code: "NETWORK", message: "network" });
  }
  if (res.status === 204) return undefined as T;
  const ct = res.headers.get("content-type") ?? "";
  const data = ct.includes("application/json") ? await res.json() : null;
  if (!res.ok) {
    const err = new ApiError(res.status, data ?? { code: res.status >= 500 ? "SERVER_ERROR" : "ERROR", message: res.statusText });
    // Session lost, or administrator second factor to confirm again: reload the context (guards react to it).
    if (res.status === 401 || err.code === "OTP_REQUIRED") window.dispatchEvent(new CustomEvent("stocklink:unauthorized"));
    if (err.code === "ORG_MISMATCH") window.dispatchEvent(new CustomEvent("stocklink:org-mismatch"));
    throw err;
  }
  return data as T;
}

export const api = {
  get: <T>(path: ApiPath, p?: Params, q?: Params) => request<T>("GET", apiUrl(path, p, q)),
  post: <T>(path: ApiPath, body?: unknown, p?: Params, extra: Omit<RequestOptions, "body"> = {}) =>
    request<T>("POST", apiUrl(path, p), { ...extra, body }),
  patch: <T>(path: ApiPath, body: unknown, p?: Params) => request<T>("PATCH", apiUrl(path, p), { body }),
  put: <T>(path: ApiPath, body: unknown, p?: Params, q?: Params) => request<T>("PUT", apiUrl(path, p, q), { body }),
  del: <T>(path: ApiPath, p?: Params, q?: Params) => request<T>("DELETE", apiUrl(path, p, q)),
  upload: <T>(path: ApiPath, form: FormData, p?: Params) => request<T>("POST", apiUrl(path, p), { form }),
};

/** Same-origin file URL (PDF, CSV) for direct download links. */
export function fileUrl(path: ApiPath, p?: Params, q?: Params) {
  return apiUrl(path, p, q);
}

export function newKey(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
}
