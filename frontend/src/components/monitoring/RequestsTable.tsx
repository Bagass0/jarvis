import Paper from '@mui/material/Paper';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableContainer from '@mui/material/TableContainer';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import Tooltip from '@mui/material/Tooltip';
import { useQuery } from '@tanstack/react-query';

import { fetchRequests } from '../../api/monitoring';
import { formatDateTime, formatMs, formatNumber } from './format';
import { StatusBadge } from './StatusBadge';

const STATUS = {
  ok: { tone: 'ok', label: 'Réussie' },
  error: { tone: 'critical', label: 'Erreur' },
  cancelled: { tone: 'info', label: 'Arrêtée' },
} as const;

const num = { fontVariantNumeric: 'tabular-nums' } as const;

/** Dernières requêtes au LLM, une ligne par réponse générée. */
export default function RequestsTable() {
  const { data } = useQuery({
    queryKey: ['admin', 'monitoring', 'requests'],
    queryFn: () => fetchRequests(30),
    refetchInterval: 30_000,
  });

  return (
    <TableContainer component={Paper} variant="outlined">
      <Table size="small" sx={{ minWidth: 860 }}>
        <TableHead>
          <TableRow>
            <TableCell>Date</TableCell>
            <TableCell>Utilisateur</TableCell>
            <TableCell>Modèle</TableCell>
            <TableCell>Résultat</TableCell>
            <TableCell align="right">Tokens (entrée / sortie)</TableCell>
            <TableCell align="right">1er mot</TableCell>
            <TableCell align="right">Durée</TableCell>
            <TableCell align="right">Vitesse</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {data?.length === 0 && (
            <TableRow>
              <TableCell colSpan={8} align="center" sx={{ py: 3, color: 'text.secondary' }}>
                Aucune requête pour l'instant.
              </TableCell>
            </TableRow>
          )}
          {data?.map((r) => (
            <TableRow key={r.id} hover>
              <TableCell sx={{ whiteSpace: 'nowrap', ...num }}>{formatDateTime(r.created_at)}</TableCell>
              <TableCell>{r.user_email ?? '—'}</TableCell>
              <TableCell>
                {r.model_tag}
                <br />
                <span style={{ opacity: 0.7, fontSize: 12 }}>{r.provider_name}</span>
              </TableCell>
              <TableCell>
                <Tooltip title={r.error ?? ''}>
                  <span>
                    <StatusBadge tone={STATUS[r.status].tone} label={STATUS[r.status].label} />
                  </span>
                </Tooltip>
              </TableCell>
              <TableCell align="right" sx={num}>
                {formatNumber(r.prompt_tokens)} / {formatNumber(r.completion_tokens)}
              </TableCell>
              <TableCell align="right" sx={num}>
                {formatMs(r.ttft_ms)}
              </TableCell>
              <TableCell align="right" sx={num}>
                {formatMs(r.duration_ms)}
              </TableCell>
              <TableCell align="right" sx={num}>
                {r.tokens_per_second == null ? '—' : `${formatNumber(r.tokens_per_second, 1)} tok/s`}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  );
}
