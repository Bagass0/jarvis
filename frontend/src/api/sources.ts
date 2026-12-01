// Sources synchronisées (NAS, partages réseau) — voir backend/app/api/routes/sources.py
import { api } from './client';

export type SyncStatus = 'ok' | 'warning' | 'error' | 'running';

export interface SyncStats {
  seen?: number;
  added?: number;
  updated?: number;
  removed?: number;
  unsupported?: number;
  skipped?: { path: string; reason: string }[];
  errors?: string[];
  removal_skipped?: string;
}

export interface SyncSource {
  id: number;
  name: string;
  host: string; // vide pour les non-admins
  port: number;
  share: string;
  username: string;
  domain: string;
  folders: string[]; // vide = tout le partage
  interval_minutes: number;
  enabled: boolean;
  last_sync_at: string | null;
  last_status: SyncStatus | null;
  last_error: string | null;
  last_stats: SyncStats;
  documents: number;
  job: { id: number; status: string; progress: { status?: string; completed?: number | null; total?: number | null } } | null;
}

export interface SyncSourceInput {
  name: string;
  host: string;
  port: number;
  share: string;
  username: string;
  password: string | null; // vide en modification = inchangé
  domain: string;
  folders: string[];
  interval_minutes: number;
  enabled: boolean;
}

export interface BrowseInput {
  source_id: number | null;
  host: string;
  port: number;
  share: string;
  username: string;
  password: string | null;
  domain: string;
  path: string;
}

export const fetchSources = () => api<SyncSource[]>('/library/sources');
export const createSource = (input: SyncSourceInput) => api<SyncSource>('/library/sources', { json: input });
export const updateSource = (id: number, input: SyncSourceInput) =>
  api<SyncSource>(`/library/sources/${id}`, { method: 'PATCH', json: input });
export const deleteSource = (id: number) => api<void>(`/library/sources/${id}`, { method: 'DELETE' });
export const syncSourceNow = (id: number) => api<SyncSource>(`/library/sources/${id}/sync`, { method: 'POST' });
export const browseSource = (input: BrowseInput) =>
  api<{ path: string; folders: string[] }>('/library/sources/browse', { json: input });

export const INTERVALS: { value: number; label: string }[] = [
  { value: 15, label: 'toutes les 15 minutes' },
  { value: 30, label: 'toutes les 30 minutes' },
  { value: 60, label: 'toutes les heures' },
  { value: 360, label: 'toutes les 6 heures' },
  { value: 1440, label: 'une fois par jour' },
];

export const intervalLabel = (minutes: number) =>
  INTERVALS.find((i) => i.value === minutes)?.label ?? `toutes les ${minutes} minutes`;
