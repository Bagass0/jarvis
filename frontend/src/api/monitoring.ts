// Monitoring (superAdmin) : types et appels API — voir backend/app/schemas/monitoring.py
import { api, streamEvents } from './client';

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
  error: string | null;
  latency_ms: number | null;
  status: Status;
  availability_pct: number | null;
  average_latency_ms: number | null;
  max_latency_ms: number | null;
  loaded_models: LoadedModelInfo[];
  latency_series: (number | null)[];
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
  warning: number | null;
  critical: number | null;
}

export interface Dashboard {
  generated_at: string;
  range: RangeKey;
  interval_seconds: number;
  timestamps: string[];
  machine_label: string;
  is_docker_desktop: boolean;
  host_measured: boolean; // le Mac lui-même (agent de mesure), pas la machine virtuelle de Docker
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

/** Mesure en direct de la machine (toutes les 2 s) : voir backend/app/services/monitoring.py */
export interface LiveReading {
  at: string;
  host: boolean; // true : le Mac lui-même (agent) ; false : la machine qui fait tourner Docker
  machine_label: string | null;
  cpu_count: number | null;
  cpu_percent: number | null;
  mem_used_bytes: number | null;
  mem_total_bytes: number | null;
  swap_used_bytes: number | null;
  swap_total_bytes: number | null;
  swap_out_bytes_per_s: number | null; // écriture vers le swap en ce moment
  memory_pressure_percent: number | null; // pression mémoire de macOS (agent du Mac)
  disk_used_bytes: number | null;
  disk_total_bytes: number | null;
  net_rx_bytes_per_s: number | null;
  net_tx_bytes_per_s: number | null;
  gpu_util_percent: number | null;
  gpu_mem_used_bytes: number | null;
  gpu_mem_total_bytes: number | null;
  gpu_temp_c: number | null;
  gpu_name: string | null;
  interval_seconds: number;
  server: string | null; // serveur Ollama utilisé par Jarvis
  server_online: boolean;
  loaded_models: LoadedModelInfo[];
}

export type LiveEvent =
  | { type: 'history'; readings: LiveReading[] }
  | { type: 'reading'; reading: LiveReading };

export const streamLive = (signal: AbortSignal) => streamEvents<LiveEvent>('/admin/monitoring/live', signal);

export const fetchDashboard = (range: RangeKey) =>
  api<Dashboard>(`/admin/monitoring/dashboard?range=${range}`);

export const fetchEvents = (level: EventLevel | null, beforeId?: number) => {
  const params = new URLSearchParams({ limit: '30' });
  if (level) params.set('level', level);
  if (beforeId) params.set('before_id', String(beforeId));
  return api<MonitoringEvent[]>(`/admin/monitoring/events?${params}`);
};

export const fetchRequests = (limit = 30) =>
  api<LLMRequestInfo[]>(`/admin/monitoring/requests?limit=${limit}`);
