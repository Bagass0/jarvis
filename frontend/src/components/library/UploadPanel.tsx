import CloudUploadRoundedIcon from '@mui/icons-material/CloudUploadRounded';
import CreateNewFolderRoundedIcon from '@mui/icons-material/CreateNewFolderRounded';
import NoteAddRoundedIcon from '@mui/icons-material/NoteAddRounded';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Collapse from '@mui/material/Collapse';
import LinearProgress from '@mui/material/LinearProgress';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { useQueryClient } from '@tanstack/react-query';
import { useRef, useState, type DragEvent } from 'react';

import { type FileToSend, uploadLibraryFiles } from '../../api/knowledge';
import { errorMessage } from '../../stores/notify';
import { ACCEPTED_EXTENSIONS, batches, filesFromDrop, filesFromInput } from '../../utils/files';

interface Progress {
  total: number;
  sent: number;
  added: number;
  duplicates: string[];
  skipped: { path: string; reason: string }[];
  running: boolean;
}

/** Zone d'envoi : fichiers et dossiers entiers (glisser-déposer ou boutons), envoyés par paquets. */
export default function UploadPanel({ folder }: { folder: string }) {
  const queryClient = useQueryClient();
  const filesInput = useRef<HTMLInputElement>(null);
  const folderInput = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [showDetails, setShowDetails] = useState(false);

  async function send(items: FileToSend[]) {
    if (items.length === 0) return;
    setShowDetails(false);
    const state: Progress = { total: items.length, sent: 0, added: 0, duplicates: [], skipped: [], running: true };
    setProgress({ ...state });
    for (const batch of batches(items)) {
      try {
        const result = await uploadLibraryFiles(batch, folder);
        state.added += result.added.length;
        state.duplicates.push(...result.duplicates);
        state.skipped.push(...result.skipped);
      } catch (err) {
        state.skipped.push(...batch.map((b) => ({ path: b.path, reason: errorMessage(err) })));
      }
      state.sent += batch.length;
      setProgress({ ...state });
      queryClient.invalidateQueries({ queryKey: ['library'] });
    }
    setProgress({ ...state, running: false });
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    filesFromDrop(event.dataTransfer).then(send);
  }

  const percent = progress ? (progress.sent / progress.total) * 100 : 0;
  const ignored = progress ? progress.duplicates.length + progress.skipped.length : 0;

  return (
    <Paper
      variant="outlined"
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
      sx={{
        p: { xs: 2, sm: 3 },
        borderStyle: 'dashed',
        borderWidth: 2,
        borderColor: dragging ? 'primary.main' : 'divider',
        bgcolor: dragging ? 'action.hover' : 'transparent',
        transition: 'border-color 120ms, background-color 120ms',
      }}
    >
      <Stack direction={{ xs: 'column', md: 'row' }} sx={{ alignItems: { md: 'center' }, gap: 2 }}>
        <CloudUploadRoundedIcon sx={{ fontSize: 40, color: 'primary.main', display: { xs: 'none', sm: 'block' } }} />
        <Box sx={{ flex: 1 }}>
          <Typography sx={{ fontWeight: 600 }}>
            Glisse ici des fichiers ou des dossiers entiers
            {folder && <> dans « {folder.split('/').pop()} »</>}
          </Typography>
          <Typography variant="body2" color="text.secondary">
            PDF, Word, PowerPoint, Excel, CSV, texte. L'arborescence des dossiers est conservée et sert à la
            recherche (ex. : année, client, projet). Les doublons sont ignorés.
          </Typography>
        </Box>
        <Stack direction="row" spacing={1} sx={{ flexShrink: 0 }}>
          <Button variant="contained" startIcon={<CreateNewFolderRoundedIcon />} onClick={() => folderInput.current?.click()}>
            Ajouter un dossier
          </Button>
          <Button variant="outlined" startIcon={<NoteAddRoundedIcon />} onClick={() => filesInput.current?.click()}>
            Fichiers
          </Button>
        </Stack>
      </Stack>

      <input
        ref={filesInput}
        type="file"
        multiple
        hidden
        accept={ACCEPTED_EXTENSIONS}
        onChange={(e) => {
          send(filesFromInput(e.target.files));
          e.target.value = '';
        }}
      />
      <input
        ref={folderInput}
        type="file"
        hidden
        webkitdirectory="" // choix d'un dossier entier (pris en charge par les navigateurs récents)
        onChange={(e) => {
          send(filesFromInput(e.target.files));
          e.target.value = '';
        }}
      />

      {progress && (
        <Box sx={{ mt: 2 }}>
          {progress.running ? (
            <>
              <LinearProgress variant="determinate" value={percent} sx={{ height: 6, borderRadius: 3 }} />
              <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75 }}>
                Envoi : {progress.sent} / {progress.total} fichiers… (tu peux continuer à naviguer dans la page)
              </Typography>
            </>
          ) : (
            <Alert
              severity={progress.skipped.length ? 'warning' : 'success'}
              onClose={() => setProgress(null)}
              action={
                ignored > 0 ? (
                  <Button color="inherit" size="small" onClick={() => setShowDetails((v) => !v)}>
                    {showDetails ? 'Masquer' : 'Détails'}
                  </Button>
                ) : undefined
              }
            >
              {progress.added} fichier(s) ajouté(s), indexation en cours en arrière-plan.
              {progress.duplicates.length > 0 && ` ${progress.duplicates.length} déjà présent(s).`}
              {progress.skipped.length > 0 && ` ${progress.skipped.length} non pris en charge.`}
            </Alert>
          )}
          <Collapse in={showDetails && !progress.running}>
            <Box sx={{ mt: 1, maxHeight: 220, overflow: 'auto' }}>
              {progress.skipped.map((s) => (
                <Typography key={s.path} variant="caption" component="div">
                  ⚠ <b>{s.path}</b> : {s.reason}
                </Typography>
              ))}
              {progress.duplicates.map((path) => (
                <Typography key={path} variant="caption" component="div" color="text.secondary">
                  ↺ {path} : déjà présent (même contenu)
                </Typography>
              ))}
            </Box>
          </Collapse>
        </Box>
      )}
    </Paper>
  );
}
