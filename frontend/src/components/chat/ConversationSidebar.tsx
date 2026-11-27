import AddRoundedIcon from '@mui/icons-material/AddRounded';
import DeleteOutlineRoundedIcon from '@mui/icons-material/DeleteOutlineRounded';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import IconButton from '@mui/material/IconButton';
import List from '@mui/material/List';
import ListItem from '@mui/material/ListItem';
import ListItemButton from '@mui/material/ListItemButton';
import ListItemText from '@mui/material/ListItemText';
import Skeleton from '@mui/material/Skeleton';
import Typography from '@mui/material/Typography';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useNavigate } from 'react-router';

import { deleteConversation, fetchConversations } from '../../api/endpoints';
import type { Conversation } from '../../api/types';
import { errorMessage, useNotify } from '../../stores/notify';
import { formatRelative } from '../../utils/format';
import ConfirmDialog from '../common/ConfirmDialog';

interface Props {
  activeId: number | null;
  onNavigate?: () => void; // ferme le tiroir sur mobile
}

export default function ConversationSidebar({ activeId, onNavigate }: Props) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const notify = useNotify((s) => s.notify);
  const [toDelete, setToDelete] = useState<Conversation | null>(null);
  const { data, isLoading } = useQuery({ queryKey: ['conversations'], queryFn: fetchConversations });

  const removal = useMutation({
    mutationFn: (id: number) => deleteConversation(id),
    onSuccess: (_, id) => {
      queryClient.invalidateQueries({ queryKey: ['conversations'] });
      if (id === activeId) navigate('/chat');
      setToDelete(null);
    },
    onError: (err) => notify(errorMessage(err), 'error'),
  });

  const go = (to: string) => {
    navigate(to);
    onNavigate?.();
  };

  return (
    <Box sx={{ width: 280, height: '100%', display: 'flex', flexDirection: 'column' }}>
      <Box sx={{ p: 1.5 }}>
        <Button fullWidth variant="outlined" startIcon={<AddRoundedIcon />} onClick={() => go('/chat')}>
          Nouvelle conversation
        </Button>
      </Box>
      <List dense sx={{ flex: 1, overflowY: 'auto', px: 1, pt: 0 }}>
        {isLoading &&
          Array.from({ length: 5 }, (_, i) => (
            <Skeleton key={i} variant="rounded" height={44} sx={{ mb: 0.75 }} />
          ))}
        {data?.length === 0 && (
          <Typography variant="body2" color="text.secondary" sx={{ px: 1.5, py: 2 }}>
            Aucune conversation pour l'instant.
          </Typography>
        )}
        {data?.map((conversation) => (
          <ListItem
            key={conversation.id}
            disablePadding
            sx={{
              mb: 0.25,
              // Bouton supprimer visible au survol (toujours visible sur écran tactile)
              '& .delete-btn': { opacity: 0 },
              '&:hover .delete-btn, & .delete-btn:focus-visible': { opacity: 1 },
              '@media (hover: none)': { '& .delete-btn': { opacity: 1 } },
            }}
            secondaryAction={
              <IconButton
                className="delete-btn"
                edge="end"
                size="small"
                aria-label="Supprimer la conversation"
                onClick={() => setToDelete(conversation)}
              >
                <DeleteOutlineRoundedIcon fontSize="small" />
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
        ))}
      </List>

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
