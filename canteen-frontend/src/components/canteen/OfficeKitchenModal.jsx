import { useState, useEffect, useCallback } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { 
  Building2, 
  Plus, 
  Edit2, 
  CheckCircle2, 
  Loader2, 
  X, 
  Save, 
  RefreshCw 
} from 'lucide-react';
import { adminAPI } from '../../utils/api';
import { useAuth } from '../../context/AuthContext';
import Modal from '../Modal';
import { toast } from 'react-toastify';

export default function OfficeManagementModal({ isOpen, onClose, onOfficeUpdated }) {
  const { user } = useAuth();
  const isSuperAdmin = Boolean(user && (user.role === 'super_admin' || user.is_superuser));
  const ownOfficeId = user?.office_id ?? user?.office ?? null;
  const ownOfficeName = user?.office_name || user?.diner_profile?.office_name || 'Assigned office';
  const [offices, setOffices] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showAddForm, setShowAddForm] = useState(false);
  const [editingOffice, setEditingOffice] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  const [formData, setFormData] = useState({
    name: '',
    code: '',
  });

  const loadOffices = useCallback(async (signal) => {
    if (!isSuperAdmin) {
      setOffices([]);
      setLoading(false);
      return;
    }
    try {
      setLoading(true);
      const res = await adminAPI.getOffices({}, { signal });
      const list = Array.isArray(res.data?.results) ? res.data.results : (Array.isArray(res.data) ? res.data : []);
      if (!signal?.aborted) setOffices(list);
    } catch (err) {
      if (signal?.aborted || err.code === 'ERR_CANCELED') return;
      if (err?.response?.status === 403) {
        toast.error('You do not have permission to manage office locations.');
        return;
      }
      toast.error('Could not load offices list.');
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [isSuperAdmin, ownOfficeId]);

  useEffect(() => {
    if (isOpen) {
      const controller = new AbortController();
      loadOffices(controller.signal);
      setShowAddForm(false);
      setEditingOffice(null);
      return () => controller.abort();
    }
    return undefined;
  }, [isOpen, loadOffices]);

  const resetForm = () => {
    setFormData({ name: '', code: '' });
    setShowAddForm(false);
    setEditingOffice(null);
  };

  const handleStartEdit = (office) => {
    setEditingOffice(office);
    setFormData({
      name: office.name,
      code: office.code,
    });
    setShowAddForm(true);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!formData.name.trim() || !formData.code.trim()) {
      toast.error('Office name and code are required.');
      return;
    }

    setSubmitting(true);
    try {
      if (editingOffice) {
        await adminAPI.updateOffice(editingOffice.id, {
          name: formData.name.trim(),
          code: formData.code.trim().toUpperCase(),
        });
        toast.success(`Office "${formData.name}" updated successfully.`);
      } else {
        await adminAPI.createOffice({
          name: formData.name.trim(),
          code: formData.code.trim().toUpperCase(),
        });
        toast.success(`Office "${formData.name}" created!`);
      }
      resetForm();
      loadOffices();
      if (onOfficeUpdated) onOfficeUpdated();
    } catch (err) {
      if (err?.response?.status === 403) {
        toast.error('You do not have permission to manage office locations.');
        loadOffices();
        return;
      }
      const msg = err.response?.data?.name?.[0] || err.response?.data?.code?.[0] || err.response?.data?.error || 'Failed to save office.';
      toast.error(msg);
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleActive = async (office) => {
    const action = office.is_active ? 'deactivate' : 'activate';
    if (!window.confirm(`Are you sure you want to ${action} ${office.name}?`)) return;

    try {
      await adminAPI.updateOffice(office.id, { is_active: !office.is_active });
      toast.success(`${office.name} ${action}d.`);
      loadOffices();
      if (onOfficeUpdated) onOfficeUpdated();
    } catch (err) {
      if (err?.response?.status === 403) {
        toast.error('You do not have permission to manage office locations.');
      } else {
        toast.error(`Could not ${action} office.`);
      }
      loadOffices();
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Office Locations"
      subtitle="Manage office branches."
      maxWidth="max-w-3xl"
    >
      <div className="space-y-4">
        {/* Header Action Bar */}
        <div className="flex flex-wrap items-center justify-between gap-2.5 pb-2 border-b border-slate-100">
          <div className="flex items-center gap-2">
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-cobalt-50 text-cobalt-700">
              <Building2 className="h-4 w-4" />
            </span>
            <p className="text-xs font-bold text-ink">Total Locations: {offices.length}</p>
          </div>

          <div className="flex items-center gap-2">
            {!isSuperAdmin && (
              <span className="inline-flex items-center gap-1.5 rounded-xl border border-cobalt-200 bg-cobalt-50 px-2.5 py-1.5 text-xs font-bold text-cobalt-800">
                <Building2 className="h-3.5 w-3.5 text-cobalt-700" />
                {ownOfficeName}
              </span>
            )}
            <button
              type="button"
              onClick={loadOffices}
              disabled={loading}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 bg-white text-xs font-semibold text-ink-mute hover:text-ink hover:bg-slate-50 transition-colors"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              <span>Refresh</span>
            </button>
            {isSuperAdmin && (
              <button
                type="button"
                onClick={() => {
                  if (showAddForm) resetForm();
                  else setShowAddForm(true);
                }}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-cobalt-600 hover:bg-cobalt-700 text-white text-xs font-bold shadow-sm transition-colors"
              >
                {showAddForm ? <X className="h-3.5 w-3.5" /> : <Plus className="h-3.5 w-3.5" />}
                <span>{showAddForm ? 'Cancel' : 'Add Office'}</span>
              </button>
            )}
          </div>
        </div>

        {/* Create / Edit Office Form */}
        <AnimatePresence>
          {isSuperAdmin && showAddForm && (
            <motion.form
              initial={{ opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: 'auto' }}
              exit={{ opacity: 0, height: 0 }}
              onSubmit={handleSubmit}
              className="rounded-2xl border border-cobalt-200/80 bg-cobalt-50/50 p-4 space-y-3.5 overflow-hidden"
            >
              <div className="flex items-center justify-between">
                <h4 className="text-xs font-bold text-cobalt-950 flex items-center gap-1.5">
                  <Building2 className="h-3.5 w-3.5 text-cobalt-700" />
                  {editingOffice ? `Edit Office: ${editingOffice.name}` : 'Create New Office Location'}
                </h4>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-bold text-slate-700 mb-1">
                    Office Name <span className="text-rose-500">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Trichy Campus"
                    value={formData.name}
                    onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                    className="w-full px-3 py-1.5 text-xs bg-white border border-slate-300 rounded-lg focus:ring-2 focus:ring-cobalt-500 focus:outline-none"
                  />
                </div>

                <div>
                  <label className="block text-[11px] font-bold text-slate-700 mb-1">
                    Location Code <span className="text-rose-500">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    maxLength={10}
                    placeholder="e.g. OFF-01"
                    value={formData.code}
                    onChange={(e) => setFormData({ ...formData, code: e.target.value.toUpperCase() })}
                    className="w-full px-3 py-1.5 text-xs font-mono font-bold uppercase bg-white border border-slate-300 rounded-lg focus:ring-2 focus:ring-cobalt-500 focus:outline-none"
                  />
                </div>
              </div>

              <div className="flex items-center justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={resetForm}
                  className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-xs font-semibold text-slate-700 hover:bg-slate-50 transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-cobalt-600 hover:bg-cobalt-700 text-white text-xs font-bold shadow-sm transition-colors disabled:opacity-50"
                >
                  {submitting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
                  <span>{editingOffice ? 'Save Changes' : 'Create Office'}</span>
                </button>
              </div>
            </motion.form>
          )}
        </AnimatePresence>

        {/* Office Cards Grid */}
        {loading ? (
          <div className="py-12 flex flex-col items-center justify-center gap-2">
            <Loader2 className="h-6 w-6 animate-spin text-cobalt-600" />
            <p className="text-xs text-ink-mute">Loading office locations…</p>
          </div>
        ) : offices.length === 0 ? (
          <div className="py-10 text-center rounded-2xl border border-dashed border-slate-300 bg-slate-50 p-6">
            <Building2 className="h-8 w-8 mx-auto text-slate-400 mb-2" />
            <p className="text-sm font-bold text-slate-700">No Offices Configured</p>
            <p className="text-xs text-slate-500 mt-1">Click "Add Office" above to create your first office location.</p>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 max-h-[460px] overflow-y-auto pr-1">
            {offices.map((office) => (
              <div
                key={office.id}
                className={`rounded-2xl border p-4 space-y-3 transition-shadow hover:shadow-sm ${
                  office.is_active ? 'bg-white border-slate-200' : 'bg-slate-50/70 border-slate-200/60 opacity-75'
                }`}
              >
                {/* Office Header */}
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-start gap-2.5">
                    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-cobalt-600 text-white font-bold text-xs shadow-sm">
                      {office.code}
                    </span>
                    <h4 className="text-sm font-bold text-ink leading-tight flex items-center gap-1.5">
                      {office.name}
                      {!office.is_active && (
                        <span className="text-[10px] font-bold text-rose-700 bg-rose-50 px-1.5 py-0.5 rounded">
                          Inactive
                        </span>
                      )}
                    </h4>
                  </div>

                  {isSuperAdmin && (
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => handleStartEdit(office)}
                        className="p-1.5 text-slate-500 hover:text-cobalt-600 hover:bg-slate-100 rounded-lg transition-colors"
                        title="Edit office"
                      >
                        <Edit2 className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleToggleActive(office)}
                        className={`p-1.5 rounded-lg transition-colors ${
                          office.is_active 
                            ? 'text-slate-400 hover:text-rose-600 hover:bg-rose-50' 
                            : 'text-emerald-600 hover:bg-emerald-50'
                        }`}
                        title={office.is_active ? 'Deactivate location' : 'Activate location'}
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  )}
                </div>

              </div>
            ))}
          </div>
        )}
      </div>
    </Modal>
  );
}
