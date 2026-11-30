import Box from '@mui/material/Box';
import Container from '@mui/material/Container';
import LinearProgress from '@mui/material/LinearProgress';
import Tab from '@mui/material/Tab';
import Tabs from '@mui/material/Tabs';
import { Suspense } from 'react';
import { Link, Outlet, useLocation } from 'react-router';

import { hasRole, useAuthStore } from '../../stores/auth';

export default function AdminLayout() {
  const user = useAuthStore((s) => s.user);
  const { pathname } = useLocation();
  const isSuperAdmin = hasRole(user, 'superadmin');

  const tabs = [
    ...(isSuperAdmin
      ? [
          { to: '/admin/models', label: 'Modèles' },
          { to: '/admin/providers', label: 'Serveurs' },
          { to: '/admin/monitoring', label: 'Monitoring' },
        ]
      : []),
    { to: '/admin/users', label: 'Utilisateurs' },
  ];
  const current = tabs.find((t) => pathname.startsWith(t.to))?.to ?? false;

  return (
    <Box sx={{ flex: 1, overflowY: 'auto' }}>
      <Box sx={{ borderBottom: 1, borderColor: 'divider', bgcolor: 'background.paper' }}>
        <Container maxWidth="lg">
          <Tabs value={current} variant="scrollable" scrollButtons={false}>
            {tabs.map((tab) => (
              <Tab key={tab.to} value={tab.to} label={tab.label} component={Link} to={tab.to} />
            ))}
          </Tabs>
        </Container>
      </Box>
      <Container maxWidth="lg" sx={{ py: 3 }}>
        <Suspense fallback={<LinearProgress />}>
          <Outlet />
        </Suspense>
      </Container>
    </Box>
  );
}
