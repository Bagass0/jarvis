import Box from '@mui/material/Box';
import LinearProgress from '@mui/material/LinearProgress';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableContainer from '@mui/material/TableContainer';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import Typography from '@mui/material/Typography';

import type { ModelFit, Verdict } from '../../api/monitoring';
import { formatBytes } from '../../utils/format';
import { formatMs, formatNumber } from './format';
import { StatusBadge, ToneIcon } from './StatusBadge';

const num = { fontVariantNumeric: 'tabular-nums' } as const;

/** « Faut-il faire évoluer la machine ? » : synthèse et recommandations. */
export function VerdictCard({ verdict }: { verdict: Verdict }) {
  return (
    <Paper variant="outlined" sx={{ p: { xs: 2, sm: 2.5 } }}>
      <Stack direction="row" sx={{ alignItems: 'center', gap: 1.5 }}>
        <ToneIcon tone={verdict.status} size={26} />
        <Box>
          <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 600, letterSpacing: 0.4 }}>
            FAUT-IL FAIRE ÉVOLUER LA MACHINE ?
          </Typography>
          <Typography sx={{ fontWeight: 700, fontSize: 18, lineHeight: 1.3 }}>{verdict.headline}</Typography>
        </Box>
      </Stack>

      {verdict.findings.length > 0 && (
        <Stack spacing={1.5} sx={{ mt: 2 }}>
          {verdict.findings.map((f) => (
            <Paper key={f.title} variant="outlined" sx={{ p: 1.5, bgcolor: 'transparent' }}>
              <Stack direction="row" sx={{ gap: 1, alignItems: 'flex-start' }}>
                <Box sx={{ pt: 0.25 }}>
                  <ToneIcon tone={f.level} />
                </Box>
                <Box sx={{ minWidth: 0 }}>
                  <Typography variant="body2" sx={{ fontWeight: 600 }}>
                    {f.title}
                  </Typography>
                  <Typography variant="body2" color="text.secondary">
                    {f.detail}
                  </Typography>
                  <Typography variant="body2" sx={{ mt: 0.5 }}>
                    → {f.advice}
                  </Typography>
                </Box>
              </Stack>
            </Paper>
          ))}
        </Stack>
      )}
      {verdict.notes.map((note) => (
        <Typography key={note} variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1.5 }}>
          {note}
        </Typography>
      ))}
    </Paper>
  );
}

/** Part du modèle en mémoire GPU : jauge + pourcentage (le reste tourne sur le processeur). */
function GpuShare({ share }: { share: number | null }) {
  if (share == null) return <>—</>;
  const pct = share * 100;
  const color = pct >= 95 ? 'success' : pct >= 50 ? 'warning' : 'error';
  return (
    <Stack spacing={0.5} sx={{ minWidth: 90 }}>
      <Typography variant="body2" sx={num}>
        {pct >= 99.5 ? '100 %' : `${formatNumber(pct)} %`}
      </Typography>
      <LinearProgress
        variant="determinate"
        value={pct}
        color={color}
        sx={{ height: 6, borderRadius: 3 }}
        aria-label={`${Math.round(pct)} % sur le GPU`}
      />
    </Stack>
  );
}

/** « Chaque modèle est-il adapté à la machine ? » */
export function ModelFitTable({ models }: { models: ModelFit[] }) {
  return (
    <TableContainer component={Paper} variant="outlined">
      <Table size="small" sx={{ minWidth: 900 }}>
        <TableHead>
          <TableRow>
            <TableCell>Modèle</TableCell>
            <TableCell>Verdict</TableCell>
            <TableCell align="right">Mémoire</TableCell>
            <TableCell>Sur le GPU</TableCell>
            <TableCell align="right">Vitesse</TableCell>
            <TableCell align="right">1er mot</TableCell>
            <TableCell align="right">Requêtes</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {models.length === 0 && (
            <TableRow>
              <TableCell colSpan={7} align="center" sx={{ py: 3, color: 'text.secondary' }}>
                Aucun modèle utilisé sur cette période.
              </TableCell>
            </TableRow>
          )}
          {models.map((m) => (
            <TableRow key={`${m.provider_id}-${m.tag}`} sx={{ verticalAlign: 'top' }}>
              <TableCell sx={{ minWidth: 170 }}>
                <Typography variant="body2" sx={{ fontWeight: 600 }}>
                  {m.display_name ?? m.tag}
                </Typography>
                <Typography variant="caption" color="text.secondary">
                  {m.tag} · {m.provider_name}
                </Typography>
              </TableCell>
              <TableCell sx={{ minWidth: 260 }}>
                <StatusBadge tone={m.status} label={m.verdict} />
                <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.25 }}>
                  {m.reasons.join(' ')}
                </Typography>
              </TableCell>
              <TableCell align="right" sx={num}>
                {m.size_bytes ? formatBytes(m.size_bytes) : '—'}
              </TableCell>
              <TableCell>
                <GpuShare share={m.gpu_share} />
              </TableCell>
              <TableCell align="right" sx={num}>
                {m.avg_tokens_per_second == null ? '—' : `${formatNumber(m.avg_tokens_per_second, 1)} tok/s`}
              </TableCell>
              <TableCell align="right" sx={num}>
                {formatMs(m.avg_ttft_ms)}
              </TableCell>
              <TableCell align="right" sx={num}>
                {formatNumber(m.requests)}
                {m.errors > 0 && (
                  <Typography variant="caption" color="error.main" component="div">
                    {m.errors} erreur(s)
                  </Typography>
                )}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  );
}
