import CheckCircleRoundedIcon from '@mui/icons-material/CheckCircleRounded';
import ErrorRoundedIcon from '@mui/icons-material/ErrorRounded';
import HelpOutlineRoundedIcon from '@mui/icons-material/HelpOutlineRounded';
import InfoRoundedIcon from '@mui/icons-material/InfoRounded';
import WarningRoundedIcon from '@mui/icons-material/WarningRounded';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';

import type { EventLevel, Status } from '../../api/monitoring';

export type Tone = Status | 'info';

const TONES: Record<Tone, { color: string; icon: typeof CheckCircleRoundedIcon }> = {
  ok: { color: 'success.main', icon: CheckCircleRoundedIcon },
  info: { color: 'info.main', icon: InfoRoundedIcon },
  warning: { color: 'warning.main', icon: WarningRoundedIcon },
  critical: { color: 'error.main', icon: ErrorRoundedIcon },
  unknown: { color: 'text.disabled', icon: HelpOutlineRoundedIcon },
};

export const STATUS_LABEL: Record<Status, string> = {
  ok: 'Opérationnel',
  warning: 'Attention',
  critical: 'Critique',
  unknown: 'Pas de données',
};

export const toneColor = (tone: Tone) => TONES[tone].color;
export const ToneIcon = ({ tone, size = 18 }: { tone: Tone; size?: number }) => {
  const Icon = TONES[tone].icon;
  return <Icon sx={{ fontSize: size, color: TONES[tone].color }} />;
};

/** Un état n'est jamais porté par la couleur seule : icône + libellé. */
export function StatusBadge({ tone, label }: { tone: Tone; label?: string }) {
  return (
    <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center', flexShrink: 0 }}>
      <ToneIcon tone={tone} />
      <Typography variant="body2" sx={{ fontWeight: 600, color: TONES[tone].color }}>
        {label ?? STATUS_LABEL[tone as Status] ?? ''}
      </Typography>
    </Stack>
  );
}

export const eventTone = (level: EventLevel): Tone =>
  level === 'info' ? 'info' : level === 'warning' ? 'warning' : 'critical';

export const EVENT_LABEL: Record<EventLevel, string> = {
  info: 'Info',
  warning: 'Attention',
  error: 'Erreur',
};
