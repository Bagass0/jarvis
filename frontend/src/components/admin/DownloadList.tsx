import CheckCircleRoundedIcon from '@mui/icons-material/CheckCircleRounded';
import CloseRoundedIcon from '@mui/icons-material/CloseRounded';
import ErrorRoundedIcon from '@mui/icons-material/ErrorRounded';
import Box from '@mui/material/Box';
import IconButton from '@mui/material/IconButton';
import LinearProgress from '@mui/material/LinearProgress';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { useMutation, useQueryClient } from '@tanstack/react-query';

import { cancelDownload } from '../../api/endpoints';
import type { Download } from '../../api/types';
import { downloadPercent, isActiveDownload } from '../../api/useDownloads';
import { errorMessage, useNotify } from '../../stores/notify';
import { formatBytes } from '../../utils/format';

function stepLabel(d: Download): string {
  if (d.status === 'queued') return 'En attente…';
  if (d.step.startsWith('pulling manifest')) return 'Préparation…';
  if (d.step.startsWith('pulling')) {
    return d.total ? `${formatBytes(d.completed)} / ${formatBytes(d.total)}` : 'Téléchargement…';
  }
  if (d.step.startsWith('verifying')) return 'Vérification…';
  if (d.step.startsWith('writing') || d.step === 'success') return 'Finalisation…';
  return d.step || 'Téléchargement…';
}

/** Liste des téléchargements (en cours, puis terminés récemment). */
export default function DownloadList({ downloads }: { downloads: Download[] }) {
  const queryClient = useQueryClient();
  const notify = useNotify((s) => s.notify);
  const cancel = useMutation({
    mutationFn: (id: number) => cancelDownload(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['admin', 'downloads'] }),
    onError: (err) => notify(errorMessage(err), 'error'),
  });

  if (downloads.length === 0) return null;
  const sorted = [...downloads].sort(
    (a, b) => Number(isActiveDownload(b)) - Number(isActiveDownload(a)) || a.id - b.id,
  );

  return (
    <Stack spacing={1.5}>
      {sorted.map((d) => {
        const percent = downloadPercent(d);
        return (
          <Box key={d.id}>
            <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 0.5 }}>
              <Typography variant="body2" sx={{ fontWeight: 600, flex: 1, minWidth: 0 }} noWrap>
                {d.tag}
                <Typography component="span" variant="caption" color="text.secondary">
                  {' '}
                  → {d.provider_name}
                </Typography>
              </Typography>
              {isActiveDownload(d) ? (
                <>
                  <Typography variant="caption" color="text.secondary" noWrap>
                    {stepLabel(d)}
                    {percent !== null && ` · ${percent.toFixed(0)} %`}
                  </Typography>
                  <Tooltip title="Annuler (les morceaux déjà reçus sont gardés)">
                    <IconButton size="small" onClick={() => cancel.mutate(d.id)} aria-label="Annuler">
                      <CloseRoundedIcon fontSize="small" />
                    </IconButton>
                  </Tooltip>
                </>
              ) : d.status === 'done' ? (
                <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center', color: 'success.main' }}>
                  <CheckCircleRoundedIcon fontSize="small" />
                  <Typography variant="caption">Prêt</Typography>
                </Stack>
              ) : d.status === 'error' ? (
                <Tooltip title={d.error ?? ''}>
                  <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center', color: 'error.main' }}>
                    <ErrorRoundedIcon fontSize="small" />
                    <Typography variant="caption" noWrap sx={{ maxWidth: 260 }}>
                      {d.error ?? 'Échec'}
                    </Typography>
                  </Stack>
                </Tooltip>
              ) : (
                <Typography variant="caption" color="text.secondary">
                  Annulé
                </Typography>
              )}
            </Stack>
            {isActiveDownload(d) && (
              <LinearProgress
                variant={percent === null ? 'indeterminate' : 'determinate'}
                value={percent ?? 0}
              />
            )}
          </Box>
        );
      })}
    </Stack>
  );
}
