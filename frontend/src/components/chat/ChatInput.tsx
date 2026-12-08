import AttachFileRoundedIcon from '@mui/icons-material/AttachFileRounded';
import LightbulbRoundedIcon from '@mui/icons-material/LightbulbRounded';
import PublicRoundedIcon from '@mui/icons-material/PublicRounded';
import SendRoundedIcon from '@mui/icons-material/SendRounded';
import StopRoundedIcon from '@mui/icons-material/StopRounded';
import Chip from '@mui/material/Chip';
import ListItemText from '@mui/material/ListItemText';
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
import CircularProgress from '@mui/material/CircularProgress';
import IconButton from '@mui/material/IconButton';
import InputBase from '@mui/material/InputBase';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { useRef, useState, type KeyboardEvent } from 'react';

import { type DocumentInfo, isPending } from '../../api/knowledge';
import type { WebMode } from '../../stores/chatPrefs';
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
  webMode: WebMode;
  onWebModeChange: (value: WebMode) => void;
  webAvailable: boolean; // recherche sur Internet configurée côté serveur
  webAutoAvailable: boolean; // le modèle choisi sait décider seul de chercher
  thinking: boolean; // bouton « Réflexion » activé
  onThinkingChange: (value: boolean) => void;
  thinkingAvailable: boolean; // le modèle choisi sait raisonner
}

const WEB_MODES: { value: WebMode; label: string; detail: string }[] = [
  { value: 'off', label: 'Désactivé', detail: 'Jarvis ne va jamais sur Internet.' },
  {
    value: 'auto',
    label: 'Auto',
    detail: 'Jarvis cherche seulement quand la question le demande (actualité, prix, horaires…).',
  },
  {
    value: 'always',
    label: 'Toujours',
    detail: 'Jarvis cherche avant chaque réponse (quelques secondes de plus à chaque fois).',
  },
];

export default function ChatInput(props: Props) {
  const { onSend, onStop, streaming, disabled, attachments, uploading } = props;
  const [value, setValue] = useState('');
  const [webMenu, setWebMenu] = useState<HTMLElement | null>(null);
  const autoUnavailable = props.webMode === 'auto' && !props.webAutoAvailable;
  const webOn = props.webMode !== 'off' && !autoUnavailable;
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
            <Chip
              size="small"
              variant="outlined"
              icon={<CircularProgress size={14} />}
              label={`Envoi de ${uploading} fichier(s)…`}
            />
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
            <IconButton
              onClick={() => fileInput.current?.click()}
              disabled={disabled}
              aria-label="Joindre des fichiers"
            >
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

      <Stack
        direction="row"
        sx={{
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 1,
          mt: 0.75,
          flexWrap: 'wrap',
        }}
      >
        <Stack direction="row" sx={{ gap: 0.75, flexWrap: 'wrap' }}>
          {props.thinkingAvailable && (
            <Tooltip
              title={
                props.thinking
                  ? 'Jarvis réfléchit avant de répondre : plus lent, plus juste pour les calculs, comparaisons et plans.'
                  : 'Activer la réflexion : Jarvis raisonne avant de répondre (plus lent, plus juste).'
              }
            >
              <Chip
                size="small"
                icon={<LightbulbRoundedIcon />}
                label="Réflexion"
                color={props.thinking ? 'primary' : 'default'}
                variant={props.thinking ? 'filled' : 'outlined'}
                onClick={() => props.onThinkingChange(!props.thinking)}
                aria-pressed={props.thinking}
              />
            </Tooltip>
          )}
          {props.webAvailable && (
            <>
              <Tooltip
                title={
                  autoUnavailable
                    ? 'Ce modèle ne sait pas décider seul de chercher : choisis un modèle plus gros (ex. : « Fort »), ou « Toujours ».'
                    : WEB_MODES.find((m) => m.value === props.webMode)?.detail
                }
              >
                <Chip
                  size="small"
                  icon={<PublicRoundedIcon />}
                  label={`Internet : ${WEB_MODES.find((m) => m.value === props.webMode)?.label}${autoUnavailable ? ' (indisponible)' : ''}`}
                  color={webOn ? 'primary' : 'default'}
                  variant={webOn ? 'filled' : 'outlined'}
                  onClick={(e) => setWebMenu(e.currentTarget)}
                  aria-haspopup="menu"
                />
              </Tooltip>
              <Menu
                anchorEl={webMenu}
                open={!!webMenu}
                onClose={() => setWebMenu(null)}
                anchorOrigin={{ vertical: 'top', horizontal: 'left' }}
                transformOrigin={{ vertical: 'bottom', horizontal: 'left' }}
              >
                {WEB_MODES.map((mode) => (
                  <MenuItem
                    key={mode.value}
                    selected={mode.value === props.webMode}
                    disabled={mode.value === 'auto' && !props.webAutoAvailable}
                    onClick={() => {
                      props.onWebModeChange(mode.value);
                      setWebMenu(null);
                    }}
                    sx={{ maxWidth: 380, whiteSpace: 'normal' }}
                  >
                    <ListItemText
                      primary={mode.label}
                      secondary={
                        mode.value === 'auto' && !props.webAutoAvailable
                          ? 'Indisponible avec ce modèle : il faut un modèle plus gros (ex. : « Fort »).'
                          : mode.detail
                      }
                    />
                  </MenuItem>
                ))}
              </Menu>
            </>
          )}
        </Stack>
        <Typography variant="caption" color="text.disabled" sx={{ display: { xs: 'none', sm: 'block' } }}>
          Entrée pour envoyer · Maj + Entrée pour aller à la ligne ·{' '}
          {webOn && props.webAvailable ? 'Seule la recherche sort sur Internet' : 'Tout reste sur ta machine'}
        </Typography>
      </Stack>
    </>
  );
}
