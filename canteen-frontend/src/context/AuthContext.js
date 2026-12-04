import { createContext, useContext, useState, useEffect, useCallback, useRef, useMemo } from 'react';
import { authAPI, clearAuthTokens, getAccessToken } from '../utils/api';
import { useNavigate, useLocation } from 'react-router-dom';
import { toast } from 'react-toastify';
import 'react-toastify/dist/ReactToastify.css';
import { getDefaultRoute } from '../utils/routes';
import LoadingFallback from '../components/canteen/LoadingFallback';
import { disconnectWebSocket } from '../utils/orderSync';

const AuthContext = createContext();

const DINER_ROLES = ['employee', 'intern', 'guest'];
const PUBLIC_PATHS = new Set(['/login', '/forgot-password', '/reset-password']);

const normalizePath = (pathname) => pathname.replace(/\/+$/, '') || '/';

const getStoredUser = (userData) => {
  const role = (userData.role || '').toLowerCase();
  const isDiner = DINER_ROLES.includes(role);
  const dinerProfile = isDiner ? (userData.diner_profile || null) : null;
  const balance = isDiner
    ? (dinerProfile?.monthly_tokens
      ?? userData.tokens
      ?? userData.monthly_tokens
      ?? userData.tokens_remaining)
    : null;

  return {
    id: userData.id,
    username: userData.username,
    email: userData.email,
    role: userData.role,
    user_id: dinerProfile?.badge_id || userData.user_id,
    name: userData.name || userData.username,
    office_id: dinerProfile?.office_id ?? userData.office_id ?? null,
    office_name: dinerProfile?.office_name ?? userData.office_name ?? null,
    diner_profile: dinerProfile,
    must_change_password: Boolean(userData.must_change_password),
    use_default_password: Boolean(userData.use_default_password),
    shift: isDiner ? (dinerProfile?.work_shift || userData.work_shift || userData.shift || null) : null,
    ...(isDiner ? {
      tokens: balance ?? 0,
      monthly_tokens: balance ?? 0,
      tokens_remaining: balance ?? 0,
      ...(dinerProfile ? { diner_profile: { ...dinerProfile, monthly_tokens: balance ?? 0 } } : {}),
    } : {
      tokens: null,
      monthly_tokens: null,
      tokens_remaining: null,
      diner_profile: null,
    }),
  };
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};

export const AuthProvider = ({ children }) => {
  // Synchronously initialize user and auth state from localStorage to prevent white screens
  const [user, setUser] = useState(() => {
    try {
      if (!getAccessToken()) return null;
      const stored = localStorage.getItem('user');
      return stored ? JSON.parse(stored) : null;
    } catch {
      return null;
    }
  });

  const [isAuthenticated, setIsAuthenticated] = useState(() => {
    try {
      return Boolean(getAccessToken() && localStorage.getItem('user'));
    } catch {
      return false;
    }
  });

  const [loading, setLoading] = useState(() => {
    try {
      return Boolean(getAccessToken() && !localStorage.getItem('user'));
    } catch {
      return false;
    }
  });

  const [error, setError] = useState(null);
  const navigate = useNavigate();
  const location = useLocation();
  const initialCheckedRef = useRef(false);

  // Check if user is authenticated with backend session / JWT
  const checkAuth = useCallback(async (isSilent = false) => {
    try {
      if (!isSilent) setLoading(true);
      setError(null);
      
      if (!getAccessToken()) {
        clearAuthTokens();
        setUser(null);
        setIsAuthenticated(false);
        setLoading(false);
        return null;
      }
      
      const response = await authAPI.getProfile();
      
      const userData = response?.data;
      if (!userData || !userData.id) {
        throw new Error('Invalid profile data');
      }
      
      // Update state with verified user data
      const userToStore = getStoredUser(userData);
      setUser(userToStore);
      setIsAuthenticated(true);
      
      // Store minimal user data in localStorage for persistence
      localStorage.setItem('user', JSON.stringify(userToStore));
      return userToStore;
    } catch (error) {
      if (error.response?.status === 401) {
        clearAuthTokens();
        disconnectWebSocket();
        setUser(null);
        setIsAuthenticated(false);
      }
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  // Check auth status ONCE on initial application mount only
  // DO NOT re-run on every location/route change (that caused white screens on every navigation)
  useEffect(() => {
    if (initialCheckedRef.current) return;

    const isPublicRoute = PUBLIC_PATHS.has(normalizePath(location.pathname));
    if (isPublicRoute) {
      if (!getAccessToken()) {
        setUser(null);
        setIsAuthenticated(false);
      }
      setLoading(false);
      return;
    }

    initialCheckedRef.current = true;
    if (getAccessToken()) {
      const hasStoredUser = !!localStorage.getItem('user');
      checkAuth(hasStoredUser);
    } else {
      setUser(null);
      setIsAuthenticated(false);
      setLoading(false);
    }
  }, [checkAuth, location.pathname]);

  useEffect(() => {
    const handleUnauthorized = () => {
      disconnectWebSocket();
      setUser(null);
      setIsAuthenticated(false);
      setError(null);
      setLoading(false);
    };
    window.addEventListener('auth:unauthorized', handleUnauthorized);
    return () => window.removeEventListener('auth:unauthorized', handleUnauthorized);
  }, [user?.id, user?.role, checkAuth]);

  const login = async (credentials) => {
    try {
      setLoading(true);
      setError(null);
      
      // Make the login request
      const loginResponse = await authAPI.login(credentials);
      const activeUser = loginResponse?.data?.user || loginResponse?.data;
      
      if (!activeUser || !activeUser.id) {
        throw new Error('Login failed: Invalid user profile data received from server');
      }
      
      // Store user data in localStorage for immediate session persistence
      const userToStore = getStoredUser(activeUser);
      
      localStorage.setItem('user', JSON.stringify(userToStore));

      // Update state synchronously
      setUser(userToStore);
      setIsAuthenticated(true);
      setLoading(false);
      initialCheckedRef.current = true;
      
      toast.success(`Welcome back, ${userToStore.name}.`);
      
      // Redirect based on role
      const redirectPath = location.state?.from?.pathname || getDefaultRoute(activeUser.role);
      navigate(redirectPath, { replace: true });
      
      return { success: true, user: userToStore };
    } catch (error) {
      console.error('Login failed:', error);
      let errorMessage = '';
      if (error.response?.data) {
        const d = error.response.data;
        if (typeof d === 'string') {
          errorMessage = d;
        } else if (d.detail) {
          errorMessage = typeof d.detail === 'string' ? d.detail : String(d.detail);
        } else if (d.error) {
          errorMessage = typeof d.error === 'string' ? d.error : String(d.error);
        } else if (d.message) {
          errorMessage = typeof d.message === 'string' ? d.message : String(d.message);
        } else if (Array.isArray(d.non_field_errors) && d.non_field_errors.length > 0) {
          errorMessage = String(d.non_field_errors[0]);
        } else if (Array.isArray(d.username) && d.username.length > 0) {
          errorMessage = `Username error: ${d.username[0]}`;
        } else if (Array.isArray(d.password) && d.password.length > 0) {
          errorMessage = `Password error: ${d.password[0]}`;
        }
      }

      if (!errorMessage) {
        if (error.response?.status === 400 || error.response?.status === 401) {
          errorMessage = 'Invalid credentials: Username or password does not match.';
        } else if (error.response?.status === 429) {
          errorMessage = 'Too many login attempts. Please wait a moment and try again.';
        } else if (error.response?.status === 404) {
          errorMessage = 'Canteen service is unavailable right now. Please try again in a moment.';
        } else if (error.code === 'ERR_NETWORK' || error.message?.includes('Network Error')) {
          errorMessage = 'Cannot reach the canteen server. Check your connection and try again in a moment.';
        } else {
          errorMessage = 'Login failed: Invalid credentials or network error.';
        }
      }

      setError(errorMessage);
      setUser(null);
      setIsAuthenticated(false);
      toast.error(errorMessage);
      return { 
        success: false, 
        error: errorMessage
      };
    } finally {
      setLoading(false);
    }
  };

  const logout = async () => {
    const logoutRequest = authAPI.logout();
    clearAuthTokens();
    disconnectWebSocket();
    setUser(null);
    setIsAuthenticated(false);
    setError(null);
    setLoading(false);
    navigate('/login', { replace: true });
    toast.success('Logged out successfully', { autoClose: 1400 });
    try {
      await logoutRequest;
    } catch (err) {
      console.warn('Logout API call failed, continuing client cleanup:', err);
    }
  };

  const updateUser = useCallback((userData) => {
    setUser((prev) => {
      const patch = typeof userData === 'function' ? userData(prev) : userData;
      const updated = { ...(prev || {}), ...(patch || {}) };
      const role = (updated?.role || '').toLowerCase();
      const isDiner = DINER_ROLES.includes(role);
      if (!isDiner) {
        updated.diner_profile = null;
        updated.tokens = null;
        updated.monthly_tokens = null;
        updated.tokens_remaining = null;
        updated.shift = null;
      } else {
        if (patch?.diner_profile) {
          updated.diner_profile = { ...(prev?.diner_profile || {}), ...patch.diner_profile };
        }
        if (patch?.monthly_tokens !== undefined) {
          updated.monthly_tokens = patch.monthly_tokens;
          updated.tokens = patch.monthly_tokens;
          if (updated.diner_profile) {
            updated.diner_profile.monthly_tokens = patch.monthly_tokens;
          }
        }
      }
      try {
        localStorage.setItem('user', JSON.stringify(updated));
      } catch (e) {
        console.warn('Failed to update localStorage user:', e);
      }
      return updated;
    });
  }, []);

  const updatePassword = async (passwordData) => {
    try {
      const response = await authAPI.updatePassword(passwordData);
      return { success: true, data: response.data };
    } catch (err) {
      console.error('Password update error:', err);
      const errorMessage =
        err.response?.data?.error ||
        err.response?.data?.message ||
        err.message ||
        'Failed to update password';
      return { success: false, error: errorMessage };
    }
  };

  // Memoize the context value to prevent unnecessary re-renders
  const contextValue = useMemo(() => ({
    user,
    setUser,
    updateUser,
    updatePassword,
    isAuthenticated,
    loading,
    error,
    login,
    logout,
    checkAuth,
  }), [user, isAuthenticated, loading, error, login, logout, checkAuth, updateUser, updatePassword]);

  return (
    <AuthContext.Provider value={contextValue}>
      {loading && !user ? <LoadingFallback message="Verifying session…" /> : children}
    </AuthContext.Provider>
  );
};
