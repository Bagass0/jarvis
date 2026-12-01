import ChevronRightRoundedIcon from '@mui/icons-material/ChevronRightRounded';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import type { ReactNode } from 'react';

import type { RangeKey, Status, Unit } from '../../api/monitoring';
import { formatPercent, formatValue, RANGE_PHRASE } from './format';
import { MetricIcon } from './metricIcons';
import { StatusBadge } from './StatusBadge';
import ThresholdChart, { type ChartSeries } from './ThresholdChart';

export interface MetricCardProps {
  icon: string;
  title: string;
  status: Status;
  value: number | null;
  valueHint?: string; // ex : « moyenne sur la période »
  unit: Unit;
  average: number | null;
  extreme: number | null;
  extremeLabel: string; // « max. » ou « min. »
  withinPct: number | null;
  withinLabel?: string;
  range: RangeKey;
  timestamps: Date[];
  series: ChartSeries[];
  kind?: 'line' | 'bar';
  warning?: number | null;
  critical?: number | null;
  dimmed?: boolean;
  onDetails: () => void;
  extra?: ReactNode; // contenu propre à la carte (modèles chargés…)
}

/** Carte d'une mesure : état, valeur, résumé, courbe avec seuils, part du temps dans les seuils. */
export default function MetricCard(props: MetricCardProps) {
  const { icon, title, status, value, unit, range } = props;
  return (
    <Paper variant="outlined" sx={{ p: 2, display: 'flex', flexDirection: 'column', minWidth: 0 }}>
      {/* Titre et état l'un sous l'autre : les titres longs ne sont pas écrasés */}
      <Stack direction="row" sx={{ alignItems: 'center', gap: 1.25 }}>
        <MetricIcon name={icon} status={status} />
        <Box sx={{ minWidth: 0 }}>
          <Typography sx={{ fontWeight: 600, lineHeight: 1.25 }} noWrap title={title}>
            {title}
          </Typography>
          <StatusBadge tone={status} />
        </Box>
      </Stack>

      <Stack direction="row" sx={{ alignItems: 'baseline', justifyContent: 'space-between', gap: 1, mt: 1.5 }}>
        <Typography sx={{ fontSize: 28, fontWeight: 700, lineHeight: 1.1, whiteSpace: 'nowrap' }}>
          {formatValue(value, unit)}
        </Typography>
        <Typography variant="caption" color="text.secondary" sx={{ textAlign: 'right' }}>
          {props.average != null && `moy. ${formatValue(props.average, unit)}`}
          {props.average != null && props.extreme != null && ' · '}
          {props.extreme != null && `${props.extremeLabel} ${formatValue(props.extreme, unit)}`}
        </Typography>
      </Stack>
      {props.valueHint && (
        <Typography variant="caption" color="text.secondary">
          {props.valueHint}
        </Typography>
      )}

      <Box sx={{ mt: 1, opacity: props.dimmed ? 0.6 : 1, transition: 'opacity 150ms' }}>
        <ThresholdChart
          compact
          height={130}
          range={range}
          unit={unit}
          timestamps={props.timestamps}
          series={props.series}
          kind={props.kind}
          warning={props.warning}
          critical={props.critical}
        />
      </Box>
      {props.extra}

      <Box sx={{ flex: 1 }} />
      <Divider sx={{ mt: 1.5 }} />
      <Stack direction="row" sx={{ alignItems: 'center', justifyContent: 'space-between', gap: 1, pt: 1 }}>
        <Typography variant="caption" color="text.secondary">
          {props.withinPct != null ? (
            <>
              <b>{formatPercent(props.withinPct)}</b> {props.withinLabel ?? 'du temps dans les seuils'} ·{' '}
              {RANGE_PHRASE[range]}
            </>
          ) : (
            RANGE_PHRASE[range]
          )}
        </Typography>
        <Button size="small" endIcon={<ChevronRightRoundedIcon />} onClick={props.onDetails} sx={{ flexShrink: 0 }}>
          Détails
        </Button>
      </Stack>
    </Paper>
  );
}
