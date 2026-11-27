import DarkModeRoundedIcon from '@mui/icons-material/DarkModeRounded';
import LightModeRoundedIcon from '@mui/icons-material/LightModeRounded';
import SettingsBrightnessRoundedIcon from '@mui/icons-material/SettingsBrightnessRounded';
import IconButton from '@mui/material/IconButton';
import Tooltip from '@mui/material/Tooltip';
import { useColorScheme } from '@mui/material/styles';

const NEXT = { system: 'light', light: 'dark', dark: 'system' } as const;
const LABEL = { system: 'Thème : système', light: 'Thème : clair', dark: 'Thème : sombre' };

export default function ThemeToggle() {
  const { mode, setMode } = useColorScheme();
  if (!mode) return null;

  const icon =
    mode === 'light' ? (
      <LightModeRoundedIcon />
    ) : mode === 'dark' ? (
      <DarkModeRoundedIcon />
    ) : (
      <SettingsBrightnessRoundedIcon />
    );

  return (
    <Tooltip title={LABEL[mode]}>
      <IconButton onClick={() => setMode(NEXT[mode])} aria-label={LABEL[mode]}>
        {icon}
      </IconButton>
    </Tooltip>
  );
}
