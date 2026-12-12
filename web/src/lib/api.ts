import type {
  AnalyzeRequest,
  ApiFinalReport,
  ApiReportDetail,
  FinalReport,
  HealthResponse,
  LoginRequest,
  OverviewStats,
  RegisterRequest,
  ReportDetail,
  ReportPage,
  SchemaCreate,
  SchemaDetail,
  SchemaOut,
  Stats,
  TokenResponse,
  UserOut,
} from "@/lib/types";

/** The browser always talks to the API through the same-origin /api prefix. */
export const API_BASE = "/api";

const TOKEN_KEY = "sqlagent.token";
export const AUTH_EVENT = "sqlagent:auth-changed";

// ------------------------------------------------------------------ token storage
export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (token) window.localStorage.setItem(TOKEN_KEY, token);
    else window.localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage unavailable (private mode); the session simply won't persist */
  }
  window.dispatchEvent(new Event(AUTH_EVENT));
}

// ------------------------------------------------------------------ errors
export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

interface ValidationIssue {
  loc?: (string | number)[];
  msg?: string;
}

function isValidationIssue(value: unknown): value is ValidationIssue {
  return typeof value === "object" && value !== null && "msg" in value;
}

/** Turn FastAPI's `detail` (a string or a list of validation issues) into readable text. */
export function formatDetail(detail: unknown, fallback: string): string {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const parts = detail.map((item) => {
      if (isValidationIssue(item)) {
        const field = (item.loc ?? []).filter((p) => p !== "body" && p !== "query" && p !== "path").join(".");
        const msg = (item.msg ?? "Invalid value").replace(/^Value error, /, "");
        return field ? `${field}: ${msg}` : msg;
      }
      return typeof item === "string" ? item : JSON.stringify(item);
    });
    if (parts.length) return parts.join("; ");
  }
  if (detail && typeof detail === "object") return JSON.stringify(detail);
  return fallback;
}

function statusFallback(status: number): string {
  switch (status) {
    case 400:
      return "The request was not valid.";
    case 401:
      return "Your session has expired. Please sign in again.";
    case 403:
      return "You are not allowed to do that.";
    case 404:
      return "Not found.";
    case 409:
      return "Conflict with the current state.";
    case 422:
      return "Some fields are not valid.";
    case 429:
      return "Too many requests. Please wait a moment and try again.";
    case 502:
    case 503:
    case 504:
      return "The API is not reachable right now. Is the backend running?";
    default:
      return status >= 500 ? "The server hit an unexpected error." : `Request failed (${status}).`;
  }
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}

// ------------------------------------------------------------------ core request
type QueryValue = string | number | boolean | null | undefined;

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  query?: Record<string, QueryValue>;
  /** Auth endpoints answer 401 for wrong credentials; don't treat that as an expired session. */
  skipAuthRedirect?: boolean;
  signal?: AbortSignal;
}

function buildUrl(path: string, query?: Record<string, QueryValue>): string {
  const params = new URLSearchParams();
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value === undefined || value === null || value === "") continue;
      params.set(key, String(value));
    }
  }
  const qs = params.toString();
  return `${API_BASE}${path}${qs ? `?${qs}` : ""}`;
}

function handleUnauthorized(): void {
  setToken(null);
  if (typeof window !== "undefined") {
    const here = window.location.pathname;
    if (here !== "/login" && here !== "/register") {
      const next = encodeURIComponent(window.location.pathname + window.location.search);
      window.location.assign(`/login?next=${next}`);
    }
  }
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, query, skipAuthRedirect = false, signal } = options;
  const headers: Record<string, string> = { Accept: "application/json" };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";

  let response: Response;
  try {
    response = await fetch(buildUrl(path, query), {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
      cache: "no-store",
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError(0, "Cannot reach the API. Check your connection and that the backend is running.");
  }

  if (response.status === 204) return undefined as T;

  const text = await response.text();
  let data: unknown = undefined;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!response.ok) {
    if (response.status === 401 && !skipAuthRedirect) handleUnauthorized();
    const detail =
      data && typeof data === "object" && "detail" in data ? (data as { detail: unknown }).detail : data;
    const fallback = statusFallback(response.status);
    const message =
      typeof detail === "string" && detail.startsWith("<") ? fallback : formatDetail(detail, fallback);
    throw new ApiError(response.status, message, detail);
  }

  return data as T;
}

// ------------------------------------------------------------------ normalization
/** Fill in the list/dict fields the OpenAPI schema marks optional (old stored reports may lack them). */
export function normalizeReport(report: ApiFinalReport): FinalReport {
  return {
    ...report,
    errors: report.errors ?? [],
    corrections: report.corrections ?? [],
    validation: report.validation ?? [],
    ml_predictions: report.ml_predictions ?? [],
    confidence_breakdown: report.confidence_breakdown ?? {},
  };
}

// ------------------------------------------------------------------ endpoints
export interface ReportFilters {
  page?: number;
  page_size?: number;
  status?: string;
  category?: string;
  q?: string;
  all_users?: boolean;
}

export const api = {
  health: () => request<HealthResponse>("/health", { skipAuthRedirect: true }),

  // auth
  register: (body: RegisterRequest) =>
    request<TokenResponse>("/auth/register", { method: "POST", body, skipAuthRedirect: true }),
  login: (body: LoginRequest) =>
    request<TokenResponse>("/auth/login", { method: "POST", body, skipAuthRedirect: true }),
  me: () => request<UserOut>("/me"),

  // agent
  analyze: (body: AnalyzeRequest, signal?: AbortSignal) =>
    request<ApiFinalReport>("/analyze", { method: "POST", body, signal }).then(normalizeReport),
  approveReport: (reportId: string) =>
    request<ApiFinalReport>(`/reports/${encodeURIComponent(reportId)}/approve`, { method: "POST" }).then(
      normalizeReport,
    ),

  // history
  listReports: (filters: ReportFilters = {}) =>
    request<ReportPage>("/reports", { query: { ...filters, all_users: filters.all_users || undefined } }),
  getReport: (reportId: string) =>
    request<ApiReportDetail>(`/reports/${encodeURIComponent(reportId)}`).then(
      (d): ReportDetail => ({ ...d, report: normalizeReport(d.report) }),
    ),

  // schemas
  listSchemas: () => request<SchemaOut[]>("/schemas"),
  getSchema: (id: number) => request<SchemaDetail>(`/schemas/${id}`),
  createSchema: (body: SchemaCreate) => request<SchemaDetail>("/schemas", { method: "POST", body }),
  deleteSchema: (id: number) => request<void>(`/schemas/${id}`, { method: "DELETE" }),

  // stats
  myStats: (days: number) => request<Stats>("/stats/me", { query: { days } }),
  overviewStats: (days: number, source: "auto" | "gold" | "app" = "auto") =>
    request<OverviewStats>("/stats/overview", { query: { days, source } }),
};
