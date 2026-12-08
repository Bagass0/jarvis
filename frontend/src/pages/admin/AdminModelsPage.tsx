import AddRoundedIcon from '@mui/icons-material/AddRounded';
import BoltRoundedIcon from '@mui/icons-material/BoltRounded';
import DataObjectRoundedIcon from '@mui/icons-material/DataObjectRounded';
import DeleteOutlineRoundedIcon from '@mui/icons-material/DeleteOutlineRounded';
import MoreVertRoundedIcon from '@mui/icons-material/MoreVertRounded';
import PsychologyRoundedIcon from '@mui/icons-material/PsychologyRounded';
import RefreshRoundedIcon from '@mui/icons-material/RefreshRounded';
import RocketLaunchRoundedIcon from '@mui/icons-material/RocketLaunchRounded';
import TuneRoundedIcon from '@mui/icons-material/TuneRounded';
import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import IconButton from '@mui/material/IconButton';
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
import { Fragment, useState } from 'react';

import {
  deleteAdminModel,
  fetchAdminModels,
  fetchProviders,
  refreshAdminModel,
  setDefaultModel,
  updateAdminModel,
} from '../../api/endpoints';
import type { AdminModel, DefaultKind } from '../../api/types';
import ModelFormDialog from '../../components/admin/ModelFormDialog';
import { LaunchBanner, LaunchDialog, useLaunchStatus } from '../../components/admin/ModelLaunch';
import PageHeader from '../../components/admin/PageHeader';
import CapabilityIcons from '../../components/chat/CapabilityIcons';
import ConfirmDialog from '../../components/common/ConfirmDialog';
import { errorMessage, useNotify } from '../../stores/notify';
import { formatContext } from '../../utils/format';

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
  const [toLaunch, setToLaunch] = useState<AdminModel | null>(null);
  const launchStatus = useLaunchStatus();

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
    mutationFn: (id: number) => deleteAdminModel(id),
    onSuccess: () => {
      notify('Modèle supprimé.', 'success');
      setToDelete(null);
      invalidate();
    },
    onError,
  });

  const providers = providersQuery.data ?? [];
  // Par catégorie (Chat, Code, Vision, Embeddings), puis les modèles servis d'abord, puis par nom
  const categoryOrder = Object.keys(CATEGORY_LABEL);
  const models = [...(modelsQuery.data ?? [])].sort(
    (a, b) =>
      categoryOrder.indexOf(a.category) - categoryOrder.indexOf(b.category) ||
      Number(b.installed === true) - Number(a.installed === true) ||
      a.display_name.localeCompare(b.display_name, 'fr'),
  );
  const offline = models.some((m) => m.installed === null);

  return (
    <>
      <PageHeader
        title="Modèles"
        description={
          <>
            Les modèles servis par vLLM : règle-les, choisis le modèle <b>Rapide</b> (celui du chat par
            défaut) et le <b>Fort</b> (le plus puissant, en tête de la liste du chat).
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

      <LaunchBanner status={launchStatus} models={models} />
      {offline && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          Un serveur de modèles est injoignable : l'état de ses modèles ne peut pas être vérifié. Voir
          Administration › Serveurs.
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
                  <TableCell colSpan={7}>
                    <Skeleton height={36} />
                  </TableCell>
                </TableRow>
              ))}
            {models.map((model, i) => {
              const firstOfCategory = i === 0 || models[i - 1].category !== model.category;
              const count = models.filter((m) => m.category === model.category).length;
              return (
                <Fragment key={model.id}>
                {firstOfCategory && (
                  <TableRow>
                    <TableCell colSpan={7} sx={{ bgcolor: 'action.hover', py: 1 }}>
                      <Typography variant="subtitle2" component="span" sx={{ fontWeight: 700 }}>
                        {CATEGORY_LABEL[model.category]}
                      </Typography>
                      <Typography variant="caption" color="text.secondary" component="span" sx={{ ml: 1 }}>
                        {count} modèle{count > 1 ? 's' : ''}
                      </Typography>
                    </TableCell>
                  </TableRow>
                )}
                <TableRow hover>
                  <TableCell>
                    <Typography variant="body2" sx={{ fontWeight: 600 }}>
                      {model.display_name}
                    </Typography>
                    <Typography variant="caption" color="text.secondary">
                      {model.tag} · {model.provider_name}
                    </Typography>
                  </TableCell>
                  <TableCell>
                    <CapabilityIcons capabilities={model.capabilities} />
                  </TableCell>
                  <TableCell>{formatContext(model.context_length)}</TableCell>
                  <TableCell>
                    {model.installed === null ? (
                      <Chip size="small" variant="outlined" color="warning" label="Serveur injoignable" />
                    ) : model.installed ? (
                      <Chip
                        size="small"
                        variant="outlined"
                        color="success"
                        label="Servi"
                      />
                    ) : launchStatus?.state === 'starting' && launchStatus.names.includes(model.tag) ? (
                      <Chip size="small" variant="outlined" color="info" label="Lancement…" />
                    ) : (
                      <Tooltip title="Aucune instance vLLM ne sert ce modèle sur cette machine. Menu ⋮ › « Lancer sur cette machine » pour le démarrer.">
                        <Chip size="small" variant="outlined" label="Pas servi ici" />
                      </Tooltip>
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
                </Fragment>
              );
            })}
            {modelsQuery.isSuccess && models.length === 0 && (
              <TableRow>
                <TableCell colSpan={7} align="center" sx={{ py: 4, color: 'text.secondary' }}>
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
            Utiliser comme « Rapide » (par défaut)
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
        {menu?.model.launchable && menu.model.installed === false && launchStatus?.available && (
          <MenuItem
            onClick={() => {
              setToLaunch(menu.model);
              setMenu(null);
            }}
          >
            <ListItemIcon>
              <RocketLaunchRoundedIcon fontSize="small" />
            </ListItemIcon>
            Lancer sur cette machine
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
        <MenuItem
          sx={{ color: 'error.main' }}
          onClick={() => {
            if (menu) setToDelete(menu.model);
            setMenu(null);
          }}
        >
          <ListItemIcon>
            <DeleteOutlineRoundedIcon fontSize="small" color="error" />
          </ListItemIcon>
          Supprimer
        </MenuItem>
      </Menu>

      <LaunchDialog
        model={toLaunch}
        status={launchStatus}
        models={models}
        onClose={() => setToLaunch(null)}
        onLaunched={() => {
          setToLaunch(null);
          invalidate();
        }}
      />

      <ModelFormDialog
        open={dialog.open}
        model={dialog.model}
        providers={providers}
        onClose={() => setDialog({ open: false, model: null })}
        onSaved={() => {
          setDialog({ open: false, model: null });
          invalidate();
        }}
      />

      <ConfirmDialog
        open={!!toDelete}
        title={`Supprimer ${toDelete?.display_name ?? ''} ?`}
        confirmLabel="Supprimer"
        danger
        loading={removal.isPending}
        onClose={() => setToDelete(null)}
        onConfirm={() => toDelete && removal.mutate(toDelete.id)}
      >
        Le modèle ne sera plus proposé dans Jarvis. Les conversations existantes sont conservées.
      </ConfirmDialog>
    </>
  );
}
