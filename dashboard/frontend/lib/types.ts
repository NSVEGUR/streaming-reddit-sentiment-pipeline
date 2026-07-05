export interface DataPoint {
  window_start_utc: number;
  window_end_utc: number;
  positive_pct: number;
  negative_pct: number;
  positive_count: number;
  negative_count: number;
  total_count: number;
  model_version: string;
  subreddit?: string | null;
  original_body?: string | null;
  language?: string | null;
  processing_latency_ms?: number | null;
}

export interface KeywordSummary {
  keyword: string;
  latest_positive_pct: number;
  latest_negative_pct: number;
  delta_24h: number | null;
  total_count_24h: number;
  last_seen_utc: number | null;
  group?: string | null;
  backfill_status?: "running" | "done" | "failed" | null;
}

export interface Mover {
  keyword: string;
  delta_24h: number;
  direction: "up" | "down";
  latest_positive_pct: number;
}

export interface OverviewStats {
  total_keywords: number;
  avg_positive_pct: number;
  total_comments_24h: number;
  active_since_utc: number | null;
  movers: Mover[];
}

export interface ServiceStatus {
  name: string;
  status: "ok" | "degraded" | "unknown" | "mock";
  checked_at_utc: number;
}

export interface KafkaTopic {
  name: string;
  partitions: number;
  lag: number;
  msg_in_rate: number;
}

export interface ModelVersion {
  version: string;
  trained_at_utc: number;
  training_samples: number;
  accuracy: number;
  embedding: string;
  notes: string;
  is_latest: boolean;
  f1?: number | null;
  precision?: number | null;
  recall?: number | null;
  confusion_matrix?: number[][] | null;
}

export interface DriftKeyword {
  keyword: string;
  std_dev: number;
  mean_pct: number;
  windows: number;
}

export interface DriftResponse {
  drift_score: number;
  keywords: DriftKeyword[];
}

export interface SentimentResponse {
  keyword: string;
  data_points: DataPoint[];
}

export interface CompareResponse {
  range: string;
  series: Record<string, DataPoint[]>;
}

export interface KeywordsResponse {
  keywords: KeywordSummary[];
  groups?: Record<string, string[]>;
}

export interface PipelineStatusResponse {
  services: ServiceStatus[];
}

export interface KafkaTopicsResponse {
  topics: KafkaTopic[];
}

export interface ModelsResponse {
  versions: ModelVersion[];
  latest: string | null;
}

export interface SetKeywordsResponse {
  keywords: string[];
  published: boolean;
  backfill_started?: string[];
}

export interface SetKeywordsPayload {
  keywords: string[];
  groups?: Record<string, string[]>;
}

export interface FlinkJob {
  id: string;
  name: string;
  state: string;
  duration_ms: number;
}

export interface FlinkJobsResponse {
  jobs: FlinkJob[];
  reachable: boolean;
}

export interface Alert {
  level: "warn" | "critical";
  keyword: string;
  message: string;
  checked_at_utc: number;
}

export interface AlertsResponse {
  alerts: Alert[];
}

