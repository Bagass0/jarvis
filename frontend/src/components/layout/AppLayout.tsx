import AdminPanelSettingsRoundedIcon from '@mui/icons-material/AdminPanelSettingsRounded';
import ChatRoundedIcon from '@mui/icons-material/ChatRounded';
import LibraryBooksRoundedIcon from '@mui/icons-material/LibraryBooksRounded';
import MonitorHeartRoundedIcon from '@mui/icons-material/MonitorHeartRounded';
import AppBar from '@mui/material/AppBar';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Toolbar from '@mui/material/Toolbar';
import Typography from '@mui/material/Typography';
import type { ReactNode } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router';

import { hasRole, useAuthStore } from '../../stores/auth';
import Notifier from '../common/Notifier';
import JarvisLogo from './JarvisLogo';
import ThemeToggle from './ThemeToggle';
import UserMenu from './UserMenu';

export default function AppLayout() {
  const user = useAuthStore((s) => s.user);
  const { pathname } = useLocation();

  const navButton = (to: string, label: string, icon: ReactNode) => (
    <Button
      component={NavLink}
      to={to}
      startIcon={icon}
      color={pathname.startsWith(to) ? 'primary' : 'inherit'}
      sx={{ display: { xs: 'none', sm: 'inline-flex' } }}
    >
      {label}
    </Button>
  );

  return (
    <Box sx={{ height: '100dvh', display: 'flex', flexDirection: 'column' }}>
      <AppBar
        position="static"
        color="inherit"
        elevation={0}
        sx={{ borderBottom: 1, borderColor: 'divider' }}
      >
        <Toolbar variant="dense" sx={{ gap: 1 }}>
          <JarvisLogo />
          <Typography variant="h6" sx={{ fontWeight: 700, mr: 2 }}>
            Jarvis
          </Typography>
          {navButton('/chat', 'Chat', <ChatRoundedIcon />)}
          {navButton('/library', 'Base de connaissances', <LibraryBooksRoundedIcon />)}
          {hasRole(user, 'superadmin') && navButton('/monitoring', 'Monitoring', <MonitorHeartRoundedIcon />)}
          {hasRole(user, 'admin') &&
            navButton('/admin', 'Administration', <AdminPanelSettingsRoundedIcon />)}
          <Box sx={{ flex: 1 }} />
          <ThemeToggle />
          <UserMenu />
        </Toolbar>
      </AppBar>
      <Box component="main" sx={{ flex: 1, minHeight: 0, display: 'flex' }}>
        <Outlet />
      </Box>
      <Notifier />
    </Box>
  );
}
