// Monitoring (superAdmin) : types et appels API — voir backend/app/schemas/monitoring.py
import { api } from './client';

export type RangeKey = '1h' | '24h' | '7d' | '30d';
export type EventLevel = 'info' | 'warning' | 'error';
export type ServiceStatus = 'ok' | 'warning' | 'down';

export interface MonitoringEvent {
  id: number;
  created_at: string;
  level: EventLevel;
  source: string;
  message: string;
}

export interface ServiceInfo {
  key: string;
  name: string;
  status: ServiceStatus;
  detail: string;
  since: string | null;
  latency_ms: number | null;
}

export interface LoadedModelInfo {
  tag: string;
  size_bytes: number;
  vram_bytes: number;
}

export interface ProviderLive {
  id: number;
  name: string;
  is_primary: boolean;
  online: boolean;
  version: string | null;
  error: string | null;
  latency_ms: number | null;
  loaded_models: LoadedModelInfo[];
  availability_pct: number | null;
}

export interface MachineInfo {
  label: string;
  is_docker_desktop: boolean;
  cpu_count: number;
  cpu_percent: number;
  mem_used_bytes: number;
  mem_total_bytes: number;
  disk_used_bytes: number;
  disk_total_bytes: number;
  sampled_at: string;
}

export interface ModelUsage {
  model_tag: string;
  provider_name: string;
  requests: number;
  errors: number;
  avg_tokens_per_second: number | null;
  avg_ttft_ms: number | null;
}

export interface UsageSummary {
  requests: number;
  errors: number;
  cancelled: number;
  avg_tokens_per_second: number | null;
  avg_ttft_ms: number | null;
  avg_duration_ms: number | null;
  by_model: ModelUsage[];
}

export interface MonitoringOverview {
  generated_at: string;
  range: RangeKey;
  services: ServiceInfo[];
  providers: ProviderLive[];
  machine: MachineInfo | null;
  database_size_bytes: number | null;
  usage: UsageSummary;
  recent_events: MonitoringEvent[];
}

export interface ProviderSeries {
  id: number;
  name: string;
  latency_ms: (number | null)[];
  availability_pct: (number | null)[];
}

export interface MonitoringHistory {
  range: RangeKey;
  bucket_seconds: number;
  timestamps: string[];
  cpu_percent: (number | null)[];
  mem_percent: (number | null)[];
  disk_percent: (number | null)[];
  db_latency_ms: (number | null)[];
  providers: ProviderSeries[];
  requests: number[];
  errors: number[];
  tokens_per_second: (number | null)[];
  ttft_ms: (number | null)[];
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

export const fetchOverview = (range: RangeKey) =>
  api<MonitoringOverview>(`/admin/monitoring/overview?range=${range}`);

export const fetchHistory = (range: RangeKey) =>
  api<MonitoringHistory>(`/admin/monitoring/history?range=${range}`);

export const fetchEvents = (level: EventLevel | null, beforeId?: number) => {
  const params = new URLSearchParams({ limit: '30' });
  if (level) params.set('level', level);
  if (beforeId) params.set('before_id', String(beforeId));
  return api<MonitoringEvent[]>(`/admin/monitoring/events?${params}`);
};

export const fetchRequests = (limit = 30) =>
  api<LLMRequestInfo[]>(`/admin/monitoring/requests?limit=${limit}`);
