import AddRoundedIcon from '@mui/icons-material/AddRounded';
import BoltRoundedIcon from '@mui/icons-material/BoltRounded';
import DataObjectRoundedIcon from '@mui/icons-material/DataObjectRounded';
import DeleteOutlineRoundedIcon from '@mui/icons-material/DeleteOutlineRounded';
import DownloadRoundedIcon from '@mui/icons-material/DownloadRounded';
import MoreVertRoundedIcon from '@mui/icons-material/MoreVertRounded';
import PsychologyRoundedIcon from '@mui/icons-material/PsychologyRounded';
import RefreshRoundedIcon from '@mui/icons-material/RefreshRounded';
import TuneRoundedIcon from '@mui/icons-material/TuneRounded';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import Chip from '@mui/material/Chip';
import FormControlLabel from '@mui/material/FormControlLabel';
import IconButton from '@mui/material/IconButton';
import LinearProgress from '@mui/material/LinearProgress';
import ListItemIcon from '@mui/material/ListItemIcon';
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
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
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { streamSSE } from '../../api/client';
import {
  deleteAdminModel,
  fetchAdminModels,
  fetchProviders,
  refreshAdminModel,
  setDefaultModel,
  updateAdminModel,
} from '../../api/endpoints';
import type { AdminModel, DefaultKind, PullEvent } from '../../api/types';
import ModelFormDialog from '../../components/admin/ModelFormDialog';
import PageHeader from '../../components/admin/PageHeader';
import CapabilityIcons from '../../components/chat/CapabilityIcons';
import ConfirmDialog from '../../components/common/ConfirmDialog';
import { errorMessage, useNotify } from '../../stores/notify';
import { formatBytes, formatContext } from '../../utils/format';

interface PullState {
  status: string;
  percent: number | null;
}

const CATEGORY_LABEL = { chat: 'Chat', code: 'Code', vision: 'Vision', embedding: 'Embeddings' };

export default function AdminModelsPage() {
  const queryClient = useQueryClient();
  const notify = useNotify((s) => s.notify);
  const modelsQuery = useQuery({ queryKey: ['admin', 'models'], queryFn: fetchAdminModels });
  const providersQuery = useQuery({ queryKey: ['admin', 'providers'], queryFn: fetchProviders });

  const [dialog, setDialog] = useState<{ open: boolean; model: AdminModel | null }>({
    open: false,
    model: null,
  });
  const [menu, setMenu] = useState<{ anchor: HTMLElement; model: AdminModel } | null>(null);
  const [toDelete, setToDelete] = useState<AdminModel | null>(null);
  const [deleteFiles, setDeleteFiles] = useState(false);
  const [pulls, setPulls] = useState<Record<number, PullState>>({});

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['admin', 'models'] });
    queryClient.invalidateQueries({ queryKey: ['models'] }); // sélecteur du chat
  };
  const onError = (err: Error) => notify(errorMessage(err), 'error');

  const toggle = useMutation({
    mutationFn: (m: AdminModel) => updateAdminModel(m.id, { is_enabled: !m.is_enabled }),
    onSuccess: invalidate,
    onError,
  });
  const makeDefault = useMutation({
    mutationFn: ({ id, kind }: { id: number; kind: DefaultKind }) => setDefaultModel(id, kind),
    onSuccess: (m) => {
      notify(`« ${m.display_name} » est maintenant le modèle par défaut.`, 'success');
      invalidate();
    },
    onError,
  });
  const refresh = useMutation({
    mutationFn: (id: number) => refreshAdminModel(id),
    onSuccess: () => {
      notify('Informations du modèle mises à jour.', 'success');
      invalidate();
    },
    onError,
  });
  const removal = useMutation({
    mutationFn: ({ id, files }: { id: number; files: boolean }) => deleteAdminModel(id, files),
    onSuccess: () => {
      notify('Modèle supprimé.', 'success');
      setToDelete(null);
      invalidate();
    },
    onError,
  });

  /** Téléchargement avec progression en direct (flux SSE). */
  async function pull(model: AdminModel) {
    setPulls((p) => ({ ...p, [model.id]: { status: 'Démarrage…', percent: null } }));
    try {
      for await (const event of streamSSE<PullEvent>(`/admin/models/${model.id}/pull`, {})) {
        if (event.type === 'progress') {
          const percent =
            event.total && event.completed != null ? (event.completed / event.total) * 100 : null;
          setPulls((p) => ({ ...p, [model.id]: { status: event.status, percent } }));
        } else if (event.type === 'error') {
          throw new Error(event.message);
        } else if (event.type === 'done') {
          notify(`« ${model.display_name} » est téléchargé et prêt.`, 'success');
        }
      }
    } catch (err) {
      notify(errorMessage(err), 'error');
    } finally {
      setPulls(({ [model.id]: _, ...rest }) => rest);
      invalidate();
    }
  }

  const providers = providersQuery.data ?? [];
  const models = modelsQuery.data ?? [];
  const offline = models.some((m) => m.installed === null);

  return (
    <>
      <PageHeader
        title="Modèles"
        description={
          <>
            Ajoute n'importe quel modèle de la bibliothèque Ollama, règle-le, et choisis ceux qui
            servent de boutons <b>Fort</b> et <b>Rapide</b> dans le chat.
          </>
        }
        actions={
          <Button
            variant="contained"
            startIcon={<AddRoundedIcon />}
            onClick={() => setDialog({ open: true, model: null })}
            disabled={providers.length === 0}
          >
            Ajouter un modèle
          </Button>
        }
      />

      {offline && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          Un serveur Ollama est injoignable : l'état des modèles ne peut pas être vérifié. En dev,
          vérifie qu'Ollama est lancé sur le Mac (<code>ollama serve</code> ou l'application).
        </Alert>
      )}
      {modelsQuery.error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {errorMessage(modelsQuery.error)}
        </Alert>
      )}

      <TableContainer component={Paper} variant="outlined">
        <Table size="small" sx={{ minWidth: 900 }}>
          <TableHead>
            <TableRow>
              <TableCell>Modèle</TableCell>
              <TableCell>Catégorie</TableCell>
              <TableCell>Capacités</TableCell>
              <TableCell>Contexte</TableCell>
              <TableCell sx={{ minWidth: 190 }}>État</TableCell>
              <TableCell>Par défaut</TableCell>
              <TableCell align="center">Activé</TableCell>
              <TableCell align="right">Actions</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {modelsQuery.isLoading &&
              Array.from({ length: 4 }, (_, i) => (
                <TableRow key={i}>
                  <TableCell colSpan={8}>
                    <Skeleton height={36} />
                  </TableCell>
                </TableRow>
              ))}
            {models.map((model) => {
              const pullState = pulls[model.id];
              return (
                <TableRow key={model.id} hover>
                  <TableCell>
                    <Typography variant="body2" sx={{ fontWeight: 600 }}>
                      {model.display_name}
                    </Typography>
                    <Typography variant="caption" color="text.secondary">
                      {model.tag} · {model.provider_name}
                    </Typography>
                  </TableCell>
                  <TableCell>{CATEGORY_LABEL[model.category]}</TableCell>
                  <TableCell>
                    <CapabilityIcons capabilities={model.capabilities} />
                  </TableCell>
                  <TableCell>{formatContext(model.context_length)}</TableCell>
                  <TableCell>
                    {pullState ? (
                      <Box>
                        <LinearProgress
                          variant={pullState.percent === null ? 'indeterminate' : 'determinate'}
                          value={pullState.percent ?? 0}
                        />
                        <Typography variant="caption" color="text.secondary" noWrap component="div">
                          {pullState.status}
                          {pullState.percent !== null && ` · ${pullState.percent.toFixed(0)} %`}
                        </Typography>
                      </Box>
                    ) : model.installed === null ? (
                      <Chip size="small" variant="outlined" color="warning" label="Serveur injoignable" />
                    ) : model.installed ? (
                      <Chip
                        size="small"
                        variant="outlined"
                        color="success"
                        label={`Installé · ${formatBytes(model.size_bytes)}`}
                      />
                    ) : (
                      <Button size="small" startIcon={<DownloadRoundedIcon />} onClick={() => pull(model)}>
                        Télécharger
                      </Button>
                    )}
                  </TableCell>
                  <TableCell>
                    <Stack direction="row" spacing={0.5}>
                      {model.is_default_strong && (
                        <Chip size="small" color="primary" icon={<PsychologyRoundedIcon />} label="Fort" />
                      )}
                      {model.is_default_fast && (
                        <Chip size="small" color="secondary" icon={<BoltRoundedIcon />} label="Rapide" />
                      )}
                      {model.is_default_embedding && (
                        <Chip size="small" icon={<DataObjectRoundedIcon />} label="Embeddings" />
                      )}
                    </Stack>
                  </TableCell>
                  <TableCell align="center">
                    <Switch
                      size="small"
                      checked={model.is_enabled}
                      onChange={() => toggle.mutate(model)}
                      slotProps={{ input: { 'aria-label': 'Activer le modèle' } }}
                    />
                  </TableCell>
                  <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                    <Tooltip title="Régler">
                      <IconButton size="small" onClick={() => setDialog({ open: true, model })}>
                        <TuneRoundedIcon fontSize="small" />
                      </IconButton>
                    </Tooltip>
                    <IconButton
                      size="small"
                      aria-label="Plus d'actions"
                      onClick={(e) => setMenu({ anchor: e.currentTarget, model })}
                    >
                      <MoreVertRoundedIcon fontSize="small" />
                    </IconButton>
                  </TableCell>
                </TableRow>
              );
            })}
            {modelsQuery.isSuccess && models.length === 0 && (
              <TableRow>
                <TableCell colSpan={8} align="center" sx={{ py: 4, color: 'text.secondary' }}>
                  Aucun modèle déclaré. Clique sur « Ajouter un modèle ».
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </TableContainer>

      {/* Menu d'actions secondaires */}
      <Menu anchorEl={menu?.anchor} open={!!menu} onClose={() => setMenu(null)}>
        {menu && menu.model.category !== 'embedding' && [
          <MenuItem
            key="strong"
            disabled={menu.model.is_default_strong || !menu.model.is_enabled}
            onClick={() => {
              makeDefault.mutate({ id: menu.model.id, kind: 'strong' });
              setMenu(null);
            }}
          >
            <ListItemIcon>
              <PsychologyRoundedIcon fontSize="small" />
            </ListItemIcon>
            Utiliser comme « Fort »
          </MenuItem>,
          <MenuItem
            key="fast"
            disabled={menu.model.is_default_fast || !menu.model.is_enabled}
            onClick={() => {
              makeDefault.mutate({ id: menu.model.id, kind: 'fast' });
              setMenu(null);
            }}
          >
            <ListItemIcon>
              <BoltRoundedIcon fontSize="small" />
            </ListItemIcon>
            Utiliser comme « Rapide »
          </MenuItem>,
        ]}
        {menu && menu.model.category === 'embedding' && (
          <MenuItem
            disabled={menu.model.is_default_embedding || !menu.model.is_enabled}
            onClick={() => {
              makeDefault.mutate({ id: menu.model.id, kind: 'embedding' });
              setMenu(null);
            }}
          >
            <ListItemIcon>
              <DataObjectRoundedIcon fontSize="small" />
            </ListItemIcon>
            Utiliser pour les embeddings
          </MenuItem>
        )}
        {menu?.model.installed && (
          <MenuItem
            onClick={() => {
              refresh.mutate(menu.model.id);
              setMenu(null);
            }}
          >
            <ListItemIcon>
              <RefreshRoundedIcon fontSize="small" />
            </ListItemIcon>
            Relire les capacités
          </MenuItem>
        )}
        {menu?.model.installed && (
          <MenuItem
            onClick={() => {
              pull(menu.model);
              setMenu(null);
            }}
          >
            <ListItemIcon>
              <DownloadRoundedIcon fontSize="small" />
            </ListItemIcon>
            Mettre à jour (re-télécharger)
          </MenuItem>
        )}
        <MenuItem
          sx={{ color: 'error.main' }}
          onClick={() => {
            if (menu) {
              setDeleteFiles(false);
              setToDelete(menu.model);
            }
            setMenu(null);
          }}
        >
          <ListItemIcon>
            <DeleteOutlineRoundedIcon fontSize="small" color="error" />
          </ListItemIcon>
          Supprimer
        </MenuItem>
      </Menu>

      <ModelFormDialog
        open={dialog.open}
        model={dialog.model}
        providers={providers}
        onClose={() => setDialog({ open: false, model: null })}
        onSaved={(saved, pullNow) => {
          setDialog({ open: false, model: null });
          invalidate();
          if (pullNow) pull(saved);
        }}
      />

      <ConfirmDialog
        open={!!toDelete}
        title={`Supprimer ${toDelete?.display_name ?? ''} ?`}
        confirmLabel="Supprimer"
        danger
        loading={removal.isPending}
        onClose={() => setToDelete(null)}
        onConfirm={() => toDelete && removal.mutate({ id: toDelete.id, files: deleteFiles })}
      >
        <Typography variant="body2" sx={{ mb: 1 }}>
          Le modèle ne sera plus proposé dans Jarvis. Les conversations existantes sont conservées.
        </Typography>
        {toDelete?.installed && (
          <FormControlLabel
            control={<Checkbox checked={deleteFiles} onChange={(e) => setDeleteFiles(e.target.checked)} />}
            label={`Supprimer aussi les fichiers du serveur (libère ${formatBytes(toDelete.size_bytes)})`}
          />
        )}
      </ConfirmDialog>
    </>
  );
}
