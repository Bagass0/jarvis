import CheckCircleRoundedIcon from '@mui/icons-material/CheckCircleRounded';
import ErrorRoundedIcon from '@mui/icons-material/ErrorRounded';
import InfoRoundedIcon from '@mui/icons-material/InfoRounded';
import WarningRoundedIcon from '@mui/icons-material/WarningRounded';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';

import type { EventLevel, ServiceStatus } from '../../api/monitoring';

type Tone = 'ok' | 'info' | 'warning' | 'down';

const TONES: Record<Tone, { color: string; icon: typeof CheckCircleRoundedIcon }> = {
  ok: { color: 'success.main', icon: CheckCircleRoundedIcon },
  info: { color: 'info.main', icon: InfoRoundedIcon },
  warning: { color: 'warning.main', icon: WarningRoundedIcon },
  down: { color: 'error.main', icon: ErrorRoundedIcon },
};

/** Un état n'est jamais porté par la couleur seule : icône + libellé. */
export function StatusBadge({ tone, label }: { tone: Tone; label: string }) {
  const { color, icon: Icon } = TONES[tone];
  return (
    <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}>
      <Icon sx={{ fontSize: 18, color }} />
      <Typography variant="body2" sx={{ fontWeight: 600 }}>
        {label}
      </Typography>
    </Stack>
  );
}

export const serviceTone = (status: ServiceStatus): Tone =>
  status === 'ok' ? 'ok' : status === 'warning' ? 'warning' : 'down';

export const SERVICE_LABEL: Record<ServiceStatus, string> = {
  ok: 'Opérationnel',
  warning: 'Dégradé',
  down: 'Arrêté',
};

export const eventTone = (level: EventLevel): Tone =>
  level === 'info' ? 'info' : level === 'warning' ? 'warning' : 'down';

export const EVENT_LABEL: Record<EventLevel, string> = {
  info: 'Info',
  warning: 'Attention',
  error: 'Erreur',
};
