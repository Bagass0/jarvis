import { api } from './client';
import type {
  ActivationResult,
  AdminModel,
  Conversation,
  ConversationDetail,
  DefaultKind,
  InstalledModel,
  LaunchStatus,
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
/** Conversations, la plus récente d'abord ; `q` : titre ou messages contenant ce texte. */
export const fetchConversations = (q?: string) =>
  api<Conversation[]>(q ? `/conversations?q=${encodeURIComponent(q)}` : '/conversations');
export const fetchConversation = (id: number) => api<ConversationDetail>(`/conversations/${id}`);
export const createConversation = (payload: { title?: string; model_id?: number | null }) =>
  api<Conversation>('/conversations', { json: payload });
export const updateConversation = (id: number, payload: { title?: string; model_id?: number; pinned?: boolean }) =>
  api<Conversation>(`/conversations/${id}`, { method: 'PATCH', json: payload });
export const deleteConversation = (id: number) =>
  api<void>(`/conversations/${id}`, { method: 'DELETE' });
/** Nouvelle conversation reprenant celle-ci jusqu'à un message (et sa réponse). */
export const forkConversation = (id: number, messageId: number) =>
  api<Conversation>(`/conversations/${id}/fork`, { method: 'POST', json: { message_id: messageId } });
/** « Stop » : la réponse en cours s'arrête côté serveur (sa partie déjà écrite est gardée). */
export const stopAnswer = (id: number) => api<void>(`/conversations/${id}/stop`, { method: 'POST' });

// ---------------------------------------------------------------- admin : modèles
export const fetchAdminModels = () => api<AdminModel[]>('/admin/models');
export const fetchLaunchStatus = () => api<LaunchStatus>('/admin/models/launch');
export const launchModel = (id: number) => api<LaunchStatus>(`/admin/models/${id}/launch`, { method: 'POST' });
export const createAdminModel = (payload: ModelCreatePayload) =>
  api<AdminModel>('/admin/models', { json: payload });
export const updateAdminModel = (id: number, payload: ModelUpdatePayload) =>
  api<AdminModel>(`/admin/models/${id}`, { method: 'PATCH', json: payload });
export const deleteAdminModel = (id: number) =>
  api<void>(`/admin/models/${id}`, { method: 'DELETE' });
export const setDefaultModel = (id: number, kind: DefaultKind) =>
  api<AdminModel>(`/admin/models/${id}/default`, { json: { kind } });
export const refreshAdminModel = (id: number) =>
  api<AdminModel>(`/admin/models/${id}/refresh`, { method: 'POST' });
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
