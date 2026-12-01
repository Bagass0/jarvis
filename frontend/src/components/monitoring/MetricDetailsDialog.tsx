import InsertChartOutlinedRoundedIcon from '@mui/icons-material/InsertChartOutlinedRounded';
import TableRowsOutlinedIcon from '@mui/icons-material/TableRowsOutlined';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import Divider from '@mui/material/Divider';
import InputAdornment from '@mui/material/InputAdornment';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { type Direction, type RangeKey, resetThreshold, saveThreshold, type Unit } from '../../api/monitoring';
import { errorMessage, useNotify } from '../../stores/notify';
import { formatDateTime, formatValue, RANGE_PHRASE } from './format';
import ThresholdChart, { type ChartSeries } from './ThresholdChart';

const UNIT_SUFFIX: Record<Unit, string> = {
  percent: '%',
  ms: 'ms',
  tps: 'tok/s',
  bytes: 'o',
  bytes_per_s: 'o/s',
  celsius: '°C',
  count: '',
};

export interface MetricDetails {
  title: string;
  description: string;
  unit: Unit;
  kind?: 'line' | 'bar';
  series: ChartSeries[];
  stats: { label: string; value: string }[];
  thresholdKey?: string; // mesure dont on peut régler les seuils
  direction?: Direction | null;
  warning?: number | null;
  critical?: number | null;
  defaultWarning?: number | null;
  defaultCritical?: number | null;
}

interface Props {
  details: MetricDetails | null;
  range: RangeKey;
  timestamps: Date[];
  onClose: () => void;
}

function ThresholdEditor({ details, onDone }: { details: MetricDetails; onDone: () => void }) {
  const queryClient = useQueryClient();
  const notify = useNotify((s) => s.notify);
  const [warning, setWarning] = useState(details.warning?.toString() ?? '');
  const [critical, setCritical] = useState(details.critical?.toString() ?? '');
  const parse = (v: string) => (v.trim() === '' ? null : Number(v.replace(',', '.')));
  const suffix = UNIT_SUFFIX[details.unit];
  const sign = details.direction === 'below' ? '≤' : '≥';

  const refresh = () => queryClient.invalidateQueries({ queryKey: ['admin', 'monitoring'] });
  const save = useMutation({
    mutationFn: () => saveThreshold(details.thresholdKey!, parse(warning), parse(critical)),
    onSuccess: () => {
      notify('Seuils enregistrés.', 'success');
      refresh();
      onDone();
    },
    onError: (err) => notify(errorMessage(err), 'error'),
  });
  const reset = useMutation({
    mutationFn: () => resetThreshold(details.thresholdKey!),
    onSuccess: () => {
      notify('Seuils par défaut rétablis.', 'success');
      refresh();
      onDone();
    },
    onError: (err) => notify(errorMessage(err), 'error'),
  });

  return (
    <Paper variant="outlined" sx={{ p: 2 }}>
      <Typography variant="subtitle2">Points de surveillance</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        La carte passe en « Attention » ou « Critique » quand la valeur est {sign} au seuil. Pour les
        ressources de la machine, un événement est ajouté au journal après 30 s de dépassement.
      </Typography>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
        <TextField
          size="small"
          label={`Attention (${sign})`}
          value={warning}
          onChange={(e) => setWarning(e.target.value)}
          slotProps={{ input: { endAdornment: <InputAdornment position="end">{suffix}</InputAdornment> } }}
          helperText={`Par défaut : ${details.defaultWarning ?? '—'}`}
        />
        <TextField
          size="small"
          label={`Critique (${sign})`}
          value={critical}
          onChange={(e) => setCritical(e.target.value)}
          slotProps={{ input: { endAdornment: <InputAdornment position="end">{suffix}</InputAdornment> } }}
          helperText={`Par défaut : ${details.defaultCritical ?? '—'}`}
        />
      </Stack>
      <Stack direction="row" spacing={1} sx={{ mt: 1.5 }}>
        <Button variant="contained" size="small" loading={save.isPending} onClick={() => save.mutate()}>
          Enregistrer
        </Button>
        <Button size="small" loading={reset.isPending} onClick={() => reset.mutate()}>
          Valeurs par défaut
        </Button>
      </Stack>
    </Paper>
  );
}

/** Vue détaillée d'une mesure : grande courbe (ou tableau), chiffres clés et seuils réglables. */
export default function MetricDetailsDialog({ details, range, timestamps, onClose }: Props) {
  const [view, setView] = useState<'chart' | 'table'>('chart');
  if (!details) return null;

  const rows = timestamps
    .map((t, i) => ({ t, values: details.series.map((s) => s.data[i]) }))
    .filter((row) => row.values.some((v) => v != null))
    .reverse();

  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle sx={{ pb: 0.5 }}>{details.title}</DialogTitle>
      <DialogContent>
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

        <Stack direction="row" sx={{ alignItems: 'center', justifyContent: 'space-between', mt: 3, mb: 1 }}>
          <Typography variant="subtitle2">Évolution {RANGE_PHRASE[range]}</Typography>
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

        {details.thresholdKey && (
          <>
            <Divider sx={{ my: 3 }} />
            <ThresholdEditor key={details.thresholdKey} details={details} onDone={onClose} />
          </>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Fermer</Button>
      </DialogActions>
    </Dialog>
  );
}
