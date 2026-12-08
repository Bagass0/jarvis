import Inventory2RoundedIcon from '@mui/icons-material/Inventory2Rounded';
import RefreshRoundedIcon from '@mui/icons-material/RefreshRounded';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import Paper from '@mui/material/Paper';
import Radio from '@mui/material/Radio';
import Skeleton from '@mui/material/Skeleton';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { activateProvider } from '../../api/endpoints';
import type { Provider } from '../../api/types';
import { errorMessage, useNotify } from '../../stores/notify';
import ConfirmDialog from '../common/ConfirmDialog';

interface Props {
  providers: Provider[] | undefined;
  refreshing: boolean;
  onRefresh: () => void;
}

/** Modèles servis par un serveur (ses instances vLLM). */
function ServerModels({ provider }: { provider: Provider }) {
  const models = provider.installed_models;
  return (
    <Box sx={{ mt: 1, p: 1, borderRadius: 1, bgcolor: 'action.hover' }} onClick={(e) => e.stopPropagation()}>
      <Stack direction="row" sx={{ gap: 1, alignItems: 'flex-start' }}>
        <Inventory2RoundedIcon sx={{ fontSize: 18, color: 'text.secondary', mt: 0.25 }} />
        <Box sx={{ minWidth: 0 }}>
          <Typography variant="body2">
            {models == null ? (
              'Modèles servis : inconnus tant que le serveur est hors ligne.'
            ) : models.length === 0 ? (
              <b>Aucun modèle servi par ce serveur.</b>
            ) : (
              <b>
                {models.length} modèle{models.length > 1 ? 's' : ''} servi{models.length > 1 ? 's' : ''}
              </b>
            )}
          </Typography>
          {models && models.length > 0 && (
            <Stack direction="row" sx={{ gap: 0.75, flexWrap: 'wrap', mt: 1 }}>
              {models.map((m) => (
                <Chip key={m.tag} size="small" variant="outlined" label={m.tag} />
              ))}
            </Stack>
          )}
        </Box>
      </Stack>
    </Box>
  );
}

/** Choix du serveur utilisé par Jarvis et modèles activés qu'il ne sert pas. */
export default function PrimaryServerCard({ providers, refreshing, onRefresh }: Props) {
  const queryClient = useQueryClient();
  const notify = useNotify((s) => s.notify);
  const [target, setTarget] = useState<Provider | null>(null);

  const activate = useMutation({
    mutationFn: (p: Provider) => activateProvider(p.id),
    onSuccess: ({ provider }) => {
      notify(`Jarvis utilise maintenant « ${provider.name} ».`, 'success');
      setTarget(null);
      queryClient.invalidateQueries({ queryKey: ['admin', 'providers'] });
      queryClient.invalidateQueries({ queryKey: ['admin', 'models'] });
      queryClient.invalidateQueries({ queryKey: ['models'] });
    },
    onError: (err) => notify(errorMessage(err), 'error'),
  });

  const primary = providers?.find((p) => p.is_primary);
  const choices = providers?.filter((p) => p.is_active || p.is_primary) ?? [];
  const missing = primary?.missing_models ?? [];

  return (
    <Paper variant="outlined" sx={{ p: { xs: 2, sm: 3 }, mb: 4 }}>
      <Stack direction="row" sx={{ alignItems: 'flex-start', gap: 2 }}>
        <Box sx={{ flex: 1 }}>
          <Typography variant="h6" sx={{ fontWeight: 700 }}>
            Serveur utilisé par Jarvis
          </Typography>
          <Typography variant="body2" color="text.secondary">
            Les modèles tournent sur ce serveur (instances vLLM). Basculer y rattache tous les modèles et leurs
            réglages.
          </Typography>
        </Box>
        <Button size="small" startIcon={<RefreshRoundedIcon />} onClick={onRefresh} loading={refreshing}>
          Actualiser
        </Button>
      </Stack>

      <Stack spacing={1.5} sx={{ mt: 2.5 }}>
        {!providers && [0, 1].map((i) => <Skeleton key={i} variant="rounded" height={72} />)}
        {choices.map((p) => (
          <Paper
            key={p.id}
            variant="outlined"
            onClick={() => !p.is_primary && p.online && setTarget(p)}
            sx={{
              p: 1.5,
              display: 'flex',
              gap: 1,
              alignItems: 'flex-start',
              borderColor: p.is_primary ? 'primary.main' : 'divider',
              borderWidth: p.is_primary ? 2 : 1,
              cursor: !p.is_primary && p.online ? 'pointer' : 'default',
              '&:hover': !p.is_primary && p.online ? { bgcolor: 'action.hover' } : undefined,
            }}
          >
            <Radio
              checked={p.is_primary}
              disabled={!p.online && !p.is_primary}
              sx={{ mt: -0.5 }}
              slotProps={{ input: { 'aria-label': `Utiliser ${p.name}` } }}
            />
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Stack direction="row" sx={{ gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                <Typography sx={{ fontWeight: 600 }}>{p.name}</Typography>
                {p.online ? (
                  <Chip size="small" color="success" variant="outlined" label="En ligne" />
                ) : (
                  <Chip size="small" color="error" variant="outlined" label="Hors ligne" />
                )}
                {p.is_primary && <Chip size="small" color="primary" label="Utilisé" />}
              </Stack>
              <Typography variant="body2" color="text.secondary" sx={{ mt: 0.25 }}>
                {p.description || p.base_url}
              </Typography>
              <ServerModels provider={p} />
            </Box>
          </Paper>
        ))}
      </Stack>

      {primary && (
        <Box sx={{ mt: 2.5 }}>
          {!primary.online ? (
            <Alert severity="error">
              « {primary.name} » est injoignable : Jarvis ne peut pas répondre. Lance les instances vLLM (
              <code>make vllm</code> sur Mac), puis clique sur « Actualiser ».
            </Alert>
          ) : missing.length > 0 ? (
            <Alert severity="info">
              {missing.length === 1 ? '1 modèle activé n’est' : `${missing.length} modèles activés ne sont`} pas
              servi{missing.length > 1 ? 's' : ''} ici (prévu{missing.length > 1 ? 's' : ''} pour une autre machine,
              ou instance à lancer) : <b>{missing.map((m) => m.display_name).join(', ')}</b>
            </Alert>
          ) : (
            <Alert severity="success">Tous les modèles activés sont servis par ce serveur.</Alert>
          )}
        </Box>
      )}

      <ConfirmDialog
        open={!!target}
        title={`Utiliser « ${target?.name ?? ''} » ?`}
        confirmLabel="Basculer"
        loading={activate.isPending}
        onClose={() => setTarget(null)}
        onConfirm={() => target && activate.mutate(target)}
      >
        Les modèles de « {primary?.name} » et leurs réglages seront rattachés à « {target?.name} ». Ceux que «{' '}
        {target?.name} » ne sert pas resteront indisponibles tant que leur instance n'y est pas lancée. Les
        conversations sont conservées.
      </ConfirmDialog>
    </Paper>
  );
}
