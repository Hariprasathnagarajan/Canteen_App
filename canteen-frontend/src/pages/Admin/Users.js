import { useState, useEffect, useCallback, useMemo } from 'react';
import { Plus, Edit2, Trash2, Save, X, UserCheck, Search, CreditCard, KeyRound, Loader2, Check, Clock, ShieldCheck, AlertCircle, RefreshCw, Upload, RotateCcw, History, Building2, UtensilsCrossed, Users, Coins, Layers } from 'lucide-react';
import { adminAPI } from '../../utils/api';
import { useAuth } from '../../context/AuthContext';
import { useOffice } from '../../context/OfficeContext';
import { toast } from 'react-toastify';
import BulkUploadPanel from '../../components/BulkUploadPanel';
import EmptyState from '../../components/canteen/EmptyState';
import Modal from '../../components/Modal';
import CreateOfficeModal from '../../components/canteen/CreateOfficeModal';
import CreateEntityModal from '../../components/canteen/CreateEntityModal';
import TopUpModal from '../../components/canteen/TopUpModal';
import UsersManagement from './UsersManagement';

const USERS_TEMPLATE_CSV = 'username,user_id,email,role,work_shift,office,entity';

const STAFF_TEMPLATE_CSV = 'username,user_id,email,role,work_shift';

const DINER_ROLES = ['employee', 'intern', 'guest'];

const OPERATIONS_ROLE_OPTIONS = [
  { value: 'admin', label: 'Admin' },
  { value: 'staff_admin', label: 'Staff Admin' },
  { value: 'staff', label: 'Kitchen Staff' },
  { value: 'finance', label: 'Finance' },
  { value: 'super_admin', label: 'Super Admin' },
];

const isDinerRole = (role) => DINER_ROLES.includes(String(role || '').toLowerCase());

const getFormRoleOptions = (isSuperAdmin) => isSuperAdmin
  ? OPERATIONS_ROLE_OPTIONS
  : OPERATIONS_ROLE_OPTIONS.filter(({ value }) => ['staff_admin', 'staff', 'finance'].includes(value));

const withRoleLabels = (options = []) => options.map((role) => role.value === 'staff' ? { ...role, label: 'Kitchen Staff' } : role);

const UserForm = ({ formData, setFormData, handleSubmit, resetForm, editingUser, isStaffAdmin, isSuperAdmin, offices = [], entities = [], workShifts = [], onManageOffices, pinnedOfficeName }) => (
  <Modal
    onClose={resetForm}
    title={editingUser ? 'Edit User' : 'Add New User'}
    subtitle={editingUser ? `Updating ${editingUser.username}` : 'Create an account with username, employee ID, shift, and office.'}
    maxWidth="max-w-xl"
  >
    <form onSubmit={handleSubmit} className="space-y-4">
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <div>
          <label className="block mb-1 text-sm font-medium text-slate-700">Username</label>
          <input
            type="text"
            required
            value={formData.username}
            onChange={(e) => setFormData({ ...formData, username: e.target.value })}
            placeholder="e.g. arunkumar"
            className="w-full px-3 py-2 border border-slate-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
          />
        </div>

        <div>
          <label className="block mb-1 text-sm font-medium text-gray-700">
            Employee ID
          </label>
          <input
            type="text"
            value={formData.employee_id || ''}
            onChange={(e) => setFormData({ ...formData, employee_id: e.target.value })}
            placeholder="e.g. EMP101"
            className="w-full px-3 py-2 border border-slate-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
          />
        </div>
      </div>

      <div>
        <label className="block mb-1 text-sm font-medium text-gray-700">Email</label>
        <input
          type="email"
          value={formData.email}
          onChange={(e) => setFormData({ ...formData, email: e.target.value })}
          placeholder="e.g. arun@vdart.com"
          className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
        />
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <div>
          <label className="block mb-1 text-sm font-medium text-gray-700">Work Shift</label>
          <select
            required
            value={formData.work_shift}
            onChange={(e) => setFormData({ ...formData, work_shift: e.target.value })}
            className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
          >
            <option value="">Select a shift</option>
            {workShifts.map((shift) => <option key={shift.value} value={shift.value}>{shift.label}</option>)}
          </select>
        </div>

        <div>
          <label className="block mb-1 text-sm font-medium text-gray-700">Role</label>
          {isStaffAdmin ? (
            <div className="w-full px-3 py-2 border border-slate-200 rounded-lg bg-slate-50 text-sm font-semibold text-slate-700">
              Kitchen Staff (staff)
            </div>
          ) : (
            <select
              required
              value={formData.role}
              onChange={(e) => setFormData({ ...formData, role: e.target.value })}
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent font-medium"
            >
              {getFormRoleOptions(isSuperAdmin)
                .map((role) => <option key={role.value} value={role.value}>{role.label}</option>)}
            </select>
          )}
        </div>
      </div>

      <div>
        <div className="flex items-center justify-between mb-1">
          <label className="text-sm font-medium text-gray-700">Office Location</label>
          {isSuperAdmin && onManageOffices && (
            <button
              type="button"
              onClick={onManageOffices}
              className="text-xs text-indigo-600 hover:text-indigo-800 font-semibold"
            >
              + Manage Offices
            </button>
          )}
        </div>
        {isSuperAdmin ? (
          <select
            value={formData.office_id || ''}
            onChange={(e) => {
              const offId = e.target.value ? parseInt(e.target.value) : '';
              setFormData({
                ...formData,
                office_id: offId,
                entity_id: '',
              });
            }}
            className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent font-medium"
          >
            <option value="">-- Select Office --</option>
            {offices.map((off) => (
              <option key={off.id} value={off.id}>
                {off.name} ({off.code})
              </option>
            ))}
          </select>
        ) : (
          <div className="w-full px-3 py-2 border border-slate-200 rounded-lg bg-slate-50 text-sm font-semibold text-slate-700">
            {pinnedOfficeName}
          </div>
        )}
      </div>

      {isDinerRole(formData.role) && (
        <div>
          <label className="block mb-1 text-sm font-medium text-gray-700">
            Entity {(formData.role === 'employee' || formData.role === 'guest') && <span className="text-red-500">*</span>}
          </label>
          <select
            value={formData.entity_id || ''}
            required={formData.role === 'employee' || formData.role === 'guest'}
            onChange={(e) => setFormData({ ...formData, entity_id: e.target.value ? parseInt(e.target.value) : '' })}
            className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent font-medium"
          >
            <option value="">-- Select Entity --</option>
            {entities
              .filter((ent) => {
                const officeId = ent.office_id ?? ent.office;
                return !formData.office_id || !officeId || officeId === Number(formData.office_id);
              })
              .map((ent) => (
                <option key={ent.id} value={ent.id}>
                  {ent.name} {ent.code ? `(${ent.code})` : ''}
                </option>
              ))}
          </select>
        </div>
      )}

      <div className="flex space-x-2 pt-2">
        <button
          type="submit"
          className="flex items-center px-4 py-2 space-x-2 text-white transition-colors rounded-lg bg-primary hover:bg-cobalt-700"
        >
          <Save size={16} />
          <span>{editingUser ? 'Update' : 'Add'} User</span>
        </button>
        <button
          type="button"
          onClick={resetForm}
          className="btn-tactile flex items-center px-4 py-2 space-x-2 text-white transition-colors bg-slate-500 rounded-xl hover:bg-slate-600"
        >
          <X size={16} />
          <span>Cancel</span>
        </button>
      </div>
    </form>
  </Modal>
);

const LegacyAdminUsers = () => {
  const { user: currentUser } = useAuth();
  const { offices } = useOffice();
  const isStaffAdmin = currentUser?.role === 'staff_admin';
  const isSuperAdmin = currentUser?.role === 'super_admin' || Boolean(currentUser?.is_superuser);
  const canManagePasswordResets = ['admin', 'super_admin'].includes(currentUser?.role) || Boolean(currentUser?.is_superuser);

  const [users, setUsers] = useState([]);
  const [entities, setEntities] = useState([]);
  const [roleOptions, setRoleOptions] = useState([]);
  const [workShiftOptions, setWorkShiftOptions] = useState([]);
  const [showCreateOfficeModal, setShowCreateOfficeModal] = useState(false);
  const [showCreateEntityModal, setShowCreateEntityModal] = useState(false);
  const [topUpModalUser, setTopUpModalUser] = useState(null);
  const [deletedUsers, setDeletedUsers] = useState([]);
  const [loadingDeleted, setLoadingDeleted] = useState(false);
  const [restoringId, setRestoringId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [editingUser, setEditingUser] = useState(null);
  const [showAddForm, setShowAddForm] = useState(false);
  const [showBulkPanel, setShowBulkPanel] = useState(false);
  const [selectedIds, setSelectedIds] = useState([]);
  const [showBulkEdit, setShowBulkEdit] = useState(false);
  const [bulkField, setBulkField] = useState('role');
  const [bulkValue, setBulkValue] = useState('');
  const [bulkSubmitting, setBulkSubmitting] = useState(false);
  const [searchTerm, setSearchTerm] = useState("");
  const [selectedOfficeFilter, setSelectedOfficeFilter] = useState('all');
  const [selectedRoleFilter, setSelectedRoleFilter] = useState('all');
  const [selectedEntityFilter, setSelectedEntityFilter] = useState('all');
  const [userSubFilter, setUserSubFilter] = useState('all'); // 'all' | 'employee' | 'guest'
  const [activeTab, setActiveTab] = useState('all');
  const [formData, setFormData] = useState({
    username: '',
    employee_id: '',
    email: '',
    role: 'staff',
    work_shift: 'day',
    office_id: isSuperAdmin ? '' : String(currentUser?.office_id ?? currentUser?.office ?? ''),
    entity_id: '',
  });

  const fetchUsers = useCallback(async (signal) => {
    try {
      const response = await adminAPI.getUsers({ signal });
      setUsers(response.data.results || response.data);
    } catch (error) {
      if (signal?.aborted || error.code === 'ERR_CANCELED') return;
      console.error('Error fetching users:', error);
      toast.error('Could not load users. Please refresh the page.');
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  const fetchOfficesAndEntities = useCallback(async (signal) => {
    try {
      const { data } = await adminAPI.getFilterOptions({ signal });
      if (signal?.aborted) return;
      setEntities(data?.entities || []);
      setRoleOptions(data?.roles || []);
      setWorkShiftOptions(data?.work_shifts || []);
    } catch (err) {
      if (!signal?.aborted && err.code !== 'ERR_CANCELED') {
        console.error('Failed to load offices and entities:', err);
      }
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    fetchUsers(controller.signal);
    fetchOfficesAndEntities(controller.signal);
    return () => controller.abort();
  }, [fetchUsers, fetchOfficesAndEntities]);

  const fetchDeletedUsers = useCallback(async (signal) => {
    setLoadingDeleted(true);
    try {
      const response = await adminAPI.getDeletedUsers({ signal });
      setDeletedUsers(response.data.results || response.data);
    } catch (error) {
      if (signal?.aborted || error.code === 'ERR_CANCELED') return;
      console.error('Error fetching deleted users:', error);
      toast.error('Could not load deleted users. Please refresh the page.');
    } finally {
      if (!signal?.aborted) setLoadingDeleted(false);
    }
  }, []);

const formatApiError = (error) => {
  if (!error?.response?.data) return error.message || 'Error saving user';
  const data = error.response.data;
  if (typeof data === 'string') return data;
  if (data.detail) return data.detail;
  if (data.error) return data.error;
  if (data.message) return data.message;
  if (typeof data === 'object') {
    const msgs = Object.entries(data).map(([field, err]) => {
      const errStr = Array.isArray(err) ? err.join(' ') : String(err);
      const fieldName = field.replace('_', ' ');
      return `${fieldName.charAt(0).toUpperCase() + fieldName.slice(1)}: ${errStr}`;
    });
    if (msgs.length) return msgs.join(' • ');
  }
  return 'Error saving user. Please check form fields.';
};

const handleSubmit = async (e) => {
  e.preventDefault();
  try {
    const role = formData.role || 'staff';
    const dinerRole = isDinerRole(role);
    if (['employee', 'guest'].includes(role) && !formData.entity_id) {
      toast.error('Entity is required for employee and guest accounts.');
      return;
    }

    const payload = {
      username: formData.username?.trim(),
      user_id: formData.employee_id?.trim() || null,
      email: formData.email?.trim() || '',
      role,
      work_shift: formData.work_shift || 'day',
      office: formData.office_id ? parseInt(formData.office_id) : null,
    };

    if (dinerRole) {
      payload.entity = formData.entity_id ? parseInt(formData.entity_id) : null;
    }

    if (editingUser) {
      await adminAPI.updateUser(editingUser.id, payload);
      setUsers(users.map(user =>
        user.id === editingUser.id ? { ...user, ...payload } : user
      ));
      setEditingUser(null);
      toast.success('User updated successfully');
      fetchUsers();
    } else {
      const response = await adminAPI.createUser(payload);
      setUsers([response.data, ...users]);
      setShowAddForm(false);
      toast.success('User created successfully');
      fetchUsers();
    }

    resetForm();

  } catch (error) {
    console.error('Error in handleSubmit:', error);
    const errMsg = formatApiError(error);
    toast.error(errMsg);
  }
};

  const handleEdit = (user) => {
    setEditingUser(user);
    setFormData({
      username: user.username || '',
      employee_id: user.employee_id || user.user_id || user.badge_id || '',
      email: user.email || '',
      role: user.role,
      work_shift: user.work_shift || user.shift || 'day',
      office_id: isSuperAdmin
        ? (user.office_id ?? user.office ?? '')
        : String(currentUser?.office_id ?? currentUser?.office ?? ''),
      entity_id: user.entity_id ?? user.entity ?? '',
    });
    setShowAddForm(false);
  };

  const handleDelete = async (id) => {
    if (window.confirm('Are you sure you want to delete this user?')) {
      try {
        await adminAPI.deleteUser(id);
        setUsers(users.filter(user => user.id !== id));
        toast.success('User deleted');
      } catch (error) {
        console.error('Error deleting user:', error);
        toast.error(formatApiError(error) || 'Failed to delete user');
      }
    }
  };

  const handleRestore = async (id) => {
    setRestoringId(id);
    try {
      const response = await adminAPI.restoreUser(id);
      setDeletedUsers(deletedUsers.filter(user => user.id !== id));
      setUsers(prev => [response.data, ...prev.filter(u => u.id !== id)]);
      toast.success('User restored');
    } catch (error) {
      console.error('Error restoring user:', error);
      toast.error(formatApiError(error) || 'Failed to restore user');
    } finally {
      setRestoringId(null);
    }
  };

  const resetForm = () => {
    setFormData({
      username: '',
      employee_id: '',
      email: '',
      role: 'staff',
      work_shift: 'day',
      office_id: isSuperAdmin ? '' : String(currentUser?.office_id ?? currentUser?.office ?? ''),
      entity_id: '',
    });
    setEditingUser(null);
    setShowAddForm(false);
  };

  const [resetModalUser, setResetModalUser] = useState(null);
  const [resettingPassword, setResettingPassword] = useState(false);
  const [togglingDefaultId, setTogglingDefaultId] = useState(null);

  const handleAdminResetPassword = async (e) => {
    e.preventDefault();
    if (!resetModalUser) return;
    setResettingPassword(true);
    try {
      const response = await adminAPI.resetUserPassword(resetModalUser.id);
      const defaultPwd = response.data?.default_password || resetModalUser.user_id || resetModalUser.username;
      toast.success(
        response.data?.message || `Default password turned ON for ${resetModalUser.username} (${defaultPwd}).`
      );
      setUsers(prev => prev.map(u => u.id === resetModalUser.id ? { ...u, use_default_password: true, is_password_changed: false } : u));
      setResetModalUser(null);
    } catch (err) {
      console.error('Password reset authorisation error:', err);
      toast.error(err.response?.data?.error || 'Failed to authorise the password reset');
    } finally {
      setResettingPassword(false);
    }
  };

  const handleToggleDefaultPassword = async (user) => {
    const nextState = !user.use_default_password;
    const defaultPwd = user.user_id || user.username;
    const confirmMsg = nextState
      ? `Reset password for ${user.username} and turn ON default password (${defaultPwd})? The user can log in with their Employee ID.`
      : `Turn OFF default password for ${user.username}?`;

    if (!window.confirm(confirmMsg)) return;

    setTogglingDefaultId(user.id);
    try {
      const response = await adminAPI.toggleDefaultPassword(user.id, { use_default_password: nextState });
      toast.success(response.data?.message || `Default password ${nextState ? 'enabled' : 'disabled'} for ${user.username}`);
      setUsers(prev => prev.map(u => u.id === user.id ? { ...u, use_default_password: nextState, is_password_changed: !nextState } : u));
    } catch (error) {
      console.error('Error toggling default password:', error);
      toast.error(formatApiError(error) || 'Failed to toggle default password');
    } finally {
      setTogglingDefaultId(null);
    }
  };

  // Password Reset Requests State
  const [resetRequests, setResetRequests] = useState([]);
  const [loadingRequests, setLoadingRequests] = useState(false);
  const [processingRequestId, setProcessingRequestId] = useState(null);
  const [resetRequestsError, setResetRequestsError] = useState('');
  const fetchResetRequests = useCallback(async ({ silent = false, signal } = {}) => {
    // Only system admins can view reset requests (the API is admin-only).
    if (!canManagePasswordResets) return;
    setLoadingRequests(true);
    setResetRequestsError('');
    try {
      const res = await adminAPI.getPasswordResetRequests({ signal });
      if (signal?.aborted) return;
      setResetRequests(res.data.results || res.data || []);
    } catch (err) {
      if (signal?.aborted || err.code === 'ERR_CANCELED') return;
      console.error('Error fetching reset requests:', err);
      const message = err.response?.status === 403
        ? 'Password reset approvals are limited to the system admin.'
        : 'Could not load password reset requests.';
      setResetRequestsError(message);
      // Initial background load stays silent; explicit refreshes surface one deduped toast.
      if (!silent) {
        toast.error(message, { toastId: 'password-reset-requests-error' });
      }
    } finally {
      if (!signal?.aborted) setLoadingRequests(false);
    }
  }, [canManagePasswordResets]);

  useEffect(() => {
    if (!canManagePasswordResets) {
      setResetRequests([]);
      setResetRequestsError('');
      return;
    }
    const controller = new AbortController();
    fetchResetRequests({ silent: true, signal: controller.signal });
    return () => controller.abort();
  }, [fetchResetRequests, canManagePasswordResets]);

  const handleApproveRequest = async (requestId) => {
    setProcessingRequestId(requestId);
    try {
      const res = await adminAPI.approvePasswordReset(requestId);
      toast.success(res.data?.message || 'Password reset request approved.');
      await fetchResetRequests();
    } catch (err) {
      console.error('Approve error:', err);
      toast.error(err.response?.data?.error || 'Failed to approve request');
    } finally {
      setProcessingRequestId(null);
    }
  };

  const handleRejectRequest = async (requestId) => {
    const notes = window.prompt('Enter rejection note / reason (optional):') || '';
    setProcessingRequestId(requestId);
    try {
      const res = await adminAPI.rejectPasswordReset(requestId, { notes });
      toast.info(res.data?.message || 'Request rejected');
      await fetchResetRequests();
    } catch (err) {
      console.error('Reject error:', err);
      toast.error(err.response?.data?.error || 'Failed to reject request');
    } finally {
      setProcessingRequestId(null);
    }
  };

  const pendingRequestsCount = resetRequests.filter(r => r.status === 'pending').length;

  const getRoleBadgeColor = (role) => {
    switch (role) {
      case 'super_admin': return 'bg-purple-100 text-purple-800 border-purple-300';
      case 'admin': return 'bg-indigo-100 text-indigo-800 border-indigo-300';
      case 'finance': return 'bg-cyan-100 text-cyan-800 border-cyan-300';
      case 'staff_admin':
      case 'staff': return 'bg-orange-100 text-orange-800 border-orange-300';
      case 'employee': return 'bg-emerald-100 text-emerald-800 border-emerald-300';
      case 'intern': return 'bg-sky-100 text-sky-800 border-sky-300';
      case 'guest': return 'bg-slate-100 text-slate-800 border-slate-300';
      default: return 'bg-slate-100 text-slate-800 border-slate-300';
    }
  };

  // Categorized counts
  const staffAdminsCount = users.filter(u => u.role === 'staff_admin').length;
  const staffCrewCount = users.filter(u => u.role === 'staff').length;
  const regularUsersCount = users.filter(u => ['employee', 'intern', 'guest'].includes(u.role)).length;
  const employeesCount = users.filter(u => u.role === 'employee').length;
  const internsCount = users.filter(u => u.role === 'intern').length;
  const guestsCount = users.filter(u => u.role === 'guest').length;

  useEffect(() => {
    if (activeTab !== 'deleted') return undefined;
    const controller = new AbortController();
    fetchDeletedUsers(controller.signal);
    return () => controller.abort();
  }, [activeTab, fetchDeletedUsers]);

  // Filtered list based on search term
  const filteredUsers = useMemo(() => {
    const term = searchTerm.trim().toLowerCase();
    if (!term) return users;
    return users.filter(user =>
      (user.username || '').toLowerCase().includes(term) ||
      (user.user_id || '').toLowerCase().includes(term) ||
      (user.name || '').toLowerCase().includes(term) ||
      (user.email || '').toLowerCase().includes(term)
    );
  }, [users, searchTerm]);

  const displayedUsers = useMemo(() => {
    let list = Array.isArray(users) ? users : [];

    if (activeTab === 'deleted') {
      list = Array.isArray(deletedUsers) ? deletedUsers : [];
    }

    // Search filter (Username / Badge ID / Email / Name)
    if (searchTerm.trim()) {
      const term = searchTerm.toLowerCase();
      list = list.filter((u) =>
        (u.username && u.username.toLowerCase().includes(term)) ||
        (u.user_id && u.user_id.toLowerCase().includes(term)) ||
        (u.email && u.email.toLowerCase().includes(term)) ||
        (u.name && u.name.toLowerCase().includes(term))
      );
    }

    // Office Location Filter
    if (!isStaffAdmin && selectedOfficeFilter !== 'all') {
      const offId = Number(selectedOfficeFilter);
      list = list.filter((u) => u.office === offId || u.office_id === offId);
    }

    // Role Filter
    if (selectedRoleFilter !== 'all') {
      if (selectedRoleFilter === 'admin') {
        list = list.filter((u) => ['admin', 'super_admin'].includes(u.role));
      } else {
        list = list.filter((u) => u.role === selectedRoleFilter);
      }
    }

    if (isStaffAdmin) {
      list = list.filter((u) => u.role === 'staff');
    }

    return list;
  }, [users, deletedUsers, activeTab, searchTerm, selectedOfficeFilter, selectedRoleFilter, isStaffAdmin]);

  const showDinerColumns = useMemo(
    () => displayedUsers.some((user) => isDinerRole(user.role)),
    [displayedUsers]
  );

  const handleOpenAddForm = () => {
    const defaultRole = activeTab === 'staff_admin' ? 'staff_admin' : 'staff';
    const defaultOffice = isSuperAdmin
      ? (selectedOfficeFilter !== 'all' ? parseInt(selectedOfficeFilter) : '')
      : String(currentUser?.office_id ?? currentUser?.office ?? '');

    setFormData({
      username: '',
      employee_id: '',
      email: '',
      role: defaultRole,
      work_shift: 'day',
      office_id: defaultOffice,
      entity_id: '',
    });
    setEditingUser(null);
    setShowAddForm(true);
  };

  const toggleSelected = (id) => {
    setSelectedIds((prev) => prev.includes(id) ? prev.filter((value) => value !== id) : [...prev, id]);
  };

  const toggleSelectAll = () => {
    const visibleIds = displayedUsers.map((user) => user.id);
    const allSelected = visibleIds.length > 0 && visibleIds.every((id) => selectedIds.includes(id));
    setSelectedIds(allSelected ? selectedIds.filter((id) => !visibleIds.includes(id)) : Array.from(new Set([...selectedIds, ...visibleIds])));
  };

  const openBulkEdit = () => {
    setBulkField(isStaffAdmin ? 'work_shift' : 'role');
    setBulkValue('');
    setShowBulkEdit(true);
  };

  const handleBulkEdit = async (event) => {
    event.preventDefault();
    if (!bulkValue) {
      toast.error('Choose a value to apply');
      return;
    }
    setBulkSubmitting(true);
    try {
      const changes = {
        [bulkField]: bulkField === 'office' || bulkField === 'is_active'
          ? (bulkField === 'is_active' ? bulkValue === 'true' : Number(bulkValue))
          : (bulkField === 'entity' ? (!bulkValue ? null : Number(bulkValue)) : bulkValue)
      };
      const response = await adminAPI.bulkUpdateUsers(selectedIds, changes);
      toast.success(response.data?.message || 'Users updated');
      setShowBulkEdit(false);
      setSelectedIds([]);
      fetchUsers();
    } catch (error) {
      toast.error(formatApiError(error));
    } finally {
      setBulkSubmitting(false);
    }
  };

  return (
    <div className="flex flex-col h-full">
   <div className="p-4">
      {/* Header */}
      <div className="flex flex-col gap-3 mb-4 md:flex-row md:items-center md:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
            {isStaffAdmin 
              ? `Staff Crew — ${currentUser?.office_name || currentUser?.diner_profile?.office_name || 'Office'}`
              : 'User & Staff Directory'}
          </h1>
          <p className="text-xs text-slate-500 mt-0.5">
            {isStaffAdmin 
              ? 'Manage staff crew members assigned to your office'
              : 'Dedicated management for Staff Admins, Staff Crew, and Users segmented by Office'}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 md:flex-none">
          {!showAddForm && !editingUser && activeTab !== 'deleted' && (
            <>
              {!isStaffAdmin && (
                <>
                  <button
                    type="button"
                    onClick={() => setShowCreateOfficeModal(true)}
                    className="btn-tactile flex items-center px-3.5 py-2 space-x-1.5 text-xs font-bold text-indigo-900 bg-indigo-50 border rounded-xl border-indigo-200 hover:bg-indigo-100 shadow-2xs transition-colors"
                    title="Provision a new office location with business entities"
                  >
                    <Building2 size={14} className="text-indigo-700" />
                    <span>+ Create Office</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowCreateEntityModal(true)}
                    className="btn-tactile flex items-center px-3.5 py-2 space-x-1.5 text-xs font-bold text-purple-900 bg-purple-50 border rounded-xl border-purple-200 hover:bg-purple-100 shadow-2xs transition-colors"
                    title="Register a new global company entity"
                  >
                    <Layers size={14} className="text-purple-700" />
                    <span>+ Create Entity</span>
                  </button>
                </>
              )}
              <button
                type="button"
                onClick={() => setShowBulkPanel((prev) => !prev)}
                className="btn-tactile flex items-center px-3.5 py-2 space-x-1.5 text-xs font-semibold text-slate-800 bg-white border rounded-xl border-slate-200 hover:bg-slate-50 shadow-2xs transition-colors"
              >
                <Upload size={14} />
                <span>Bulk Upload</span>
              </button>
              <button
                type="button"
                onClick={openBulkEdit}
                disabled={selectedIds.length === 0}
                className="btn-tactile flex items-center px-3.5 py-2 space-x-1.5 text-xs font-semibold text-slate-800 bg-white border rounded-xl border-slate-200 hover:bg-slate-50 shadow-2xs transition-colors disabled:cursor-not-allowed disabled:opacity-40"
                title="Apply a change to multiple selected users"
              >
                <Edit2 size={14} />
                <span>Bulk Edit{selectedIds.length ? ` (${selectedIds.length})` : ''}</span>
              </button>
              <button
                type="button"
                onClick={handleOpenAddForm}
                className="btn-tactile flex items-center px-3.5 py-2 space-x-1.5 text-xs font-bold text-white transition-colors rounded-xl bg-cobalt-600 hover:bg-cobalt-700 shadow-cobalt"
              >
                <Plus size={15} />
                <span>{isStaffAdmin ? 'Add Staff' : 'Add User'}</span>
              </button>
            </>
          )}
        </div>
      </div>

      {/* Filters Grid */}
      <div className="flex flex-wrap items-center gap-2.5 mb-4 p-3 bg-white border border-slate-200/90 rounded-2xl shadow-2xs">
        {/* Search by Username / Badge ID */}
        <div className="relative min-w-[220px] flex-1">
          <input
            type="text"
            placeholder="Search by Username, Badge ID, or Email..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="w-full px-3 py-2 pl-9 text-xs border border-slate-300 rounded-xl focus:ring-2 focus:ring-cobalt-500 font-medium"
          />
          <Search className="absolute w-4 h-4 text-slate-400 left-3 top-2.5" />
        </div>

        {/* Filter dropdown by Office Location (Super Admin only) */}
        {isSuperAdmin && (
          <div className="relative">
            <select
              value={selectedOfficeFilter}
              onChange={(e) => setSelectedOfficeFilter(e.target.value)}
              className="px-3 py-2 text-xs font-bold text-slate-800 bg-slate-50 border rounded-xl border-slate-300 hover:bg-slate-100 shadow-2xs transition-colors cursor-pointer"
              title="Filter users by office location"
            >
              <option value="all">🏢 All Office Locations</option>
              {offices.map((off) => (
                <option key={off.id} value={String(off.id)}>
                  📍 {off.name} ({off.code})
                </option>
              ))}
            </select>
          </div>
        )}

        {/* Filter dropdown by Role */}
        {!isStaffAdmin && (
          <div className="relative">
            <select
              value={selectedRoleFilter}
              onChange={(e) => setSelectedRoleFilter(e.target.value)}
              className="px-3 py-2 text-xs font-bold text-slate-800 bg-slate-50 border rounded-xl border-slate-300 hover:bg-slate-100 shadow-2xs transition-colors cursor-pointer"
              title="Filter users by role"
            >
              <option value="all">👤 All Roles</option>
              {withRoleLabels(roleOptions)
                .filter(({ value }) => isSuperAdmin || value !== 'super_admin')
                .map((role) => <option key={role.value} value={role.value}>{role.label}</option>)}
            </select>
          </div>
        )}
      </div>

      {/* Bulk Upload Panel */}
      {showBulkPanel && (
        <BulkUploadPanel
          title={isStaffAdmin ? "Bulk Upload Staff" : "Bulk Upload Users"}
          description={isStaffAdmin ? "Import staff from CSV, JSON, or Excel (.xlsx)." : "Import employees, guests or staff from a CSV, JSON or Excel (.xlsx) file — or paste rows. Existing usernames are updated; new ones are created."}
          templateFilename={isStaffAdmin ? "VDart_Cafe_Staff_Template.csv" : "VDart_Cafe_Users_Template.csv"}
          templateContent={isStaffAdmin ? STAFF_TEMPLATE_CSV : USERS_TEMPLATE_CSV}
          placeholder={isStaffAdmin ? STAFF_TEMPLATE_CSV : USERS_TEMPLATE_CSV}
          importFn={adminAPI.bulkImportUsers}
          onImported={(data) => {
            const created = data?.created ?? 0;
            const updated = data?.updated ?? 0;
            toast.success(`Users imported — ${created} created, ${updated} updated.`);
            fetchUsers();
          }}
          onClose={() => setShowBulkPanel(false)}
        />
      )}

      {/* Form */}
      {(showAddForm || editingUser) && (
        <UserForm
          formData={formData}
          setFormData={setFormData}
          handleSubmit={handleSubmit}
          resetForm={resetForm}
          editingUser={editingUser}
          isStaffAdmin={isStaffAdmin}
          isSuperAdmin={isSuperAdmin}
          offices={offices}
          entities={entities}
          workShifts={workShiftOptions}
          onManageOffices={() => setShowCreateOfficeModal(true)}
          pinnedOfficeName={currentUser?.office_name || currentUser?.diner_profile?.office_name || 'Your office'}
        />
      )}

      {showBulkEdit && (
        <Modal
          onClose={() => setShowBulkEdit(false)}
          title="Bulk edit users"
          subtitle={`Applying changes to ${selectedIds.length} selected account${selectedIds.length === 1 ? '' : 's'}.`}
          maxWidth="max-w-lg"
        >
          <form onSubmit={handleBulkEdit} className="space-y-4">
            <div>
              <label className="block mb-1 text-sm font-medium text-slate-700">Field</label>
              <select
                value={bulkField}
                onChange={(event) => {
                  setBulkField(event.target.value);
                  setBulkValue('');
                }}
                className="w-full px-3 py-2 border border-slate-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
              >
                {!isStaffAdmin && <option value="role">Role</option>}
                <option value="work_shift">Work shift</option>
                {isSuperAdmin && <option value="office">Office</option>}
                {!isStaffAdmin && activeTab === 'users' && <option value="entity">Entity</option>}
                <option value="is_active">Account status</option>
              </select>
            </div>

            <div>
              <label className="block mb-1 text-sm font-medium text-slate-700">New value</label>
              {bulkField === 'role' ? (
                <select
                  value={bulkValue}
                  onChange={(event) => setBulkValue(event.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                >
                  <option value="">Choose a role</option>
                  {withRoleLabels(roleOptions)
                    .filter(({ value }) => isSuperAdmin || !['super_admin', 'admin'].includes(value))
                    .map((role) => <option key={role.value} value={role.value}>{role.label}</option>)}
                </select>
              ) : bulkField === 'work_shift' ? (
                <select
                  value={bulkValue}
                  onChange={(event) => setBulkValue(event.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                >
                  <option value="">Choose a shift</option>
                  {workShiftOptions.map((shift) => <option key={shift.value} value={shift.value}>{shift.label}</option>)}
                </select>
              ) : bulkField === 'office' ? (
                <select
                  value={bulkValue}
                  onChange={(event) => setBulkValue(event.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                >
                  <option value="">Choose an office</option>
                  {offices.map((office) => (
                    <option key={office.id} value={office.id}>{office.name} ({office.code})</option>
                  ))}
                </select>
              ) : bulkField === 'entity' ? (
                <select
                  value={bulkValue}
                  onChange={(event) => setBulkValue(event.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                >
                  <option value="">Choose an entity</option>
                  {entities.map((entity) => (
                    <option key={entity.id} value={entity.id}>
                      {entity.office_name ? `${entity.office_name} · ` : ''}{entity.name} {entity.code ? `(${entity.code})` : ''}
                    </option>
                  ))}
                </select>
              ) : (
                <select
                  value={bulkValue}
                  onChange={(event) => setBulkValue(event.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                >
                  <option value="">Choose a status</option>
                  <option value="true">Active</option>
                  <option value="false">Inactive</option>
                </select>
              )}
            </div>

            <div className="rounded-xl bg-amber-50 border border-amber-200 px-3 py-2 text-xs text-amber-900">
              Admin and Super Admin roles can only be assigned or changed by a Super Admin.
            </div>

            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowBulkEdit(false)}
                className="btn-tactile flex items-center px-4 py-2 space-x-2 text-white transition-colors bg-slate-500 rounded-xl hover:bg-slate-600"
              >
                <X size={16} />
                <span>Cancel</span>
              </button>
              <button
                type="submit"
                disabled={bulkSubmitting}
                className="btn-tactile flex items-center px-4 py-2 space-x-2 text-white transition-colors rounded-xl bg-primary hover:bg-cobalt-700 disabled:opacity-60"
              >
                {bulkSubmitting ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
                <span>Apply to {selectedIds.length}</span>
              </button>
            </div>
          </form>
        </Modal>
      )}

      {/* Segmented Category Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4 border-b border-gray-200">
        <div className="flex gap-1 sm:gap-2 overflow-x-auto">
          {!isStaffAdmin ? (
            <>
              {/* Tab 1: Staff Admin */}
              <button
                onClick={() => setActiveTab('staff_admin')}
                className={`relative inline-flex items-center gap-1.5 px-3.5 py-2.5 text-xs font-bold transition-colors ${
                  activeTab === 'staff_admin' ? 'text-indigo-700 font-extrabold' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <ShieldCheck className="w-3.5 h-3.5" />
                <span>Staff Admins</span>
                <span className={`px-1.5 py-0.5 rounded-full text-[10px] font-bold ${
                  activeTab === 'staff_admin' ? 'bg-indigo-100 text-indigo-800' : 'bg-slate-100 text-slate-600'
                }`}>
                  {staffAdminsCount}
                </span>
                {activeTab === 'staff_admin' && (
                  <span className="absolute bottom-0 left-0 w-full h-0.5 bg-indigo-600 transition-all duration-300"></span>
                )}
              </button>

              {/* Tab 2: Staff Crew */}
              <button
                onClick={() => setActiveTab('staff_crew')}
                className={`relative inline-flex items-center gap-1.5 px-3.5 py-2.5 text-xs font-bold transition-colors ${
                  activeTab === 'staff_crew' ? 'text-emerald-700 font-extrabold' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <UtensilsCrossed className="w-3.5 h-3.5" />
                <span>Staff Crew</span>
                <span className={`px-1.5 py-0.5 rounded-full text-[10px] font-bold ${
                  activeTab === 'staff_crew' ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 text-slate-600'
                }`}>
                  {staffCrewCount}
                </span>
                {activeTab === 'staff_crew' && (
                  <span className="absolute bottom-0 left-0 w-full h-0.5 bg-emerald-600 transition-all duration-300"></span>
                )}
              </button>

              {/* Tab 3: Users */}
              <button
                onClick={() => setActiveTab('users')}
                className={`relative inline-flex items-center gap-1.5 px-3.5 py-2.5 text-xs font-bold transition-colors ${
                  activeTab === 'users' ? 'text-cobalt-700 font-extrabold' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <Users className="w-3.5 h-3.5" />
                <span>Users</span>
                <span className={`px-1.5 py-0.5 rounded-full text-[10px] font-bold ${
                  activeTab === 'users' ? 'bg-cobalt-100 text-cobalt-800' : 'bg-slate-100 text-slate-600'
                }`}>
                  {regularUsersCount}
                </span>
                {activeTab === 'users' && (
                  <span className="absolute bottom-0 left-0 w-full h-0.5 bg-cobalt-600 transition-all duration-300"></span>
                )}
              </button>

              {/* Tab 4: All Accounts */}
              <button
                onClick={() => setActiveTab('all')}
                className={`relative inline-flex items-center gap-1.5 px-3.5 py-2.5 text-xs font-bold transition-colors ${
                  activeTab === 'all' ? 'text-primary font-extrabold' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <span>All Accounts</span>
                <span className={`px-1.5 py-0.5 rounded-full text-[10px] font-bold ${
                  activeTab === 'all' ? 'bg-slate-200 text-slate-800' : 'bg-slate-100 text-slate-600'
                }`}>
                  {users.length}
                </span>
                {activeTab === 'all' && (
                  <span className="absolute bottom-0 left-0 w-full h-0.5 bg-primary transition-all duration-300"></span>
                )}
              </button>

              {/* Tab 5: Deleted */}
              <button
                onClick={() => setActiveTab('deleted')}
                className={`relative inline-flex items-center gap-1.5 px-3.5 py-2.5 text-xs font-bold transition-colors ${
                  activeTab === 'deleted' ? 'text-primary font-extrabold' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <History className="w-3.5 h-3.5" />
                <span>Deleted</span>
                {activeTab === 'deleted' && (
                  <span className="absolute bottom-0 left-0 w-full h-0.5 bg-primary transition-all duration-300"></span>
                )}
              </button>
            </>
          ) : (
            /* For staff_admin: Strictly Staff Crew only */
            <button
              onClick={() => setActiveTab('staff_crew')}
              className="relative inline-flex items-center gap-1.5 px-3.5 py-2.5 text-xs font-bold text-emerald-700 font-extrabold"
            >
              <UtensilsCrossed className="w-3.5 h-3.5" />
              <span>Staff Crew</span>
              <span className="px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800">
                {staffCrewCount}
              </span>
              <span className="absolute bottom-0 left-0 w-full h-0.5 bg-emerald-600"></span>
            </button>
          )}

          {/* Password Reset Requests (system admin only) */}
          {canManagePasswordResets && (
            <button
              onClick={() => setActiveTab('requests')}
              className={`relative inline-flex items-center gap-1.5 px-3.5 py-2.5 text-xs font-bold transition-colors ${
                activeTab === 'requests' ? 'text-primary font-extrabold' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <KeyRound className="w-3.5 h-3.5" />
              <span>Reset Requests</span>
              {pendingRequestsCount > 0 ? (
                <span className="px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-cobalt-600 text-white animate-pulse">
                  {pendingRequestsCount} pending
                </span>
              ) : (
                <span className="px-1.5 py-0.5 rounded-full text-[10px] font-semibold bg-slate-100 text-slate-600">
                  {resetRequests.length}
                </span>
              )}
              {activeTab === 'requests' && (
                <span className="absolute bottom-0 left-0 w-full h-0.5 bg-primary transition-all duration-300"></span>
              )}
            </button>
          )}
        </div>

        {canManagePasswordResets && activeTab === 'requests' && (
          <button
            onClick={() => fetchResetRequests()}
            className="inline-flex items-center space-x-1.5 px-3 py-1.5 text-xs font-medium text-slate-600 hover:text-slate-900 bg-slate-100 hover:bg-slate-200 rounded-lg transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loadingRequests ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        )}
      </div>

      {/* Sub-filter pill row for Users tab */}
      {!isStaffAdmin && activeTab === 'users' && (
        <div className="flex items-center gap-2 mb-4 bg-slate-50 border border-slate-200/80 rounded-2xl p-1.5 text-xs w-fit">
          <span className="text-[11px] font-bold text-slate-500 uppercase px-2">Role:</span>
          <button
            onClick={() => setUserSubFilter('all')}
            className={`px-3 py-1 rounded-xl font-bold transition-colors ${
              userSubFilter === 'all'
                ? 'bg-cobalt-600 text-white shadow-2xs'
                : 'text-slate-600 hover:text-slate-900 hover:bg-white'
            }`}
          >
            All Users ({regularUsersCount})
          </button>
          <button
            onClick={() => setUserSubFilter('employee')}
            className={`px-3 py-1 rounded-xl font-bold transition-colors ${
              userSubFilter === 'employee'
                ? 'bg-cobalt-600 text-white shadow-2xs'
                : 'text-slate-600 hover:text-slate-900 hover:bg-white'
            }`}
          >
            Employees ({employeesCount})
          </button>
          <button
            onClick={() => setUserSubFilter('guest')}
            className={`px-3 py-1 rounded-xl font-bold transition-colors ${
              userSubFilter === 'guest'
                ? 'bg-cobalt-600 text-white shadow-2xs'
                : 'text-slate-600 hover:text-slate-900 hover:bg-white'
            }`}
          >
            Guests ({guestsCount})
          </button>
        </div>
      )}

      {/* RENDER TAB: PASSWORD RESET REQUESTS */}
      {canManagePasswordResets && activeTab === 'requests' ? (
        <div className="space-y-4">
          <div className="p-4 bg-cobalt-50/70 border border-cobalt-200/80 rounded-2xl flex items-start space-x-3 text-xs text-cobalt-900">
            <ShieldCheck className="w-5 h-5 text-cobalt-600 flex-shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold text-sm text-cobalt-950 mb-0.5">Password Reset Policy</p>
              <p className="text-cobalt-800">
                When an employee or staff member forgets their password, they submit a request here. When you click <strong>"Approve"</strong>, they receive a single-use permission to set their own new password from the reset page. The password is never shown, stored in plain text, or chosen by an administrator.
              </p>
            </div>
          </div>

          {loadingRequests ? (
            <div className="flex items-center justify-center py-12">
              <div className="w-12 h-12 border-b-2 rounded-full animate-spin border-primary"></div>
            </div>
          ) : resetRequestsError ? (
            <div className="flex flex-col gap-3 rounded-2xl border border-red-200 bg-red-50/70 p-4 text-xs text-red-900 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-start gap-3">
                <AlertCircle className="h-5 w-5 flex-shrink-0 text-red-600" />
                <div>
                  <p className="text-sm font-semibold text-red-950">Password reset requests unavailable</p>
                  <p className="text-red-800">{resetRequestsError}</p>
                </div>
              </div>
              <button
                onClick={() => fetchResetRequests({ silent: true })}
                className="inline-flex items-center gap-1.5 self-start rounded-xl border border-red-300 bg-white px-3 py-1.5 font-semibold text-red-700 transition-colors hover:bg-red-100 sm:self-auto"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                <span>Retry</span>
              </button>
            </div>
          ) : resetRequests.length === 0 ? (
            <EmptyState
              icon={KeyRound}
              art="receipt"
              title="No Password Reset Requests"
              hint="When employees or staff request a password reset, it will appear here for your approval."
            />
          ) : (
            <div className="grid gap-3.5">
              {resetRequests.map((req) => (
                <div
                  key={req.id}
                  className="bg-white border border-slate-200 rounded-2xl p-4 sm:p-5 shadow-sm hover:shadow-md transition-shadow flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4"
                >
                  <div className="space-y-1.5 flex-1">
                    <div className="flex items-center space-x-2.5 flex-wrap gap-y-1">
                      <span className="font-bold text-slate-900 text-sm">
                        {req.user_details?.username}
                      </span>
                      <span className={`px-2 py-0.5 rounded-full text-xs font-semibold capitalize ${getRoleBadgeColor(req.user_details?.role)}`}>
                        {req.user_details?.role}
                      </span>
                      <span className="text-xs font-mono font-medium text-slate-700 bg-slate-100 px-2 py-0.5 rounded">
                        Employee ID: {req.user_details?.user_id || 'N/A'}
                      </span>
                    </div>

                    <div className="text-xs text-slate-600 flex flex-wrap items-center gap-x-4 gap-y-1 pt-0.5">
                      <span className="min-w-0">Email: <strong className="text-slate-800 break-all">{req.user_details?.email || 'N/A'}</strong></span>
                      <span>Requested: {new Date(req.created_at).toLocaleString()}</span>
                      {req.reason && <span className="italic text-slate-500">Reason: "{req.reason}"</span>}
                    </div>

                    {req.admin_notes && (
                      <p className="text-xs text-slate-500 pt-1 border-t border-slate-100">
                        {req.admin_notes}
                      </p>
                    )}
                  </div>

                  {/* Actions / Status */}
                  <div className="flex items-center space-x-2">
                    {req.status === 'pending' ? (
                      <div className="flex items-center space-x-2">
                        <button
                          onClick={() => handleApproveRequest(req.id)}
                          disabled={processingRequestId === req.id}
                          className="inline-flex items-center px-3.5 py-2 rounded-xl text-xs font-semibold text-white bg-emerald-600 hover:bg-emerald-700 active:scale-95 transition-all shadow-sm shadow-emerald-500/20 disabled:opacity-50"
                        >
                          {processingRequestId === req.id ? (
                            <Loader2 className="w-3.5 h-3.5 mr-1.5 animate-spin" />
                          ) : (
                            <Check className="w-3.5 h-3.5 mr-1.5" />
                          )}
                          <span>Approve</span>
                        </button>
                        <button
                          onClick={() => handleRejectRequest(req.id)}
                          disabled={processingRequestId === req.id}
                          className="inline-flex items-center px-3 py-2 rounded-xl text-xs font-semibold text-red-600 hover:bg-red-50 active:scale-95 transition-all border border-red-200 disabled:opacity-50"
                        >
                          <X className="w-3.5 h-3.5 mr-1" />
                          <span>Reject</span>
                        </button>
                      </div>
                    ) : req.status === 'approved' ? (
                      req.reset_completed_at ? (
                        <span className="inline-flex items-center px-3 py-1.5 rounded-xl text-xs font-bold bg-slate-100 text-slate-700 border border-slate-200">
                          <Check className="w-3.5 h-3.5 mr-1" />
                          Password Set
                        </span>
                      ) : req.reset_permission_granted ? (
                        <span className="inline-flex items-center px-3 py-1.5 rounded-xl text-xs font-bold bg-amber-50 text-amber-700 border border-amber-200">
                          <Clock className="w-3.5 h-3.5 mr-1" />
                          Approved — Awaiting New Password
                        </span>
                      ) : (
                        <span className="inline-flex items-center px-3 py-1.5 rounded-xl text-xs font-bold bg-emerald-50 text-emerald-700 border border-emerald-200">
                          <Check className="w-3.5 h-3.5 mr-1" />
                          Approved
                        </span>
                      )
                    ) : (
                      <span className="inline-flex items-center px-3 py-1.5 rounded-xl text-xs font-bold bg-red-50 text-red-700 border border-red-200">
                        <AlertCircle className="w-3.5 h-3.5 mr-1" />
                        Rejected
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : activeTab === 'deleted' ? (
        /* RENDER TAB: DELETED USERS */
        <div className="space-y-4">
          <div className="flex items-start space-x-3 rounded-2xl border border-amber-200/80 bg-amber-50/70 p-4 text-xs text-amber-900">
            <AlertCircle className="mt-0.5 h-5 w-5 flex-shrink-0 text-amber-600" />
            <div>
              <p className="mb-0.5 text-sm font-semibold text-amber-950">Recoverable Accounts</p>
              <p className="text-amber-800">
                Deleted accounts are hidden from the user list but their orders, tokens and transactions are preserved. Restoring an account re-activates it and makes it visible again.
              </p>
            </div>
          </div>

          {loadingDeleted ? (
            <div className="grid gap-3">
              {[1, 2, 3].map((n) => (
                <div key={n} className="flex items-center justify-between rounded-2xl border border-slate-200/80 bg-white p-4 shadow-2xs">
                  <div className="flex items-center gap-3">
                    <div className="skeleton-shimmer h-9 w-9 rounded-full shrink-0" />
                    <div className="space-y-1.5">
                      <div className="skeleton-shimmer h-3.5 w-32 rounded-full" />
                      <div className="skeleton-shimmer h-2.5 w-24 rounded-full" />
                    </div>
                  </div>
                  <div className="skeleton-shimmer h-8 w-24 rounded-xl" />
                </div>
              ))}
            </div>
          ) : deletedUsers.length === 0 ? (
            <EmptyState
              icon={History}
              art="tray"
              title="No Deleted Users"
              hint="Accounts you delete will appear here, so you can restore them if needed."
            />
          ) : (
            <div className="grid gap-4">
              {deletedUsers.map((user) => (
                <div
                  key={user.id}
                  className="flex flex-col gap-3 rounded-lg border border-slate-200 bg-white p-3 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="flex flex-wrap items-center gap-2.5">
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-slate-100">
                      <UserCheck className="h-4 w-4 text-slate-400" />
                    </div>
                    <div>
                      <p className="text-sm font-semibold text-slate-500 line-through">
                        {user.username}
                      </p>
                    </div>
                    <span className="text-xs font-mono font-medium text-slate-600 bg-slate-100 px-2 py-0.5 rounded border border-slate-200">
                      ID: {user.user_id || 'N/A'}
                    </span>
                    <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${getRoleBadgeColor(user.role)}`}>
                      {user.role.charAt(0).toUpperCase() + user.role.slice(1)}
                    </span>
                    <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium bg-amber-50 text-amber-800 border border-amber-200 capitalize">
                      Shift: {user.work_shift || 'day'}
                    </span>
                    <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium bg-slate-100 text-slate-600 border border-slate-200">
                      📍 {user.office_name || 'No office'}
                    </span>
                    {isDinerRole(user.role) && (
                      <span className={`inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium border ${
                        user.entity_name
                          ? 'bg-blue-50 text-blue-700 border-blue-200'
                          : 'bg-slate-100 text-slate-500 border-slate-200'
                      }`}>
                        🏢 {user.entity_name ? (user.entity_code ? `${user.entity_name} (${user.entity_code})` : user.entity_name) : 'Unassigned'}
                      </span>
                    )}
                    <span className="text-xs text-slate-400 truncate max-w-[160px]">
                      {user.email || 'No email'}
                    </span>
                    <span className="inline-flex items-center space-x-1 rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-medium text-slate-600">
                      <Clock className="h-3 w-3" />
                      <span>
                        {user.deleted_at ? `Deleted ${new Date(user.deleted_at).toLocaleDateString()}` : 'Deleted'}
                      </span>
                    </span>
                  </div>

                  <div className="flex items-center justify-end">
                    <button
                      onClick={() => handleRestore(user.id)}
                      disabled={restoringId === user.id}
                      className="inline-flex items-center space-x-1.5 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs font-semibold text-emerald-700 transition-colors hover:bg-emerald-100 active:scale-95 disabled:opacity-50"
                      title="Restore user"
                    >
                      {restoringId === user.id ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <RotateCcw className="h-3.5 w-3.5" />
                      )}
                      <span>Restore</span>
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : (
        /* User List */
        loading ? (
          <div className="grid gap-3">
            {[1, 2, 3, 4, 5].map((n) => (
              <div key={n} className="flex items-center justify-between p-4 bg-white border border-slate-200/80 rounded-2xl shadow-2xs">
                <div className="flex items-center gap-3">
                  <div className="skeleton-shimmer h-9 w-9 rounded-full shrink-0" />
                  <div className="space-y-1.5">
                    <div className="skeleton-shimmer h-3.5 w-32 rounded-full" />
                    <div className="skeleton-shimmer h-2.5 w-24 rounded-full" />
                  </div>
                </div>
                <div className="skeleton-shimmer h-8 w-24 rounded-xl" />
              </div>
            ))}
          </div>
        ) : (
          <div className="space-y-3">
            {displayedUsers.length > 0 && (
              <div className="flex items-center justify-between px-1 text-xs font-semibold text-slate-600">
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={displayedUsers.every((user) => selectedIds.includes(user.id))}
                    onChange={toggleSelectAll}
                    className="h-4 w-4 rounded border-slate-300 text-cobalt-600 focus:ring-cobalt-500"
                  />
                  <span>Select all {displayedUsers.length} visible</span>
                </label>
                {selectedIds.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setSelectedIds([])}
                    className="text-[11px] font-bold text-cobalt-700 hover:underline"
                  >
                    Clear selection ({selectedIds.length})
                  </button>
                )}
              </div>
            )}

            {displayedUsers.length > 0 ? (
              <div className="overflow-x-auto bg-white border border-slate-200/80 rounded-2xl shadow-xs">
                <table className="w-full text-left border-collapse min-w-[760px]">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50/75 text-[11px] font-bold uppercase tracking-wider text-slate-500">
                      <th className="py-3 px-4 w-10">
                        <input
                          type="checkbox"
                          checked={displayedUsers.length > 0 && displayedUsers.every((u) => selectedIds.includes(u.id))}
                          onChange={toggleSelectAll}
                          className="h-4 w-4 rounded border-slate-300 text-cobalt-600 focus:ring-cobalt-500"
                          aria-label="Select all visible users"
                        />
                      </th>
                      <th className="py-3 px-4">User</th>
                      <th className="py-3 px-4">Office</th>
                      {showDinerColumns && <th className="py-3 px-4">Entity</th>}
                      <th className="py-3 px-4">Shift</th>
                      {showDinerColumns && <th className="py-3 px-4">Wallet Balance</th>}
                      <th className="py-3 px-4 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 text-sm">
                    {displayedUsers.map((user) => {
                      const isSelected = selectedIds.includes(user.id);
                      const balance = user.tokens ?? user.monthly_tokens ?? 0;
                      return (
                        <tr
                          key={user.id}
                          className={`transition-colors hover:bg-slate-50/80 ${isSelected ? 'bg-cobalt-50/40' : ''}`}
                        >
                          <td className="py-3.5 px-4">
                            <input
                              type="checkbox"
                              checked={isSelected}
                              onChange={() => toggleSelected(user.id)}
                              className="h-4 w-4 rounded border-slate-300 text-cobalt-600 focus:ring-cobalt-500"
                              aria-label={`Select ${user.username}`}
                            />
                          </td>
                          <td className="py-3.5 px-4">
                            <div className="flex items-center gap-3">
                              <div className="flex items-center justify-center w-8 h-8 rounded-full bg-slate-100 text-slate-600 shrink-0">
                                <UserCheck className="w-4 h-4" />
                              </div>
                              <div className="min-w-0">
                                <div className="flex items-center gap-2">
                                  <span className="font-bold text-slate-900 truncate">{user.username}</span>
                                  <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold tracking-wide ${getRoleBadgeColor(user.role)}`}>
                                    {user.role ? (user.role.charAt(0).toUpperCase() + user.role.slice(1)) : 'User'}
                                  </span>
                                </div>
                                <div className="flex items-center gap-2 mt-0.5 text-xs text-slate-500">
                                  <span className="font-mono bg-slate-100 px-1.5 py-0.5 rounded text-[11px] text-slate-700 border border-slate-200" title={`Employee ID: ${user.user_id || 'N/A'}`}>
                                    ID: {user.user_id || 'N/A'}
                                  </span>
                                  {user.email && (
                                    <span className="truncate max-w-[160px] text-slate-400" title={user.email}>
                                      {user.email}
                                    </span>
                                  )}
                                </div>
                              </div>
                            </div>
                          </td>
                          <td className="py-3.5 px-4">
                            <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold bg-slate-100 text-slate-700 border border-slate-200">
                              <Building2 className="w-3 h-3 text-slate-500" />
                              <span>{user.office_name || 'No office'}</span>
                            </span>
                          </td>
                          {showDinerColumns && (
                            <td className="py-3.5 px-4">
                              <span className={`text-xs font-medium ${user.entity_name ? 'text-slate-800' : 'text-slate-400 italic'}`}>
                                {user.entity_name ? (user.entity_code ? `${user.entity_name} (${user.entity_code})` : user.entity_name) : 'Unassigned'}
                              </span>
                            </td>
                          )}
                          <td className="py-3.5 px-4">
                            <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold capitalize border ${
                              user.work_shift === 'night'
                                ? 'bg-purple-50 text-purple-700 border-purple-200'
                                : user.work_shift === 'mid'
                                ? 'bg-blue-50 text-blue-700 border-blue-200'
                                : 'bg-amber-50 text-amber-700 border-amber-200'
                            }`}>
                              {user.work_shift || 'day'}
                            </span>
                          </td>
                          {showDinerColumns && (
                            <td className="py-3.5 px-4">
                              {isDinerRole(user.role) ? (
                                <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold bg-emerald-50 text-emerald-800 border border-emerald-200">
                                  <CreditCard className="w-3.5 h-3.5 text-emerald-600" />
                                  <span>{balance} tk</span>
                                </span>
                              ) : (
                                <span className="text-xs font-semibold text-slate-400 pl-2">—</span>
                              )}
                            </td>
                          )}
                          <td className="py-3.5 px-4 text-right">
                            <div className="flex items-center justify-end gap-1.5">
                              {/* Top-Up Action (Only for dining consumer roles) */}
                              {['employee', 'intern', 'guest'].includes(user.role?.toLowerCase()) && (
                                <button
                                  type="button"
                                  onClick={() => setTopUpModalUser(user)}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-bold bg-emerald-600 text-white hover:bg-emerald-700 transition-colors shadow-2xs cursor-pointer"
                                  title={`Top-up tokens for ${user.username}`}
                                >
                                  <Coins className="w-3.5 h-3.5" />
                                  <span>Top-Up</span>
                                </button>
                              )}

                              {/* Default Password Toggle */}
                              <button
                                type="button"
                                onClick={() => handleToggleDefaultPassword(user)}
                                disabled={togglingDefaultId === user.id}
                                className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] font-bold transition-all border ${
                                  user.use_default_password
                                    ? 'bg-emerald-50 text-emerald-700 border-emerald-300 hover:bg-emerald-100'
                                    : 'bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100'
                                }`}
                                title={
                                  user.use_default_password
                                    ? `Default Password is ON (Employee ID: ${user.user_id || user.username}). Click to turn off.`
                                    : `Default Password is OFF. Click to turn on default Employee ID password.`
                                }
                              >
                                {togglingDefaultId === user.id ? (
                                  <Loader2 className="w-3 h-3 animate-spin" />
                                ) : (
                                  <span className={`w-1.5 h-1.5 rounded-full ${user.use_default_password ? 'bg-emerald-500' : 'bg-slate-400'}`} />
                                )}
                                <span>Pwd: {user.use_default_password ? 'ON' : 'OFF'}</span>
                              </button>

                              {/* Password Reset */}
                              <button
                                type="button"
                                onClick={() => setResetModalUser(user)}
                                className="p-1.5 text-cobalt-600 transition-colors hover:text-cobalt-800 hover:bg-cobalt-50 rounded-lg cursor-pointer"
                                title="Reset user password to default Employee ID"
                              >
                                <KeyRound size={15} />
                              </button>

                              {/* Edit */}
                              <button
                                type="button"
                                onClick={() => handleEdit(user)}
                                className="p-1.5 text-cobalt-600 transition-colors hover:text-cobalt-800 hover:bg-cobalt-50 rounded-lg cursor-pointer"
                                title="Edit user"
                              >
                                <Edit2 size={15} />
                              </button>

                              {/* Delete */}
                              <button
                                type="button"
                                onClick={() => handleDelete(user.id)}
                                className="p-1.5 text-red-500 transition-colors hover:text-red-700 hover:bg-red-50 rounded-lg cursor-pointer"
                                title="Delete user"
                              >
                                <Trash2 size={15} />
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState
                art={searchTerm || activeTab !== 'all' ? 'receipt' : 'tray'}
                title="No users found"
                hint={
                  searchTerm
                    ? `Nothing matched "${searchTerm}". Try a different name, email or username.`
                    : 'No users in this view yet. Add a user or run a bulk upload to get started.'
                }
              />
            )}
          </div>
        )
      )}

      {/* Admin Reset Password Modal */}
      {resetModalUser && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-sm">
          <div className="relative w-full max-w-md p-6 bg-white border border-slate-100 shadow-2xl rounded-2xl animate-modalIn">
            <div className="flex items-center justify-between pb-3 mb-4 border-b border-slate-100">
              <div className="flex items-center space-x-2.5">
                <div className="p-2 text-cobalt-600 bg-cobalt-50 rounded-xl">
                  <KeyRound className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="font-bold text-slate-900">Reset User Password</h3>
                  <p className="text-xs text-slate-500">Admin Password Management</p>
                </div>
              </div>
              <button
                onClick={() => setResetModalUser(null)}
                className="p-1 text-slate-400 hover:text-slate-600 hover:bg-slate-100 rounded-lg"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-3 mb-4 text-xs rounded-xl bg-slate-50 border border-slate-200/60 space-y-1 text-slate-600">
              <div><span className="font-semibold text-slate-700">Username:</span> {resetModalUser.username}</div>
              <div><span className="font-semibold text-slate-700">Role:</span> <span className="capitalize">{resetModalUser.role}</span> • Employee ID: {resetModalUser.user_id || 'N/A'}</div>
            </div>

            <div className="p-3 mb-4 text-xs rounded-xl bg-cobalt-50/80 border border-cobalt-200/80 text-cobalt-900 space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-bold text-cobalt-950">Default Password Mode:</span>
                <span className="px-2 py-0.5 rounded-full text-[11px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-200">
                  Turns ON
                </span>
              </div>
              <p>
                Resetting password for <strong>{resetModalUser.username}</strong> will reset their password to their <strong>Employee ID</strong> (<code>{resetModalUser.user_id || resetModalUser.username}</code>) and turn <strong>ON</strong> default password mode.
              </p>
              <p className="text-[11px] text-cobalt-700">
                The user will sign in with their Employee ID and be prompted to set their new custom password.
              </p>
            </div>

            <form onSubmit={handleAdminResetPassword} className="space-y-4">
              <div className="flex justify-end space-x-2 pt-2">
                <button
                  type="button"
                  onClick={() => setResetModalUser(null)}
                  className="px-4 py-2 text-sm font-medium text-slate-600 hover:bg-slate-100 rounded-xl transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={resettingPassword}
                  className="inline-flex items-center px-4 py-2 text-sm font-medium text-white bg-cobalt-600 hover:bg-cobalt-700 rounded-xl disabled:opacity-50 transition-colors shadow-sm shadow-cobalt-500/20"
                >
                  {resettingPassword ? (
                    <>
                      <Loader2 className="w-4 h-4 mr-1.5 animate-spin" />
                      Authorising...
                    </>
                  ) : (
                    'Authorise Password Reset'
                  )}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Office Creation Modal */}
      <CreateOfficeModal
        isOpen={showCreateOfficeModal}
        onClose={() => setShowCreateOfficeModal(false)}
        onOfficeCreated={() => {
          fetchOfficesAndEntities();
          fetchUsers();
        }}
      />

      {/* Entity Creation Modal */}
      <CreateEntityModal
        isOpen={showCreateEntityModal}
        onClose={() => setShowCreateEntityModal(false)}
        onEntityCreated={() => {
          fetchOfficesAndEntities();
          fetchUsers();
        }}
      />

      {/* User Top-Up Modal */}
      <TopUpModal
        isOpen={Boolean(topUpModalUser)}
        user={topUpModalUser}
        onClose={() => setTopUpModalUser(null)}
        onSuccess={(data, userId, newBalance) => {
          setUsers((prev) =>
            prev.map((u) =>
              u.id === userId ? { ...u, tokens: newBalance, monthly_tokens: newBalance } : u
            )
          );
          fetchUsers();
        }}
      />
    </div>
    </div>
  );
};

const AdminUsers = () => {
  const { user } = useAuth();
  if (['admin', 'super_admin'].includes(user?.role)) {
    return <UsersManagement />;
  }
  return <LegacyAdminUsers />;
};

export default AdminUsers;
