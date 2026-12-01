import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { BarChart } from '@mui/x-charts/BarChart';
import { ChartsReferenceLine } from '@mui/x-charts/ChartsReferenceLine';
import { LineChart, lineClasses } from '@mui/x-charts/LineChart';

import type { RangeKey, Unit } from '../../api/monitoring';
import { formatAxis, formatDateTime, formatTick, formatValue } from './format';
import { useSeriesColors } from './useSeriesColors';

export interface ChartSeries {
  key: string;
  label: string;
  data: (number | null)[];
  color?: string;
}

interface Props {
  timestamps: Date[];
  range: RangeKey;
  unit: Unit;
  series: ChartSeries[];
  kind?: 'line' | 'bar';
  warning?: number | null;
  critical?: number | null;
  height: number;
  compact?: boolean; // carte : pas de légende, axes allégés
}

// Lignes de seuil : couleurs de statut (réservées aux états, jamais aux séries)
const WARNING_COLOR = '#fbb315';
const CRITICAL_COLOR = '#dc3c3d';

/** Courbe d'une mesure avec ses points de surveillance (seuils en pointillés). */
export default function ThresholdChart({
  timestamps,
  range,
  unit,
  series,
  kind = 'line',
  warning,
  critical,
  height,
  compact = false,
}: Props) {
  const colors = useSeriesColors();
  const values = series.flatMap((s) => s.data).filter((v): v is number => v != null);
  if (values.length === 0 || (unit === 'count' && values.every((v) => v === 0))) {
    return (
      <Box sx={{ height, display: 'grid', placeItems: 'center', color: 'text.secondary' }}>
        <Typography variant="body2">Pas encore de données sur cette période.</Typography>
      </Box>
    );
  }

  // Échelle : 0–100 pour un pourcentage ; sinon assez haut pour voir le seuil d'attention.
  const dataMax = Math.max(...values);
  let yMax: number | undefined;
  if (unit === 'percent') yMax = 100;
  else if (warning != null) yMax = Math.max(dataMax * 1.15, warning * 1.1);
  const showCritical = critical != null && (yMax == null || critical <= yMax);

  const xFormatter = (value: Date, context: { location: string }) =>
    context.location === 'tick' ? formatTick(value, range) : formatDateTime(value, range === '15m');
  const valueFormatter = (v: number | null) => formatValue(v, unit);
  const yAxis = [{ min: 0, max: yMax, valueFormatter: (v: number) => formatAxis(v, unit), width: compact ? 58 : 64 }];
  const thresholdLines = (
    <>
      {warning != null && (
        <ChartsReferenceLine
          y={warning}
          lineStyle={{ stroke: WARNING_COLOR, strokeDasharray: '5 4', strokeWidth: 1.5 }}
        />
      )}
      {showCritical && (
        <ChartsReferenceLine
          y={critical}
          lineStyle={{ stroke: CRITICAL_COLOR, strokeDasharray: '5 4', strokeWidth: 1.5 }}
        />
      )}
    </>
  );
  const every = Math.max(1, Math.round(timestamps.length / (compact ? 3 : 6)));

  if (kind === 'bar') {
    return (
      <BarChart
        height={height}
        skipAnimation
        hideLegend={compact || series.length < 2}
        grid={{ horizontal: true }}
        borderRadius={3}
        margin={compact ? { left: 0, right: 4, top: 8, bottom: 0 } : undefined}
        xAxis={[
          {
            data: timestamps,
            scaleType: 'band',
            valueFormatter: xFormatter,
            tickInterval: (_: Date, index: number) => index % every === 0,
            categoryGapRatio: 0.3,
          },
        ]}
        yAxis={[{ ...yAxis[0], tickMinStep: 1 }]}
        series={series.map((s, i) => ({
          id: s.key,
          label: s.label,
          data: s.data,
          color: s.color ?? colors.series[i],
          stack: 'total',
          valueFormatter,
        }))}
      >
        {thresholdLines}
      </BarChart>
    );
  }

  // Un point entouré de trous ne forme pas de ligne : on l'affiche comme un point
  const isolated = (data: (number | null)[]) => (params: { index: number }) =>
    data[params.index] != null && data[params.index - 1] == null && data[params.index + 1] == null;

  return (
    <LineChart
      height={height}
      skipAnimation
      hideLegend={compact || series.length < 2}
      grid={{ horizontal: true }}
      margin={compact ? { left: 0, right: 4, top: 8, bottom: 0 } : undefined}
      xAxis={[
        {
          data: timestamps,
          scaleType: 'time',
          valueFormatter: xFormatter,
          tickNumber: compact ? 3 : 6,
        },
      ]}
      yAxis={yAxis}
      series={series.map((s, i) => ({
        id: s.key,
        label: s.label,
        data: s.data,
        color: s.color ?? colors.series[i],
        showMark: isolated(s.data),
        curve: 'linear',
        connectNulls: false, // un trou = pas de relevé (Jarvis arrêté)
        area: series.length === 1,
        valueFormatter,
      }))}
      sx={{
        // Trait de 2 px et simple voile sous la courbe (jamais un aplat saturé)
        [`& .${lineClasses.line}`]: { strokeWidth: 2 },
        [`& .${lineClasses.area}`]: { fillOpacity: 0.12 },
      }}
    >
      {thresholdLines}
    </LineChart>
  );
}
