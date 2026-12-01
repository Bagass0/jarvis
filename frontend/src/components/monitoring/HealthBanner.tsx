import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import { alpha, useTheme } from '@mui/material/styles';
import Typography from '@mui/material/Typography';
import { useQuery } from '@tanstack/react-query';

import type { Health, RangeKey } from '../../api/monitoring';
import { formatMs, formatNumber, formatPercent, RANGE_PHRASE } from './format';
import { STATUS_LABEL, ToneIcon } from './StatusBadge';

/** Temps de réponse de Jarvis mesuré depuis le navigateur (« depuis cet appareil »). */
async function ping(): Promise<number> {
  const start = performance.now();
  await fetch('/api/health', { cache: 'no-store' });
  return performance.now() - start;
}

function Tile({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <Paper variant="outlined" sx={{ p: 1.75, bgcolor: 'transparent' }}>
      <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 600, letterSpacing: 0.4 }}>
        {label.toUpperCase()}
      </Typography>
      <Typography sx={{ fontSize: 22, fontWeight: 700, lineHeight: 1.3 }}>{value}</Typography>
      <Typography variant="caption" color="text.secondary">
        {hint}
      </Typography>
    </Paper>
  );
}

export default function HealthBanner({ health, range }: { health: Health; range: RangeKey }) {
  const theme = useTheme();
  const latency = useQuery({ queryKey: ['monitoring-ping'], queryFn: ping, refetchInterval: 10_000 });
  const color = {
    ok: theme.palette.success.main,
    warning: theme.palette.warning.main,
    critical: theme.palette.error.main,
    unknown: theme.palette.text.disabled,
  }[health.status];
  const failing = health.checks.filter((c) => c.status === 'warning' || c.status === 'critical');

  return (
    <Paper
      variant="outlined"
      sx={{
        p: { xs: 2, sm: 2.5 },
        borderColor: alpha(color, 0.4),
        background: `linear-gradient(135deg, ${alpha(color, 0.12)}, ${alpha(color, 0.02)} 60%)`,
      }}
    >
      <Stack direction="row" sx={{ alignItems: 'center', gap: 2 }}>
        <Box
          sx={{
            width: 52,
            height: 52,
            borderRadius: '50%',
            display: 'grid',
            placeItems: 'center',
            bgcolor: alpha(color, 0.18),
            flexShrink: 0,
          }}
        >
          <ToneIcon tone={health.status} size={30} />
        </Box>
        <Box>
          <Typography variant="h6" sx={{ fontWeight: 700, lineHeight: 1.25 }}>
            {health.headline}
          </Typography>
          <Typography variant="body2" color="text.secondary">
            {health.checks_ok} mesure{health.checks_ok > 1 ? 's' : ''} sur {health.checks_total} au vert en ce
            moment
          </Typography>
        </Box>
      </Stack>

      {failing.length > 0 && (
        <Stack direction="row" sx={{ gap: 1, flexWrap: 'wrap', mt: 2 }}>
          {failing.map((c) => (
            <Chip
              key={c.key}
              size="small"
              variant="outlined"
              icon={<ToneIcon tone={c.status} size={16} />}
              label={`${c.label} : ${STATUS_LABEL[c.status].toLowerCase()}`}
              title={c.detail}
            />
          ))}
        </Stack>
      )}

      <Box
        sx={{
          display: 'grid',
          gap: 1.5,
          mt: 2,
          gridTemplateColumns: { xs: '1fr', sm: 'repeat(3, 1fr)' },
        }}
      >
        <Tile
          label="Disponibilité"
          value={formatPercent(health.availability_pct)}
          hint={`du serveur utilisé, ${RANGE_PHRASE[range]}`}
        />
        <Tile label="Incidents" value={formatNumber(health.incidents)} hint={`alertes et erreurs, ${RANGE_PHRASE[range]}`} />
        <Tile label="Temps de réponse" value={formatMs(latency.data)} hint="de Jarvis, depuis cet appareil" />
      </Box>
    </Paper>
  );
}
