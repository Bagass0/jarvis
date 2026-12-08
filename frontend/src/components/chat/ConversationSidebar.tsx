import AddRoundedIcon from '@mui/icons-material/AddRounded';
import ClearRoundedIcon from '@mui/icons-material/ClearRounded';
import DeleteOutlineRoundedIcon from '@mui/icons-material/DeleteOutlineRounded';
import EditOutlinedIcon from '@mui/icons-material/EditOutlined';
import ExpandMoreRoundedIcon from '@mui/icons-material/ExpandMoreRounded';
import MoreHorizRoundedIcon from '@mui/icons-material/MoreHorizRounded';
import PushPinOutlinedIcon from '@mui/icons-material/PushPinOutlined';
import SearchRoundedIcon from '@mui/icons-material/SearchRounded';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Collapse from '@mui/material/Collapse';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import IconButton from '@mui/material/IconButton';
import InputAdornment from '@mui/material/InputAdornment';
import List from '@mui/material/List';
import ListItem from '@mui/material/ListItem';
import ListItemButton from '@mui/material/ListItemButton';
import ListItemIcon from '@mui/material/ListItemIcon';
import ListItemText from '@mui/material/ListItemText';
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
import Skeleton from '@mui/material/Skeleton';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router';

import { deleteConversation, fetchConversations, updateConversation } from '../../api/endpoints';
import type { Conversation } from '../../api/types';
import { errorMessage, useNotify } from '../../stores/notify';
import { formatRelative } from '../../utils/format';
import ConfirmDialog from '../common/ConfirmDialog';

interface Props {
  activeId: number | null;
  onNavigate?: () => void; // ferme le tiroir sur mobile
}

type Section = 'pinned' | 'recent';
const COLLAPSED_KEY = 'jarvis-sidebar-collapsed';

function readCollapsed(): Section[] {
  try {
    return JSON.parse(localStorage.getItem(COLLAPSED_KEY) ?? '[]');
  } catch {
    return [];
  }
}

/** Texte de recherche, appliqué 300 ms après la dernière frappe. */
function useDebounced(value: string, delay = 300): string {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}

export default function ConversationSidebar({ activeId, onNavigate }: Props) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const notify = useNotify((s) => s.notify);
  const [search, setSearch] = useState('');
  const q = useDebounced(search.trim());
  const [collapsed, setCollapsed] = useState<Section[]>(readCollapsed);
  const [menu, setMenu] = useState<{ anchor: HTMLElement; conversation: Conversation } | null>(null);
  const [toDelete, setToDelete] = useState<Conversation | null>(null);
  const [toRename, setToRename] = useState<{ conversation: Conversation; title: string } | null>(null);

  const { data, isLoading, isFetching } = useQuery({
    queryKey: ['conversations', q],
    queryFn: () => fetchConversations(q || undefined),
    placeholderData: keepPreviousData, // pas de clignotement pendant la frappe
  });

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['conversations'] });
  const removal = useMutation({
    mutationFn: (id: number) => deleteConversation(id),
    onSuccess: (_, id) => {
      invalidate();
      if (id === activeId) navigate('/chat');
      setToDelete(null);
    },
    onError: (err) => notify(errorMessage(err), 'error'),
  });
  const update = useMutation({
    mutationFn: ({ id, ...payload }: { id: number; title?: string; pinned?: boolean }) =>
      updateConversation(id, payload),
    onSuccess: (conversation) => {
      invalidate();
      queryClient.invalidateQueries({ queryKey: ['conversation', conversation.id] });
      setToRename(null);
    },
    onError: (err) => notify(errorMessage(err), 'error'),
  });

  const go = (to: string) => {
    navigate(to);
    onNavigate?.();
  };
  const toggleSection = (section: Section) => {
    const next = collapsed.includes(section) ? collapsed.filter((s) => s !== section) : [...collapsed, section];
    setCollapsed(next);
    localStorage.setItem(COLLAPSED_KEY, JSON.stringify(next));
  };

  // Épinglées : la dernière épinglée en haut ; récentes : la dernière active en haut (ordre du serveur)
  const pinned = (data ?? [])
    .filter((c) => c.pinned_at)
    .sort((a, b) => b.pinned_at!.localeCompare(a.pinned_at!));
  const recent = (data ?? []).filter((c) => !c.pinned_at);

  const renderItem = (conversation: Conversation) => (
    <ListItem
      key={conversation.id}
      disablePadding
      sx={{
        mb: 0.25,
        // Bouton « ⋯ » visible au survol, sur la conversation ouverte et sur écran tactile
        '& .more-btn': { opacity: conversation.id === activeId || menu?.conversation.id === conversation.id ? 1 : 0 },
        '&:hover .more-btn, & .more-btn:focus-visible': { opacity: 1 },
        '@media (hover: none)': { '& .more-btn': { opacity: 1 } },
      }}
      secondaryAction={
        <IconButton
          className="more-btn"
          edge="end"
          size="small"
          aria-label="Actions de la conversation"
          onClick={(e) => setMenu({ anchor: e.currentTarget, conversation })}
        >
          <MoreHorizRoundedIcon fontSize="small" />
        </IconButton>
      }
    >
      <ListItemButton
        selected={conversation.id === activeId}
        onClick={() => go(`/chat/${conversation.id}`)}
        sx={{ borderRadius: 1.5, pr: 5 }}
      >
        <ListItemText
          primary={conversation.title}
          secondary={formatRelative(conversation.updated_at)}
          slotProps={{ primary: { noWrap: true } }}
        />
      </ListItemButton>
    </ListItem>
  );

  const renderSection = (section: Section, label: string, items: Conversation[]) => {
    const open = !collapsed.includes(section);
    return (
      <Box key={section} sx={{ mb: 1 }}>
        <ListItemButton
          onClick={() => toggleSection(section)}
          aria-expanded={open}
          sx={{ borderRadius: 1.5, py: 0.25, color: 'text.secondary' }}
        >
          <Typography variant="caption" sx={{ fontWeight: 600 }}>
            {label}
          </Typography>
          <ExpandMoreRoundedIcon
            sx={{ fontSize: 16, ml: 0.5, transition: 'transform .2s', transform: open ? 'none' : 'rotate(-90deg)' }}
          />
        </ListItemButton>
        <Collapse in={open} unmountOnExit>
          {items.map(renderItem)}
        </Collapse>
      </Box>
    );
  };

  return (
    <Box sx={{ width: 280, height: '100%', display: 'flex', flexDirection: 'column' }}>
      <Box sx={{ p: 1.5, pb: 1, display: 'flex', flexDirection: 'column', gap: 1 }}>
        <Button fullWidth variant="outlined" startIcon={<AddRoundedIcon />} onClick={() => go('/chat')}>
          Nouvelle conversation
        </Button>
        <TextField
          size="small"
          placeholder="Rechercher"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          onKeyDown={(e) => e.key === 'Escape' && setSearch('')}
          slotProps={{
            htmlInput: { 'aria-label': 'Rechercher dans les conversations' },
            input: {
              startAdornment: (
                <InputAdornment position="start">
                  <SearchRoundedIcon fontSize="small" />
                </InputAdornment>
              ),
              endAdornment: search && (
                <InputAdornment position="end">
                  <IconButton size="small" edge="end" aria-label="Effacer la recherche" onClick={() => setSearch('')}>
                    <ClearRoundedIcon fontSize="small" />
                  </IconButton>
                </InputAdornment>
              ),
            },
          }}
        />
      </Box>
      <List dense sx={{ flex: 1, overflowY: 'auto', px: 1, pt: 0, opacity: isFetching && q ? 0.6 : 1 }}>
        {isLoading &&
          Array.from({ length: 5 }, (_, i) => <Skeleton key={i} variant="rounded" height={44} sx={{ mb: 0.75 }} />)}
        {data?.length === 0 && (
          <Typography variant="body2" color="text.secondary" sx={{ px: 1.5, py: 2 }}>
            {q ? `Aucune conversation ne contient « ${q} ».` : "Aucune conversation pour l'instant."}
          </Typography>
        )}
        {q
          ? data?.map(renderItem) // résultats : la plus récente d'abord, épinglées ou non
          : [
              pinned.length > 0 && renderSection('pinned', 'Épinglés', pinned),
              recent.length > 0 && renderSection('recent', 'Récents', recent),
            ]}
      </List>

      {/* Actions d'une conversation */}
      <Menu anchorEl={menu?.anchor} open={!!menu} onClose={() => setMenu(null)}>
        {menu && [
          <MenuItem
            key="pin"
            onClick={() => {
              update.mutate({ id: menu.conversation.id, pinned: !menu.conversation.pinned_at });
              setMenu(null);
            }}
          >
            <ListItemIcon>
              <PushPinOutlinedIcon fontSize="small" />
            </ListItemIcon>
            {menu.conversation.pinned_at ? 'Désépingler' : 'Épingler'}
          </MenuItem>,
          <MenuItem
            key="rename"
            onClick={() => {
              setToRename({ conversation: menu.conversation, title: menu.conversation.title });
              setMenu(null);
            }}
          >
            <ListItemIcon>
              <EditOutlinedIcon fontSize="small" />
            </ListItemIcon>
            Renommer
          </MenuItem>,
          <MenuItem
            key="delete"
            sx={{ color: 'error.main' }}
            onClick={() => {
              setToDelete(menu.conversation);
              setMenu(null);
            }}
          >
            <ListItemIcon sx={{ color: 'inherit' }}>
              <DeleteOutlineRoundedIcon fontSize="small" />
            </ListItemIcon>
            Supprimer
          </MenuItem>,
        ]}
      </Menu>

      <Dialog open={!!toRename} onClose={() => setToRename(null)} maxWidth="xs" fullWidth>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const title = toRename?.title.trim();
            if (toRename && title) update.mutate({ id: toRename.conversation.id, title });
          }}
        >
          <DialogTitle>Renommer la conversation</DialogTitle>
          <DialogContent>
            <TextField
              autoFocus
              fullWidth
              size="small"
              value={toRename?.title ?? ''}
              onChange={(e) => toRename && setToRename({ ...toRename, title: e.target.value })}
              slotProps={{ htmlInput: { maxLength: 200, 'aria-label': 'Nouveau titre' } }}
              sx={{ mt: 1 }}
            />
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setToRename(null)}>Annuler</Button>
            <Button type="submit" variant="contained" loading={update.isPending} disabled={!toRename?.title.trim()}>
              Renommer
            </Button>
          </DialogActions>
        </form>
      </Dialog>

      <ConfirmDialog
        open={!!toDelete}
        title="Supprimer la conversation ?"
        confirmLabel="Supprimer"
        danger
        loading={removal.isPending}
        onClose={() => setToDelete(null)}
        onConfirm={() => toDelete && removal.mutate(toDelete.id)}
      >
        « {toDelete?.title} » et tous ses messages seront définitivement supprimés.
      </ConfirmDialog>
    </Box>
  );
}
