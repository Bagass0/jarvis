import { create } from 'zustand';
import { persist } from 'zustand/middleware';

interface ChatPrefs {
  useLibrary: boolean; // « Utiliser la base de connaissances » (activé par défaut)
  setUseLibrary: (value: boolean) => void;
}

/** Préférences du chat, mémorisées dans le navigateur. */
export const useChatPrefs = create<ChatPrefs>()(
  persist(
    (set) => ({
      useLibrary: true,
      setUseLibrary: (useLibrary) => set({ useLibrary }),
    }),
    { name: 'jarvis-chat-prefs' },
  ),
);
