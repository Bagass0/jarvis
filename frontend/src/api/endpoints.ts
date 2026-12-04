import { api } from './client';
import type {
  ActivationResult,
  AdminModel,
  Conversation,
  ConversationDetail,
  DefaultKind,
  Download,
  InstalledModel,
  ModelCreatePayload,
  ModelsResponse,
  ModelUpdatePayload,
  Provider,
  TokenResponse,
  User,
  UserRole,
} from './types';

// ---------------------------------------------------------------- auth
export const login = (email: string, password: string) =>
  api<TokenResponse>('/auth/login', {
    form: new URLSearchParams({ username: email, password }),
  });

export const fetchMe = () => api<User>('/auth/me');

// ---------------------------------------------------------------- chat
export const fetchModels = () => api<ModelsResponse>('/models');
/** Charge le modèle en mémoire dès qu'il est choisi : le premier message part sans attendre. */
export const loadModel = (id: number) => api<void>(`/models/${id}/load`, { method: 'POST' });
export const fetchConversations = () => api<Conversation[]>('/conversations');
export const fetchConversation = (id: number) => api<ConversationDetail>(`/conversations/${id}`);
export const createConversation = (payload: { title?: string; model_id?: number | null }) =>
  api<Conversation>('/conversations', { json: payload });
export const updateConversation = (id: number, payload: { title?: string; model_id?: number }) =>
  api<Conversation>(`/conversations/${id}`, { method: 'PATCH', json: payload });
export const deleteConversation = (id: number) =>
  api<void>(`/conversations/${id}`, { method: 'DELETE' });

// ---------------------------------------------------------------- admin : modèles
export const fetchAdminModels = () => api<AdminModel[]>('/admin/models');
export const createAdminModel = (payload: ModelCreatePayload) =>
  api<AdminModel>('/admin/models', { json: payload });
export const updateAdminModel = (id: number, payload: ModelUpdatePayload) =>
  api<AdminModel>(`/admin/models/${id}`, { method: 'PATCH', json: payload });
export const deleteAdminModel = (id: number, deleteFromServer: boolean) =>
  api<void>(`/admin/models/${id}?delete_from_server=${deleteFromServer}`, { method: 'DELETE' });
export const setDefaultModel = (id: number, kind: DefaultKind) =>
  api<AdminModel>(`/admin/models/${id}/default`, { json: { kind } });
export const refreshAdminModel = (id: number) =>
  api<AdminModel>(`/admin/models/${id}/refresh`, { method: 'POST' });
export const pullAdminModel = (id: number) =>
  api<Download>(`/admin/models/${id}/pull`, { method: 'POST' });

// ---------------------------------------------------------------- admin : téléchargements
export const fetchDownloads = () => api<Download[]>('/admin/downloads');
export const cancelDownload = (id: number) =>
  api<Download>(`/admin/downloads/${id}/cancel`, { method: 'POST' });

// ---------------------------------------------------------------- admin : serveurs
export const fetchProviders = () => api<Provider[]>('/admin/providers');
export const createProvider = (payload: { name: string; base_url: string }) =>
  api<Provider>('/admin/providers', { json: payload });
export const updateProvider = (
  id: number,
  payload: Partial<{ name: string; base_url: string; is_active: boolean }>,
) => api<Provider>(`/admin/providers/${id}`, { method: 'PATCH', json: payload });
export const deleteProvider = (id: number) =>
  api<void>(`/admin/providers/${id}`, { method: 'DELETE' });
export const activateProvider = (id: number) =>
  api<ActivationResult>(`/admin/providers/${id}/activate`, { method: 'POST' });
export const pullMissingModels = (id: number) =>
  api<Download[]>(`/admin/providers/${id}/pull-missing`, { method: 'POST' });
export const fetchInstalledModels = (providerId: number) =>
  api<InstalledModel[]>(`/admin/providers/${providerId}/installed`);

// ---------------------------------------------------------------- admin : utilisateurs
export const fetchUsers = () => api<User[]>('/admin/users');
export const createUser = (payload: {
  email: string;
  full_name: string;
  password: string;
  role: UserRole;
}) => api<User>('/admin/users', { json: payload });
export const updateUser = (
  id: number,
  payload: Partial<{ full_name: string; role: UserRole; is_active: boolean; password: string }>,
) => api<User>(`/admin/users/${id}`, { method: 'PATCH', json: payload });
