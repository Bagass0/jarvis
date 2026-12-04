import ChevronRightRoundedIcon from '@mui/icons-material/ChevronRightRounded';
import Box from '@mui/material/Box';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { SparkLineChart } from '@mui/x-charts/SparkLineChart';
import type { ReactNode } from 'react';

import type { Status, Unit } from '../../api/monitoring';
import { formatDateTime, formatValue } from './format';
import { MetricIcon } from './metricIcons';
import { STATUS_LABEL } from './StatusBadge';

export interface TileProps {
  icon: string;
  title: string;
  value: string;
  caption: ReactNode;
  status: Status;
  data: (number | null)[];
  dates: Date[];
  unit: Unit;
  max?: number;
  color: string;
  help: string;
  bar?: boolean; // nombre de requêtes : barres
  withDate?: boolean; // infobulle avec la date (courbes sur 24 h)
  onDetails?: () => void;
}

/** Une mesure : valeur, état, petite courbe ; un clic ouvre son historique détaillé. */
export default function Tile(props: TileProps) {
  const { icon, title, value, caption, status, data, dates, unit, max, color, help, bar, withDate, onDetails } = props;
  const hasData = data.some((v) => v != null);
  return (
    <Paper
      variant="outlined"
      role={onDetails ? 'button' : undefined}
      tabIndex={onDetails ? 0 : undefined}
      onClick={onDetails}
      onKeyDown={(e) => onDetails && (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), onDetails())}
      sx={{
        p: 1.5,
        minWidth: 0,
        cursor: onDetails ? 'pointer' : 'default',
        transition: 'border-color 120ms',
        '&:hover, &:focus-visible': onDetails ? { borderColor: 'primary.main', outline: 'none' } : undefined,
      }}
    >
      <Tooltip title={help} placement="top-start">
        <Stack direction="row" sx={{ gap: 1, alignItems: 'center' }}>
          <MetricIcon name={icon} status={status} />
          <Box sx={{ minWidth: 0, flex: 1 }}>
            <Typography variant="body2" color="text.secondary" noWrap>
              {title}
            </Typography>
            <Stack direction="row" sx={{ gap: 0.75, alignItems: 'baseline' }}>
              <Typography sx={{ fontSize: 22, fontWeight: 700, lineHeight: 1.2, fontVariantNumeric: 'tabular-nums' }}>
                {value}
              </Typography>
              {(status === 'warning' || status === 'critical') && (
                <Typography variant="caption" sx={{ fontWeight: 700, color: status === 'critical' ? 'error.main' : 'warning.main' }}>
                  {STATUS_LABEL[status]}
                </Typography>
              )}
            </Stack>
          </Box>
          {onDetails && <ChevronRightRoundedIcon fontSize="small" sx={{ color: 'text.disabled', alignSelf: 'flex-start' }} />}
        </Stack>
      </Tooltip>
      <Typography variant="caption" color="text.secondary" component="div" noWrap sx={{ mt: 0.25, minHeight: 20 }}>
        {caption}
      </Typography>
      <Box sx={{ height: 44, mt: 0.5 }}>
        {hasData ? (
          <SparkLineChart
            data={data as number[]} /* null = pas de mesure : trou dans la courbe */
            height={44}
            plotType={bar ? 'bar' : 'line'}
            area={!bar}
            curve="linear"
            color={color}
            showHighlight
            showTooltip
            yAxis={{ min: 0, max }}
            xAxis={{
              scaleType: bar ? 'band' : 'time',
              data: dates,
              valueFormatter: (d: Date) => (withDate ? formatDateTime(d) : d.toLocaleTimeString('fr-FR')),
            }}
            valueFormatter={(v) => formatValue(v, unit)}
          />
        ) : (
          <Box sx={{ height: 44, borderBottom: 1, borderColor: 'divider', borderStyle: 'dashed' }} />
        )}
      </Box>
    </Paper>
  );
}
