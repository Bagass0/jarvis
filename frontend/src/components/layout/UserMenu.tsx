import AdminPanelSettingsRoundedIcon from '@mui/icons-material/AdminPanelSettingsRounded';
import ChatRoundedIcon from '@mui/icons-material/ChatRounded';
import LibraryBooksRoundedIcon from '@mui/icons-material/LibraryBooksRounded';
import LogoutRoundedIcon from '@mui/icons-material/LogoutRounded';
import MonitorHeartRoundedIcon from '@mui/icons-material/MonitorHeartRounded';
import Avatar from '@mui/material/Avatar';
import Divider from '@mui/material/Divider';
import IconButton from '@mui/material/IconButton';
import ListItemIcon from '@mui/material/ListItemIcon';
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
import Typography from '@mui/material/Typography';
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useNavigate } from 'react-router';

import { hasRole, useAuthStore } from '../../stores/auth';

const ROLE_LABEL = { user: 'Utilisateur', admin: 'Admin', superadmin: 'SuperAdmin' };

export default function UserMenu() {
  const { user, logout } = useAuthStore();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  if (!user) return null;

  const initials = (user.full_name || user.email).slice(0, 2).toUpperCase();
  const go = (to: string) => {
    setAnchor(null);
    navigate(to);
  };

  return (
    <>
      <IconButton onClick={(e) => setAnchor(e.currentTarget)} aria-label="Mon compte">
        <Avatar sx={{ width: 30, height: 30, fontSize: 13, bgcolor: 'secondary.main' }}>
          {initials}
        </Avatar>
      </IconButton>
      <Menu
        anchorEl={anchor}
        open={!!anchor}
        onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
        transformOrigin={{ vertical: 'top', horizontal: 'right' }}
      >
        <MenuItem disabled sx={{ display: 'block', opacity: '1 !important' }}>
          <Typography variant="body2" sx={{ fontWeight: 600 }}>
            {user.full_name || user.email}
          </Typography>
          <Typography variant="caption" color="text.secondary">
            {user.email} · {ROLE_LABEL[user.role]}
          </Typography>
        </MenuItem>
        <Divider />
        {/* Navigation aussi accessible ici sur mobile */}
        <MenuItem onClick={() => go('/chat')} sx={{ display: { sm: 'none' } }}>
          <ListItemIcon>
            <ChatRoundedIcon fontSize="small" />
          </ListItemIcon>
          Chat
        </MenuItem>
        <MenuItem onClick={() => go('/library')} sx={{ display: { sm: 'none' } }}>
          <ListItemIcon>
            <LibraryBooksRoundedIcon fontSize="small" />
          </ListItemIcon>
          Base de connaissances
        </MenuItem>
        {hasRole(user, 'superadmin') && (
          <MenuItem onClick={() => go('/monitoring')} sx={{ display: { sm: 'none' } }}>
            <ListItemIcon>
              <MonitorHeartRoundedIcon fontSize="small" />
            </ListItemIcon>
            Monitoring
          </MenuItem>
        )}
        {hasRole(user, 'admin') && (
          <MenuItem onClick={() => go('/admin')} sx={{ display: { sm: 'none' } }}>
            <ListItemIcon>
              <AdminPanelSettingsRoundedIcon fontSize="small" />
            </ListItemIcon>
            Administration
          </MenuItem>
        )}
        <MenuItem
          onClick={() => {
            setAnchor(null);
            logout();
            queryClient.clear();
            navigate('/login');
          }}
        >
          <ListItemIcon>
            <LogoutRoundedIcon fontSize="small" />
          </ListItemIcon>
          Se déconnecter
        </MenuItem>
      </Menu>
    </>
  );
}
