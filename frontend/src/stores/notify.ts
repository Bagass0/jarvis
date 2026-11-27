import { create } from 'zustand';

type Severity = 'success' | 'info' | 'warning' | 'error';

interface Notification {
  id: number;
  message: string;
  severity: Severity;
}

interface NotifyState {
  current: Notification | null;
  notify: (message: string, severity?: Severity) => void;
  close: () => void;
}

/** Notifications globales (affichées par <Notifier /> dans le layout). */
export const useNotify = create<NotifyState>()((set) => ({
  current: null,
  notify: (message, severity = 'info') => set({ current: { id: Date.now(), message, severity } }),
  close: () => set({ current: null }),
}));

export const errorMessage = (error: unknown): string =>
  error instanceof Error ? error.message : 'Une erreur inattendue est survenue.';
