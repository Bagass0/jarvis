// Base de connaissances (RAG) et pièces jointes — voir backend/app/api/routes/library.py
import { api, authHeaders } from './client';

export type DocumentStatus = 'queued' | 'processing' | 'ready' | 'empty' | 'error';

export interface DocumentInfo {
  id: number;
  path: string;
  filename: string;
  extension: string;
  size_bytes: number;
  status: DocumentStatus;
  error: string | null;
  page_count: number | null;
  chunk_count: number;
  char_count: number;
  uploaded_by: number | null;
  file_modified_at: string | null;
  created_at: string;
  indexed_at: string | null;
  source_id: number | null; // synchronisé depuis un NAS : géré par la synchronisation
}

export interface UploadResult {
  added: DocumentInfo[];
  duplicates: string[];
  skipped: { path: string; reason: string }[];
}

export interface LibraryStats {
  documents: number;
  size_bytes: number;
  chunks: number;
  ready: number;
  pending: number;
  empty: number;
  errors: number;
  embedding_model: string | null;
  outdated: number;
}

export interface SearchHit {
  document_id: number;
  filename: string;
  path: string;
  location: string;
  content: string;
  score: number;
  similarity: number | null;
  keyword: boolean;
}

/** Source citée dans une réponse du chat ([1], [2]…) : un document… */
export interface DocumentSource {
  n: number;
  kind?: 'document';
  document_id: number;
  name: string;
  path: string;
  location: string;
  scope: 'library' | 'conversation';
}

/** … ou une page trouvée sur Internet. */
export interface WebSource {
  n: number;
  kind: 'web';
  name: string; // titre de la page
  url: string;
  site: string;
}

export type Source = DocumentSource | WebSource;

/** Fichier à envoyer, avec son chemin relatif (envoi de dossiers). */
export interface FileToSend {
  file: File;
  path: string;
}

export const isPending = (d: DocumentInfo) => d.status === 'queued' || d.status === 'processing';

// ---------------------------------------------------------------- base de connaissances
export const fetchLibraryDocuments = () => api<DocumentInfo[]>('/library/documents');
export const fetchLibraryStats = () => api<LibraryStats>('/library/stats');

export function uploadLibraryFiles(files: FileToSend[], folder: string) {
  const form = new FormData();
  for (const { file, path } of files) {
    form.append('files', file, file.name);
    form.append('paths', path);
    form.append('modified', String(file.lastModified || ''));
  }
  form.append('folder', folder);
  return api<UploadResult>('/library/documents', { method: 'POST', form });
}

export const deleteLibraryDocument = (id: number) =>
  api<void>(`/library/documents/${id}`, { method: 'DELETE' });
export const deleteLibraryFolder = (path: string) =>
  api<void>('/library/folders/delete', { json: { path } });
export const reindexDocument = (id: number) =>
  api<DocumentInfo>(`/library/documents/${id}/reindex`, { method: 'POST' });
export const reindexLibrary = (onlyOutdated: boolean) =>
  api<{ queued: number }>('/library/reindex', { json: { only_outdated: onlyOutdated } });
export const searchLibrary = (query: string, limit = 8) =>
  api<SearchHit[]>('/library/search', { json: { query, limit } });

// ---------------------------------------------------------------- pièces jointes du chat
export const fetchAttachments = (conversationId: number) =>
  api<DocumentInfo[]>(`/conversations/${conversationId}/attachments`);

export function uploadAttachments(conversationId: number, files: File[]) {
  const form = new FormData();
  for (const file of files) {
    form.append('files', file, file.name);
    form.append('modified', String(file.lastModified || ''));
  }
  return api<UploadResult>(`/conversations/${conversationId}/attachments`, { method: 'POST', form });
}

export const deleteAttachment = (conversationId: number, id: number) =>
  api<void>(`/conversations/${conversationId}/attachments/${id}`, { method: 'DELETE' });

/** Ouvre le fichier d'origine dans un nouvel onglet (le lien a besoin du jeton de connexion). */
export async function openDocument(id: number): Promise<void> {
  const tab = window.open('', '_blank'); // ouvert tout de suite : évite le blocage des pop-ups
  try {
    const response = await fetch(`/api/documents/${id}/file`, { headers: authHeaders() });
    if (!response.ok) throw new Error(`Erreur ${response.status}`);
    const url = URL.createObjectURL(await response.blob());
    if (tab) tab.location.href = url;
    else window.location.href = url;
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } catch (err) {
    tab?.close();
    throw err;
  }
}
