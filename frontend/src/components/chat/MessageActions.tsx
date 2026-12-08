import CallSplitRoundedIcon from '@mui/icons-material/CallSplitRounded';
import CheckRoundedIcon from '@mui/icons-material/CheckRounded';
import ContentCopyRoundedIcon from '@mui/icons-material/ContentCopyRounded';
import EditRoundedIcon from '@mui/icons-material/EditRounded';
import ReplayRoundedIcon from '@mui/icons-material/ReplayRounded';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import type { ReactNode } from 'react';
import { useState } from 'react';

import { formatRelative } from '../../utils/format';

/** Copie dans le presse-papiers, y compris hors HTTPS (Jarvis servi en http sur le réseau du bureau). */
async function copyText(text: string): Promise<void> {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const area = document.createElement('textarea');
  area.value = text;
  area.style.position = 'fixed';
  area.style.opacity = '0';
  document.body.appendChild(area);
  area.select();
  document.execCommand('copy');
  area.remove();
}

function Action({ title, onClick, children }: { title: string; onClick: () => void; children: ReactNode }) {
  return (
    <Tooltip title={title}>
      <IconButton size="small" onClick={onClick} aria-label={title} sx={{ color: 'text.secondary' }}>
        {children}
      </IconButton>
    </Tooltip>
  );
}

export interface MessageActionHandlers {
  onRetry?: () => void; // relancer la réponse
  onEdit?: () => void; // modifier le message (questions)
  onFork?: () => void; // nouvelle conversation à partir d'ici
}

/** Actions sous un message, comme dans Claude : date, nouvelle conversation, relancer, modifier, copier. */
export default function MessageActions({
  text,
  createdAt,
  extra,
  align = 'left',
  timeLast = false,
  onRetry,
  onEdit,
  onFork,
}: MessageActionHandlers & {
  text: string;
  createdAt?: string;
  extra?: ReactNode;
  align?: 'left' | 'right';
  timeLast?: boolean; // réponse : copier, relancer, puis l'heure (comme dans Claude)
}) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    await copyText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  const icon = { fontSize: 16 } as const;
  const time = createdAt && (
    <Typography variant="caption" color="text.disabled" sx={{ mx: 0.75 }}>
      {formatRelative(createdAt)}
    </Typography>
  );
  const copyButton = (
    <Action title={copied ? 'Copié' : 'Copier'} onClick={copy}>
      {copied ? <CheckRoundedIcon sx={icon} /> : <ContentCopyRoundedIcon sx={icon} />}
    </Action>
  );
  return (
    <Stack
      direction="row"
      className="message-actions"
      sx={{ alignItems: 'center', gap: 0.25, mt: 0.5, justifyContent: align === 'right' ? 'flex-end' : 'flex-start' }}
    >
      {!timeLast && time}
      {timeLast && copyButton}
      {onFork && (
        <Action title="Nouvelle conversation à partir d'ici" onClick={onFork}>
          <CallSplitRoundedIcon sx={icon} />
        </Action>
      )}
      {onRetry && (
        <Action title="Relancer" onClick={onRetry}>
          <ReplayRoundedIcon sx={icon} />
        </Action>
      )}
      {onEdit && (
        <Action title="Modifier" onClick={onEdit}>
          <EditRoundedIcon sx={icon} />
        </Action>
      )}
      {!timeLast && copyButton}
      {timeLast && time}
      {extra}
    </Stack>
  );
}
