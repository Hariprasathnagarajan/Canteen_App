import { createContext, useContext, useState, useEffect, useCallback, useRef, useMemo } from 'react';
import { authAPI, clearAuthTokens, getAccessToken, getRefreshToken } from '../utils/api';
import { useNavigate, useLocation } from 'react-router-dom';
import { toast } from 'react-toastify';
import 'react-toastify/dist/ReactToastify.css';
import { getDefaultRoute } from '../utils/routes';
import LoadingFallback from '../components/canteen/LoadingFallback';
import { registerWsUser, subscribeToTokenUpdates } from '../utils/orderSync';

const AuthContext = createContext();

const DINER_ROLES = ['employee', 'intern', 'guest'];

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
      const stored = localStorage.getItem('user');
      return stored ? JSON.parse(stored) : null;
    } catch {
      return null;
    }
  });

  const [isAuthenticated, setIsAuthenticated] = useState(() => {
    try {
      return !!(localStorage.getItem('user') || getAccessToken() || getRefreshToken());
    } catch {
      return false;
    }
  });

  // Only start in loading state if we have NO cached user credentials at all
  const [loading, setLoading] = useState(() => {
    try {
      return !localStorage.getItem('user');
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
      
      const token = getAccessToken() || getRefreshToken();
      if (!token && !localStorage.getItem('user')) {
        setUser(null);
        setIsAuthenticated(false);
        setLoading(false);
        return null;
      }
      
      const response = await authAPI.getProfile().catch(err => {
        if (err.response?.status === 401) {
          clearAuthTokens();
        }
        throw err;
      });
      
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
    initialCheckedRef.current = true;

    if (location.pathname !== '/login' && location.pathname !== '/reset-password') {
      const hasStoredUser = !!localStorage.getItem('user');
      // If we have a cached user, do silent background re-validation (0ms white screen)
      checkAuth(hasStoredUser);
    } else {
      setLoading(false);
    }
  }, [checkAuth, location.pathname]);

  // Real-time synchronization via WebSocket: register user and listen for live balance updates
  useEffect(() => {
    if (user?.id) {
      registerWsUser(user);
    }
  }, [user?.id, user?.role]);

  useEffect(() => {
    if (!user?.id || !DINER_ROLES.includes((user?.role || '').toLowerCase())) return;
    const unsubscribe = subscribeToTokenUpdates((event) => {
      const payload = event?.data || event;
      const targetUserId = event?.user_id ?? payload?.user_id;
      if (targetUserId && Number(targetUserId) !== Number(user.id)) return;

      const newBalance = event.monthly_tokens ?? event.tokens ?? payload?.monthly_tokens ?? payload?.tokens;
      if (newBalance !== undefined && newBalance !== null) {
        setUser((prev) => {
          if (!prev) return prev;
          const updated = {
            ...prev,
            tokens: newBalance,
            monthly_tokens: newBalance,
            tokens_remaining: newBalance,
            diner_profile: prev.diner_profile
              ? {
                  ...prev.diner_profile,
                  monthly_tokens: newBalance,
                  daily_limit: event.daily_limit ?? payload?.daily_limit ?? prev.diner_profile.daily_limit,
                  tokens_used_today: event.tokens_used_today ?? payload?.tokens_used_today ?? prev.diner_profile.tokens_used_today,
                  daily_remaining: event.daily_remaining ?? payload?.daily_remaining ?? prev.diner_profile.daily_remaining,
                  category_limits: event.category_limits ?? payload?.category_limits ?? prev.diner_profile.category_limits,
                  category_usage: event.category_usage ?? payload?.category_usage ?? prev.diner_profile.category_usage,
                  category_remaining: event.category_remaining ?? payload?.category_remaining ?? prev.diner_profile.category_remaining,
                }
              : prev.diner_profile,
          };
          try {
            localStorage.setItem('user', JSON.stringify(updated));
          } catch (e) {}
          return updated;
        });

        const credited = Number(event.credited_tokens ?? payload?.credited_tokens ?? 0);
        const reason = String(event.reason || payload?.reason || '');
        if (credited > 0) {
          if (reason.toLowerCase().includes('monthly')) {
            toast.success(`Monthly allocation: ${newBalance} tokens in your wallet`);
          } else {
            toast.success(`+${credited} tokens credited! New balance: ${newBalance} tk`);
          }
        }
      }

      // Re-validate state from backend silently
      checkAuth(true);
    });
    return unsubscribe;
  }, [user?.id, checkAuth]);

  // Periodic polling & window focus sync for diner roles
  useEffect(() => {
    if (!user?.id || !['employee', 'intern', 'guest'].includes(user?.role)) return;

    const handleFocus = () => {
      checkAuth(true);
    };
    window.addEventListener('focus', handleFocus);

    const timer = setInterval(() => {
      checkAuth(true);
    }, 8000);

    return () => {
      window.removeEventListener('focus', handleFocus);
      clearInterval(timer);
    };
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
    try {
      setLoading(true);
      try {
        await authAPI.logout();
      } catch (err) {
        console.warn('Logout API call failed, continuing client cleanup:', err);
      }
    } finally {
      // Always clear auth tokens and state
      clearAuthTokens();
      setUser(null);
      setIsAuthenticated(false);
      setError(null);
      setLoading(false);
      navigate('/login', { replace: true });
      toast.success('Logged out successfully', { autoClose: 1400 });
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
