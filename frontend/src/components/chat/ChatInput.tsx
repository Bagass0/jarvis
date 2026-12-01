import AttachFileRoundedIcon from '@mui/icons-material/AttachFileRounded';
import LibraryBooksRoundedIcon from '@mui/icons-material/LibraryBooksRounded';
import SendRoundedIcon from '@mui/icons-material/SendRounded';
import StopRoundedIcon from '@mui/icons-material/StopRounded';
import Chip from '@mui/material/Chip';
import CircularProgress from '@mui/material/CircularProgress';
import IconButton from '@mui/material/IconButton';
import InputBase from '@mui/material/InputBase';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { useRef, useState, type KeyboardEvent } from 'react';

import { type DocumentInfo, isPending } from '../../api/knowledge';
import { ACCEPTED_EXTENSIONS } from '../../utils/files';
import { FileIcon } from '../library/DocumentStatusChip';
import { ToneIcon } from '../monitoring/StatusBadge';

interface Props {
  onSend: (text: string) => void;
  onStop: () => void;
  streaming: boolean;
  disabled?: boolean;
  attachments: DocumentInfo[];
  uploading: number; // fichiers en cours d'envoi
  onAttach: (files: File[]) => void;
  onRemoveAttachment: (id: number) => void;
  useLibrary: boolean;
  onToggleLibrary: (value: boolean) => void;
  libraryAvailable: boolean; // la base de connaissances contient des documents prêts
}

export default function ChatInput(props: Props) {
  const { onSend, onStop, streaming, disabled, attachments, uploading } = props;
  const [value, setValue] = useState('');
  const fileInput = useRef<HTMLInputElement>(null);
  const reading = uploading > 0 || attachments.some(isPending);
  const blocked = disabled || reading;

  function submit() {
    const text = value.trim();
    if (!text || streaming || blocked) return;
    onSend(text);
    setValue('');
  }

  function handleKeyDown(event: KeyboardEvent) {
    // Entrée = envoyer, Maj+Entrée = nouvelle ligne
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  }

  return (
    <>
      {(attachments.length > 0 || uploading > 0) && (
        <Stack direction="row" sx={{ gap: 1, flexWrap: 'wrap', mb: 1 }}>
          {attachments.map((a) => {
            const problem = a.status === 'error' || a.status === 'empty';
            return (
              <Tooltip key={a.id} title={problem ? (a.error ?? '') : isPending(a) ? 'Lecture en cours…' : 'Prête'}>
                <Chip
                  size="small"
                  variant="outlined"
                  icon={
                    isPending(a) ? (
                      <CircularProgress size={14} />
                    ) : problem ? (
                      <ToneIcon tone="warning" size={16} />
                    ) : (
                      <FileIcon extension={a.extension} />
                    )
                  }
                  label={a.filename}
                  onDelete={() => props.onRemoveAttachment(a.id)}
                  sx={{ maxWidth: 260 }}
                />
              </Tooltip>
            );
          })}
          {uploading > 0 && (
            <Chip size="small" variant="outlined" icon={<CircularProgress size={14} />} label={`Envoi de ${uploading} fichier(s)…`} />
          )}
        </Stack>
      )}

      <Paper
        variant="outlined"
        sx={{
          display: 'flex',
          alignItems: 'flex-end',
          gap: 0.5,
          p: 1,
          borderRadius: 3,
          '&:focus-within': { borderColor: 'primary.main' },
        }}
      >
        <Tooltip title="Joindre des fichiers (PDF, Word, PowerPoint, Excel, CSV…)">
          <span>
            <IconButton onClick={() => fileInput.current?.click()} disabled={disabled} aria-label="Joindre des fichiers">
              <AttachFileRoundedIcon />
            </IconButton>
          </span>
        </Tooltip>
        <input
          ref={fileInput}
          type="file"
          multiple
          hidden
          accept={ACCEPTED_EXTENSIONS}
          onChange={(e) => {
            props.onAttach(Array.from(e.target.files ?? []));
            e.target.value = '';
          }}
        />
        <InputBase
          multiline
          maxRows={8}
          fullWidth
          autoFocus
          disabled={disabled}
          placeholder="Écris ton message…"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={handleKeyDown}
          sx={{ py: 0.75 }}
        />
        {streaming ? (
          <Tooltip title="Arrêter la génération">
            <IconButton color="error" onClick={onStop} aria-label="Arrêter">
              <StopRoundedIcon />
            </IconButton>
          </Tooltip>
        ) : (
          <Tooltip title={reading ? 'Lecture des pièces jointes en cours…' : ''}>
            <span>
              <IconButton color="primary" onClick={submit} disabled={!value.trim() || blocked} aria-label="Envoyer">
                <SendRoundedIcon />
              </IconButton>
            </span>
          </Tooltip>
        )}
      </Paper>

      <Stack direction="row" sx={{ alignItems: 'center', justifyContent: 'space-between', gap: 1, mt: 0.75, flexWrap: 'wrap' }}>
        {props.libraryAvailable ? (
          <Tooltip
            title={
              props.useLibrary
                ? 'Jarvis cherche dans la base de connaissances avant de répondre et cite ses sources. Clique pour désactiver (réponse plus rapide).'
                : 'Jarvis répond sans consulter la base de connaissances. Clique pour activer.'
            }
          >
            <Chip
              size="small"
              icon={<LibraryBooksRoundedIcon />}
              label="Utiliser la base de connaissances"
              color={props.useLibrary ? 'primary' : 'default'}
              variant={props.useLibrary ? 'filled' : 'outlined'}
              onClick={() => props.onToggleLibrary(!props.useLibrary)}
              aria-pressed={props.useLibrary}
            />
          </Tooltip>
        ) : (
          <span />
        )}
        <Typography variant="caption" color="text.disabled" sx={{ display: { xs: 'none', sm: 'block' } }}>
          Entrée pour envoyer · Maj + Entrée pour aller à la ligne · Tout reste sur ta machine
        </Typography>
      </Stack>
    </>
  );
}
