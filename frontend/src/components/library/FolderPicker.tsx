import ChevronRightRoundedIcon from '@mui/icons-material/ChevronRightRounded';
import ExpandMoreRoundedIcon from '@mui/icons-material/ExpandMoreRounded';
import FolderRoundedIcon from '@mui/icons-material/FolderRounded';
import Box from '@mui/material/Box';
import Checkbox from '@mui/material/Checkbox';
import CircularProgress from '@mui/material/CircularProgress';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

interface Props {
  /** Sous-dossiers de chaque dossier déjà parcouru ('' = racine du partage). */
  tree: Record<string, string[]>;
  loadFolder: (path: string) => Promise<void>;
  selected: string[];
  onChange: (selected: string[]) => void;
}

const join = (parent: string, name: string) => (parent ? `${parent}/${name}` : name);
const isInside = (path: string, folder: string) => path.startsWith(`${folder}/`);

/** Arborescence du partage, chargée au fur et à mesure, pour cocher les dossiers à synchroniser. */
export default function FolderPicker({ tree, loadFolder, selected, onChange }: Props) {
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState<string | null>(null);

  async function toggleExpand(path: string) {
    const next = new Set(expanded);
    if (next.has(path)) {
      next.delete(path);
    } else {
      next.add(path);
      if (!tree[path]) {
        setLoading(path);
        try {
          await loadFolder(path);
        } finally {
          setLoading(null);
        }
      }
    }
    setExpanded(next);
  }

  function toggleSelect(path: string) {
    if (selected.includes(path)) onChange(selected.filter((p) => p !== path));
    // Cocher un dossier inclut ses sous-dossiers : inutile de les garder cochés à part
    else onChange([...selected.filter((p) => !isInside(p, path)), path].sort());
  }

  function renderLevel(parent: string, depth: number) {
    const names = tree[parent] ?? [];
    if (names.length === 0) {
      return (
        <Typography variant="body2" color="text.secondary" sx={{ pl: depth * 3 + 5.5, py: 0.5 }}>
          Aucun sous-dossier
        </Typography>
      );
    }
    return names.map((name) => {
      const path = join(parent, name);
      const included = selected.some((s) => isInside(path, s)); // un dossier parent est coché
      const open = expanded.has(path);
      return (
        <Box key={path}>
          <Stack direction="row" sx={{ alignItems: 'center', pl: depth * 3, minHeight: 36 }}>
            <IconButton size="small" aria-label={open ? `Replier ${name}` : `Déplier ${name}`} onClick={() => toggleExpand(path)}>
              {loading === path ? (
                <CircularProgress size={16} />
              ) : open ? (
                <ExpandMoreRoundedIcon fontSize="small" />
              ) : (
                <ChevronRightRoundedIcon fontSize="small" />
              )}
            </IconButton>
            <Checkbox
              size="small"
              checked={included || selected.includes(path)}
              disabled={included}
              onChange={() => toggleSelect(path)}
              slotProps={{ input: { 'aria-label': `Synchroniser ${name}` } }}
            />
            <FolderRoundedIcon sx={{ color: '#f2a600', fontSize: 20, mr: 1 }} />
            <Typography variant="body2" noWrap sx={{ minWidth: 0 }}>
              {name}
            </Typography>
          </Stack>
          {open && tree[path] && renderLevel(path, depth + 1)}
        </Box>
      );
    });
  }

  return (
    <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 1, maxHeight: 280, overflowY: 'auto', py: 0.5, pr: 1 }}>
      {renderLevel('', 0)}
    </Box>
  );
}
