import RocketLaunchRoundedIcon from '@mui/icons-material/RocketLaunchRounded';
import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import LinearProgress from '@mui/material/LinearProgress';
import Typography from '@mui/material/Typography';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef } from 'react';

import { fetchLaunchStatus, launchModel } from '../../api/endpoints';
import type { AdminModel, LaunchStatus } from '../../api/types';
import { errorMessage } from '../../stores/notify';

/** Avancement du lancement d'un modèle de chat : rafraîchi toutes les 3 s pendant le lancement. */
export function useLaunchStatus() {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ['admin', 'launch'],
    queryFn: fetchLaunchStatus,
    refetchInterval: (q) => (q.state.data?.state === 'starting' ? 3000 : 30000),
  });
  // Modèle prêt : les listes (servi / pas servi, contexte) changent
  const previous = useRef<LaunchStatus['state']>(null);
  useEffect(() => {
    const state = query.data?.state ?? null;
    if (previous.current === 'starting' && state !== 'starting') {
      queryClient.invalidateQueries({ queryKey: ['admin', 'models'] });
      queryClient.invalidateQueries({ queryKey: ['admin', 'providers'] });
      queryClient.invalidateQueries({ queryKey: ['models'] });
    }
    previous.current = state;
  }, [query.data?.state, queryClient]);
  return query.data;
}

function minutesSince(since: number | null): string {
  if (!since) return '';
  const minutes = Math.floor((Date.now() / 1000 - since) / 60);
  return minutes < 1 ? '' : ` (depuis ${minutes} min)`;
}

/** Bandeau : lancement en cours, ou dernier lancement en erreur. */
export function LaunchBanner({ status, models }: { status: LaunchStatus | undefined; models: AdminModel[] }) {
  if (!status?.available || (status.state !== 'starting' && status.state !== 'error')) return null;
  const name = models.find((m) => status.names.includes(m.tag))?.display_name ?? status.names[0] ?? 'le modèle';
  if (status.state === 'error') {
    return (
      <Alert severity="error" sx={{ mb: 2 }}>
        Le lancement de « {name} » a échoué{minutesSince(status.since)} : {status.message || 'erreur inconnue'}.
        Nouvel essai automatique toutes les 30 s ; tu peux aussi relancer un autre modèle.
      </Alert>
    );
  }
  return (
    <Alert severity="info" icon={<RocketLaunchRoundedIcon />} sx={{ mb: 2, '& .MuiAlert-message': { width: '100%' } }}>
      Lancement de « {name} »{minutesSince(status.since)} : téléchargement des fichiers au premier lancement
      (plusieurs Go, quelques minutes), puis chargement en mémoire. Le chat utilise le nouveau modèle dès
      qu'il est prêt.
      <LinearProgress sx={{ my: 1 }} />
      <Typography variant="caption" color="text.secondary" component="div" sx={{ wordBreak: 'break-all' }}>
        {status.message}
      </Typography>
    </Alert>
  );
}

/** Confirmation avant de lancer un modèle à la place du modèle de chat en cours. */
export function LaunchDialog({
  model,
  status,
  models,
  onClose,
  onLaunched,
}: {
  model: AdminModel | null;
  status: LaunchStatus | undefined;
  models: AdminModel[];
  onClose: () => void;
  onLaunched: () => void;
}) {
  const queryClient = useQueryClient();
  const launch = useMutation({
    mutationFn: (id: number) => launchModel(id),
    onSuccess: (next) => {
      queryClient.setQueryData(['admin', 'launch'], next);
      onLaunched();
    },
  });
  const current = models.filter((m) => status?.names.includes(m.tag)).map((m) => m.display_name);
  const machine = status?.machine_memory_gb;
  const tooBig = !!model?.memory_gb && !!machine && model.memory_gb > machine;
  return (
    <Dialog open={!!model} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>Lancer « {model?.display_name} » sur cette machine ?</DialogTitle>
      <DialogContent>
        <Typography variant="body2" sx={{ mb: 1.5 }}>
          Il remplace le modèle de chat en cours{current.length ? ` (${current.join(', ')})` : ''}, qui est
          seulement <b>arrêté</b> : ses fichiers restent sur le disque, tu pourras le relancer de la même façon.
          Au premier lancement, les fichiers du modèle se téléchargent : compte quelques minutes.
        </Typography>
        {model?.memory_gb != null && (
          <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
            Mémoire nécessaire : ~{model.memory_gb} Go
            {machine ? ` · cette machine : ${machine} Go` : ''}.
          </Typography>
        )}
        {tooBig && (
          <Alert severity="warning" sx={{ mb: 1 }}>
            Cette machine n'a pas assez de mémoire pour ce modèle : il risque d'être très lent, de ralentir
            toute la machine, ou de ne pas démarrer. Tu peux le lancer quand même.
          </Alert>
        )}
        {launch.error && <Alert severity="error">{errorMessage(launch.error)}</Alert>}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Annuler</Button>
        <Button
          variant="contained"
          color={tooBig ? 'warning' : 'primary'}
          startIcon={<RocketLaunchRoundedIcon />}
          disabled={launch.isPending}
          onClick={() => model && launch.mutate(model.id)}
        >
          {tooBig ? 'Lancer quand même' : 'Lancer'}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
