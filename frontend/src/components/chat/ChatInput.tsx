import SendRoundedIcon from '@mui/icons-material/SendRounded';
import StopRoundedIcon from '@mui/icons-material/StopRounded';
import IconButton from '@mui/material/IconButton';
import InputBase from '@mui/material/InputBase';
import Paper from '@mui/material/Paper';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { useState, type KeyboardEvent } from 'react';

interface Props {
  onSend: (text: string) => void;
  onStop: () => void;
  streaming: boolean;
  disabled?: boolean;
}

export default function ChatInput({ onSend, onStop, streaming, disabled }: Props) {
  const [value, setValue] = useState('');

  function submit() {
    const text = value.trim();
    if (!text || streaming || disabled) return;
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
      <Paper
        variant="outlined"
        sx={{
          display: 'flex',
          alignItems: 'flex-end',
          gap: 1,
          p: 1,
          pl: 2,
          borderRadius: 3,
          '&:focus-within': { borderColor: 'primary.main' },
        }}
      >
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
          <IconButton
            color="primary"
            onClick={submit}
            disabled={!value.trim() || disabled}
            aria-label="Envoyer"
          >
            <SendRoundedIcon />
          </IconButton>
        )}
      </Paper>
      <Typography
        variant="caption"
        color="text.disabled"
        sx={{ display: { xs: 'none', sm: 'block' }, textAlign: 'center', mt: 0.75 }}
      >
        Entrée pour envoyer · Maj + Entrée pour aller à la ligne · Tout reste sur ta machine
      </Typography>
    </>
  );
}
