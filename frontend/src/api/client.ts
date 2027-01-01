import type {
  CadImportResult,
  CandidateStrategy,
  FontEntry,
  GrainAxis,
  HealthResponse,
  JobPollResponse,
  NestJobRequest,
  NormalizedPart,
  PreFlightReport,
  RotationDeg,
  SaveOffcutRequest,
  StockSheet,
  TextIngestRequest,
} from "../types/schemas";

const DEFAULT_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8765";
const TOKEN_STORAGE_KEY = "woodnest_session_token";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export function getInitialToken(): string {
  const envToken = (import.meta.env.VITE_WOODNEST_TOKEN || "").trim();
  if (envToken) return envToken;
  try {
    return window.sessionStorage.getItem(TOKEN_STORAGE_KEY) || "";
  } catch {
    return "";
  }
}

let runtimeToken = getInitialToken();

export function setRuntimeToken(token: string): void {
  runtimeToken = token.trim();
  try {
    if (runtimeToken) {
      window.sessionStorage.setItem(TOKEN_STORAGE_KEY, runtimeToken);
    } else {
      window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

export function getRuntimeToken(): string {
  return runtimeToken;
}

async function extractErrorMessage(res: Response): Promise<string> {
  try {
    const data = await res.json();
    if (typeof data?.detail === "string") return data.detail;
    if (data?.detail?.message) {
      const diag = Array.isArray(data.detail.diagnostics)
        ? ` (${data.detail.diagnostics.join("; ")})`
        : "";
      return `${data.detail.message}${diag}`;
    }
    if (typeof data?.message === "string") return data.message;
    return JSON.stringify(data);
  } catch {
    const txt = await res.text().catch(() => "");
    return txt || `HTTP ${res.status} ${res.statusText}`;
  }
}

async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
  includeAuth = true
): Promise<T> {
  const headers = new Headers(init.headers || {});
  if (includeAuth && runtimeToken) {
    headers.set("X-WoodNest-Token", runtimeToken);
  }
  const res = await fetch(`${DEFAULT_BASE_URL}${path}`, {
    ...init,
    headers,
  });
  if (!res.ok) {
    const msg = await extractErrorMessage(res);
    throw new ApiError(res.status, msg);
  }
  return (await res.json()) as T;
}

export async function fetchHealth(): Promise<HealthResponse> {
  return apiFetch<HealthResponse>("/api/health", {}, false);
}

export async function fetchFonts(): Promise<FontEntry[]> {
  const res = await apiFetch<{ fonts: FontEntry[] }>("/api/fonts");
  return res.fonts;
}

export async function ingestText(
  payload: TextIngestRequest
): Promise<{ parts: NormalizedPart[]; warnings: string[] }> {
  return apiFetch<{ parts: NormalizedPart[]; warnings: string[] }>(
    "/api/ingest/text",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }
  );
}

export async function ingestCad(params: {
  file: File;
  confirmed_unit?: "mm" | "cm" | "inch" | "px";
  filter_background_rect?: boolean;
  grain_angle_deg?: RotationDeg;
  stitch_tol_mm?: number;
  keep_inner_grouped?: boolean;
}): Promise<CadImportResult> {
  const fd = new FormData();
  fd.append("file", params.file);
  if (params.confirmed_unit) {
    fd.append("confirmed_unit", params.confirmed_unit);
  }
  fd.append(
    "filter_background_rect",
    String(params.filter_background_rect ?? true)
  );
  fd.append("grain_angle_deg", String(params.grain_angle_deg ?? 0));
  fd.append("stitch_tol_mm", String(params.stitch_tol_mm ?? 0.05));
  fd.append("keep_inner_grouped", String(params.keep_inner_grouped ?? true));
  return apiFetch<CadImportResult>("/api/ingest/cad", {
    method: "POST",
    body: fd,
  });
}

export async function runPreflightCheck(
  payload: NestJobRequest
): Promise<PreFlightReport> {
  return apiFetch<PreFlightReport>("/api/preflight", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function startNestJob(payload: NestJobRequest): Promise<{
  job_id: string;
  job_status: string;
  previous_valid_job_id: string | null;
}> {
  return apiFetch("/api/jobs/nest", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function pollNestJob(jobId: string): Promise<JobPollResponse> {
  return apiFetch<JobPollResponse>(`/api/jobs/${encodeURIComponent(jobId)}`);
}

export async function cancelNestJob(jobId: string): Promise<{
  job_id: string;
  status: string;
  previous_valid_job_id: string | null;
}> {
  return apiFetch(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, {
    method: "POST",
  });
}

export async function saveOffcutToStock(
  payload: SaveOffcutRequest
): Promise<StockSheet> {
  return apiFetch<StockSheet>("/api/stock/save-offcut", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function downloadBlobEndpoint(
  path: string,
  fallbackFilename: string
): Promise<void> {
  const headers = new Headers();
  if (runtimeToken) {
    headers.set("X-WoodNest-Token", runtimeToken);
  }
  const res = await fetch(`${DEFAULT_BASE_URL}${path}`, { headers });
  if (!res.ok) {
    const msg = await extractErrorMessage(res);
    throw new ApiError(res.status, msg);
  }
  const blob = await res.blob();
  const disp = res.headers.get("Content-Disposition") || "";
  const match = disp.match(/filename="?([^"]+)"?/i);
  const filename = match?.[1] || fallbackFilename;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export async function openHtmlEndpointInNewTab(path: string): Promise<void> {
  const sep = path.includes("?") ? "&" : "?";
  const url = `${DEFAULT_BASE_URL}${path}${sep}token=${encodeURIComponent(runtimeToken)}`;
  window.open(url, "_blank", "noopener,noreferrer");
}

export function buildExportDxfPath(
  jobId: string,
  mode: "smooth" | "polyline_arc",
  strategy?: CandidateStrategy
): string {
  const q = new URLSearchParams({ mode });
  if (strategy) q.set("strategy", strategy);
  return `/api/jobs/${encodeURIComponent(jobId)}/export/dxf?${q.toString()}`;
}

export function buildShopSheetPath(
  jobId: string,
  strategy?: CandidateStrategy
): string {
  const q = new URLSearchParams();
  if (strategy) q.set("strategy", strategy);
  const qs = q.toString();
  return `/api/jobs/${encodeURIComponent(jobId)}/export/shop-sheet${qs ? `?${qs}` : ""}`;
}

export function buildCamRecipePath(
  jobId: string,
  format: "html" | "json",
  strategy?: CandidateStrategy
): string {
  const q = new URLSearchParams({ format });
  if (strategy) q.set("strategy", strategy);
  return `/api/jobs/${encodeURIComponent(jobId)}/export/cam-recipe?${q.toString()}`;
}

export function buildManifestPath(
  jobId: string,
  format: "json" | "csv",
  strategy?: CandidateStrategy
): string {
  const q = new URLSearchParams({ format });
  if (strategy) q.set("strategy", strategy);
  return `/api/jobs/${encodeURIComponent(jobId)}/export/manifest?${q.toString()}`;
}

export function buildCalibrationTestCutPath(
  mode: "smooth" | "polyline_arc"
): string {
  return `/api/export/calibration-test-cut?mode=${encodeURIComponent(mode)}`;
}

export async function saveJobFile(payload: NestJobRequest): Promise<void> {
  const headers = new Headers({ "Content-Type": "application/json" });
  if (runtimeToken) headers.set("X-WoodNest-Token", runtimeToken);
  const res = await fetch(`${DEFAULT_BASE_URL}/api/jobs/save-file`, {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new ApiError(res.status, await extractErrorMessage(res));
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${payload.job_name || "woodnest_job"}.woodnest.json`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export async function loadJobFile(file: File): Promise<NestJobRequest> {
  const fd = new FormData();
  fd.append("file", file);
  return apiFetch<NestJobRequest>("/api/jobs/load-file", {
    method: "POST",
    body: fd,
  });
}

export type { GrainAxis };
