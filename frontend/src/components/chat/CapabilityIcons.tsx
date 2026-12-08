import BuildRoundedIcon from '@mui/icons-material/BuildRounded';
import DataObjectRoundedIcon from '@mui/icons-material/DataObjectRounded';
import LightbulbRoundedIcon from '@mui/icons-material/LightbulbRounded';
import VisibilityRoundedIcon from '@mui/icons-material/VisibilityRounded';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import type { ReactElement } from 'react';

// Capacités des modèles (déclarées dans le catalogue) que l'on affiche dans l'interface.
const CAPABILITIES: Record<string, { label: string; icon: ReactElement }> = {
  vision: { label: 'Vision : comprend les images', icon: <VisibilityRoundedIcon fontSize="inherit" /> },
  thinking: { label: 'Raisonnement', icon: <LightbulbRoundedIcon fontSize="inherit" /> },
  tools: { label: 'Outils (appels de fonctions)', icon: <BuildRoundedIcon fontSize="inherit" /> },
  embedding: { label: 'Embeddings (RAG)', icon: <DataObjectRoundedIcon fontSize="inherit" /> },
};

export default function CapabilityIcons({ capabilities }: { capabilities: string[] }) {
  const known = capabilities.filter((c) => c in CAPABILITIES);
  if (!known.length) return null;
  return (
    <Stack direction="row" spacing={0.5} sx={{ color: 'text.secondary', fontSize: 16 }}>
      {known.map((capability) => (
        <Tooltip key={capability} title={CAPABILITIES[capability].label}>
          <span style={{ display: 'inline-flex' }}>{CAPABILITIES[capability].icon}</span>
        </Tooltip>
      ))}
    </Stack>
  );
}
