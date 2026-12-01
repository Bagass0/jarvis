import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import CircularProgress from '@mui/material/CircularProgress';
import Container from '@mui/material/Container';
import Paper from '@mui/material/Paper';
import Skeleton from '@mui/material/Skeleton';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { type ReactNode, useState } from 'react';

import { fetchLibraryDocuments, fetchLibraryStats, reindexLibrary } from '../api/knowledge';
import DocumentBrowser from '../components/library/DocumentBrowser';
import SearchTester from '../components/library/SearchTester';
import SyncSourcesPanel from '../components/library/SyncSourcesPanel';
import UploadPanel from '../components/library/UploadPanel';
import { hasRole, useAuthStore } from '../stores/auth';
import { errorMessage, useNotify } from '../stores/notify';
import { formatBytes } from '../utils/format';

function Tile({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <Paper variant="outlined" sx={{ p: 2 }}>
      <Typography variant="body2" color="text.secondary">
        {label}
      </Typography>
      <Typography component="div" sx={{ fontSize: 26, fontWeight: 700, lineHeight: 1.3 }}>
        {value}
      </Typography>
      {hint && (
        <Typography variant="caption" color="text.secondary">
          {hint}
        </Typography>
      )}
    </Paper>
  );
}

/** Base de connaissances : les documents que Jarvis consulte pour répondre. */
export default function LibraryPage() {
  const user = useAuthStore((s) => s.user);
  const queryClient = useQueryClient();
  const notify = useNotify((s) => s.notify);
  const [folder, setFolder] = useState('');

  const stats = useQuery({
    queryKey: ['library', 'stats'],
    queryFn: fetchLibraryStats,
    refetchInterval: (q) => (q.state.data?.pending ? 3000 : 30_000),
  });
  const pending = stats.data?.pending ?? 0;
  const documents = useQuery({
    queryKey: ['library', 'documents'],
    queryFn: fetchLibraryDocuments,
    refetchInterval: pending ? 3000 : 30_000, // suit l'indexation en direct
  });
  const reindex = useMutation({
    mutationFn: () => reindexLibrary(true),
    onSuccess: (r) => {
      notify(`${r.queued} document(s) à réindexer.`, 'info');
      queryClient.invalidateQueries({ queryKey: ['library'] });
    },
    onError: (err) => notify(errorMessage(err), 'error'),
  });

  const s = stats.data;
  return (
    <Box sx={{ flex: 1, overflowY: 'auto' }}>
      <Container maxWidth="lg" sx={{ py: 3 }}>
        <Typography variant="h5" sx={{ fontWeight: 700 }}>
          Base de connaissances
        </Typography>
        <Typography color="text.secondary" sx={{ mb: 3, maxWidth: 860 }}>
          Les documents que Jarvis consulte pour répondre à tes questions. Glisse ici des fichiers ou des dossiers
          entiers (devis, contrats, fiches fournisseurs, procédures, comptes rendus…), ou relie un NAS : Jarvis
          pourra s'en servir dans le chat et citera ses sources. Tout reste sur la machine, rien ne part sur Internet.
        </Typography>

        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: 'repeat(2, 1fr)', md: 'repeat(4, 1fr)' }, mb: 3 }}>
          {s ? (
            <>
              <Tile label="Documents prêts" value={s.ready.toLocaleString('fr-FR')} hint={`${s.chunks.toLocaleString('fr-FR')} passages indexés`} />
              <Tile
                label="Indexation en cours"
                value={
                  <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                    <span>{s.pending.toLocaleString('fr-FR')}</span>
                    {s.pending > 0 && <CircularProgress size={18} />}
                  </Stack>
                }
                hint={s.pending ? 'en arrière-plan, tu peux continuer' : 'rien en attente'}
              />
              <Tile label="À vérifier" value={(s.errors + s.empty).toLocaleString('fr-FR')} hint="erreurs ou documents scannés" />
              <Tile label="Volume" value={formatBytes(s.size_bytes)} hint={s.embedding_model ? `modèle ${s.embedding_model}` : 'aucun modèle d’embeddings'} />
            </>
          ) : (
            [0, 1, 2, 3].map((i) => <Skeleton key={i} variant="rounded" height={96} />)
          )}
        </Box>

        {s && !s.embedding_model && (
          <Alert severity="error" sx={{ mb: 2 }}>
            Aucun modèle d'embeddings actif : les documents ne peuvent pas être indexés. Un superAdmin doit en choisir
            un dans Administration › Modèles.
          </Alert>
        )}
        {s && s.outdated > 0 && hasRole(user, 'admin') && (
          <Alert
            severity="warning"
            sx={{ mb: 2 }}
            action={
              <Button color="inherit" size="small" loading={reindex.isPending} onClick={() => reindex.mutate()}>
                Réindexer
              </Button>
            }
          >
            {s.outdated} document(s) ont été indexés avec un autre modèle d'embeddings : ils ne sont plus trouvés par la
            recherche tant qu'ils ne sont pas réindexés.
          </Alert>
        )}

        <Stack spacing={2}>
          <UploadPanel folder={folder} />
          <SyncSourcesPanel />
          <SearchTester />
          {documents.data ? (
            <DocumentBrowser documents={documents.data} folder={folder} onFolderChange={setFolder} />
          ) : (
            <Skeleton variant="rounded" height={240} />
          )}
        </Stack>
      </Container>
    </Box>
  );
}
