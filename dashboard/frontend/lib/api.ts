import type {
  SentimentResponse,
  CompareResponse,
  KeywordsResponse,
  OverviewStats,
  PipelineStatusResponse,
  KafkaTopicsResponse,
  ModelsResponse,
  SetKeywordsResponse,
  SetKeywordsPayload,
  FlinkJobsResponse,
  AlertsResponse,
  DriftResponse,
} from "./types";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`GET ${path} → ${res.status}`);
  return res.json() as Promise<T>;
}

export function fetchOverview(): Promise<OverviewStats> {
  return get<OverviewStats>("/api/overview");
}

export function fetchKeywords(): Promise<KeywordsResponse> {
  return get<KeywordsResponse>("/api/keywords");
}

export function fetchSentiment(
  keyword: string,
  limit = 720,
  range?: string
): Promise<SentimentResponse> {
  const params = new URLSearchParams({ keyword, limit: String(limit) });
  if (range) params.set("range", range);
  return get<SentimentResponse>(`/api/sentiment?${params}`);
}

export function fetchSentimentCompare(
  keywords: string[],
  range?: string
): Promise<CompareResponse> {
  const params = new URLSearchParams();
  keywords.forEach((k) => params.append("kw", k));
  if (range) params.set("range", range);
  return get<CompareResponse>(`/api/sentiment/compare?${params}`);
}

export function fetchPipelineStatus(): Promise<PipelineStatusResponse> {
  return get<PipelineStatusResponse>("/api/pipeline/status");
}

export function fetchKafkaTopics(): Promise<KafkaTopicsResponse> {
  return get<KafkaTopicsResponse>("/api/kafka/topics");
}

export function fetchModels(): Promise<ModelsResponse> {
  return get<ModelsResponse>("/api/models");
}

export function fetchDrift(): Promise<DriftResponse> {
  return get<DriftResponse>("/api/models/drift");
}

export function fetchFlinkJobs(): Promise<FlinkJobsResponse> {
  return get<FlinkJobsResponse>("/api/flink/jobs");
}

export function fetchAlerts(): Promise<AlertsResponse> {
  return get<AlertsResponse>("/api/alerts");
}

export async function setKeywords(
  payload: SetKeywordsPayload
): Promise<SetKeywordsResponse> {
  const res = await fetch(`${BASE}/api/keywords`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(`POST /api/keywords → ${res.status}`);
  return res.json() as Promise<SetKeywordsResponse>;
}
