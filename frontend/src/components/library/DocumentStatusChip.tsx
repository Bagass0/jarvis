import ArticleRoundedIcon from '@mui/icons-material/ArticleRounded';
import DescriptionRoundedIcon from '@mui/icons-material/DescriptionRounded';
import InsertDriveFileRoundedIcon from '@mui/icons-material/InsertDriveFileRounded';
import PictureAsPdfRoundedIcon from '@mui/icons-material/PictureAsPdfRounded';
import SlideshowRoundedIcon from '@mui/icons-material/SlideshowRounded';
import TableChartRoundedIcon from '@mui/icons-material/TableChartRounded';
import Chip from '@mui/material/Chip';
import CircularProgress from '@mui/material/CircularProgress';
import Tooltip from '@mui/material/Tooltip';

import type { DocumentInfo } from '../../api/knowledge';
import { ToneIcon } from '../monitoring/StatusBadge';

/** Icône selon le type de fichier. */
export function FileIcon({ extension }: { extension: string }) {
  const sx = { fontSize: 20, flexShrink: 0 };
  switch (extension) {
    case '.pdf':
      return <PictureAsPdfRoundedIcon sx={{ ...sx, color: '#dc3c3d' }} />;
    case '.docx':
      return <DescriptionRoundedIcon sx={{ ...sx, color: '#257de0' }} />;
    case '.pptx':
      return <SlideshowRoundedIcon sx={{ ...sx, color: '#f47230' }} />;
    case '.xlsx':
    case '.xlsm':
    case '.csv':
      return <TableChartRoundedIcon sx={{ ...sx, color: '#008a17' }} />;
    case '.txt':
    case '.md':
      return <ArticleRoundedIcon sx={{ ...sx, color: 'text.secondary' }} />;
    default:
      return <InsertDriveFileRoundedIcon sx={{ ...sx, color: 'text.secondary' }} />;
  }
}

/** État d'indexation d'un document (icône + libellé, jamais la couleur seule). */
export default function DocumentStatusChip({ document }: { document: DocumentInfo }) {
  switch (document.status) {
    case 'ready':
      return (
        <Tooltip title={`${document.chunk_count} passage(s) indexé(s)`}>
          <Chip size="small" variant="outlined" icon={<ToneIcon tone="ok" size={16} />} label="Prêt" />
        </Tooltip>
      );
    case 'queued':
      return <Chip size="small" variant="outlined" label="En attente" />;
    case 'processing':
      return <Chip size="small" variant="outlined" icon={<CircularProgress size={12} />} label="Lecture…" />;
    case 'empty':
      return (
        <Tooltip title={document.error ?? ''}>
          <Chip size="small" variant="outlined" icon={<ToneIcon tone="warning" size={16} />} label="Sans texte (scan ?)" />
        </Tooltip>
      );
    default:
      return (
        <Tooltip title={document.error ?? ''}>
          <Chip size="small" variant="outlined" icon={<ToneIcon tone="critical" size={16} />} label="Erreur" />
        </Tooltip>
      );
  }
}
