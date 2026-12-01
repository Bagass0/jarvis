// Client HTTP : ajoute le jeton, transforme les erreurs, lit les flux SSE.
import { useAuthStore } from '../stores/auth';

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export function authHeaders(): Record<string, string> {
  const token = useAuthStore.getState().token;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function toApiError(response: Response): Promise<ApiError> {
  let message = `Erreur ${response.status}`;
  try {
    const data: unknown = await response.json();
    const detail = (data as { detail?: unknown }).detail;
    if (typeof detail === 'string') message = detail;
    else if (Array.isArray(detail)) {
      message = detail.map((d: { msg?: string }) => d.msg ?? '').filter(Boolean).join(' · ');
    }
  } catch {
    // réponse non JSON : on garde le message générique
  }
  if (response.status === 401) useAuthStore.getState().logout();
  return new ApiError(response.status, message);
}

interface RequestOptions {
  method?: string;
  json?: unknown;
  form?: URLSearchParams | FormData; // FormData : envoi de fichiers (multipart)
  signal?: AbortSignal;
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers = authHeaders();
  let body: BodyInit | undefined;
  if (options.json !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(options.json);
  } else if (options.form) {
    body = options.form;
  }
  const response = await fetch(`/api${path}`, {
    method: options.method ?? (body ? 'POST' : 'GET'),
    headers,
    body,
    signal: options.signal,
  });
  if (!response.ok) throw await toApiError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** Envoie une requête POST et lit la réponse comme un flux Server-Sent Events. */
export async function* streamSSE<T>(
  path: string,
  json: unknown,
  signal?: AbortSignal,
): AsyncGenerator<T> {
  const response = await fetch(`/api${path}`, {
    method: 'POST',
    headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify(json ?? {}),
    signal,
  });
  if (!response.ok || !response.body) throw await toApiError(response);

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    let separator = buffer.indexOf('\n\n');
    while (separator !== -1) {
      const raw = buffer.slice(0, separator);
      buffer = buffer.slice(separator + 2);
      const data = raw
        .split('\n')
        .filter((line) => line.startsWith('data:'))
        .map((line) => line.slice(5).trimStart())
        .join('\n');
      if (data) yield JSON.parse(data) as T;
      separator = buffer.indexOf('\n\n');
    }
  }
}
