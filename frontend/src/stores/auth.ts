import { create } from 'zustand';
import { persist } from 'zustand/middleware';

import type { User, UserRole } from '../api/types';

interface AuthState {
  token: string | null;
  user: User | null;
  setSession: (token: string, user: User) => void;
  setUser: (user: User) => void;
  logout: () => void;
}

// Session conservée dans le navigateur (localStorage) entre deux visites.
export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      token: null,
      user: null,
      setSession: (token, user) => set({ token, user }),
      setUser: (user) => set({ user }),
      logout: () => set({ token: null, user: null }),
    }),
    { name: 'jarvis-auth' },
  ),
);

const ROLE_LEVEL: Record<UserRole, number> = { user: 0, admin: 1, superadmin: 2 };

export function hasRole(user: User | null, role: UserRole): boolean {
  return !!user && ROLE_LEVEL[user.role] >= ROLE_LEVEL[role];
}
