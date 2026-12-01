import BoltRoundedIcon from '@mui/icons-material/BoltRounded';
import ChatRoundedIcon from '@mui/icons-material/ChatRounded';
import DeveloperBoardRoundedIcon from '@mui/icons-material/DeveloperBoardRounded';
import DnsRoundedIcon from '@mui/icons-material/DnsRounded';
import ErrorOutlineRoundedIcon from '@mui/icons-material/ErrorOutlineRounded';
import MemoryRoundedIcon from '@mui/icons-material/MemoryRounded';
import SdCardRoundedIcon from '@mui/icons-material/SdCardRounded';
import SpeedRoundedIcon from '@mui/icons-material/SpeedRounded';
import StorageRoundedIcon from '@mui/icons-material/StorageRounded';
import SwapVertRoundedIcon from '@mui/icons-material/SwapVertRounded';
import SyncAltRoundedIcon from '@mui/icons-material/SyncAltRounded';
import TableChartRoundedIcon from '@mui/icons-material/TableChartRounded';
import ThermostatRoundedIcon from '@mui/icons-material/ThermostatRounded';
import TimerRoundedIcon from '@mui/icons-material/TimerRounded';
import Box from '@mui/material/Box';
import type { ReactElement } from 'react';

import type { Status } from '../../api/monitoring';
import { toneColor } from './StatusBadge';

const ICONS: Record<string, ReactElement> = {
  cpu: <SpeedRoundedIcon fontSize="small" />,
  memory: <MemoryRoundedIcon fontSize="small" />,
  swap: <SwapVertRoundedIcon fontSize="small" />,
  disk: <StorageRoundedIcon fontSize="small" />,
  network: <SyncAltRoundedIcon fontSize="small" />,
  gpu_util: <DeveloperBoardRoundedIcon fontSize="small" />,
  gpu_memory: <SdCardRoundedIcon fontSize="small" />,
  gpu_temp: <ThermostatRoundedIcon fontSize="small" />,
  gpu_activity: <DeveloperBoardRoundedIcon fontSize="small" />,
  gpu_vram: <SdCardRoundedIcon fontSize="small" />,
  ttft: <TimerRoundedIcon fontSize="small" />,
  speed: <BoltRoundedIcon fontSize="small" />,
  errors: <ErrorOutlineRoundedIcon fontSize="small" />,
  requests: <ChatRoundedIcon fontSize="small" />,
  db_latency: <TableChartRoundedIcon fontSize="small" />,
  server: <DnsRoundedIcon fontSize="small" />,
};

/** Pastille d'icône teintée selon l'état de la mesure. */
export function MetricIcon({ name, status }: { name: string; status: Status }) {
  const color = status === 'unknown' ? 'text.secondary' : toneColor(status);
  return (
    <Box
      sx={{
        width: 34,
        height: 34,
        borderRadius: 2,
        display: 'grid',
        placeItems: 'center',
        flexShrink: 0,
        color,
        bgcolor: 'action.hover',
      }}
    >
      {ICONS[name] ?? ICONS.server}
    </Box>
  );
}
