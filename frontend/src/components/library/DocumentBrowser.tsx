import DeleteOutlineRoundedIcon from '@mui/icons-material/DeleteOutlineRounded';
import FolderRoundedIcon from '@mui/icons-material/FolderRounded';
import OpenInNewRoundedIcon from '@mui/icons-material/OpenInNewRounded';
import RefreshRoundedIcon from '@mui/icons-material/RefreshRounded';
import SearchRoundedIcon from '@mui/icons-material/SearchRounded';
import SyncRoundedIcon from '@mui/icons-material/SyncRounded';
import Box from '@mui/material/Box';
import Breadcrumbs from '@mui/material/Breadcrumbs';
import Button from '@mui/material/Button';
import IconButton from '@mui/material/IconButton';
import InputAdornment from '@mui/material/InputAdornment';
import Link from '@mui/material/Link';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useMemo, useState } from 'react';

import {
  deleteLibraryDocument,
  deleteLibraryFolder,
  type DocumentInfo,
  isPending,
  openDocument,
  reindexDocument,
} from '../../api/knowledge';
import { hasRole, useAuthStore } from '../../stores/auth';
import { errorMessage, useNotify } from '../../stores/notify';
import { formatBytes, formatDate } from '../../utils/format';
import ConfirmDialog from '../common/ConfirmDialog';
import DocumentStatusChip, { FileIcon } from './DocumentStatusChip';

type Filter = 'all' | 'pending' | 'problems';
const PAGE = 200;

interface FolderEntry {
  name: string;
  path: string;
  count: number;
  pending: number;
  problems: number;
  synced: number; // documents venant d'un NAS (gérés par la synchronisation)
}

/** Sous-dossiers et fichiers directs d'un dossier, à partir des chemins des documents. */
function listFolder(documents: DocumentInfo[], folder: string) {
  const prefix = folder ? `${folder}/` : '';
  const folders = new Map<string, FolderEntry>();
  const files: DocumentInfo[] = [];
  for (const d of documents) {
    if (!d.path.startsWith(prefix)) continue;
    const rest = d.path.slice(prefix.length);
    const slash = rest.indexOf('/');
    if (slash === -1) {
      files.push(d);
      continue;
    }
    const name = rest.slice(0, slash);
    const entry = folders.get(name) ?? { name, path: prefix + name, count: 0, pending: 0, problems: 0, synced: 0 };
    entry.count += 1;
    if (isPending(d)) entry.pending += 1;
    if (d.status === 'error' || d.status === 'empty') entry.problems += 1;
    if (d.source_id !== null) entry.synced += 1;
    folders.set(name, entry);
  }
  return {
    folders: [...folders.values()].sort((a, b) => a.name.localeCompare(b.name, 'fr', { numeric: true })),
    files: files.sort((a, b) => a.filename.localeCompare(b.filename, 'fr', { numeric: true })),
  };
}

interface Props {
  documents: DocumentInfo[];
  folder: string;
  onFolderChange: (folder: string) => void;
}

/** Navigation dans la base, dossier par dossier, avec recherche par nom et filtres d'état. */
export default function DocumentBrowser({ documents, folder, onFolderChange }: Props) {
  const user = useAuthStore((s) => s.user);
  const isAdmin = hasRole(user, 'admin');
  const queryClient = useQueryClient();
  const notify = useNotify((s) => s.notify);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<Filter>('all');
  const [shown, setShown] = useState(PAGE);
  const [toDelete, setToDelete] = useState<{ kind: 'file'; doc: DocumentInfo } | { kind: 'folder'; entry: FolderEntry } | null>(null);

  const refresh = () => queryClient.invalidateQueries({ queryKey: ['library'] });
  const onError = (err: Error) => notify(errorMessage(err), 'error');
  const removal = useMutation({
    mutationFn: async () => {
      if (!toDelete) return;
      if (toDelete.kind === 'file') await deleteLibraryDocument(toDelete.doc.id);
      else await deleteLibraryFolder(toDelete.entry.path);
    },
    onSuccess: () => {
      notify('Supprimé de la base.', 'success');
      setToDelete(null);
      refresh();
    },
    onError,
  });
  const reindex = useMutation({
    mutationFn: (id: number) => reindexDocument(id),
    onSuccess: () => {
      notify('Réindexation programmée.', 'info');
      refresh();
    },
    onError,
  });

  // Recherche par nom ou filtre d'état : liste à plat dans tous les dossiers
  const flat = query.trim() !== '' || filter !== 'all';
  const view = useMemo(() => {
    if (!flat) return listFolder(documents, folder);
    const q = query.trim().toLocaleLowerCase('fr');
    const files = documents.filter(
      (d) =>
        (!q || d.path.toLocaleLowerCase('fr').includes(q)) &&
        (filter === 'all' ||
          (filter === 'pending' && isPending(d)) ||
          (filter === 'problems' && (d.status === 'error' || d.status === 'empty'))),
    );
    return { folders: [] as FolderEntry[], files };
  }, [documents, folder, flat, query, filter]);

  const crumbs = folder ? folder.split('/') : [];
  const canEdit = (d: DocumentInfo) => isAdmin || d.uploaded_by === user?.id;

  return (
    <Paper variant="outlined">
      <Stack
        direction={{ xs: 'column', md: 'row' }}
        sx={{ p: 2, gap: 1.5, alignItems: { md: 'center' }, borderBottom: 1, borderColor: 'divider' }}
      >
        <Breadcrumbs sx={{ flex: 1, minWidth: 0 }} maxItems={5}>
          <Link component="button" underline="hover" color={folder ? 'inherit' : 'text.primary'} onClick={() => onFolderChange('')}>
            Tous les dossiers
          </Link>
          {crumbs.map((name, i) => {
            const path = crumbs.slice(0, i + 1).join('/');
            return (
              <Link
                key={path}
                component="button"
                underline="hover"
                color={i === crumbs.length - 1 ? 'text.primary' : 'inherit'}
                onClick={() => onFolderChange(path)}
              >
                {name}
              </Link>
            );
          })}
        </Breadcrumbs>
        <TextField
          size="small"
          placeholder="Chercher un fichier par son nom…"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setShown(PAGE);
          }}
          slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchRoundedIcon fontSize="small" /></InputAdornment> } }}
          sx={{ minWidth: { md: 280 } }}
        />
        <ToggleButtonGroup size="small" exclusive value={filter} onChange={(_, v: Filter | null) => v && setFilter(v)}>
          <ToggleButton value="all">Tous</ToggleButton>
          <ToggleButton value="pending">En cours</ToggleButton>
          <ToggleButton value="problems">À vérifier</ToggleButton>
        </ToggleButtonGroup>
      </Stack>

      {view.folders.length === 0 && view.files.length === 0 && (
        <Typography color="text.secondary" sx={{ p: 4, textAlign: 'center' }}>
          {flat ? 'Aucun fichier ne correspond.' : 'Ce dossier est vide : glisse des fichiers ou des dossiers ci-dessus.'}
        </Typography>
      )}

      {view.folders.map((entry) => (
        <Stack
          key={entry.path}
          direction="row"
          role="button"
          tabIndex={0}
          aria-label={`Ouvrir le dossier ${entry.name}`}
          onClick={() => onFolderChange(entry.path)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              onFolderChange(entry.path);
            }
          }}
          sx={{
            px: 2,
            py: 1.25,
            gap: 1.5,
            alignItems: 'center',
            cursor: 'pointer',
            borderBottom: 1,
            borderColor: 'divider',
            '&:hover, &:focus-visible': { bgcolor: 'action.hover', outline: 'none' },
          }}
        >
          <FolderRoundedIcon sx={{ color: '#f2a600', fontSize: 22 }} />
          <Typography sx={{ fontWeight: 600, minWidth: 0 }} noWrap>
            {entry.name}
          </Typography>
          {entry.synced === entry.count && (
            <Tooltip title="Synchronisé depuis un NAS : mis à jour automatiquement">
              <SyncRoundedIcon sx={{ fontSize: 16, color: 'text.secondary' }} />
            </Tooltip>
          )}
          <Box sx={{ flex: 1 }} />
          <Typography variant="body2" color="text.secondary" sx={{ flexShrink: 0 }}>
            {entry.count} fichier{entry.count > 1 ? 's' : ''}
            {entry.pending > 0 && ` · ${entry.pending} en cours`}
            {entry.problems > 0 && ` · ${entry.problems} à vérifier`}
          </Typography>
          {isAdmin && entry.synced < entry.count && (
            <Tooltip title="Supprimer ce dossier de la base">
              <IconButton
                size="small"
                onClick={(e) => {
                  e.stopPropagation();
                  setToDelete({ kind: 'folder', entry });
                }}
              >
                <DeleteOutlineRoundedIcon fontSize="small" />
              </IconButton>
            </Tooltip>
          )}
        </Stack>
      ))}

      {view.files.slice(0, shown).map((d) => (
        <Stack
          key={d.id}
          direction={{ xs: 'column', sm: 'row' }}
          sx={{ px: 2, py: 1, gap: { xs: 0.5, sm: 1.5 }, alignItems: { sm: 'center' }, borderBottom: 1, borderColor: 'divider' }}
        >
          <Stack direction="row" sx={{ gap: 1.5, alignItems: 'center', flex: 1, minWidth: 0 }}>
            <FileIcon extension={d.extension} />
            <Box sx={{ minWidth: 0 }}>
              <Stack direction="row" sx={{ gap: 0.75, alignItems: 'center', minWidth: 0 }}>
                <Typography variant="body2" noWrap title={d.path}>
                  {d.filename}
                </Typography>
                {d.source_id !== null && (
                  <Tooltip title="Synchronisé depuis un NAS : mis à jour ou retiré automatiquement">
                    <SyncRoundedIcon sx={{ fontSize: 15, color: 'text.secondary', flexShrink: 0 }} />
                  </Tooltip>
                )}
              </Stack>
              <Typography variant="caption" color="text.secondary" noWrap component="div">
                {flat && `${d.path.split('/').slice(0, -1).join(' › ') || 'Racine'} · `}
                {formatBytes(d.size_bytes)}
                {d.page_count ? ` · ${d.page_count} p.` : ''}
                {d.file_modified_at ? ` · ${formatDate(d.file_modified_at)}` : ''}
              </Typography>
            </Box>
          </Stack>
          <Stack direction="row" sx={{ gap: 0.5, alignItems: 'center', flexShrink: 0 }}>
            <DocumentStatusChip document={d} />
            <Tooltip title="Ouvrir">
              <IconButton size="small" onClick={() => openDocument(d.id).catch(onError)}>
                <OpenInNewRoundedIcon fontSize="small" />
              </IconButton>
            </Tooltip>
            {canEdit(d) && !isPending(d) && (
              <Tooltip title="Relire et réindexer">
                <IconButton size="small" onClick={() => reindex.mutate(d.id)}>
                  <RefreshRoundedIcon fontSize="small" />
                </IconButton>
              </Tooltip>
            )}
            {canEdit(d) && d.source_id === null && (
              <Tooltip title="Supprimer de la base">
                <IconButton size="small" onClick={() => setToDelete({ kind: 'file', doc: d })}>
                  <DeleteOutlineRoundedIcon fontSize="small" />
                </IconButton>
              </Tooltip>
            )}
          </Stack>
        </Stack>
      ))}
      {view.files.length > shown && (
        <Box sx={{ p: 1.5, textAlign: 'center' }}>
          <Button size="small" onClick={() => setShown((n) => n + PAGE)}>
            Afficher plus ({view.files.length - shown} restants)
          </Button>
        </Box>
      )}

      <ConfirmDialog
        open={!!toDelete}
        title={toDelete?.kind === 'folder' ? 'Supprimer ce dossier de la base ?' : 'Supprimer ce document de la base ?'}
        confirmLabel="Supprimer"
        danger
        loading={removal.isPending}
        onClose={() => setToDelete(null)}
        onConfirm={() => removal.mutate()}
      >
        {toDelete?.kind === 'folder'
          ? `Les ${toDelete.entry.count - toDelete.entry.synced} document(s) de « ${toDelete.entry.name} » ne seront plus utilisés par Jarvis. Les fichiers d'origine (sur ton NAS ou ton Mac) ne sont pas touchés.${toDelete.entry.synced ? ` Les ${toDelete.entry.synced} document(s) synchronisés depuis un NAS sont conservés : ils se gèrent depuis leur source.` : ''}`
          : `« ${toDelete?.kind === 'file' ? toDelete.doc.filename : ''} » ne sera plus utilisé par Jarvis. Le fichier d'origine (sur ton NAS ou ton Mac) n'est pas touché.`}
      </ConfirmDialog>
    </Paper>
  );
}
