import RefreshRoundedIcon from '@mui/icons-material/RefreshRounded';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import Divider from '@mui/material/Divider';
import Link from '@mui/material/Link';
import Paper from '@mui/material/Paper';
import Radio from '@mui/material/Radio';
import Skeleton from '@mui/material/Skeleton';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { activateProvider, pullMissingModels } from '../../api/endpoints';
import type { Download, Provider } from '../../api/types';
import { isActiveDownload } from '../../api/useDownloads';
import { errorMessage, useNotify } from '../../stores/notify';
import ConfirmDialog from '../common/ConfirmDialog';
import DownloadList from './DownloadList';

interface Props {
  providers: Provider[] | undefined;
  downloads: Download[];
  refreshing: boolean;
  onRefresh: () => void;
}

/** Choix du serveur utilisé par Jarvis + modèles manquants à télécharger. */
export default function PrimaryServerCard({ providers, downloads, refreshing, onRefresh }: Props) {
  const queryClient = useQueryClient();
  const notify = useNotify((s) => s.notify);
  const [target, setTarget] = useState<Provider | null>(null);

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['admin', 'providers'] });
    queryClient.invalidateQueries({ queryKey: ['admin', 'models'] });
    queryClient.invalidateQueries({ queryKey: ['admin', 'downloads'] });
    queryClient.invalidateQueries({ queryKey: ['models'] });
  };

  const activate = useMutation({
    mutationFn: (p: Provider) => activateProvider(p.id),
    onSuccess: ({ provider }) => {
      const missing = provider.missing_models?.length ?? 0;
      notify(
        missing
          ? `Jarvis utilise maintenant « ${provider.name} ». ${missing} modèle(s) à télécharger.`
          : `Jarvis utilise maintenant « ${provider.name} ».`,
        missing ? 'info' : 'success',
      );
      setTarget(null);
      invalidate();
    },
    onError: (err) => notify(errorMessage(err), 'error'),
  });

  const pullMissing = useMutation({
    mutationFn: (p: Provider) => pullMissingModels(p.id),
    onSuccess: (jobs) => {
      notify(`${jobs.length} téléchargement(s) lancé(s) : ils continuent même si tu fermes la page.`, 'success');
      invalidate();
    },
    onError: (err) => notify(errorMessage(err), 'error'),
  });

  const primary = providers?.find((p) => p.is_primary);
  const choices = providers?.filter((p) => p.is_active || p.is_primary) ?? [];
  const primaryDownloads = downloads.filter((d) => d.provider_id === primary?.id);
  const downloadingTags = new Set(primaryDownloads.filter(isActiveDownload).map((d) => d.tag));
  const missing = primary?.missing_models ?? [];
  const toDownload = missing.filter((m) => !downloadingTags.has(m.tag));

  return (
    <Paper variant="outlined" sx={{ p: { xs: 2, sm: 3 }, mb: 4 }}>
      <Stack direction="row" sx={{ alignItems: 'flex-start', gap: 2 }}>
        <Box sx={{ flex: 1 }}>
          <Typography variant="h6" sx={{ fontWeight: 700 }}>
            Serveur utilisé par Jarvis
          </Typography>
          <Typography variant="body2" color="text.secondary">
            Les modèles tournent sur ce serveur. Basculer y rattache tous les modèles.
          </Typography>
        </Box>
        <Button
          size="small"
          startIcon={<RefreshRoundedIcon />}
          onClick={onRefresh}
          loading={refreshing}
        >
          Actualiser
        </Button>
      </Stack>

      <Stack spacing={1.5} sx={{ mt: 2.5 }}>
        {!providers &&
          [0, 1].map((i) => <Skeleton key={i} variant="rounded" height={72} />)}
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
              {!p.online && p.config_key === 'host' && (
                <Typography variant="body2" sx={{ mt: 0.75 }}>
                  Pour l'activer : installe{' '}
                  <Link href="https://ollama.com/download" target="_blank" rel="noreferrer">
                    l'application Ollama pour Mac
                  </Link>
                  , ouvre-la, puis clique sur « Actualiser ».
                </Typography>
              )}
            </Box>
          </Paper>
        ))}
      </Stack>

      {primary && (
        <Box sx={{ mt: 2.5 }}>
          {!primary.online ? (
            <Alert severity="error">
              « {primary.name} » est injoignable : Jarvis ne peut pas répondre. Relance-le, ou
              bascule sur un autre serveur.
            </Alert>
          ) : toDownload.length > 0 ? (
            <Alert
              severity="warning"
              action={
                <Button
                  color="inherit"
                  size="small"
                  variant="outlined"
                  loading={pullMissing.isPending}
                  onClick={() => pullMissing.mutate(primary)}
                  sx={{ whiteSpace: 'nowrap' }}
                >
                  Les télécharger
                </Button>
              }
            >
              {toDownload.length === 1
                ? '1 modèle n’est pas encore sur ce serveur : '
                : `${toDownload.length} modèles ne sont pas encore sur ce serveur : `}
              <b>{toDownload.map((m) => m.display_name).join(', ')}</b>
            </Alert>
          ) : missing.length === 0 && primaryDownloads.every((d) => !isActiveDownload(d)) ? (
            <Alert severity="success">Tous les modèles activés sont prêts sur ce serveur.</Alert>
          ) : null}
        </Box>
      )}

      {downloads.length > 0 && (
        <>
          <Divider sx={{ my: 2.5 }} />
          <Typography variant="subtitle2" sx={{ mb: 1.5 }}>
            Téléchargements
          </Typography>
          <DownloadList downloads={downloads} />
        </>
      )}

      <ConfirmDialog
        open={!!target}
        title={`Utiliser « ${target?.name ?? ''} » ?`}
        confirmLabel="Basculer"
        loading={activate.isPending}
        onClose={() => setTarget(null)}
        onConfirm={() => target && activate.mutate(target)}
      >
        Les modèles de « {primary?.name} » seront rattachés à « {target?.name} ». S'ils n'y sont
        pas encore, tu pourras les télécharger juste après. Les conversations sont conservées.
      </ConfirmDialog>
    </Paper>
  );
}
