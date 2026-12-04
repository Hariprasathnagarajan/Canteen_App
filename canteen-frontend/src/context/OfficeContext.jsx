import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { toast } from 'react-toastify';
import { api } from '../utils/api';
import { useAuth } from './AuthContext';

const OfficeContext = createContext(null);
const OFFICE_STORAGE_KEY = 'vcafe_selected_office_id';
const OFFICE_SWITCH_ROLES = new Set(['super_admin']);
const OFFICE_SELECTOR_PATHS = new Set([
  '/admin/tokens',
  '/admin/users',
  '/staff/menu',
  '/staff/orders',
  '/staff-admin/claims',
  '/claims',
  '/finance/dashboard',
]);
const normalizePath = (pathname) => pathname.replace(/\/+$/, '') || '/';

const DEFAULT_OFFICE_VALUE = {
  offices: [],
  selectedOfficeId: 'all',
  setSelectedOfficeId: () => {},
  selectedOffice: null,
  refreshOffices: async () => [],
  canSwitchOffice: false,
  assignedOfficeName: 'Assigned Campus',
  assignedOfficeCode: null,
};

const readStoredOfficeId = () => {
  try {
    return sessionStorage.getItem(OFFICE_STORAGE_KEY) || 'all';
  } catch {
    return 'all';
  }
};

export const OfficeProvider = ({ children }) => {
  const { isAuthenticated, loading, user } = useAuth();
  const location = useLocation();
  const [offices, setOffices] = useState([]);
  const [selectedOfficeId, setSelectedOfficeIdState] = useState(readStoredOfficeId);
  const isSuperAdmin = Boolean(isAuthenticated && (user?.role === 'super_admin' || user?.is_superuser));
  const canSwitchOffice = isSuperAdmin;
  const routeNeedsOfficeSelector = OFFICE_SELECTOR_PATHS.has(normalizePath(location.pathname));
  const ownOfficeId = user?.office_id ? String(user.office_id) : 'all';
  const assignedOfficeName = user?.office_name || (user?.office_code ? `Campus (${user.office_code})` : 'Assigned Campus');
  const assignedOfficeCode = user?.office_code || null;

  const setSelectedOfficeId = useCallback((officeId) => {
    const nextId = String(officeId || 'all');
    setSelectedOfficeIdState(nextId);
    try {
      if (nextId === 'all') {
        sessionStorage.removeItem(OFFICE_STORAGE_KEY);
      } else {
        sessionStorage.setItem(OFFICE_STORAGE_KEY, nextId);
      }
    } catch (error) {
      toast.error('Could not save your office selection for this session.');
    }
  }, []);

  const refreshOffices = useCallback(async ({ signal } = {}) => {
    if (!isAuthenticated || !isSuperAdmin || !routeNeedsOfficeSelector) return [];
    try {
      const response = await api.get('/admin/offices/', { params: { active: true }, signal });
      const payload = response.data?.results || response.data || [];
      setOffices(payload);
      return payload;
    } catch (error) {
      if (error.name === 'CanceledError' || error.name === 'AbortError') return [];
      toast.error(error.response?.data?.detail || 'Could not load office locations.');
      throw error;
    }
  }, [isAuthenticated, isSuperAdmin, routeNeedsOfficeSelector]);

  useEffect(() => {
    if (loading) return undefined;
    if (isAuthenticated && isSuperAdmin && routeNeedsOfficeSelector) {
      try {
        sessionStorage.removeItem(OFFICE_STORAGE_KEY);
      } catch {}
      setSelectedOfficeIdState('all');
      const controller = new AbortController();
      refreshOffices({ signal: controller.signal }).catch((error) => {
        console.error('Office locations could not be refreshed.', error);
      });
      return () => controller.abort();
    }

    setSelectedOfficeIdState(ownOfficeId);
    setOffices([]);
    try {
      sessionStorage.removeItem(OFFICE_STORAGE_KEY);
    } catch {}
    return undefined;
  }, [isAuthenticated, isSuperAdmin, loading, refreshOffices, ownOfficeId, routeNeedsOfficeSelector]);

  useEffect(() => {
    if (selectedOfficeId === 'all' || offices.length === 0) return;
    if (!offices.some((office) => String(office.id) === selectedOfficeId)) {
      setSelectedOfficeId('all');
    }
  }, [offices, selectedOfficeId, setSelectedOfficeId]);

  const selectedOffice = useMemo(
    () => offices.find((office) => String(office.id) === selectedOfficeId) || null,
    [offices, selectedOfficeId]
  );

  const value = useMemo(() => ({
    offices,
    selectedOfficeId,
    setSelectedOfficeId,
    selectedOffice,
    refreshOffices,
    canSwitchOffice,
    assignedOfficeName,
    assignedOfficeCode,
  }), [offices, selectedOfficeId, setSelectedOfficeId, selectedOffice, refreshOffices, canSwitchOffice, assignedOfficeName, assignedOfficeCode]);

  return <OfficeContext.Provider value={value}>{children}</OfficeContext.Provider>;
};

export const useOffice = () => useContext(OfficeContext) || DEFAULT_OFFICE_VALUE;
