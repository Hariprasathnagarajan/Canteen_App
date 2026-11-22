import axios from 'axios';
import { resolveApiBaseUrl } from './apiConfig';

const configuredApiUrl = (typeof import.meta !== 'undefined' && import.meta.env?.VITE_API_URL)
  || (typeof process !== 'undefined' && process.env?.REACT_APP_API_URL)
  || '';
const hostname = typeof window !== 'undefined' ? window.location.hostname : '';
export const API_BASE_URL = resolveApiBaseUrl({ hostname, configuredUrl: configuredApiUrl });

// Token management in memory + storage
let inMemoryAccessToken = null;

export const getAccessToken = () => {
  if (inMemoryAccessToken) return inMemoryAccessToken;
  try {
    return localStorage.getItem('vcafe_access_token');
  } catch {
    return null;
  }
};

export const setAccessToken = (token) => {
  inMemoryAccessToken = token;
  try {
    if (token) {
      localStorage.setItem('vcafe_access_token', token);
    } else {
      localStorage.removeItem('vcafe_access_token');
    }
  } catch (e) {}
};

export const getRefreshToken = () => {
  try {
    return localStorage.getItem('vcafe_refresh_token');
  } catch {
    return null;
  }
};

export const setRefreshToken = (token) => {
  try {
    if (token) {
      localStorage.setItem('vcafe_refresh_token', token);
    } else {
      localStorage.removeItem('vcafe_refresh_token');
    }
  } catch (e) {}
};

export const clearAuthTokens = () => {
  inMemoryAccessToken = null;
  try {
    localStorage.removeItem('vcafe_access_token');
    localStorage.removeItem('vcafe_refresh_token');
    localStorage.removeItem('user');
  } catch (e) {}
};

// Initialize API instance
export const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
    'X-Requested-With': 'XMLHttpRequest',
  },
});

// Stubs for backwards-compatibility
export const ensureCSRFToken = async () => null;
export const initializeAPI = async () => null;

// Request interceptor: Attach JWT Bearer token
api.interceptors.request.use(
  (config) => {
    const token = getAccessToken();
    if (token) {
      config.headers['Authorization'] = `Bearer ${token}`;
    }
    try {
      let isSuperAdmin = false;
      const storedUser = localStorage.getItem('user');
      if (storedUser) {
        try {
          const parsed = JSON.parse(storedUser);
          if (parsed?.role === 'super_admin' || parsed?.is_superuser) {
            isSuperAdmin = true;
          }
        } catch {}
      }
      const selectedOfficeId = sessionStorage.getItem('vcafe_selected_office_id');
      if (!isSuperAdmin && selectedOfficeId && selectedOfficeId !== 'all') {
        config.params = { ...(config.params || {}), office_id: selectedOfficeId };
      }
    } catch (error) {
      console.error('Could not read the selected office context.', error);
    }
    if (typeof FormData !== 'undefined' && config.data instanceof FormData) {
      delete config.headers['Content-Type'];
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Response interceptor: Automatic 401 token refresh queue
let isRefreshing = false;
let failedQueue = [];

const processQueue = (error, token = null) => {
  failedQueue.forEach((prom) => {
    if (error) {
      prom.reject(error);
    } else {
      prom.resolve(token);
    }
  });
  failedQueue = [];
};

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;

    if (!originalRequest || error.response?.status !== 401 || originalRequest._retry) {
      return Promise.reject(error);
    }

    const url = originalRequest.url || '';
    if (url.includes('/auth/token/') || url.includes('/auth/logout/')) {
      return Promise.reject(error);
    }

    if (isRefreshing) {
      return new Promise((resolve, reject) => {
        failedQueue.push({ resolve, reject });
      })
        .then((token) => {
          originalRequest.headers['Authorization'] = `Bearer ${token}`;
          return api(originalRequest);
        })
        .catch((err) => Promise.reject(err));
    }

    originalRequest._retry = true;
    isRefreshing = true;

    const currentRefreshToken = getRefreshToken();
    if (!currentRefreshToken) {
      isRefreshing = false;
      clearAuthTokens();
      return Promise.reject(error);
    }

    try {
      const response = await axios.post(`${API_BASE_URL}/auth/token/refresh/`, {
        refresh: currentRefreshToken,
      });

      const newAccessToken = response.data?.access;
      if (!newAccessToken) {
        throw new Error('No access token returned by refresh');
      }

      setAccessToken(newAccessToken);
      if (response.data?.refresh) {
        setRefreshToken(response.data.refresh);
      }

      api.defaults.headers.common['Authorization'] = `Bearer ${newAccessToken}`;
      originalRequest.headers['Authorization'] = `Bearer ${newAccessToken}`;

      processQueue(null, newAccessToken);
      return api(originalRequest);
    } catch (refreshError) {
      processQueue(refreshError, null);
      clearAuthTokens();
      return Promise.reject(refreshError);
    } finally {
      isRefreshing = false;
    }
  }
);


// CSRF fetcher stub
export const fetchCSRFToken = () => Promise.resolve({ data: { csrftoken: '' } });

// Auth API
export const authAPI = {
  login: async (credentials) => {
    const response = await api.post('/auth/token/', credentials);
    if (response.data?.access) {
      setAccessToken(response.data.access);
    }
    if (response.data?.refresh) {
      setRefreshToken(response.data.refresh);
    }
    return response;
  },

  refreshToken: (refresh) => api.post('/auth/token/refresh/', { refresh }),

  logout: async () => {
    const refreshToken = getRefreshToken();
    try {
      if (refreshToken) {
        await api.post('/auth/logout/', { refresh: refreshToken });
      }
    } catch (err) {
      console.warn('Logout error:', err);
    } finally {
      clearAuthTokens();
    }
  },

  getProfile: () => api.get('/profile/'),

  updatePassword: (passwordData) => api.post('/update_password/', passwordData),

  resetPassword: (resetData) => api.post('/password_reset/', resetData),

  requestPasswordReset: (requestData) => api.post('/password_reset/request/', requestData),

  sendPasswordResetLink: (data) => api.post('/password_reset/send_link/', data),

  confirmPasswordResetLink: (data) => api.post('/password_reset/confirm/', data),
};

// Employee API
export const employeeAPI = {
  getMenu: () => api.get('/employee/menu/'),
  placeOrder: (orderData) => api.post('/employee/order/', orderData),
  getOrders: () => api.get('/employee/orders/'),
  cancelOrder: (orderId, reason = 'Cancelled by user') => api.post(`/orders/${orderId}/cancel/`, { reason }),
  getOrderReceipt: (orderId) => api.get(`/orders/${orderId}/receipt/`),
  getProfile: () => api.get('/profile/'),
};

// Guest API
export const guestAPI = {
  getMenu: () => api.get('/guest/menu/'),
  placeOrder: (orderData) => api.post('/guest/order/', orderData),
  getOrders: () => api.get('/guest/orders/'),
  cancelOrder: (orderId, reason = 'Cancelled by user') => api.post(`/orders/${orderId}/cancel/`, { reason }),
  getOrderReceipt: (orderId) => api.get(`/orders/${orderId}/receipt/`),
  getProfile: () => api.get('/profile/'),
};


// Shared payload builder for bulk imports (file upload or pasted text)
const buildBulkPayload = ({ file = null, text = '', format = '' }) => {
  if (file) {
    const formData = new FormData();
    formData.append('file', file);
    return formData;
  }
  return { text, format };
};

// Staff API
export const staffAPI = {
  getMenu: (params = {}) => api.get('/staff/menu/', { params }),
  getDeletedMenu: () => api.get('/staff/menu/', { params: { status: 'deleted' } }),
  createMenuItem: (data) => api.post('/staff/menu/', data),
  updateMenuItem: (id, data) => api.put(`/staff/menu/${id}/`, data),
  deleteMenuItem: (id) => api.delete(`/staff/menu/${id}/`),
  restoreMenuItem: (id) => api.post(`/staff/menu/${id}/restore/`),
  bulkImportMenuItems: async ({ file = null, text = '', format = '', office_id } = {}) => {
    const response = await api.post('/staff/menu/bulk-import/', buildBulkPayload({ file, text, format }), {
      params: office_id ? { office_id } : undefined,
    });
    return response;
  },
  previewTxtImport: async ({ file = null, text = '', office_id } = {}) => {
    const payload = file ? (() => { const fd = new FormData(); fd.append('file', file); return fd; })() : { text };
    const response = await api.post('/staff/menu/preview-txt-import/', payload, {
      params: office_id ? { office_id } : undefined,
    });
    return response;
  },
  confirmTxtImport: async (items, office_id) => {
    const response = await api.post('/staff/menu/confirm-txt-import/', { items }, {
      params: office_id ? { office_id } : undefined,
    });
    return response;
  },
  getOrders: (params = '') => {
    if (typeof params === 'string') {
      return api.get(`/staff/orders/${params ? `?search=${encodeURIComponent(params)}` : ''}`);
    }
    const q = new URLSearchParams();
    if (params?.search) q.append('search', params.search);
    if (params?.status && params.status !== 'all') q.append('status', params.status);
    if (params?.category && params.category !== 'all') q.append('category', params.category);
    const qs = q.toString();
    return api.get(`/staff/orders/${qs ? `?${qs}` : ''}`);
  },
  getLiveFeed: (sinceId = null) =>
    api.get(`/staff/orders/live_feed/${sinceId ? `?since_id=${sinceId}` : ''}`),
  getOrderReceipt: (orderId) => api.get(`/orders/${orderId}/receipt/`),
  updateOrderStatus: (orderId, status) =>
    api.patch(`/staff/orders/${orderId}/update_status/`, { status }),
  cancelOrder: (orderId, reason = 'Cancelled by staff') => api.post(`/orders/${orderId}/cancel/`, { reason }),
};

// Admin API
export const adminAPI = {
  getFilterOptions: () => api.get('/admin/users/filter-options/'),

  // Office Management
  getOffices: async (params = {}) => {
    return await api.get('/admin/offices/', { params });
  },
  createOffice: async (data) => {
    return await api.post('/admin/offices/', data);
  },
  updateOffice: async (id, data) => {
    return await api.patch(`/admin/offices/${id}/`, data);
  },
  deleteOffice: async (id) => {
    return await api.delete(`/admin/offices/${id}/`);
  },

  // Entity Management
  getEntities: async (params = {}) => {
    return await api.get('/admin/entities/', { params });
  },
  createEntity: async (data) => {
    return await api.post('/admin/entities/', data);
  },
  updateEntity: async (id, data) => {
    return await api.patch(`/admin/entities/${id}/`, data);
  },
  deleteEntity: async (id) => {
    return await api.delete(`/admin/entities/${id}/`);
  },
  assignEntityTokens: async (entity, shift, tokens, notes = '') => {
    try {
      return await api.post('/admin/tokens/assign-entity/', { entity, shift, tokens, notes });
    } catch (error) {
      console.error('[API] Error in assignEntityTokens:', error.response?.data || error.message);
      throw error;
    }
  },

  // User Management
  getUsers: async () => {
    const response = await api.get('/admin/users/');
    return response;
  },

  getOperationsUsers: (params = {}) => api.get('/admin/staff-users/', { params }),
  createOperationsUser: (data) => api.post('/admin/staff-users/', data),
  updateOperationsUser: (userId, data) => api.patch(`/admin/staff-users/${userId}/`, data),
  deleteOperationsUser: (userId) => api.delete(`/admin/staff-users/${userId}/`),
  assignStaffOffice: (userId, data) => api.patch(`/admin/staff-users/${userId}/assign-office/`, data),

  getDiners: (params = {}) => api.get('/admin/diners/', { params }),
  createDiner: (data) => api.post('/admin/diners/', data),
  updateDiner: (dinerId, data) => api.patch(`/admin/diners/${dinerId}/`, data),
  deleteDiner: (dinerId) => api.delete(`/admin/diners/${dinerId}/`),
  bulkUpdateDiners: (dinerIds, changes) => api.patch('/admin/diners/bulk-update/', { diner_ids: dinerIds, ...changes }),
  assignDinerOffice: (dinerId, data) => api.patch(`/admin/diners/${dinerId}/assign-office/`, data),
  
  createUser: async (userData) => {
    const response = await api.post('/admin/users/', userData);
    return response;
  },
  
  updateUser: async (userId, userData) => {
    const response = await api.put(`/admin/users/${userId}/`, userData);
    return response;
  },
  
  deleteUser: async (userId) => {
    const response = await api.delete(`/admin/users/${userId}/`);
    return response;
  },

  getDeletedUsers: async () => {
    const response = await api.get('/admin/users/', { params: { status: 'deleted' } });
    return response;
  },

  restoreUser: async (userId) => {
    const response = await api.post(`/admin/users/${userId}/restore/`);
    return response;
  },
  
  resetUserPassword: async (userId, data = {}) => {
    const response = await api.post(`/admin/users/${userId}/reset-password/`, data);
    return response;
  },

  toggleDefaultPassword: async (userId, data = {}) => {
    const response = await api.post(`/admin/users/${userId}/toggle-default-password/`, data);
    return response;
  },

  getPasswordResetRequests: async () => {
    const response = await api.get('/admin/password-resets/');
    return response;
  },

  approvePasswordReset: async (requestId) => {
    const response = await api.post(`/admin/password-resets/${requestId}/approve/`);
    return response;
  },

  rejectPasswordReset: async (requestId, data = {}) => {
    const response = await api.post(`/admin/password-resets/${requestId}/reject/`, data);
    return response;
  },
  
  // Unified Monthly Allocation Batch Timeline APIs
  getTokenWorkspace: () => api.get('/admin/tokens/workspace/'),
  updateTokenPolicies: (data) => api.patch('/admin/tokens/policies/', data),
  initializeNextTokenBatch: () => api.post('/admin/tokens/workspace/initialize/'),
  getBatchTimeline: () => api.get('/admin/tokens/batch-timeline/'),
  updateBatchTimelineSchedule: (data) => api.patch('/admin/tokens/batch-timeline/schedule/', data),

  // Token Management & Matrix Allocation Presets
  getTokenScheduleConfig: () => api.get('/admin/tokens/schedule-config/'),
  updateTokenScheduleConfig: (data) => api.patch('/admin/tokens/schedule-config/', data),
  getTokenPresets: () => api.get('/admin/token-presets/'),
  createTokenPreset: (data) => api.post('/admin/token-presets/', data),
  updateTokenPreset: (id, data) => api.patch(`/admin/token-presets/${id}/`, data),
  deleteTokenPreset: (id) => api.delete(`/admin/token-presets/${id}/`),
  simulateTokenPresets: (data = {}) => api.post('/admin/token-presets/simulate/', data),
  getTokenPresetsSummary: () => api.get('/admin/token-presets/summary/'),
  getMonthlySchedules: () => api.get('/admin/monthly-schedules/'),
  getCurrentMonthlySchedule: () => api.get('/admin/monthly-schedules/current/'),
  toggleFreezeSchedule: (id) => api.post(`/admin/monthly-schedules/${id}/toggle-freeze/`),

  assignTokens: async (shift, tokens = null) => {
    const endpoint = '/admin/tokens/assign/';
    try {
      // Normalize _shift suffix to match backend expectations
      const normalizedShift = typeof shift === 'string' ? shift.replace(/_shift$/, '') : shift;
      const payload = { shift: normalizedShift };
      if (tokens !== null && tokens !== undefined && !isNaN(Number(tokens))) {
        payload.tokens = Number(tokens);
      }
      return await api.post(endpoint, payload);
    } catch (error) {
      console.error(`[API] Error assigning tokens for ${shift} shift:`, error.response?.data || error.message);
      throw error;
    }
  },

  assignAllTokens: async (tokensByShift) => {
    try {
      return await api.post('/admin/tokens/assign/', { shift: 'all', tokens: tokensByShift });
    } catch (error) {
      console.error('[API] Error in bulk token assignment:', error.response?.data || error.message);
      throw error;
    }
  },

  getTokenSummary: async () => {
    try {
      const response = await api.get('/admin/tokens/summary/');

      if (!response.data || typeof response.data !== 'object') {
        throw new Error('Invalid response format from server');
      }

      return response;
    } catch (error) {
      console.error('[API] Error in getTokenSummary:', error.response?.status, error.response?.data || error.message);
      throw error;
    }
  },

  getUserTokenTransactions: async (userId) => {
    try {
      return await api.get(`/admin/tokens/user-transactions/${userId}/`);
    } catch (error) {
      console.error(`[API] Error in getUserTokenTransactions for ${userId}:`, error.response?.data || error.message);
      throw error;
    }
  },

  getTokenResetApprovalStatus: async () => {
    try {
      return await api.get('/admin/tokens/reset-approval-status/');
    } catch (error) {
      console.error('[API] Error in getTokenResetApprovalStatus:', error.response?.data || error.message);
      throw error;
    }
  },

  scheduleNextTokenAllocation: async (data = {}) => {
    try {
      return await api.post('/admin/tokens/schedule-next-allocation/', data);
    } catch (error) {
      console.error('[API] Error in scheduleNextTokenAllocation:', error.response?.data || error.message);
      throw error;
    }
  },

  approveTokenReset: async (data = {}) => {
    try {
      return await api.post('/admin/tokens/approve-reset/', data);
    } catch (error) {
      console.error('[API] Error in approveTokenReset:', error.response?.data || error.message);
      throw error;
    }
  },

  rejectTokenReset: async (data = {}) => {
    try {
      return await api.post('/admin/tokens/reject-reset/', data);
    } catch (error) {
      console.error('[API] Error in rejectTokenReset:', error.response?.data || error.message);
      throw error;
    }
  },

  setAllocationMode: async (mode) => {
    try {
      return await api.post('/admin/tokens/mode/', { mode });
    } catch (error) {
      console.error('[API] Error in setAllocationMode:', error.response?.data || error.message);
      throw error;
    }
  },

  getAllocationHistory: async (params = {}) => {
    try {
      return await api.get('/admin/tokens/history/', { params });
    } catch (error) {
      console.error('[API] Error in getAllocationHistory:', error.response?.data || error.message);
      throw error;
    }
  },

  // Token Allocation Timeline APIs
  getTimeline: async (params = {}) => {
    try {
      return await api.get('/admin/tokens/timeline/', { params });
    } catch (error) {
      console.error('[API] Error in getTimeline:', error.response?.data || error.message);
      throw error;
    }
  },

  createTimelineAllocation: async (data = {}) => {
    try {
      return await api.post('/admin/tokens/timeline/', data);
    } catch (error) {
      console.error('[API] Error in createTimelineAllocation:', error.response?.data || error.message);
      throw error;
    }
  },

  getTimelineAllocation: async (id) => {
    try {
      return await api.get(`/admin/tokens/timeline/${id}/`);
    } catch (error) {
      console.error(`[API] Error in getTimelineAllocation for ${id}:`, error.response?.data || error.message);
      throw error;
    }
  },

  updateTimelineAllocation: async (id, data = {}) => {
    try {
      return await api.put(`/admin/tokens/timeline/${id}/`, data);
    } catch (error) {
      console.error(`[API] Error in updateTimelineAllocation for ${id}:`, error.response?.data || error.message);
      throw error;
    }
  },

  cancelTimelineAllocation: async (id, data = {}) => {
    try {
      return await api.post(`/admin/tokens/timeline/${id}/cancel/`, data);
    } catch (error) {
      console.error(`[API] Error in cancelTimelineAllocation for ${id}:`, error.response?.data || error.message);
      throw error;
    }
  },

  bulkImportUsers: async ({ file = null, text = '', format = '' } = {}) => {
    const response = await api.post('/admin/users/bulk-import/', buildBulkPayload({ file, text, format }));
    return response;
  },

  bulkUpdateUsers: async (userIds, changes) => {
    const response = await api.post('/admin/users/bulk-update/', { user_ids: userIds, changes });
    return response;
  },

  // Token Top-Up & Allocation Reports
  topUpUserTokens: async (userId, data) => {
    return await api.post(`/admin/tokens/users/${userId}/top-up/`, data);
  },
  topUpDinerTokens: (dinerId, data) => api.post(`/admin/tokens/diners/${dinerId}/top-up/`, data),
  getTokenAllocationReport: async (params = {}) => {
    return await api.get('/admin/tokens/report/', { params });
  },
  downloadTokenAllocationReportCSV: async (month, officeId = '') => {
    return await api.get('/admin/tokens/report/', {
      params: { month, office_id: officeId || undefined, format: 'csv' },
      responseType: 'blob',
    });
  },

  // Settings
  getSettings: () => api.get('/admin/settings/'),
  updateSettings: (data) => api.patch('/admin/settings/', data),

  // Dashboard endpoint
  getDashboardStats: async () => {
    try {
      return await api.get('/admin/dashboard/stats/');
    } catch (error) {
      console.error('Error in getDashboardStats:', error.response?.status, error.response?.data || error.message);
      throw error;
    }
  },

  getRevenueData: async (period = 'week') => {
    try {
      return await api.get(`/admin/dashboard/revenue/?period=${period}`);
    } catch (error) {
      console.error('Error in getRevenueData:', error.response?.status, error.response?.data || error.message);
      throw error;
    }
  },

  getCycleRevenueData: async (date = null) => {
    try {
      return await api.get(`/admin/dashboard/cycle-revenue/${date ? `?date=${encodeURIComponent(date)}` : ''}`);
    } catch (error) {
      console.error('Error in getCycleRevenueData:', error.response?.status, error.response?.data || error.message);
      throw error;
    }
  },

  getRecentOrders: async (limit = 10) => {
    try {
      return await api.get(`/admin/dashboard/orders/recent/?limit=${limit}`);
    } catch (error) {
      console.error('Error in getRecentOrders:', error.response?.status, error.response?.data || error.message);
      throw error;
    }
  },
};

// Staff Admin API (Cafeteria Transactions Only)
export const staffAdminAPI = {
  getDashboard: async (limit = 50) => {
    try {
      return await api.get(`/staff-admin/dashboard/?limit=${limit}`);
    } catch (error) {
      console.error('Error in staffAdminAPI.getDashboard:', error.response?.status, error.response?.data || error.message);
      throw error;
    }
  },
};

export const claimsAPI = {
  list: (params = {}) => api.get('/claims/', { params }),
  create: (formData) => api.post('/claims/', formData),
  review: (id, payload) => api.patch(`/claims/${id}/review/`, payload),
  reviewPost: (id, payload) => api.post(`/claims/${id}/review/`, payload),
  disburse: (id, payload) => api.post(`/claims/${id}/disburse/`, payload),
  markPaid: (id, payload) => api.patch(`/claims/${id}/mark-paid/`, payload),
};

// Financial Transactions History API (read-only ledger for the finance team)
export const financeAPI = {
  getTransactions: (params = {}) => api.get('/finance/transactions/', { params }),
  getSummary: () => api.get('/finance/transactions/summary/'),
  getOverview: (params = {}) => api.get('/finance/overview/', { params }),
  getActivities: (params = {}) => api.get('/finance/activities/', { params }),
};

// Corporate Audit Reporting API
export const reportsAPI = {
  getAuditExportUrl: (year, month, format = 'csv') =>
    `${API_BASE_URL}/reports/audit-export/?year=${year}&month=${month}&format=${format}`,

  downloadAuditExport: (yearOrParams, maybeMonth, format = 'csv') => {
    let params = {};
    if (typeof yearOrParams === 'object' && yearOrParams !== null) {
      params = { ...yearOrParams };
    } else {
      params = { year: yearOrParams, month: maybeMonth, format };
    }
    const fmt = (params.format || 'csv').toLowerCase();
    return api.get('/reports/audit-export/', {
      params,
      responseType: fmt === 'json' ? 'json' : 'blob',
    });
  },

  getMonthlyReportData: async (params = {}) => {
    try {
      return await api.get('/reports/audit-export/', {
        params: { ...params, format: 'json' }
      });
    } catch (error) {
      console.error('Error fetching monthly report data:', error.response?.status, error.response?.data || error.message);
      throw error;
    }
  },

  downloadReportFile: async ({ year, month, start_date, end_date, cycle, format = 'csv', report_type = 'all' } = {}) => {
    const now = new Date();
    const targetYear = year || now.getFullYear();
    const targetMonth = month || (now.getMonth() + 1);
    const targetFormat = (format || 'csv').toLowerCase();

    const response = await reportsAPI.downloadAuditExport({
      year: targetYear,
      month: targetMonth,
      start_date,
      end_date,
      cycle,
      format: targetFormat,
      report_type,
    });

    const mimeTypes = {
      csv: 'text/csv;charset=utf-8;',
      xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      pdf: 'application/pdf',
      json: 'application/json',
    };

    const blob = response.data instanceof Blob 
      ? response.data 
      : new Blob([targetFormat === 'json' ? JSON.stringify(response.data, null, 2) : response.data], {
          type: mimeTypes[targetFormat] || 'application/octet-stream',
        });

    let prefix = 'VDart_Monthly_Report';
    if (report_type === 'transactions') prefix = 'VDart_Total_Transactions';
    if (report_type === 'allocations') prefix = 'VDart_Token_Allocations';
    if (report_type === 'financial_ledger') prefix = 'VDart_Financial_Ledger';
    if (report_type === 'all') prefix = 'VDart_Comprehensive_Audit';

    const rangeSuffix = start_date && end_date
      ? `${start_date}_to_${end_date}`
      : `${targetYear}_${String(targetMonth).padStart(2, '0')}`;

    const filename = `${prefix}_${rangeSuffix}.${targetFormat}`;
    const blobUrl = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = blobUrl;
    link.setAttribute('download', filename);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(blobUrl);
  },
};

export default api;

