import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef } from 'react';

import { fetchDownloads } from './endpoints';
import type { Download } from './types';

export const isActiveDownload = (d: Download) => d.status === 'queued' || d.status === 'running';

export const downloadPercent = (d: Download): number | null =>
  d.total && d.completed != null ? (d.completed / d.total) * 100 : null;

/**
 * Téléchargements exécutés par le worker. Rafraîchi chaque seconde et demie tant qu'il y en a
 * un en cours ; quand l'un se termine, les modèles et serveurs sont rechargés.
 */
export function useDownloads(enabled = true) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ['admin', 'downloads'],
    queryFn: fetchDownloads,
    enabled,
    refetchInterval: (q) => (q.state.data?.some(isActiveDownload) ? 1500 : 10_000),
  });

  const activeIds = useRef<Set<number>>(new Set());
  useEffect(() => {
    if (!query.data) return;
    const nowActive = new Set(query.data.filter(isActiveDownload).map((d) => d.id));
    const finished = [...activeIds.current].some((id) => !nowActive.has(id));
    activeIds.current = nowActive;
    if (finished) {
      queryClient.invalidateQueries({ queryKey: ['admin', 'models'] });
      queryClient.invalidateQueries({ queryKey: ['admin', 'providers'] });
      queryClient.invalidateQueries({ queryKey: ['models'] });
    }
  }, [query.data, queryClient]);

  return query;
}
