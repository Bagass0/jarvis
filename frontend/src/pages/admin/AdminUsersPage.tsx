import PersonAddRoundedIcon from '@mui/icons-material/PersonAddRounded';
import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import MenuItem from '@mui/material/MenuItem';
import Paper from '@mui/material/Paper';
import Select from '@mui/material/Select';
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
import Typography from '@mui/material/Typography';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';

import { createUser, fetchUsers, updateUser } from '../../api/endpoints';
import type { User, UserRole } from '../../api/types';
import PageHeader from '../../components/admin/PageHeader';
import { useAuthStore } from '../../stores/auth';
import { errorMessage, useNotify } from '../../stores/notify';
import { formatDate } from '../../utils/format';

const ROLE_LABEL: Record<UserRole, string> = {
  user: 'Utilisateur',
  admin: 'Admin',
  superadmin: 'SuperAdmin',
};

/** Rôles qu'un compte peut attribuer : admin → user uniquement, superadmin → tous. */
const assignableRoles = (actor: User | null): UserRole[] =>
  actor?.role === 'superadmin' ? ['user', 'admin', 'superadmin'] : ['user'];

function CreateUserDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const actor = useAuthStore((s) => s.user);
  const queryClient = useQueryClient();
  const notify = useNotify((s) => s.notify);
  const [form, setForm] = useState({ email: '', full_name: '', password: '', role: 'user' as UserRole });

  const create = useMutation({
    mutationFn: () => createUser(form),
    onSuccess: (user) => {
      notify(`Compte ${user.email} créé.`, 'success');
      queryClient.invalidateQueries({ queryKey: ['admin', 'users'] });
      onClose();
    },
    onError: (err) => notify(errorMessage(err), 'error'),
  });

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    create.mutate();
  }

  return (
    <Dialog open={open} onClose={onClose} maxWidth="xs" fullWidth>
      <form onSubmit={handleSubmit}>
        <DialogTitle>Nouvel utilisateur</DialogTitle>
        <DialogContent>
          <Stack spacing={2.5} sx={{ pt: 1 }}>
            <TextField
              label="Email"
              required
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
            />
            <TextField
              label="Nom"
              value={form.full_name}
              onChange={(e) => setForm({ ...form, full_name: e.target.value })}
            />
            <TextField
              label="Mot de passe"
              type="password"
              required
              value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })}
              helperText="8 caractères minimum"
              slotProps={{ htmlInput: { minLength: 8 } }}
            />
            <TextField
              select
              label="Rôle"
              value={form.role}
              onChange={(e) => setForm({ ...form, role: e.target.value as UserRole })}
            >
              {assignableRoles(actor).map((role) => (
                <MenuItem key={role} value={role}>
                  {ROLE_LABEL[role]}
                </MenuItem>
              ))}
            </TextField>
          </Stack>
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}>
          <Button onClick={onClose}>Annuler</Button>
          <Button type="submit" variant="contained" loading={create.isPending}>
            Créer
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}

export default function AdminUsersPage() {
  const actor = useAuthStore((s) => s.user);
  const queryClient = useQueryClient();
  const notify = useNotify((s) => s.notify);
  const { data, isLoading, error } = useQuery({ queryKey: ['admin', 'users'], queryFn: fetchUsers });
  const [dialogKey, setDialogKey] = useState<number | null>(null);

  const update = useMutation({
    mutationFn: ({ id, payload }: { id: number; payload: Partial<{ role: UserRole; is_active: boolean }> }) =>
      updateUser(id, payload),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['admin', 'users'] }),
    onError: (err) => notify(errorMessage(err), 'error'),
  });

  const canManage = (user: User) =>
    user.id !== actor?.id && (actor?.role === 'superadmin' || user.role === 'user');

  return (
    <>
      <PageHeader
        title="Utilisateurs"
        description="Les comptes qui ont accès à Jarvis. Un admin gère les utilisateurs ; un superAdmin gère aussi les admins, les modèles et les serveurs."
        actions={
          <Button variant="contained" startIcon={<PersonAddRoundedIcon />} onClick={() => setDialogKey(Date.now())}>
            Nouvel utilisateur
          </Button>
        }
      />
      {error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {errorMessage(error)}
        </Alert>
      )}
      <TableContainer component={Paper} variant="outlined">
        <Table size="small" sx={{ minWidth: 640 }}>
          <TableHead>
            <TableRow>
              <TableCell>Utilisateur</TableCell>
              <TableCell>Rôle</TableCell>
              <TableCell>Créé le</TableCell>
              <TableCell align="center">Actif</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {isLoading && (
              <TableRow>
                <TableCell colSpan={4}>
                  <Skeleton height={36} />
                </TableCell>
              </TableRow>
            )}
            {data?.map((user) => (
              <TableRow key={user.id} hover>
                <TableCell>
                  <Typography variant="body2" sx={{ fontWeight: 600 }}>
                    {user.full_name || '—'}
                    {user.id === actor?.id && ' (toi)'}
                  </Typography>
                  <Typography variant="caption" color="text.secondary">
                    {user.email}
                  </Typography>
                </TableCell>
                <TableCell>
                  {canManage(user) && actor?.role === 'superadmin' ? (
                    <Select
                      size="small"
                      value={user.role}
                      onChange={(e) =>
                        update.mutate({ id: user.id, payload: { role: e.target.value as UserRole } })
                      }
                    >
                      {assignableRoles(actor).map((role) => (
                        <MenuItem key={role} value={role}>
                          {ROLE_LABEL[role]}
                        </MenuItem>
                      ))}
                    </Select>
                  ) : (
                    ROLE_LABEL[user.role]
                  )}
                </TableCell>
                <TableCell>{formatDate(user.created_at)}</TableCell>
                <TableCell align="center">
                  <Switch
                    size="small"
                    checked={user.is_active}
                    disabled={!canManage(user)}
                    onChange={() => update.mutate({ id: user.id, payload: { is_active: !user.is_active } })}
                  />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
      {dialogKey !== null && (
        <CreateUserDialog key={dialogKey} open onClose={() => setDialogKey(null)} />
      )}
    </>
  );
}
