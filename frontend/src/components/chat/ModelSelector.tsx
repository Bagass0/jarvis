import Box from '@mui/material/Box';
import MenuItem from '@mui/material/MenuItem';
import Select from '@mui/material/Select';
import Typography from '@mui/material/Typography';

import type { ChatModel, ModelCategory, ModelsResponse } from '../../api/types';
import CapabilityIcons from './CapabilityIcons';

const CATEGORIES: ModelCategory[] = ['chat', 'code', 'vision', 'embedding'];

interface Props {
  data: ModelsResponse | undefined;
  value: number | null;
  onChange: (modelId: number) => void;
  disabled?: boolean;
}

/** Liste des modèles activés : « Rapide » (par défaut) en tête, puis « Fort », puis les autres. */
export default function ModelSelector({ data, value, onChange, disabled }: Props) {
  if (!data || data.models.length === 0) return null;
  const { models, default_strong_id: strongId, default_fast_id: fastId } = data;
  // Ordre : ce que cette machine sait faire tourner d'abord (Rapide, Fort, puis par nom), ensuite les
  // modèles qu'elle ne sert pas, grisés (Fort, puis du plus léger au plus lourd)
  const rank = (m: ChatModel) => (m.id === fastId ? 0 : m.id === strongId ? 1 : 2);
  const size = (m: ChatModel) => Number(/(\d+(?:\.\d+)?)b\b/i.exec(m.tag)?.[1] ?? 0);
  const unavailable = (m: ChatModel) => m.installed === false;
  const sorted = [...models].sort(
    (a, b) =>
      Number(unavailable(a)) - Number(unavailable(b)) ||
      rank(a) - rank(b) ||
      (unavailable(a) ? size(a) - size(b) : 0) ||
      CATEGORIES.indexOf(a.category) - CATEGORIES.indexOf(b.category) ||
      a.display_name.localeCompare(b.display_name, 'fr'),
  );

  return (
    <Select
      size="small"
      value={value ?? ''}
      disabled={disabled}
      onChange={(e) => onChange(Number(e.target.value))}
      renderValue={(id) => models.find((m) => m.id === id)?.display_name ?? 'Modèle'}
      sx={{ minWidth: 150, maxWidth: { xs: 170, sm: 240 } }}
      aria-label="Choisir un modèle"
    >
      {sorted.map((model) => (
        <MenuItem
          key={model.id}
          value={model.id}
          title={unavailable(model) ? 'Pas servi sur cette machine' : undefined}
          sx={{ gap: 2, opacity: unavailable(model) ? 0.45 : 1 }}
        >
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Typography variant="body2" sx={{ fontWeight: 600 }}>
              {model.display_name}
            </Typography>
            <Typography variant="caption" color="text.secondary">
              {model.tag}
              {model.id === fastId && ' · Rapide (par défaut)'}
              {model.id === strongId && ' · Fort'}
            </Typography>
          </Box>
          <CapabilityIcons capabilities={model.capabilities} />
        </MenuItem>
      ))}
    </Select>
  );
}
