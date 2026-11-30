import Box from '@mui/material/Box';
import Paper from '@mui/material/Paper';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableContainer from '@mui/material/TableContainer';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import Typography from '@mui/material/Typography';

import type { UsageSummary } from '../../api/monitoring';
import { formatMs, formatNumber, formatPercent } from './format';

function StatTile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Paper variant="outlined" sx={{ p: 2 }}>
      <Typography variant="body2" color="text.secondary">
        {label}
      </Typography>
      <Typography sx={{ fontSize: 28, fontWeight: 600, lineHeight: 1.3 }}>{value}</Typography>
      {hint && (
        <Typography variant="caption" color="text.secondary">
          {hint}
        </Typography>
      )}
    </Paper>
  );
}

/** Indicateurs clés d'utilisation du LLM sur la période. */
export function UsageTiles({ usage }: { usage: UsageSummary }) {
  const errorRate = usage.requests ? (usage.errors / usage.requests) * 100 : null;
  return (
    <Box
      sx={{
        display: 'grid',
        gap: 2,
        gridTemplateColumns: { xs: 'repeat(2, 1fr)', md: 'repeat(4, 1fr)' },
      }}
    >
      <StatTile
        label="Requêtes"
        value={formatNumber(usage.requests)}
        hint={usage.cancelled ? `dont ${usage.cancelled} arrêtée(s)` : undefined}
      />
      <StatTile
        label="Taux d'erreur"
        value={formatPercent(errorRate)}
        hint={`${usage.errors} erreur(s)`}
      />
      <StatTile
        label="Vitesse moyenne"
        value={usage.avg_tokens_per_second == null ? '—' : `${formatNumber(usage.avg_tokens_per_second, 1)} tok/s`}
        hint="Génération de la réponse"
      />
      <StatTile
        label="Délai avant le 1er mot"
        value={formatMs(usage.avg_ttft_ms)}
        hint="Chargement du modèle compris"
      />
    </Box>
  );
}

/** Performance comparée des modèles (utile pour comparer Docker et GPU du Mac). */
export function ModelPerformanceTable({ usage }: { usage: UsageSummary }) {
  return (
    <TableContainer component={Paper} variant="outlined">
      <Table size="small" sx={{ minWidth: 640 }}>
        <TableHead>
          <TableRow>
            <TableCell>Modèle</TableCell>
            <TableCell>Serveur</TableCell>
            <TableCell align="right">Requêtes</TableCell>
            <TableCell align="right">Erreurs</TableCell>
            <TableCell align="right">Vitesse moyenne</TableCell>
            <TableCell align="right">Délai avant le 1er mot</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {usage.by_model.length === 0 && (
            <TableRow>
              <TableCell colSpan={6} align="center" sx={{ py: 3, color: 'text.secondary' }}>
                Aucune requête sur cette période.
              </TableCell>
            </TableRow>
          )}
          {usage.by_model.map((m) => (
            <TableRow key={`${m.model_tag}-${m.provider_name}`} hover>
              <TableCell sx={{ fontWeight: 600 }}>{m.model_tag}</TableCell>
              <TableCell>{m.provider_name}</TableCell>
              <TableCell align="right" sx={{ fontVariantNumeric: 'tabular-nums' }}>
                {formatNumber(m.requests)}
              </TableCell>
              <TableCell align="right" sx={{ fontVariantNumeric: 'tabular-nums' }}>
                {formatNumber(m.errors)}
              </TableCell>
              <TableCell align="right" sx={{ fontVariantNumeric: 'tabular-nums' }}>
                {m.avg_tokens_per_second == null ? '—' : `${formatNumber(m.avg_tokens_per_second, 1)} tok/s`}
              </TableCell>
              <TableCell align="right" sx={{ fontVariantNumeric: 'tabular-nums' }}>
                {formatMs(m.avg_ttft_ms)}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  );
}
