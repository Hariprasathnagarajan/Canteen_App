import { lazy, Suspense, useEffect } from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ProfileModalProvider, useProfileModal } from './context/ProfileModalContext';
import { OfficeProvider, useOffice } from './context/OfficeContext';
import ProtectedRoute from './components/ProtectedRoute';
import Navbar from './components/Navbar';
import MobileBottomNav from './components/MobileBottomNav';
import ErrorBoundary from './components/ErrorBoundary';
import LoadingFallback from './components/canteen/LoadingFallback';
import ProfileModal from './components/canteen/ProfileModal';
import ForcePasswordChangeModal from './components/ForcePasswordChangeModal';
import { ToastContainer } from 'react-toastify';
import 'react-toastify/dist/ReactToastify.css';
import { getDefaultRoute } from './utils/routes';

import Login from './pages/Login';

const ResetPassword = lazy(() => import('./pages/ResetPassword'));
const Unauthorized = lazy(() => import('./pages/Unauthorized'));
const NotFound = lazy(() => import('./pages/NotFound'));

const EmployeeMenu = lazy(() => import('./pages/Employee/Menu'));
const EmployeeOrders = lazy(() => import('./pages/Employee/Orders'));
const GuestMenu = lazy(() => import('./pages/Guest/Menu'));
const GuestOrders = lazy(() => import('./pages/Guest/Orders'));

const StaffOrders = lazy(() => import('./pages/Staff/Orders'));
const StaffMenu = lazy(() => import('./pages/Staff/Menu'));
const StaffAdminDashboard = lazy(() => import('./pages/Staff/StaffAdminDashboard'));

const AdminUsers = lazy(() => import('./pages/Admin/Users'));
const AdminTokens = lazy(() => import('./pages/Admin/Tokens'));
const AdminDashboard = lazy(() => import('./pages/Admin/Dashboard'));
const StaffClaims = lazy(() => import('./pages/Staff/StaffClaims'));
const ClaimsHub = lazy(() => import('./pages/Claims/ClaimsHub'));
const FinanceDashboard = lazy(() => import('./pages/Finance/Dashboard'));

const PAGE_TITLES = {
  '/login': 'Sign In | VDart Cafe',
  '/reset-password': 'Reset Password | VDart Cafe',
  '/unauthorized': 'Access Denied | VDart Cafe',
  '/employee/menu': "Today's Menu | VDart Cafe",
  '/employee/orders': 'My Orders | VDart Cafe',
  '/guest/menu': 'Guest Menu | VDart Cafe',
  '/guest/orders': 'Guest Orders | VDart Cafe',
  '/staff/orders': 'Staff Orders | VDart Cafe',
  '/staff/menu': 'Menu Management | VDart Cafe',
  '/claims': 'Claims | VDart Cafe',
  '/staff/claims': 'Claims | VDart Cafe',
  '/staff-admin/claims': 'Claims | VDart Cafe',
  '/staff-admin/dashboard': 'Cafeteria Transactions | VDart Cafe',
  '/admin/dashboard': 'Admin Dashboard | VDart Cafe',
  '/admin/users': 'User Management | VDart Cafe',
  '/admin/tokens': 'Token Allocations | VDart Cafe',
  '/admin/claims': 'Claims | VDart Cafe',
  '/finance/dashboard': 'Finance & Claims Hub | VDart Cafe',
};

const PageTitle = () => {
  const location = useLocation();
  useEffect(() => {
    document.title = PAGE_TITLES[location.pathname] || 'VDart Cafe — Canteen Management System';
  }, [location.pathname]);
  return null;
};

const Layout = ({ children }) => {
  const { isAuthenticated, user } = useAuth();
  const { open, closeProfile } = useProfileModal();
  const { selectedOfficeId } = useOffice();
  return (
    <div className="min-h-[100dvh] bg-paper text-ink">
      <div className="grain-overlay" />
      {isAuthenticated && <Navbar />}
      <main className="pb-16 pt-2 sm:pt-3 lg:pb-12">
        <div className="mx-auto w-full max-w-[1200px] px-2.5 sm:px-4 lg:px-6">
          <div key={selectedOfficeId}>{children}</div>
        </div>
      </main>
      {isAuthenticated && <MobileBottomNav />}
      {isAuthenticated && <ProfileModal isOpen={open} onClose={closeProfile} />}
      {isAuthenticated && user?.must_change_password && (
        <ForcePasswordChangeModal />
      )}
    </div>
  );
};

const RoleBasedRedirect = () => {
  const { user, isAuthenticated, loading } = useAuth();
  if (loading && !user) return <LoadingFallback message="Directing to your station…" />;
  if (!isAuthenticated || !user) return <Navigate to="/login" replace />;
  return <Navigate to={getDefaultRoute(user.role)} replace />;
};

const ClaimsRoute = () => {
  const { user } = useAuth();
  if (user?.role === 'finance') {
    return <Navigate to="/finance/dashboard" replace />;
  }
  if (user?.role === 'super_admin') {
    return <Layout><ClaimsHub /></Layout>;
  }
  return <Layout><StaffClaims /></Layout>;
};

const PageLoader = () => <LoadingFallback message="Loading page…" />;

const App = () => {
  return (
    <ErrorBoundary>
      <Router>
        <AuthProvider>
          <OfficeProvider>
            <ProfileModalProvider>
              <PageTitle />
              <ToastContainer
                position="top-right"
                autoClose={1600}
                pauseOnHover={false}
                pauseOnFocusLoss={false}
                hideProgressBar
                closeOnClick
                newestOnTop
                limit={1}
                toastStyle={{ borderRadius: '1rem', fontFamily: 'Outfit, sans-serif' }}
              />
              <Suspense fallback={<PageLoader />}>
                <Routes>
                <Route path="/login" element={<Login />} />
                <Route path="/reset-password" element={<ResetPassword />} />
  
                <Route path="/unauthorized" element={<Unauthorized />} />
  
                <Route path="/employee/menu" element={
                  <ProtectedRoute allowedRoles={['employee', 'intern']}>
                    <Layout><EmployeeMenu /></Layout>
                  </ProtectedRoute>
                } />
                <Route path="/employee/orders" element={
                  <ProtectedRoute allowedRoles={['employee', 'intern']}>
                    <Layout><EmployeeOrders /></Layout>
                  </ProtectedRoute>
                } />
                <Route path="/guest/menu" element={
                  <ProtectedRoute allowedRoles={['guest']}>
                    <Layout><GuestMenu /></Layout>
                  </ProtectedRoute>
                } />
                <Route path="/guest/orders" element={
                  <ProtectedRoute allowedRoles={['guest']}>
                    <Layout><GuestOrders /></Layout>
                  </ProtectedRoute>
                } />
  
                <Route path="/staff/orders" element={
                  <ProtectedRoute allowedRoles={['admin', 'staff', 'staff_admin', 'super_admin']}>
                    <Layout><StaffOrders /></Layout>
                  </ProtectedRoute>
                } />
                <Route path="/staff/menu" element={
                  <ProtectedRoute allowedRoles={['admin', 'staff', 'staff_admin', 'super_admin']}>
                    <Layout><StaffMenu /></Layout>
                  </ProtectedRoute>
                } />
  
                <Route path="/staff-admin" element={
                  <ProtectedRoute allowedRoles={['staff_admin', 'super_admin']}>
                    <Navigate to="/staff-admin/dashboard" replace />
                  </ProtectedRoute>
                } />
                <Route path="/staff-admin/dashboard" element={
                  <ProtectedRoute allowedRoles={['staff_admin', 'super_admin']}>
                    <Layout><StaffAdminDashboard /></Layout>
                  </ProtectedRoute>
                } />
  
                <Route path="/finance" element={
                  <ProtectedRoute allowedRoles={['finance', 'super_admin']}>
                    <Navigate to="/finance/dashboard" replace />
                  </ProtectedRoute>
                } />
                <Route path="/finance/dashboard" element={
                  <ProtectedRoute allowedRoles={['finance', 'super_admin']}>
                    <Layout><FinanceDashboard /></Layout>
                  </ProtectedRoute>
                } />
                <Route path="/finance/*" element={
                  <ProtectedRoute allowedRoles={['finance', 'super_admin']}>
                    <Navigate to="/finance/dashboard" replace />
                  </ProtectedRoute>
                } />
  
                <Route path="/admin" element={
                  <ProtectedRoute allowedRoles={['admin', 'super_admin']}>
                    <RoleBasedRedirect />
                  </ProtectedRoute>
                } />
                <Route path="/admin/dashboard" element={
                  <ProtectedRoute allowedRoles={['admin', 'super_admin']}>
                    <Layout><AdminDashboard /></Layout>
                  </ProtectedRoute>
                } />
                <Route path="/admin/users" element={
                  <ProtectedRoute allowedRoles={['admin', 'super_admin', 'staff_admin']}>
                    <Layout><AdminUsers /></Layout>
                  </ProtectedRoute>
                } />
                <Route path="/admin/tokens" element={
                  <ProtectedRoute allowedRoles={['admin', 'super_admin']}>
                    <Layout><AdminTokens /></Layout>
                  </ProtectedRoute>
                } />
                <Route path="/staff-admin/claims" element={
                  <ProtectedRoute allowedRoles={['staff_admin', 'admin', 'super_admin']}>
                    <ClaimsRoute />
                  </ProtectedRoute>
                } />
                <Route path="/claims" element={
                  <ProtectedRoute allowedRoles={['staff_admin', 'admin', 'super_admin', 'finance']}>
                    <ClaimsRoute />
                  </ProtectedRoute>
                } />
                <Route path="/admin/claims" element={<Navigate to="/staff-admin/claims" replace />} />
                <Route path="/staff/claims" element={<Navigate to="/staff-admin/claims" replace />} />
                <Route path="/admin/entities" element={
                  <Navigate to="/admin/users" replace />
                } />
                <Route path="/admin/orders" element={
                  <ProtectedRoute allowedRoles={['admin', 'super_admin']}>
                    <Navigate to="/staff/orders" replace />
                  </ProtectedRoute>
                } />
                <Route path="/admin/menu" element={
                  <ProtectedRoute allowedRoles={['admin', 'super_admin']}>
                    <Navigate to="/staff/menu" replace />
                  </ProtectedRoute>
                } />
                <Route path="/admin/analytics" element={
                  <ProtectedRoute allowedRoles={['super_admin']}>
                    <Navigate to="/staff-admin/dashboard" replace />
                  </ProtectedRoute>
                } />
                <Route path="/admin/finance" element={
                  <ProtectedRoute allowedRoles={['super_admin']}>
                    <Navigate to="/finance/dashboard" replace />
                  </ProtectedRoute>
                } />
  
                <Route path="/" element={<RoleBasedRedirect />} />
  
                <Route path="*" element={
                  <Layout>
                    <NotFound />
                  </Layout>
                } />
                </Routes>
              </Suspense>
            </ProfileModalProvider>
          </OfficeProvider>
        </AuthProvider>
    </Router>
  </ErrorBoundary>
  );
};

export default App;
