import FileDownloadRoundedIcon from '@mui/icons-material/FileDownloadRounded';
import Button from '@mui/material/Button';
import CircularProgress from '@mui/material/CircularProgress';
import ListItemText from '@mui/material/ListItemText';
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { download } from '../../api/client';

const FORMATS = [
  { value: 'pdf', label: 'PDF', detail: 'Prêt à envoyer ou imprimer' },
  { value: 'docx', label: 'Word (.docx)', detail: 'Modifiable avant envoi' },
] as const;

/** « Exporter » sous une réponse : la télécharge en PDF ou en Word, aux couleurs de l'agence. */
export default function ExportButton({ path }: { path: string }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const exportAs = async (format: string) => {
    setAnchor(null);
    setBusy(true);
    setError(null);
    try {
      await download(`${path}?format=${format}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Export impossible');
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Button
        size="small"
        color="inherit"
        disabled={busy}
        startIcon={busy ? <CircularProgress size={14} /> : <FileDownloadRoundedIcon fontSize="small" />}
        onClick={(e) => setAnchor(e.currentTarget)}
        sx={{ color: 'text.secondary', minWidth: 0, px: 1, py: 0.25, fontSize: '0.75rem' }}
      >
        Exporter
      </Button>
      <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)}>
        {FORMATS.map((f) => (
          <MenuItem key={f.value} onClick={() => exportAs(f.value)}>
            <ListItemText primary={f.label} secondary={f.detail} />
          </MenuItem>
        ))}
      </Menu>
      {error && (
        <Typography variant="caption" color="error">
          {error}
        </Typography>
      )}
    </>
  );
}
