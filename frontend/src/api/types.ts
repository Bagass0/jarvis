import type { Source } from './knowledge';

// Types partagés avec le backend (voir backend/app/schemas)

export type UserRole = 'user' | 'admin' | 'superadmin';

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export type ModelCategory = 'chat' | 'code' | 'vision' | 'embedding';

export interface ChatModel {
  id: number;
  tag: string;
  display_name: string;
  description: string;
  category: ModelCategory;
  capabilities: string[];
  context_length: number | null;
  installed: boolean | null; // téléchargé sur son serveur ? (null = serveur injoignable)
  web_auto: boolean; // sait décider seul de chercher sur Internet (mode « Auto »)
}

export interface ModelsResponse {
  models: ChatModel[];
  default_strong_id: number | null;
  default_fast_id: number | null;
  web_search: boolean; // bouton « Internet » disponible (SearXNG configuré)
}

export interface ModelParams {
  temperature?: number | null;
  top_p?: number | null;
  num_ctx?: number | null;
  keep_alive?: string | null;
  think?: boolean | null;
}

export interface AdminModel extends ChatModel {
  provider_id: number;
  provider_name: string;
  params: ModelParams;
  is_enabled: boolean;
  is_default_strong: boolean;
  is_default_fast: boolean;
  is_default_embedding: boolean;
  size_bytes: number | null;
}

export interface ModelCreatePayload {
  provider_id: number;
  tag: string;
  display_name: string;
  description: string;
  category: ModelCategory;
  params: ModelParams;
  is_enabled: boolean;
}

export type ModelUpdatePayload = Partial<
  Pick<ModelCreatePayload, 'display_name' | 'description' | 'category' | 'params' | 'is_enabled'>
>;

export type DefaultKind = 'strong' | 'fast' | 'embedding';

export interface MissingModel {
  id: number;
  tag: string;
  display_name: string;
}

export interface Provider {
  id: number;
  name: string;
  kind: 'ollama';
  base_url: string;
  description: string;
  is_active: boolean;
  is_primary: boolean; // serveur utilisé par Jarvis
  config_key: 'docker' | 'host' | null; // non null = géré par la configuration (.env)
  created_at: string;
  online: boolean | null;
  version: string | null;
  error: string | null;
  installed_count: number | null;
  installed_models: InstalledModel[] | null; // modèles téléchargés sur CE serveur (chacun a les siens)
  installed_bytes: number | null;
  storage: string; // où ce serveur range ses modèles
  missing_models: MissingModel[] | null; // modèles activés pas encore téléchargés
}

export interface InstalledModel {
  tag: string;
  size_bytes: number;
}

export interface ActivationResult {
  provider: Provider;
  moved: number;
}

export type DownloadStatus = 'queued' | 'running' | 'done' | 'error' | 'cancelled';

export interface Download {
  id: number;
  status: DownloadStatus;
  provider_id: number;
  provider_name: string;
  tag: string;
  model_id: number | null;
  step: string;
  completed: number | null;
  total: number | null;
  error: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface InstalledModel {
  tag: string;
  size_bytes: number;
  registered: boolean;
}

export interface Conversation {
  id: number;
  title: string;
  model_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface Message {
  id: number;
  role: 'system' | 'user' | 'assistant';
  content: string;
  thinking: string | null;
  model_tag: string | null;
  sources?: Source[] | null; // documents cités ([1], [2]…)
  created_at: string;
}

export interface ConversationDetail extends Conversation {
  messages: Message[];
}

// Événements SSE
export type ChatEvent =
  | { type: 'start'; model: { id: number; tag: string; display_name: string }; title: string }
  | { type: 'sources'; sources: Source[] }
  | { type: 'notice'; message: string }
  | { type: 'status'; message: string } // étape avant le 1er mot (chargement, lecture…)
  | { type: 'thinking'; content: string }
  | { type: 'token'; content: string }
  | { type: 'done'; message_id: number }
  | { type: 'error'; message: string };
