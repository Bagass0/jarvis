import AddRoundedIcon from '@mui/icons-material/AddRounded';
import DeleteOutlineRoundedIcon from '@mui/icons-material/DeleteOutlineRounded';
import EditRoundedIcon from '@mui/icons-material/EditRounded';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import IconButton from '@mui/material/IconButton';
import Paper from '@mui/material/Paper';
import Skeleton from '@mui/material/Skeleton';
import Stack from '@mui/material/Stack';
import Switch from '@mui/material/Switch';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableContainer from '@mui/material/TableContainer';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';

import { createProvider, deleteProvider, fetchProviders, updateProvider } from '../../api/endpoints';
import type { Provider } from '../../api/types';
import { useDownloads } from '../../api/useDownloads';
import PageHeader from '../../components/admin/PageHeader';
import PrimaryServerCard from '../../components/admin/PrimaryServerCard';
import ConfirmDialog from '../../components/common/ConfirmDialog';
import { errorMessage, useNotify } from '../../stores/notify';
import { formatBytes } from '../../utils/format';

function ProviderDialog({
  open,
  provider,
  onClose,
}: {
  open: boolean;
  provider: Provider | null;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const notify = useNotify((s) => s.notify);
  const [name, setName] = useState(provider?.name ?? '');
  const [baseUrl, setBaseUrl] = useState(provider?.base_url ?? 'http://');

  const save = useMutation({
    mutationFn: () =>
      provider
        ? updateProvider(provider.id, { name, ...(provider.config_key ? {} : { base_url: baseUrl }) })
        : createProvider({ name, base_url: baseUrl }),
    onSuccess: (saved) => {
      notify(
        saved.online
          ? `« ${saved.name} » est joignable.`
          : `« ${saved.name} » enregistré, mais injoignable pour l'instant.`,
        saved.online ? 'success' : 'warning',
      );
      queryClient.invalidateQueries({ queryKey: ['admin', 'providers'] });
      onClose();
    },
    onError: (err) => notify(errorMessage(err), 'error'),
  });

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <form onSubmit={handleSubmit}>
        <DialogTitle>{provider ? 'Modifier le serveur' : 'Ajouter un serveur Ollama'}</DialogTitle>
        <DialogContent>
          <Stack spacing={2.5} sx={{ pt: 1 }}>
            <TextField
              label="Nom"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="ex : Serveur GPU bureau"
            />
            <TextField
              label="Adresse"
              required
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="http://192.168.1.50:11434"
              disabled={!!provider?.config_key}
              helperText={
                provider?.config_key
                  ? 'Définie par la configuration (.env) : non modifiable ici.'
                  : 'Adresse vue depuis le backend (ex : un autre PC du réseau avec Ollama).'
              }
            />
          </Stack>
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}>
          <Button onClick={onClose}>Annuler</Button>
          <Button type="submit" variant="contained" loading={save.isPending}>
            Enregistrer
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}

export default function AdminProvidersPage() {
  const queryClient = useQueryClient();
  const notify = useNotify((s) => s.notify);
  const { data, isLoading, isFetching, error, refetch } = useQuery({
    queryKey: ['admin', 'providers'],
    queryFn: fetchProviders,
  });
  const downloads = useDownloads();
  const [dialog, setDialog] = useState<{ open: boolean; provider: Provider | null; key: number }>({
    open: false,
    provider: null,
    key: 0,
  });
  const [toDelete, setToDelete] = useState<Provider | null>(null);

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['admin', 'providers'] });
    queryClient.invalidateQueries({ queryKey: ['admin', 'models'] });
    queryClient.invalidateQueries({ queryKey: ['models'] });
  };
  const toggle = useMutation({
    mutationFn: (p: Provider) => updateProvider(p.id, { is_active: !p.is_active }),
    onSuccess: invalidate,
    onError: (err) => notify(errorMessage(err), 'error'),
  });
  const removal = useMutation({
    mutationFn: (id: number) => deleteProvider(id),
    onSuccess: () => {
      setToDelete(null);
      invalidate();
    },
    onError: (err) => notify(errorMessage(err), 'error'),
  });

  // La clé force un formulaire neuf à chaque ouverture
  const open = (provider: Provider | null) =>
    setDialog((d) => ({ open: true, provider, key: d.key + 1 }));

  return (
    <>
      <PageHeader
        title="Serveurs"
        description="Les machines qui font tourner les modèles : choisis celle qu'utilise Jarvis, et télécharge-y les modèles."
      />
      {error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {errorMessage(error)}
        </Alert>
      )}
      <PrimaryServerCard
        providers={data}
        downloads={downloads.data ?? []}
        refreshing={isFetching}
        onRefresh={() => refetch()}
      />

      <Stack
        direction={{ xs: 'column', sm: 'row' }}
        sx={{ mb: 2, gap: 1, justifyContent: 'space-between', alignItems: { sm: 'center' } }}
      >
        <Box>
          <Typography variant="h6" sx={{ fontWeight: 700 }}>
            Tous les serveurs
          </Typography>
          <Typography variant="body2" color="text.secondary">
            Ajoute un autre PC avec Ollama (ex : une machine avec une bonne carte graphique).
          </Typography>
        </Box>
        <Button variant="outlined" startIcon={<AddRoundedIcon />} onClick={() => open(null)}>
          Ajouter un serveur
        </Button>
      </Stack>
      <TableContainer component={Paper} variant="outlined">
        <Table size="small" sx={{ minWidth: 700 }}>
          <TableHead>
            <TableRow>
              <TableCell>Nom</TableCell>
              <TableCell>Adresse</TableCell>
              <TableCell>État</TableCell>
              <TableCell>Modèles installés</TableCell>
              <TableCell align="center">Actif</TableCell>
              <TableCell align="right">Actions</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {isLoading && (
              <TableRow>
                <TableCell colSpan={6}>
                  <Skeleton height={36} />
                </TableCell>
              </TableRow>
            )}
            {data?.map((provider) => (
              <TableRow key={provider.id} hover>
                <TableCell>
                  <Typography variant="body2" sx={{ fontWeight: 600 }}>
                    {provider.name}
                  </Typography>
                  {provider.config_key && (
                    <Typography variant="caption" color="text.secondary">
                      Défini par la configuration
                    </Typography>
                  )}
                </TableCell>
                <TableCell>
                  <Typography variant="body2" sx={{ fontFamily: 'monospace' }}>
                    {provider.base_url}
                  </Typography>
                </TableCell>
                <TableCell>
                  {provider.online ? (
                    <Chip
                      size="small"
                      color="success"
                      variant="outlined"
                      label={`En ligne · v${provider.version}`}
                    />
                  ) : (
                    <Tooltip title={provider.error ?? ''}>
                      <Chip size="small" color="error" variant="outlined" label="Hors ligne" />
                    </Tooltip>
                  )}
                </TableCell>
                <TableCell>
                  {provider.installed_count == null
                    ? '—'
                    : `${provider.installed_count} · ${formatBytes(provider.installed_bytes)}`}
                </TableCell>
                <TableCell align="center">
                  <Switch
                    size="small"
                    checked={provider.is_active}
                    disabled={provider.is_primary}
                    onChange={() => toggle.mutate(provider)}
                  />
                </TableCell>
                <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                  <IconButton size="small" aria-label="Modifier" onClick={() => open(provider)}>
                    <EditRoundedIcon fontSize="small" />
                  </IconButton>
                  {!provider.config_key && (
                    <IconButton size="small" aria-label="Supprimer" onClick={() => setToDelete(provider)}>
                      <DeleteOutlineRoundedIcon fontSize="small" />
                    </IconButton>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>

      <ProviderDialog
        key={dialog.key}
        open={dialog.open}
        provider={dialog.provider}
        onClose={() => setDialog((d) => ({ ...d, open: false }))}
      />
      <ConfirmDialog
        open={!!toDelete}
        title="Supprimer ce serveur ?"
        confirmLabel="Supprimer"
        danger
        loading={removal.isPending}
        onClose={() => setToDelete(null)}
        onConfirm={() => toDelete && removal.mutate(toDelete.id)}
      >
        « {toDelete?.name} » sera retiré de Jarvis. Les modèles rattachés doivent être supprimés
        avant.
      </ConfirmDialog>
    </>
  );
}
