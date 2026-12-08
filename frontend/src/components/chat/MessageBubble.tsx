import ExpandMoreRoundedIcon from '@mui/icons-material/ExpandMoreRounded';
import LightbulbRoundedIcon from '@mui/icons-material/LightbulbRounded';
import Accordion from '@mui/material/Accordion';
import AccordionDetails from '@mui/material/AccordionDetails';
import AccordionSummary from '@mui/material/AccordionSummary';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import CircularProgress from '@mui/material/CircularProgress';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import type { Source } from '../../api/knowledge';
import type { GeneratedFile } from '../../api/types';
import JarvisLogo from '../layout/JarvisLogo';
import GeneratedFiles from './GeneratedFiles';
import Markdown from './Markdown';
import MessageActions from './MessageActions';
import SourcesList from './SourcesList';

export interface DisplayMessage {
  key: string;
  id?: number; // message enregistré
  role: 'user' | 'assistant';
  content: string;
  thinking: string | null;
  modelTag: string | null;
  streaming?: boolean;
  sources?: Source[] | null; // documents consultés / cités
  notices?: string[]; // ex. : pièce jointe illisible, recherche indisponible
  status?: string | null; // étape en cours avant le 1er mot
  createdAt?: string; // message enregistré
  files?: GeneratedFile[] | null; // fichiers fabriqués par Jarvis
  filesPath?: string; // réponse enregistrée : ses fichiers sont téléchargeables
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

/** Actions possibles sur un message enregistré (absentes pendant une réponse en cours). */
export interface BubbleActions {
  onRetry?: () => void;
  onFork?: () => void;
  onSubmitEdit?: (text: string) => void;
}

// Les actions apparaissent au survol du message (toujours visibles sur écran tactile)
const hoverActions = {
  '& .message-actions': { opacity: 0, transition: 'opacity 0.15s' },
  '&:hover .message-actions, &:focus-within .message-actions': { opacity: 1 },
  '@media (hover: none)': { '& .message-actions': { opacity: 1 } },
} as const;

function EditBox({ initial, onCancel, onSubmit }: { initial: string; onCancel: () => void; onSubmit: (t: string) => void }) {
  const [text, setText] = useState(initial);
  const submit = () => text.trim() && onSubmit(text.trim());
  return (
    <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 3, width: '100%' }}>
      <TextField
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            submit();
          } else if (e.key === 'Escape') onCancel();
        }}
        multiline
        autoFocus
        fullWidth
        variant="standard"
        slotProps={{ input: { disableUnderline: true } }}
      />
      <Stack direction="row" spacing={1} sx={{ justifyContent: 'flex-end', mt: 1 }}>
        <Button size="small" color="inherit" onClick={onCancel}>
          Annuler
        </Button>
        <Button size="small" variant="contained" onClick={submit} disabled={!text.trim()}>
          Envoyer
        </Button>
      </Stack>
    </Paper>
  );
}

export default function MessageBubble({ message, actions }: { message: DisplayMessage; actions?: BubbleActions }) {
  const [editing, setEditing] = useState(false);
  if (message.role === 'user') {
    if (editing && actions?.onSubmitEdit) {
      const submitEdit = actions.onSubmitEdit;
      return (
        <EditBox
          initial={message.content}
          onCancel={() => setEditing(false)}
          onSubmit={(text) => {
            setEditing(false);
            submitEdit(text);
          }}
        />
      );
    }
    return (
      <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', ...hoverActions }}>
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
        {actions && (
          <MessageActions
            text={message.content}
            createdAt={message.createdAt}
            align="right"
            onFork={actions.onFork}
            onRetry={actions.onRetry}
            onEdit={actions.onSubmitEdit && (() => setEditing(true))}
          />
        )}
      </Box>
    );
  }

  // Étape en cours : avant le 1er mot, ou une recherche sur Internet décidée pendant la réflexion
  const waiting = message.streaming && !message.content && (!message.thinking || !!message.status);
  // Étape après un début de réponse (recherche, rédaction d'un fichier) : affichée sous le texte
  const stepAfterText = message.streaming && !!message.content && !!message.status;
  const step = (
    <Stack direction="row" spacing={1} sx={{ alignItems: 'center', color: 'text.secondary', py: 0.5 }}>
      <CircularProgress size={14} />
      <Typography variant="body2">{message.status ?? 'Jarvis prépare sa réponse…'}</Typography>
    </Stack>
  );
  return (
    <Stack direction="row" spacing={1.5} sx={{ alignItems: 'flex-start', ...hoverActions }}>
      <Box sx={{ pt: 0.25 }}>
        <JarvisLogo size={28} />
      </Box>
      <Box sx={{ flex: 1, minWidth: 0 }}>
        {message.thinking && (
          <ThinkingBlock text={message.thinking} active={!!message.streaming && !message.content} />
        )}
        {waiting && step}
        {message.notices?.map((notice) => (
          <Typography key={notice} variant="caption" color="warning.main" component="div" sx={{ mb: 0.75 }}>
            ⚠ {notice}
          </Typography>
        ))}
        {message.content && <Markdown>{message.content}</Markdown>}
        {stepAfterText && step}
        {message.files && message.files.length > 0 && (
          <GeneratedFiles files={message.files} basePath={message.filesPath} />
        )}
        {message.sources && message.sources.length > 0 && (
          <SourcesList sources={message.sources} content={message.content} streaming={message.streaming} />
        )}
        {!message.streaming && actions && message.content && (
          <Box sx={{ ml: -1 }}>
            <MessageActions
              text={message.content}
              createdAt={message.createdAt}
              timeLast
              onRetry={actions.onRetry}
              extra={
                message.modelTag && (
                  <Typography variant="caption" color="text.disabled" sx={{ ml: 1 }}>
                    {message.modelTag}
                  </Typography>
                )
              }
            />
          </Box>
        )}
      </Box>
    </Stack>
  );
}
