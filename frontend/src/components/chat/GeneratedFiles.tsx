import DescriptionOutlinedIcon from '@mui/icons-material/DescriptionOutlined';
import FileDownloadOutlinedIcon from '@mui/icons-material/FileDownloadOutlined';
import PictureAsPdfOutlinedIcon from '@mui/icons-material/PictureAsPdfOutlined';
import SlideshowOutlinedIcon from '@mui/icons-material/SlideshowOutlined';
import TableChartOutlinedIcon from '@mui/icons-material/TableChartOutlined';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import ButtonBase from '@mui/material/ButtonBase';
import CircularProgress from '@mui/material/CircularProgress';
import Stack from '@mui/material/Stack';
import { alpha } from '@mui/material/styles';
import Typography from '@mui/material/Typography';

import type { GeneratedFile } from '../../api/types';
import { useDownload } from './useDownload';

/** Apparence de chaque format : icône, couleur, nature du fichier. */
const KINDS: Record<string, { Icon: typeof DescriptionOutlinedIcon; color: string; kind: string }> = {
  pdf: { Icon: PictureAsPdfOutlinedIcon, color: '#E5484D', kind: 'Document' },
  docx: { Icon: DescriptionOutlinedIcon, color: '#3E7BFA', kind: 'Document' },
  xlsx: { Icon: TableChartOutlinedIcon, color: '#30A46C', kind: 'Tableur' },
  pptx: { Icon: SlideshowOutlinedIcon, color: '#F76B15', kind: 'Présentation' },
};

/**
 * Fichiers fabriqués par Jarvis dans une réponse, présentés comme dans Claude : une carte par
 * fichier (cliquer la télécharge), puis « Tout télécharger » (archive ZIP) s'il y en a plusieurs.
 * `basePath` absent : réponse encore en cours, les fichiers seront téléchargeables à la fin.
 */
export default function GeneratedFiles({ files, basePath }: { files: GeneratedFile[]; basePath?: string }) {
  const { busy, error, start } = useDownload();
  return (
    <Stack spacing={1} sx={{ my: 1.5, maxWidth: 520 }}>
      {files.map((file, n) => {
        const path = basePath && `${basePath}/${n}`;
        const { Icon, color, kind } = KINDS[file.format] ?? KINDS.docx;
        return (
          <ButtonBase
            key={n}
            disabled={!path}
            onClick={path ? () => start(path) : undefined}
            title={path ? 'Télécharger' : 'Téléchargeable à la fin de la réponse'}
            sx={{
              justifyContent: 'flex-start',
              textAlign: 'left',
              gap: 1.5,
              p: 1.5,
              borderRadius: '12px',
              border: 1,
              borderColor: 'divider',
              bgcolor: (t) => alpha(t.palette.text.primary, 0.03),
              transition: 'background-color .15s',
              '&:hover': { bgcolor: (t) => alpha(t.palette.text.primary, 0.07) },
              '&:hover .file-download': { opacity: 1 },
            }}
          >
            <Box
              sx={{
                width: 40,
                height: 40,
                flexShrink: 0,
                borderRadius: '8px',
                display: 'grid',
                placeItems: 'center',
                color,
                bgcolor: alpha(color, 0.14),
              }}
            >
              {path && busy === path ? <CircularProgress size={18} sx={{ color }} /> : <Icon fontSize="small" />}
            </Box>
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Typography variant="body2" noWrap sx={{ fontWeight: 500 }}>
                {file.title}
              </Typography>
              <Typography variant="caption" color="text.secondary">
                {kind} · {file.format.toUpperCase()}
              </Typography>
            </Box>
            {path && (
              <FileDownloadOutlinedIcon
                className="file-download"
                fontSize="small"
                sx={{ color: 'text.secondary', opacity: 0, transition: 'opacity .15s', '@media (hover: none)': { opacity: 1 } }}
              />
            )}
          </ButtonBase>
        );
      })}
      {basePath && files.length > 1 && (
        <Box>
          <Button
            size="small"
            variant="outlined"
            color="inherit"
            startIcon={busy === basePath ? <CircularProgress size={14} /> : <FileDownloadOutlinedIcon />}
            disabled={busy === basePath}
            onClick={() => start(basePath)}
            sx={{ borderRadius: '8px', borderColor: 'divider', textTransform: 'none' }}
          >
            Tout télécharger
          </Button>
        </Box>
      )}
      {error && (
        <Typography variant="caption" color="error">
          {error}
        </Typography>
      )}
    </Stack>
  );
}
