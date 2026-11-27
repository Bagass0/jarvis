import { useQuery } from '@tanstack/react-query';
import { useEffect, type ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router';

import { fetchMe } from '../../api/endpoints';
import type { UserRole } from '../../api/types';
import { hasRole, useAuthStore } from '../../stores/auth';

/** Redirige vers /login si personne n'est connecté, et resynchronise le profil (rôle…). */
export function RequireAuth({ children }: { children: ReactNode }) {
  const token = useAuthStore((s) => s.token);
  const setUser = useAuthStore((s) => s.setUser);
  const location = useLocation();
  const me = useQuery({ queryKey: ['me', token], queryFn: fetchMe, enabled: !!token });

  useEffect(() => {
    if (me.data) setUser(me.data);
  }, [me.data, setUser]);

  if (!token) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return children;
}

/** Affiche le contenu seulement si l'utilisateur a le rôle requis. */
export function RequireRole({ role, children }: { role: UserRole; children: ReactNode }) {
  const user = useAuthStore((s) => s.user);
  if (!hasRole(user, role)) return <Navigate to="/chat" replace />;
  return children;
}
