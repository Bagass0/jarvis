import InsertChartOutlinedRoundedIcon from '@mui/icons-material/InsertChartOutlinedRounded';
import TableRowsOutlinedIcon from '@mui/icons-material/TableRowsOutlined';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import LinearProgress from '@mui/material/LinearProgress';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useMemo, useState } from 'react';

import { type Dashboard, type Direction, fetchDashboard, type Metric, type RangeKey, type Unit } from '../../api/monitoring';
import { formatDateTime, formatPercent, formatValue, RANGE_LABEL } from './format';
import ThresholdChart, { type ChartSeries } from './ThresholdChart';

export interface MetricDetails {
  title: string;
  description: string;
  unit: Unit;
  kind?: 'line' | 'bar';
  series: ChartSeries[];
  stats: { label: string; value: string }[];
  direction?: Direction | null;
  warning?: number | null;
  critical?: number | null;
}

/** Ce que montre la fenêtre, tiré du tableau de bord de la période choisie. */
export type DetailsPicker = (dashboard: Dashboard) => MetricDetails | null;

const RANGES: RangeKey[] = ['15m', '24h', '7d', '30d', '90d'];

/** Détails d'une ou plusieurs mesures du catalogue (la première donne titre, texte et seuils). */
export function metricDetails(metrics: (Metric | undefined)[], title?: string): MetricDetails | null {
  const shown = metrics.filter((m): m is Metric => !!m?.available);
  const [m] = shown;
  if (!m) return null;
  const valueLabel = m.value_kind === 'current' ? 'Maintenant' : m.value_kind === 'total' ? 'Total' : 'Moyenne';
  return {
    title: title ?? m.label,
    description: shown.map((x) => x.description).join(' '),
    unit: m.unit,
    kind: m.key === 'requests' ? 'bar' : 'line',
    series: shown.map((x) => ({ key: x.key, label: x.label, data: x.series })),
    stats: [
      { label: valueLabel, value: formatValue(m.value, m.unit) },
      { label: 'Moyenne', value: formatValue(m.average ?? m.value, m.unit) },
      { label: m.direction === 'below' ? 'Minimum' : 'Maximum', value: formatValue(m.extreme, m.unit) },
      { label: 'Dans les seuils', value: formatPercent(m.within_pct) },
    ],
    direction: m.direction,
    warning: m.warning,
    critical: m.critical,
  };
}

/** Historique détaillé d'une mesure : période au choix, grande courbe (ou tableau), chiffres clés et seuils. */
export default function MetricDetailsDialog({ pick, onClose }: { pick: DetailsPicker; onClose: () => void }) {
  const [view, setView] = useState<'chart' | 'table'>('chart');
  const [range, setRange] = useState<RangeKey>('24h');
  const query = useQuery({
    queryKey: ['admin', 'monitoring', 'dashboard', range],
    queryFn: () => fetchDashboard(range),
    placeholderData: keepPreviousData,
  });
  const data = query.data;
  const timestamps = useMemo(() => (data ? data.timestamps.map((t) => new Date(t)) : []), [data]);
  const details = data ? pick(data) : null;

  if (!details) {
    return (
      <Dialog open onClose={onClose} maxWidth="md" fullWidth>
        <DialogContent>{query.isFetching ? <LinearProgress /> : 'Pas encore de mesure pour cette période.'}</DialogContent>
        <DialogActions>
          <Button onClick={onClose}>Fermer</Button>
        </DialogActions>
      </Dialog>
    );
  }

  const rows = timestamps
    .map((t, i) => ({ t, values: details.series.map((s) => s.data[i]) }))
    .filter((row) => row.values.some((v) => v != null))
    .reverse();

  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle sx={{ pb: 0.5 }}>{details.title}</DialogTitle>
      <DialogContent sx={{ opacity: query.isPlaceholderData ? 0.6 : 1, transition: 'opacity 150ms' }}>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          {details.description}
        </Typography>

        <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: 'repeat(2, 1fr)', sm: 'repeat(4, 1fr)' } }}>
          {details.stats.map((s) => (
            <Paper key={s.label} variant="outlined" sx={{ p: 1.5 }}>
              <Typography variant="caption" color="text.secondary">
                {s.label}
              </Typography>
              <Typography sx={{ fontWeight: 700 }}>{s.value}</Typography>
            </Paper>
          ))}
        </Box>

        <Stack direction="row" sx={{ alignItems: 'center', justifyContent: 'space-between', gap: 1, flexWrap: 'wrap', mt: 3, mb: 1 }}>
          <ToggleButtonGroup
            size="small"
            exclusive
            value={range}
            onChange={(_, v: RangeKey | null) => v && setRange(v)}
            aria-label="Période"
          >
            {RANGES.map((key) => (
              <ToggleButton key={key} value={key} sx={{ px: { xs: 1, sm: 1.5 }, whiteSpace: 'nowrap' }}>
                {RANGE_LABEL[key]}
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
          <ToggleButtonGroup size="small" exclusive value={view} onChange={(_, v) => v && setView(v)}>
            <ToggleButton value="chart" aria-label="Graphique">
              <InsertChartOutlinedRoundedIcon fontSize="small" />
            </ToggleButton>
            <ToggleButton value="table" aria-label="Tableau">
              <TableRowsOutlinedIcon fontSize="small" />
            </ToggleButton>
          </ToggleButtonGroup>
        </Stack>
        {view === 'chart' ? (
          <ThresholdChart
            height={300}
            range={range}
            unit={details.unit}
            timestamps={timestamps}
            series={details.series}
            kind={details.kind}
            warning={details.warning}
            critical={details.critical}
          />
        ) : (
          <Box sx={{ height: 300, overflow: 'auto' }}>
            <Table size="small" stickyHeader>
              <TableHead>
                <TableRow>
                  <TableCell>Période</TableCell>
                  {details.series.map((s) => (
                    <TableCell key={s.key} align="right">
                      {s.label}
                    </TableCell>
                  ))}
                </TableRow>
              </TableHead>
              <TableBody>
                {rows.map((row) => (
                  <TableRow key={row.t.toISOString()}>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{formatDateTime(row.t, range === '15m')}</TableCell>
                    {row.values.map((v, i) => (
                      <TableCell key={details.series[i].key} align="right" sx={{ fontVariantNumeric: 'tabular-nums' }}>
                        {formatValue(v, details.unit)}
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Box>
        )}

        {details.direction && (details.warning != null || details.critical != null) && (
          <Typography variant="body2" color="text.secondary" sx={{ mt: 2 }}>
            Seuils : « Attention » {details.direction === 'below' ? '≤' : '≥'} {formatValue(details.warning, details.unit)}
            {details.critical != null && <> · « Critique » {details.direction === 'below' ? '≤' : '≥'} {formatValue(details.critical, details.unit)}</>}
            . Pour les ressources de la machine, une alerte est ajoutée au journal après 30 s de dépassement.
          </Typography>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Fermer</Button>
      </DialogActions>
    </Dialog>
  );
}
