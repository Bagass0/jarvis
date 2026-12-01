import AddRoundedIcon from '@mui/icons-material/AddRounded';
import CheckCircleRoundedIcon from '@mui/icons-material/CheckCircleRounded';
import DeleteOutlineRoundedIcon from '@mui/icons-material/DeleteOutlineRounded';
import EditRoundedIcon from '@mui/icons-material/EditRounded';
import ErrorRoundedIcon from '@mui/icons-material/ErrorRounded';
import HourglassEmptyRoundedIcon from '@mui/icons-material/HourglassEmptyRounded';
import LanRoundedIcon from '@mui/icons-material/LanRounded';
import SyncRoundedIcon from '@mui/icons-material/SyncRounded';
import WarningRoundedIcon from '@mui/icons-material/WarningRounded';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import IconButton from '@mui/material/IconButton';
import LinearProgress from '@mui/material/LinearProgress';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';

import { deleteSource, fetchSources, intervalLabel, type SyncSource, syncSourceNow } from '../../api/sources';
import { hasRole, useAuthStore } from '../../stores/auth';
import { errorMessage, useNotify } from '../../stores/notify';
import { formatRelative } from '../../utils/format';
import ConfirmDialog from '../common/ConfirmDialog';
import SourceDialog from './SourceDialog';

const plural = (n: number, word: string) => `${n.toLocaleString('fr-FR')} ${word}${n > 1 ? 's' : ''}`;

function StatusChip({ source }: { source: SyncSource }) {
  if (source.job?.status === 'running')
    return <Chip size="small" color="info" icon={<SyncRoundedIcon />} label="Synchronisation…" />;
  if (source.job) return <Chip size="small" icon={<HourglassEmptyRoundedIcon />} label="En attente" />;
  switch (source.last_status) {
    case 'ok':
      return <Chip size="small" color="success" variant="outlined" icon={<CheckCircleRoundedIcon />} label="À jour" />;
    case 'warning':
      return <Chip size="small" color="warning" variant="outlined" icon={<WarningRoundedIcon />} label="À vérifier" />;
    case 'error':
      return <Chip size="small" color="error" variant="outlined" icon={<ErrorRoundedIcon />} label="Erreur" />;
    default:
      return <Chip size="small" variant="outlined" label="Jamais synchronisé" />;
  }
}

function LastChanges({ source }: { source: SyncSource }) {
  const s = source.last_stats;
  const parts = [
    s.added ? `${s.added} ajouté${s.added > 1 ? 's' : ''}` : '',
    s.updated ? `${s.updated} modifié${s.updated > 1 ? 's' : ''}` : '',
    s.removed ? `${s.removed} retiré${s.removed > 1 ? 's' : ''}` : '',
  ].filter(Boolean);
  const problems = [...(s.errors ?? []), ...(s.skipped ?? []).map((x) => `${x.path} : ${x.reason}`)];
  if (!source.last_sync_at || source.last_status === 'error') return null;
  return (
    <Typography variant="caption" color="text.secondary" component="div">
      Dernier passage : {parts.length ? parts.join(' · ') : 'aucun changement'}
      {s.unsupported ? ` · ${plural(s.unsupported, 'fichier')} d'un format non lu (images, vidéos…)` : ''}
      {problems.length > 0 && (
        <Tooltip title={<Box component="ul" sx={{ m: 0, pl: 2 }}>{problems.slice(0, 10).map((p) => <li key={p}>{p}</li>)}</Box>}>
          <Box component="span" sx={{ color: 'warning.main', textDecoration: 'underline dotted', cursor: 'help' }}>
            {` · ${plural(problems.length, 'élément')} non lu${problems.length > 1 ? 's' : ''}`}
          </Box>
        </Tooltip>
      )}
      {s.removal_skipped ? ` · ${s.removal_skipped}` : ''}
    </Typography>
  );
}

/** NAS et partages réseau relus automatiquement (gestion réservée aux admins). */
export default function SyncSourcesPanel() {
  const user = useAuthStore((s) => s.user);
  const isAdmin = hasRole(user, 'admin');
  const queryClient = useQueryClient();
  const notify = useNotify((s) => s.notify);
  const [editing, setEditing] = useState<SyncSource | 'new' | null>(null);
  const [toDelete, setToDelete] = useState<SyncSource | null>(null);

  const sources = useQuery({
    queryKey: ['library', 'sources'],
    queryFn: fetchSources,
    refetchInterval: (q) => (q.state.data?.some((s) => s.job) ? 2000 : 30_000),
  });
  const active = sources.data?.some((s) => s.job) ?? false;

  // Pendant une synchronisation (et juste après), les documents arrivent : compteurs et liste suivent
  const wasActive = useRef(false);
  useEffect(() => {
    if (active || wasActive.current) {
      queryClient.invalidateQueries({ queryKey: ['library', 'stats'] });
      queryClient.invalidateQueries({ queryKey: ['library', 'documents'] });
    }
    wasActive.current = active;
  }, [sources.dataUpdatedAt, active, queryClient]);

  const refresh = () => queryClient.invalidateQueries({ queryKey: ['library'] });
  const syncNow = useMutation({
    mutationFn: (id: number) => syncSourceNow(id),
    onSuccess: refresh,
    onError: (err) => notify(errorMessage(err), 'error'),
  });
  const removal = useMutation({
    mutationFn: (id: number) => deleteSource(id),
    onSuccess: () => {
      notify('Source retirée de la base.', 'success');
      setToDelete(null);
      refresh();
    },
    onError: (err) => notify(errorMessage(err), 'error'),
  });

  const list = sources.data ?? [];
  if (!isAdmin && list.length === 0) return null;

  return (
    <Paper variant="outlined">
      <Stack
        direction={{ xs: 'column', sm: 'row' }}
        sx={{ p: 2, gap: 1.5, alignItems: { xs: 'stretch', sm: 'center' }, borderBottom: list.length ? 1 : 0, borderColor: 'divider' }}
      >
        <Stack direction="row" sx={{ gap: 1.5, alignItems: 'center', flex: 1, minWidth: 0 }}>
          <LanRoundedIcon color="primary" />
          <Box sx={{ minWidth: 0 }}>
            <Typography sx={{ fontWeight: 600 }}>Sources synchronisées</Typography>
            <Typography variant="body2" color="text.secondary">
              {list.length
                ? 'Relues automatiquement : les nouveaux fichiers et les modifications arrivent tout seuls.'
                : 'Relie un NAS ou un partage réseau : Jarvis le relira régulièrement, sans rien y modifier.'}
            </Typography>
          </Box>
        </Stack>
        {isAdmin && (
          <Button variant={list.length ? 'outlined' : 'contained'} startIcon={<AddRoundedIcon />} onClick={() => setEditing('new')} sx={{ flexShrink: 0, alignSelf: { xs: 'flex-start', sm: 'center' } }}>
            Ajouter un NAS
          </Button>
        )}
      </Stack>

      {list.map((source) => {
        const progress = source.job?.progress;
        const total = progress?.total ?? null;
        return (
          <Box key={source.id} sx={{ px: 2, py: 1.5, borderBottom: 1, borderColor: 'divider', '&:last-of-type': { borderBottom: 0 } }}>
            <Stack direction={{ xs: 'column', sm: 'row' }} sx={{ gap: 1.5, alignItems: { sm: 'center' } }}>
              <Box sx={{ flex: 1, minWidth: 0 }}>
                <Stack direction="row" sx={{ gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                  <Typography sx={{ fontWeight: 600 }}>{source.name}</Typography>
                  <StatusChip source={source} />
                  {!source.enabled && <Chip size="small" variant="outlined" label="Automatique désactivée" />}
                </Stack>
                <Typography variant="body2" color="text.secondary" sx={{ mt: 0.25 }}>
                  {isAdmin && source.host && (
                    <Box component="span" sx={{ fontFamily: 'monospace', fontSize: 13 }}>{`\\\\${source.host}\\${source.share}`} · </Box>
                  )}
                  {source.folders.length ? source.folders.map((f) => f.split('/').join(' › ')).join(', ') : 'tout le partage'}
                  {' · '}
                  {plural(source.documents, 'document')}
                  {' · '}
                  {source.enabled ? intervalLabel(source.interval_minutes) : 'à la demande'}
                  {source.last_sync_at && ` · dernier passage ${formatRelative(source.last_sync_at)}`}
                </Typography>
                <LastChanges source={source} />
              </Box>
              {isAdmin && (
                <Stack direction="row" sx={{ gap: 0.5, flexShrink: 0 }}>
                  <Button
                    size="small"
                    startIcon={<SyncRoundedIcon />}
                    disabled={!!source.job}
                    loading={syncNow.isPending && syncNow.variables === source.id}
                    onClick={() => syncNow.mutate(source.id)}
                  >
                    Synchroniser
                  </Button>
                  <Tooltip title="Modifier">
                    <IconButton size="small" onClick={() => setEditing(source)}>
                      <EditRoundedIcon fontSize="small" />
                    </IconButton>
                  </Tooltip>
                  <Tooltip title="Retirer cette source">
                    <IconButton size="small" onClick={() => setToDelete(source)}>
                      <DeleteOutlineRoundedIcon fontSize="small" />
                    </IconButton>
                  </Tooltip>
                </Stack>
              )}
            </Stack>
            {source.job?.status === 'running' && (
              <Box sx={{ mt: 1 }}>
                <LinearProgress
                  variant={total ? 'determinate' : 'indeterminate'}
                  value={total ? ((progress?.completed ?? 0) / total) * 100 : undefined}
                />
                <Typography variant="caption" color="text.secondary">
                  {progress?.status ?? 'Connexion au NAS…'}
                </Typography>
              </Box>
            )}
            {!source.job && source.last_status === 'error' && source.last_error && (
              <Alert severity="error" sx={{ mt: 1 }}>
                {source.last_error}
                {source.documents > 0 && ' Les documents déjà synchronisés restent disponibles.'}
              </Alert>
            )}
          </Box>
        );
      })}

      {editing && (
        <SourceDialog
          source={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={(saved) => {
            notify(editing === 'new' ? `« ${saved.name} » ajouté : première synchronisation lancée.` : 'Modifications enregistrées.', 'success');
            setEditing(null);
            refresh();
          }}
        />
      )}
      <ConfirmDialog
        open={!!toDelete}
        title="Retirer cette source ?"
        confirmLabel="Retirer"
        danger
        loading={removal.isPending}
        onClose={() => setToDelete(null)}
        onConfirm={() => toDelete && removal.mutate(toDelete.id)}
      >
        {`Les ${toDelete?.documents ?? 0} document(s) synchronisés depuis « ${toDelete?.name ?? ''} » seront retirés de la base. Rien n'est supprimé sur le NAS.`}
      </ConfirmDialog>
    </Paper>
  );
}
