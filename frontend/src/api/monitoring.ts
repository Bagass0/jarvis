// Monitoring (superAdmin) : types et appels API — voir backend/app/schemas/monitoring.py
import { api } from './client';

export type RangeKey = '15m' | '24h' | '7d' | '30d' | '90d';
export type EventLevel = 'info' | 'warning' | 'error';
export type Status = 'ok' | 'warning' | 'critical' | 'unknown';
export type Unit = 'percent' | 'ms' | 'tps' | 'bytes' | 'bytes_per_s' | 'celsius' | 'count';
export type Direction = 'above' | 'below';

export interface MonitoringEvent {
  id: number;
  created_at: string;
  level: EventLevel;
  source: string;
  message: string;
}

export interface Metric {
  key: string;
  section: 'machine' | 'gpu' | 'ia' | 'serveurs';
  label: string;
  unit: Unit;
  description: string;
  direction: Direction | null;
  warning: number | null;
  critical: number | null;
  default_warning: number | null;
  default_critical: number | null;
  available: boolean;
  value: number | null;
  value_kind: 'current' | 'average' | 'total';
  average: number | null;
  extreme: number | null; // max (ou min quand « trop bas = mauvais »)
  status: Status;
  within_pct: number | null;
  series: (number | null)[];
}

export interface LoadedModelInfo {
  tag: string;
  size_bytes: number;
  vram_bytes: number;
}

export interface ProviderCard {
  id: number;
  name: string;
  is_primary: boolean;
  online: boolean;
  version: string | null;
  error: string | null;
  latency_ms: number | null;
  status: Status;
  availability_pct: number | null;
  average_latency_ms: number | null;
  max_latency_ms: number | null;
  within_pct: number | null;
  has_gpu: boolean | null;
  loaded_models: LoadedModelInfo[];
  latency_series: (number | null)[];
  memory_series: (number | null)[];
}

export interface GpuServer {
  provider_id: number;
  provider_name: string;
  is_primary: boolean;
  metrics: Metric[]; // gpu_activity, gpu_vram
}

export interface ModelFit {
  provider_id: number;
  provider_name: string;
  tag: string;
  display_name: string | null;
  size_bytes: number | null;
  gpu_share: number | null;
  requests: number;
  errors: number;
  avg_tokens_per_second: number | null;
  avg_ttft_ms: number | null;
  avg_load_ms: number | null;
  status: Status;
  verdict: string;
  reasons: string[];
}

export interface Finding {
  level: Status;
  title: string;
  detail: string;
  advice: string;
}

export interface Verdict {
  status: Status;
  headline: string;
  findings: Finding[];
  notes: string[];
}

export interface Check {
  key: string;
  label: string;
  status: Status;
  detail: string;
}

export interface Health {
  status: Status;
  headline: string;
  checks_ok: number;
  checks_total: number;
  availability_pct: number | null;
  incidents: number;
  checks: Check[];
}

export interface ThresholdInfo {
  key: string;
  warning: number | null;
  critical: number | null;
  default_warning: number | null;
  default_critical: number | null;
}

export interface Dashboard {
  generated_at: string;
  range: RangeKey;
  interval_seconds: number;
  bucket_seconds: number;
  timestamps: string[];
  machine_label: string;
  is_docker_desktop: boolean;
  cpu_count: number;
  health: Health;
  metrics: Metric[];
  providers: ProviderCard[];
  provider_latency: ThresholdInfo; // seuils du temps de réponse des serveurs Ollama
  gpu_servers: GpuServer[]; // serveurs dont les modèles tournent sur un GPU (vu par Ollama)
  models: ModelFit[];
  verdict: Verdict;
}

export interface LLMRequestInfo {
  id: number;
  created_at: string;
  user_email: string | null;
  model_tag: string;
  provider_name: string;
  status: 'ok' | 'error' | 'cancelled';
  prompt_tokens: number | null;
  completion_tokens: number | null;
  ttft_ms: number | null;
  duration_ms: number;
  tokens_per_second: number | null;
  error: string | null;
}

export const fetchDashboard = (range: RangeKey) =>
  api<Dashboard>(`/admin/monitoring/dashboard?range=${range}`);

export const saveThreshold = (key: string, warning: number | null, critical: number | null) =>
  api<void>(`/admin/monitoring/thresholds/${key}`, { method: 'PUT', json: { warning, critical } });

export const resetThreshold = (key: string) =>
  api<void>(`/admin/monitoring/thresholds/${key}`, { method: 'DELETE' });

export const fetchEvents = (level: EventLevel | null, beforeId?: number) => {
  const params = new URLSearchParams({ limit: '30' });
  if (level) params.set('level', level);
  if (beforeId) params.set('before_id', String(beforeId));
  return api<MonitoringEvent[]>(`/admin/monitoring/events?${params}`);
};

export const fetchRequests = (limit = 30) =>
  api<LLMRequestInfo[]>(`/admin/monitoring/requests?limit=${limit}`);
