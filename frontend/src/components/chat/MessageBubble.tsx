import ExpandMoreRoundedIcon from '@mui/icons-material/ExpandMoreRounded';
import LightbulbRoundedIcon from '@mui/icons-material/LightbulbRounded';
import Accordion from '@mui/material/Accordion';
import AccordionDetails from '@mui/material/AccordionDetails';
import AccordionSummary from '@mui/material/AccordionSummary';
import Box from '@mui/material/Box';
import CircularProgress from '@mui/material/CircularProgress';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';

import type { Source } from '../../api/knowledge';
import JarvisLogo from '../layout/JarvisLogo';
import ExportButton from './ExportButton';
import Markdown from './Markdown';
import SourcesList from './SourcesList';

export interface DisplayMessage {
  key: string;
  role: 'user' | 'assistant';
  content: string;
  thinking: string | null;
  modelTag: string | null;
  streaming?: boolean;
  sources?: Source[] | null; // documents consultés / cités
  notices?: string[]; // ex. : pièce jointe illisible, recherche indisponible
  status?: string | null; // étape en cours avant le 1er mot
  exportPath?: string; // réponse enregistrée : exportable en PDF / Word
}

function ThinkingBlock({ text, active }: { text: string; active: boolean }) {
  return (
    <Accordion
      disableGutters
      variant="outlined"
      sx={{ mb: 1.5, borderRadius: 2, '&::before': { display: 'none' }, bgcolor: 'transparent' }}
    >
      <AccordionSummary expandIcon={<ExpandMoreRoundedIcon />} sx={{ minHeight: 40 }}>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', color: 'text.secondary' }}>
          {active ? <CircularProgress size={14} /> : <LightbulbRoundedIcon fontSize="small" />}
          <Typography variant="body2">{active ? 'Réflexion en cours…' : 'Raisonnement'}</Typography>
        </Stack>
      </AccordionSummary>
      <AccordionDetails>
        <Typography
          variant="body2"
          color="text.secondary"
          sx={{ whiteSpace: 'pre-wrap', maxHeight: 320, overflowY: 'auto' }}
        >
          {text}
        </Typography>
      </AccordionDetails>
    </Accordion>
  );
}

export default function MessageBubble({ message }: { message: DisplayMessage }) {
  if (message.role === 'user') {
    return (
      <Box sx={{ display: 'flex', justifyContent: 'flex-end' }}>
        <Paper
          sx={{
            px: 2,
            py: 1.25,
            maxWidth: '85%',
            borderRadius: 3,
            borderBottomRightRadius: 6,
            bgcolor: 'primary.main',
            color: 'primary.contrastText',
            whiteSpace: 'pre-wrap',
            wordBreak: 'break-word',
          }}
        >
          {message.content}
        </Paper>
      </Box>
    );
  }

  // Étape en cours : avant le 1er mot, ou une recherche sur Internet décidée pendant la réflexion
  const waiting = message.streaming && !message.content && (!message.thinking || !!message.status);
  return (
    <Stack direction="row" spacing={1.5} sx={{ alignItems: 'flex-start' }}>
      <Box sx={{ pt: 0.25 }}>
        <JarvisLogo size={28} />
      </Box>
      <Box sx={{ flex: 1, minWidth: 0 }}>
        {message.thinking && (
          <ThinkingBlock text={message.thinking} active={!!message.streaming && !message.content} />
        )}
        {waiting && (
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center', color: 'text.secondary', py: 0.5 }}>
            <CircularProgress size={14} />
            <Typography variant="body2">{message.status ?? 'Jarvis prépare sa réponse…'}</Typography>
          </Stack>
        )}
        {message.notices?.map((notice) => (
          <Typography key={notice} variant="caption" color="warning.main" component="div" sx={{ mb: 0.75 }}>
            ⚠ {notice}
          </Typography>
        ))}
        {message.content && <Markdown>{message.content}</Markdown>}
        {message.sources && message.sources.length > 0 && (
          <SourcesList sources={message.sources} content={message.content} streaming={message.streaming} />
        )}
        {!message.streaming && (message.modelTag || message.exportPath) && (
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mt: 0.5, ml: -1 }}>
            {message.exportPath && <ExportButton path={message.exportPath} />}
            {message.modelTag && (
              <Typography variant="caption" color="text.disabled">
                {message.modelTag}
              </Typography>
            )}
          </Stack>
        )}
      </Box>
    </Stack>
  );
}
