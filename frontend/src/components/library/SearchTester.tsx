import ManageSearchRoundedIcon from '@mui/icons-material/ManageSearchRounded';
import OpenInNewRoundedIcon from '@mui/icons-material/OpenInNewRounded';
import Accordion from '@mui/material/Accordion';
import AccordionDetails from '@mui/material/AccordionDetails';
import AccordionSummary from '@mui/material/AccordionSummary';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import IconButton from '@mui/material/IconButton';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useMutation } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';

import { openDocument, searchLibrary } from '../../api/knowledge';
import { errorMessage, useNotify } from '../../stores/notify';

/** « Quels passages Jarvis trouverait-il pour cette question ? » : pour vérifier la qualité. */
export default function SearchTester() {
  const notify = useNotify((s) => s.notify);
  const [query, setQuery] = useState('');
  const search = useMutation({ mutationFn: () => searchLibrary(query.trim()) });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (query.trim()) search.mutate();
  }

  return (
    <Accordion variant="outlined" disableGutters sx={{ '&::before': { display: 'none' } }}>
      <AccordionSummary>
        <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
          <ManageSearchRoundedIcon color="primary" />
          <Box>
            <Typography sx={{ fontWeight: 600 }}>Tester une recherche</Typography>
            <Typography variant="body2" color="text.secondary">
              Pose une question comme dans le chat et vois quels passages Jarvis retrouverait.
            </Typography>
          </Box>
        </Stack>
      </AccordionSummary>
      <AccordionDetails>
        <Stack component="form" direction="row" spacing={1} onSubmit={submit}>
          <TextField
            size="small"
            fullWidth
            placeholder="Pose une question comme dans le chat…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <Button type="submit" variant="contained" loading={search.isPending}>
            Chercher
          </Button>
        </Stack>
        {search.error && (
          <Alert severity="error" sx={{ mt: 2 }}>
            {errorMessage(search.error)}
          </Alert>
        )}
        {search.data?.length === 0 && (
          <Typography color="text.secondary" sx={{ mt: 2 }}>
            Aucun passage pertinent trouvé.
          </Typography>
        )}
        <Stack spacing={1.5} sx={{ mt: 2 }}>
          {search.data?.map((hit, i) => (
            <Paper key={`${hit.document_id}-${i}`} variant="outlined" sx={{ p: 1.5 }}>
              <Stack direction="row" sx={{ alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                <Typography variant="body2" sx={{ fontWeight: 600 }}>
                  {i + 1}. {hit.filename}
                </Typography>
                {hit.location && (
                  <Typography variant="caption" color="text.secondary">
                    {hit.location}
                  </Typography>
                )}
                <Box sx={{ flex: 1 }} />
                {hit.keyword && <Chip size="small" variant="outlined" label="mots-clés" />}
                {hit.similarity != null && (
                  <Chip size="small" variant="outlined" label={`sens ${Math.round(hit.similarity * 100)} %`} />
                )}
                <IconButton size="small" onClick={() => openDocument(hit.document_id).catch((e) => notify(errorMessage(e), 'error'))}>
                  <OpenInNewRoundedIcon fontSize="small" />
                </IconButton>
              </Stack>
              <Typography variant="caption" color="text.secondary" component="div">
                {hit.path}
              </Typography>
              <Typography variant="body2" sx={{ mt: 0.75, whiteSpace: 'pre-wrap' }}>
                {hit.content.length > 400 ? `${hit.content.slice(0, 400)}…` : hit.content}
              </Typography>
            </Paper>
          ))}
        </Stack>
      </AccordionDetails>
    </Accordion>
  );
}
