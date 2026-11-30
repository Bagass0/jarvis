import InsertChartOutlinedRoundedIcon from '@mui/icons-material/InsertChartOutlinedRounded';
import TableRowsOutlinedIcon from '@mui/icons-material/TableRowsOutlined';
import Box from '@mui/material/Box';
import IconButton from '@mui/material/IconButton';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { BarChart } from '@mui/x-charts/BarChart';
import { LineChart } from '@mui/x-charts/LineChart';
import { useState } from 'react';

import type { RangeKey } from '../../api/monitoring';
import { formatDateTime, formatTick } from './format';

export interface TimeSeries {
  key: string;
  label: string;
  data: (number | null)[];
  color: string;
  stack?: string;
}

interface Props {
  title: string;
  subtitle?: string;
  kind: 'line' | 'bar';
  range: RangeKey;
  timestamps: Date[];
  series: TimeSeries[];
  format: (value: number) => string; // infobulle et tableau
  axisFormat?: (value: number) => string; // graduations (court : l'unité est dans le sous-titre)
  yMax?: number;
  dimmed?: boolean; // rechargement : on garde l'affichage précédent, estompé
}

const CHART_HEIGHT = 240;

/** Graphique temporel + sa vue tableau (accessibilité : chaque valeur lisible sans survol). */
export default function TimeSeriesCard({
  title,
  subtitle,
  kind,
  range,
  timestamps,
  series,
  format,
  axisFormat = format,
  yMax,
  dimmed,
}: Props) {
  const [asTable, setAsTable] = useState(false);
  const hasData = series.some((s) => s.data.some((v) => v != null && v !== 0));
  const valueFormatter = (v: number | null) => (v == null ? '—' : format(v));
  const xFormatter = (value: Date, context: { location: string }) =>
    context.location === 'tick' ? formatTick(value, range) : formatDateTime(value);
  // ~6 graduations sur l'axe du temps des barres, quel que soit le nombre d'intervalles
  const every = Math.max(1, Math.round(timestamps.length / 6));
  const sparseTicks = (_: Date, index: number) => index % every === 0;
  // Un point entouré de trous ne forme pas de ligne : on l'affiche comme un point (≥ 8 px)
  const isolated = (data: (number | null)[]) => (params: { index: number }) =>
    data[params.index] != null && data[params.index - 1] == null && data[params.index + 1] == null;

  const chart =
    kind === 'line' ? (
      <LineChart
        height={CHART_HEIGHT}
        skipAnimation
        grid={{ horizontal: true }}
        hideLegend={series.length < 2}
        xAxis={[{ data: timestamps, scaleType: 'time', valueFormatter: xFormatter, tickNumber: 6 }]}
        yAxis={[{ min: 0, max: yMax, valueFormatter: (v: number) => axisFormat(v), width: 56 }]}
        series={series.map((s) => ({
          id: s.key,
          label: s.label,
          data: s.data,
          color: s.color,
          showMark: isolated(s.data),
          curve: 'linear', // pas de lissage : on montre les mesures telles quelles
          connectNulls: false, // un trou = pas de relevé (Jarvis arrêté)
          area: series.length === 1,
          valueFormatter,
        }))}
        sx={{
          '& .MuiLineElement-root': { strokeWidth: 2 },
          '& .MuiAreaElement-root': { fillOpacity: 0.1 },
        }}
      />
    ) : (
      <BarChart
        height={CHART_HEIGHT}
        skipAnimation
        grid={{ horizontal: true }}
        hideLegend={series.length < 2}
        borderRadius={4}
        xAxis={[
          {
            data: timestamps,
            scaleType: 'band',
            valueFormatter: xFormatter,
            tickInterval: sparseTicks, // les libellés suivent les graduations retenues
            categoryGapRatio: 0.3,
          },
        ]}
        yAxis={[{ min: 0, valueFormatter: (v: number) => axisFormat(v), width: 56, tickMinStep: 1 }]}
        series={series.map((s) => ({
          id: s.key,
          label: s.label,
          data: s.data,
          color: s.color,
          stack: s.stack,
          valueFormatter,
        }))}
      />
    );

  // Vue tableau : intervalles ayant au moins une valeur, du plus récent au plus ancien
  const rows = timestamps
    .map((t, i) => ({ t, values: series.map((s) => s.data[i]) }))
    .filter((row) => row.values.some((v) => v != null && v !== 0))
    .reverse();

  return (
    <Paper variant="outlined" sx={{ p: 2, display: 'flex', flexDirection: 'column', minWidth: 0 }}>
      <Stack direction="row" sx={{ alignItems: 'flex-start', gap: 1 }}>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>
            {title}
          </Typography>
          {subtitle && (
            <Typography variant="caption" color="text.secondary">
              {subtitle}
            </Typography>
          )}
        </Box>
        <Tooltip title={asTable ? 'Voir le graphique' : 'Voir les données en tableau'}>
          <IconButton size="small" onClick={() => setAsTable((v) => !v)} aria-pressed={asTable}>
            {asTable ? (
              <InsertChartOutlinedRoundedIcon fontSize="small" />
            ) : (
              <TableRowsOutlinedIcon fontSize="small" />
            )}
          </IconButton>
        </Tooltip>
      </Stack>

      <Box sx={{ opacity: dimmed ? 0.6 : 1, transition: 'opacity 150ms', mt: 1 }}>
        {!hasData ? (
          <Box
            sx={{
              height: CHART_HEIGHT,
              display: 'grid',
              placeItems: 'center',
              color: 'text.secondary',
              textAlign: 'center',
              px: 2,
            }}
          >
            <Typography variant="body2">Pas encore de données sur cette période.</Typography>
          </Box>
        ) : asTable ? (
          <Box sx={{ height: CHART_HEIGHT, overflow: 'auto' }}>
            <Table size="small" stickyHeader>
              <TableHead>
                <TableRow>
                  <TableCell>Période</TableCell>
                  {series.map((s) => (
                    <TableCell key={s.key} align="right">
                      {s.label}
                    </TableCell>
                  ))}
                </TableRow>
              </TableHead>
              <TableBody>
                {rows.map((row) => (
                  <TableRow key={row.t.toISOString()}>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{formatDateTime(row.t)}</TableCell>
                    {row.values.map((v, i) => (
                      <TableCell key={series[i].key} align="right" sx={{ fontVariantNumeric: 'tabular-nums' }}>
                        {valueFormatter(v)}
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Box>
        ) : (
          chart
        )}
      </Box>
    </Paper>
  );
}
