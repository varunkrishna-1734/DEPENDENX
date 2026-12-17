import type {
  AnalysisResult,
  CompareResult,
  DashboardData,
  DependencyGraph,
  HistoryItem,
  RepoInfo,
  Sample,
  ServiceImpact,
} from "../types";

const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, init);
  } catch {
    throw new ApiError("Cannot reach the DependenX API. Is the backend running on port 8000?", 0);
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(detail, res.status);
  }
  return (await res.json()) as T;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  health: () => request<{ status: string }>("/api/health"),
  samples: () => request<Sample[]>("/api/samples"),
  createSample: (scenario_id: string) => request<RepoInfo>("/api/repositories/sample", json({ scenario_id })),
  upload: (form: FormData) => request<RepoInfo>("/api/repositories/upload", { method: "POST", body: form }),
  start: (repository_id: string, source_service?: string | null) =>
    request<AnalysisResult>("/api/analysis/start", json({ repository_id, source_service: source_service || null })),
  analysis: (id: string) => request<AnalysisResult>(`/api/analysis/${id}`),
  latest: () => request<AnalysisResult>("/api/analysis/latest"),
  dependencies: (id: string) => request<DependencyGraph>(`/api/dependencies/${id}`),
  impact: (id: string) => request<{ analysis_id: string; affected_services: ServiceImpact[] }>(`/api/impact/${id}`),
  history: () => request<HistoryItem[]>("/api/history"),
  compare: (a: string, b: string) => request<CompareResult>(`/api/history/compare?a=${a}&b=${b}`),
  dashboard: () => request<DashboardData>("/api/dashboard"),
  reportUrl: (id: string, format: "md" | "html" | "json") => `${BASE}/api/reports/${id}?format=${format}&download=true`,
};
