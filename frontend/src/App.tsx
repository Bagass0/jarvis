import Box from '@mui/material/Box';
import CircularProgress from '@mui/material/CircularProgress';
import Container from '@mui/material/Container';
import { lazy, Suspense } from 'react';
import { Navigate, Route, Routes } from 'react-router';

import { RequireAuth, RequireRole } from './components/common/Guards';
import AppLayout from './components/layout/AppLayout';
import ChatPage from './pages/ChatPage';
import LibraryPage from './pages/LibraryPage';
import LoginPage from './pages/LoginPage';
import { hasRole, useAuthStore } from './stores/auth';

// Pages d'administration chargées à la demande (bundle initial plus léger)
const AdminLayout = lazy(() => import('./pages/admin/AdminLayout'));
const AdminModelsPage = lazy(() => import('./pages/admin/AdminModelsPage'));
const AdminProvidersPage = lazy(() => import('./pages/admin/AdminProvidersPage'));
const AdminUsersPage = lazy(() => import('./pages/admin/AdminUsersPage'));
const AdminMonitoringPage = lazy(() => import('./pages/admin/AdminMonitoringPage'));

function AdminHome() {
  const user = useAuthStore((s) => s.user);
  return <Navigate to={hasRole(user, 'superadmin') ? 'models' : 'users'} replace />;
}

const loader = (
  <Box sx={{ flex: 1, display: 'grid', placeItems: 'center' }}>
    <CircularProgress />
  </Box>
);

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <AppLayout />
          </RequireAuth>
        }
      >
        <Route index element={<Navigate to="/chat" replace />} />
        <Route path="/chat/:conversationId?" element={<ChatPage />} />
        <Route path="/library" element={<LibraryPage />} />
        <Route
          path="/monitoring"
          element={
            <RequireRole role="superadmin">
              <Box sx={{ flex: 1, overflowY: 'auto' }}>
                <Container maxWidth="lg" sx={{ py: 3 }}>
                  <Suspense fallback={loader}>
                    <AdminMonitoringPage />
                  </Suspense>
                </Container>
              </Box>
            </RequireRole>
          }
        />
        <Route
          path="/admin"
          element={
            <RequireRole role="admin">
              <Suspense fallback={loader}>
                <AdminLayout />
              </Suspense>
            </RequireRole>
          }
        >
          <Route index element={<AdminHome />} />
          <Route
            path="models"
            element={
              <RequireRole role="superadmin">
                <AdminModelsPage />
              </RequireRole>
            }
          />
          <Route
            path="providers"
            element={
              <RequireRole role="superadmin">
                <AdminProvidersPage />
              </RequireRole>
            }
          />
          <Route path="monitoring" element={<Navigate to="/monitoring" replace />} />
          <Route path="users" element={<AdminUsersPage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
