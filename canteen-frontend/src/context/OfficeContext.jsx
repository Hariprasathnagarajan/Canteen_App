import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { toast } from 'react-toastify';
import { api } from '../utils/api';
import { useAuth } from './AuthContext';

const OfficeContext = createContext(null);
const OFFICE_STORAGE_KEY = 'vcafe_selected_office_id';
const OFFICE_SWITCH_ROLES = new Set(['super_admin']);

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
  const [offices, setOffices] = useState([]);
  const [selectedOfficeId, setSelectedOfficeIdState] = useState(readStoredOfficeId);
  const isSuperAdmin = Boolean(isAuthenticated && (user?.role === 'super_admin' || user?.is_superuser));
  const canSwitchOffice = isSuperAdmin;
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

  const refreshOffices = useCallback(async () => {
    try {
      const response = await api.get('/admin/offices/', { params: { active: true } });
      const payload = response.data?.results || response.data || [];
      setOffices(payload);
      return payload;
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Could not load office locations.');
      throw error;
    }
  }, []);

  useEffect(() => {
    if (loading) return;
    if (isSuperAdmin) {
      try {
        sessionStorage.removeItem(OFFICE_STORAGE_KEY);
      } catch {}
      setSelectedOfficeIdState('all');
      refreshOffices().catch((error) => {
        console.error('Office locations could not be refreshed.', error);
      });
      return;
    }

    setSelectedOfficeIdState(ownOfficeId);
    setOffices([]);
    try {
      sessionStorage.removeItem(OFFICE_STORAGE_KEY);
    } catch {}
  }, [isSuperAdmin, loading, refreshOffices, ownOfficeId]);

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
