import BoltRoundedIcon from '@mui/icons-material/BoltRounded';
import PsychologyRoundedIcon from '@mui/icons-material/PsychologyRounded';
import Box from '@mui/material/Box';
import MenuItem from '@mui/material/MenuItem';
import Select from '@mui/material/Select';
import Stack from '@mui/material/Stack';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';

import type { ModelsResponse } from '../../api/types';
import CapabilityIcons from './CapabilityIcons';

interface Props {
  data: ModelsResponse | undefined;
  value: number | null;
  onChange: (modelId: number) => void;
  disabled?: boolean;
}

/** Bouton Fort / Rapide + liste complète des modèles activés. */
export default function ModelSelector({ data, value, onChange, disabled }: Props) {
  if (!data || data.models.length === 0) return null;
  const { models, default_strong_id: strongId, default_fast_id: fastId } = data;
  const mode = value === strongId ? 'strong' : value === fastId ? 'fast' : null;

  return (
    <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
      <ToggleButtonGroup
        size="small"
        exclusive
        value={mode}
        disabled={disabled}
        onChange={(_, next: 'strong' | 'fast' | null) => {
          if (next === 'strong' && strongId) onChange(strongId);
          if (next === 'fast' && fastId) onChange(fastId);
        }}
      >
        {/* Pas de Tooltip autour des ToggleButton : le groupe doit pouvoir leur passer `selected`. */}
        {strongId && (
          <ToggleButton value="strong" title="Modèle le plus puissant" sx={{ px: 1.25, gap: 0.5 }}>
            <PsychologyRoundedIcon fontSize="small" /> Fort
          </ToggleButton>
        )}
        {fastId && (
          <ToggleButton value="fast" title="Modèle le plus rapide" sx={{ px: 1.25, gap: 0.5 }}>
            <BoltRoundedIcon fontSize="small" /> Rapide
          </ToggleButton>
        )}
      </ToggleButtonGroup>
      <Select
        size="small"
        value={value ?? ''}
        disabled={disabled}
        onChange={(e) => onChange(Number(e.target.value))}
        renderValue={(id) => models.find((m) => m.id === id)?.display_name ?? 'Modèle'}
        sx={{ minWidth: 150, maxWidth: { xs: 170, sm: 240 } }}
        aria-label="Choisir un modèle"
      >
        {models.map((model) => (
          <MenuItem key={model.id} value={model.id} sx={{ gap: 2 }}>
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Typography variant="body2" sx={{ fontWeight: 600 }}>
                {model.display_name}
              </Typography>
              <Typography variant="caption" color="text.secondary">
                {model.tag}
                {model.id === strongId && ' · Fort'}
                {model.id === fastId && ' · Rapide'}
              </Typography>
            </Box>
            <CapabilityIcons capabilities={model.capabilities} />
          </MenuItem>
        ))}
      </Select>
    </Stack>
  );
}
