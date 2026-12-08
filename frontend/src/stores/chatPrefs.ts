import { create } from 'zustand';
import { persist } from 'zustand/middleware';

/** Internet : jamais / le modèle décide / avant chaque réponse. */
export type WebMode = 'off' | 'auto' | 'always';

interface ChatPrefs {
  webMode: WebMode; // « Internet » (Auto par défaut ; sans effet si le modèle ne sait pas décider)
  setWebMode: (value: WebMode) => void;
  thinking: boolean; // bouton « Réflexion » : le modèle raisonne avant de répondre (plus lent, plus juste)
  setThinking: (value: boolean) => void;
}

/** Préférences du chat, mémorisées dans le navigateur. */
export const useChatPrefs = create<ChatPrefs>()(
  persist(
    (set) => ({
      webMode: 'auto',
      setWebMode: (webMode) => set({ webMode }),
      thinking: false,
      setThinking: (thinking) => set({ thinking }),
    }),
    // v1 : passage d'« Internet » à Auto par défaut (les anciens navigateurs avaient « Désactivé »)
    { name: 'jarvis-chat-prefs', version: 1, migrate: () => ({ webMode: 'auto', thinking: false }) as ChatPrefs },
  ),
);
