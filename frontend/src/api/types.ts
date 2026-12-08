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
  think?: boolean | null;
}

/** Lancement d'un modèle de chat sur la machine (Administration › Modèles). */
export interface LaunchStatus {
  available: boolean; // lancement possible sur cette machine
  machine_memory_gb: number | null; // mémoire utilisable par les modèles (GPU NVIDIA, ou le Mac)
  state: 'starting' | 'ready' | 'error' | null;
  names: string[]; // noms servis par le modèle lancé
  weights: string | null;
  message: string; // dernière ligne utile du journal (téléchargement, chargement, erreur)
  since: number | null; // début de l'état, en secondes Unix
}

export interface AdminModel extends ChatModel {
  provider_id: number;
  provider_name: string;
  params: ModelParams;
  is_enabled: boolean;
  is_default_strong: boolean;
  is_default_fast: boolean;
  is_default_embedding: boolean;
  launchable: boolean; // « Lancer sur cette machine » possible
  memory_gb: number | null; // mémoire qu'il demande sur cette machine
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
  kind: 'vllm';
  base_url: string;
  description: string;
  is_active: boolean;
  is_primary: boolean; // serveur utilisé par Jarvis
  config_key: 'vllm' | null; // non null = géré par la configuration (.env)
  created_at: string;
  online: boolean | null;
  version: string | null;
  error: string | null;
  installed_count: number | null;
  installed_models: ServerModel[] | null; // modèles servis par CE serveur
  missing_models: MissingModel[] | null; // modèles activés que ce serveur ne sert pas
}

export interface ServerModel {
  tag: string;
}

export interface ActivationResult {
  provider: Provider;
  moved: number;
}

export interface InstalledModel {
  tag: string;
  registered: boolean;
}

export interface Conversation {
  id: number;
  title: string;
  model_id: number | null;
  created_at: string;
  updated_at: string;
  pinned_at: string | null; // épinglée en haut de la liste
}

export interface Message {
  id: number;
  role: 'system' | 'user' | 'assistant';
  content: string;
  thinking: string | null;
  model_tag: string | null;
  sources?: Source[] | null; // documents cités ([1], [2]…)
  files?: GeneratedFile[] | null; // fichiers fabriqués par Jarvis
  generating?: boolean; // réponse encore en cours d'écriture (contenu partiel)
  created_at: string;
}

/** Fichier fabriqué par Jarvis dans une réponse (téléchargé via …/messages/{id}/files/{n}). */
export interface GeneratedFile {
  format: 'pdf' | 'docx' | 'xlsx' | 'pptx';
  title: string;
}

export interface ConversationDetail extends Conversation {
  messages: Message[];
}

// Événements SSE
export type ChatEvent =
  | { type: 'start'; model: { id: number; tag: string; display_name: string }; title: string }
  | { type: 'sources'; sources: Source[] }
  | { type: 'files'; files: GeneratedFile[] }
  | { type: 'notice'; message: string }
  | { type: 'status'; message: string } // étape avant le 1er mot (chargement, lecture…)
  | { type: 'thinking'; content: string }
  | { type: 'token'; content: string }
  | { type: 'done'; message_id: number }
  | { type: 'error'; message: string };
