import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import { useInfiniteQuery } from '@tanstack/react-query';
import { useState } from 'react';

import { type EventLevel, fetchEvents } from '../../api/monitoring';
import { formatDateTime } from './format';
import { EVENT_LABEL, eventTone, StatusBadge } from './StatusBadge';

/** Journal d'événements, filtrable par niveau, avec chargement des plus anciens. */
export default function EventLog() {
  const [level, setLevel] = useState<EventLevel | null>(null);
  const query = useInfiniteQuery({
    queryKey: ['admin', 'monitoring', 'events', level],
    queryFn: ({ pageParam }) => fetchEvents(level, pageParam),
    initialPageParam: undefined as number | undefined,
    getNextPageParam: (last) => (last.length === 30 ? last[last.length - 1].id : undefined),
    refetchInterval: 30_000,
  });
  const events = query.data?.pages.flat() ?? [];

  return (
    <Paper variant="outlined" sx={{ p: 2 }}>
      <Stack
        direction={{ xs: 'column', sm: 'row' }}
        sx={{ justifyContent: 'space-between', gap: 1, mb: 1.5, alignItems: { sm: 'center' } }}
      >
        <Box>
          <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>
            Journal d'événements
          </Typography>
          <Typography variant="caption" color="text.secondary">
            Serveurs injoignables, démarrages, téléchargements, alertes mémoire et disque.
          </Typography>
        </Box>
        <ToggleButtonGroup
          size="small"
          exclusive
          value={level ?? 'all'}
          onChange={(_, value: EventLevel | 'all' | null) => value && setLevel(value === 'all' ? null : value)}
        >
          <ToggleButton value="all">Tout</ToggleButton>
          <ToggleButton value="error">Erreurs</ToggleButton>
          <ToggleButton value="warning">Alertes</ToggleButton>
          <ToggleButton value="info">Infos</ToggleButton>
        </ToggleButtonGroup>
      </Stack>

      {query.isSuccess && events.length === 0 && (
        <Typography variant="body2" color="text.secondary" sx={{ py: 2 }}>
          Aucun événement.
        </Typography>
      )}
      <Stack divider={<Box sx={{ borderTop: 1, borderColor: 'divider' }} />}>
        {events.map((e) => (
          <Stack
            key={e.id}
            direction={{ xs: 'column', sm: 'row' }}
            sx={{ py: 1, gap: { xs: 0.25, sm: 2 }, alignItems: { sm: 'center' } }}
          >
            <Typography
              variant="body2"
              color="text.secondary"
              sx={{ width: { sm: 130 }, flexShrink: 0, fontVariantNumeric: 'tabular-nums' }}
            >
              {formatDateTime(e.created_at)}
            </Typography>
            <Box sx={{ width: { sm: 110 }, flexShrink: 0 }}>
              <StatusBadge tone={eventTone(e.level)} label={EVENT_LABEL[e.level]} />
            </Box>
            <Typography variant="body2" sx={{ width: { sm: 160 }, flexShrink: 0, fontWeight: 600 }} noWrap>
              {e.source}
            </Typography>
            <Typography variant="body2" sx={{ flex: 1, minWidth: 0 }}>
              {e.message}
            </Typography>
          </Stack>
        ))}
      </Stack>
      {query.hasNextPage && (
        <Button
          size="small"
          sx={{ mt: 1 }}
          onClick={() => query.fetchNextPage()}
          loading={query.isFetchingNextPage}
        >
          Voir les plus anciens
        </Button>
      )}
    </Paper>
  );
}
