import { useState, useEffect, useCallback, useMemo } from 'react';
import { Building2, Plus, Edit2, Trash2, Search, Check, X, Loader2, Save, Power, ArrowRight, ShieldCheck } from 'lucide-react';
import { adminAPI } from '../../utils/api';
import Modal from '../../components/Modal';
import SectionHeading from '../../components/canteen/SectionHeading';
import EmptyState from '../../components/canteen/EmptyState';
import { toast } from 'react-toastify';
import { useAuth } from '../../context/AuthContext';

export default function Entities() {
  const { user } = useAuth();
  const isSuperAdmin = user?.role === 'super_admin' || user?.is_superuser;
  const [entities, setEntities] = useState([]);
  const [offices, setOffices] = useState([]);
  const [loading, setLoading] = useState(true);
  const [searchTerm, setSearchTerm] = useState('');
  const [officeFilter, setOfficeFilter] = useState('all');

  // Modal / Form state
  const [showModal, setShowModal] = useState(false);
  const [editingEntity, setEditingEntity] = useState(null);
  const [formData, setFormData] = useState({
    name: '',
    code: '',
  });
  const [submitting, setSubmitting] = useState(false);
  const [togglingId, setTogglingId] = useState(null);

  const fetchData = useCallback(async (signal) => {
    try {
      setLoading(true);
      const requests = [adminAPI.getEntities({ active: true }, { signal })];
      if (isSuperAdmin) requests.push(adminAPI.getOffices({ active: true }, { signal }));
      const [entRes, offRes] = await Promise.all(requests);

      const entList = Array.isArray(entRes.data?.results) ? entRes.data.results : (Array.isArray(entRes.data) ? entRes.data : []);
      const offList = offRes
        ? (Array.isArray(offRes.data?.results) ? offRes.data.results : (Array.isArray(offRes.data) ? offRes.data : []))
        : [];

      setEntities(entList);
      setOffices(offList);
    } catch (err) {
      if (signal?.aborted || err.code === 'ERR_CANCELED') return;
      console.error('Failed to load entity registry data:', err);
      toast.error('Could not load company entities.');
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [isSuperAdmin]);

  useEffect(() => {
    const controller = new AbortController();
    fetchData(controller.signal);
    return () => controller.abort();
  }, [fetchData]);

  const handleOpenAdd = () => {
    setEditingEntity(null);
    setFormData({ name: '', code: '' });
    setShowModal(true);
  };

  const handleOpenEdit = (entity) => {
    setEditingEntity(entity);
    setFormData({
      name: entity.name,
      code: entity.code || '',
    });
    setShowModal(true);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!formData.name.trim()) {
      toast.error('Entity name is required.');
      return;
    }

    try {
      setSubmitting(true);
      const payload = {
        name: formData.name.trim(),
        code: formData.code.trim().toUpperCase(),
      };

      if (editingEntity) {
        await adminAPI.updateEntity(editingEntity.id, payload);
        toast.success(`Entity "${payload.name}" updated successfully.`);
      } else {
        await adminAPI.createEntity(payload);
        toast.success(`Entity "${payload.name}" created successfully.`);
      }

      setShowModal(false);
      fetchData();
    } catch (err) {
      console.error('Error saving entity:', err);
      const errMsg = err.response?.data?.name?.[0] || err.response?.data?.code?.[0] || err.response?.data?.error || 'Failed to save entity.';
      toast.error(errMsg);
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleStatus = async (entity) => {
    try {
      setTogglingId(entity.id);
      const nextStatus = !entity.is_active;
      await adminAPI.updateEntity(entity.id, { is_active: nextStatus });
      setEntities((prev) =>
        prev.map((e) => (e.id === entity.id ? { ...e, is_active: nextStatus } : e))
      );
      toast.success(`Entity "${entity.name}" is now ${nextStatus ? 'active' : 'inactive'}.`);
    } catch (err) {
      console.error('Failed to toggle entity status:', err);
      toast.error('Could not update entity status.');
    } finally {
      setTogglingId(null);
    }
  };

  const handleDelete = async (entity) => {
    if (!window.confirm(`Are you sure you want to delete entity "${entity.name}"? Users assigned to this entity will remain intact.`)) {
      return;
    }

    try {
      await adminAPI.deleteEntity(entity.id);
      toast.success(`Entity "${entity.name}" removed.`);
      setEntities((prev) => prev.filter((e) => e.id !== entity.id));
    } catch (err) {
      console.error('Failed to delete entity:', err);
      toast.error(err.response?.data?.error || 'Could not delete entity.');
    }
  };

  const filteredEntities = useMemo(() => {
    return entities.filter((ent) => {
      const matchesSearch =
        ent.name.toLowerCase().includes(searchTerm.toLowerCase()) ||
        (ent.code && ent.code.toLowerCase().includes(searchTerm.toLowerCase()));

      const matchesOffice =
        officeFilter === 'all' ||
        String(ent.office) === officeFilter;

      return matchesSearch && matchesOffice;
    });
  }, [entities, searchTerm, officeFilter]);

  return (
    <div className="space-y-6 pb-20">
      <SectionHeading
        kicker="Global Hierarchy"
        title="Company Entities Registry"
        hint="Manage corporate business entities and their campus office location associations."
        right={
          <button
            type="button"
            onClick={handleOpenAdd}
            className="flex items-center gap-1.5 px-3.5 py-2 text-xs font-bold text-white bg-cobalt-600 hover:bg-cobalt-700 rounded-xl shadow-cobalt transition-colors"
          >
            <Plus size={15} />
            <span>New Company Entity</span>
          </button>
        }
      />

      {/* Filter and Search Bar */}
      <div className="flex flex-col sm:flex-row gap-2.5 items-stretch sm:items-center justify-between">
        <div className="relative min-w-[240px] flex-1">
          <input
            type="text"
            placeholder="Search entities by name or code..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="w-full px-3 py-2 pl-9 text-xs border border-slate-300 rounded-xl focus:ring-2 focus:ring-cobalt-500 focus:border-transparent font-medium"
          />
          <Search className="absolute w-4 h-4 text-slate-400 left-3 top-2.5" />
        </div>

        <div className="flex items-center gap-2">
          <select
            value={officeFilter}
            onChange={(e) => setOfficeFilter(e.target.value)}
            className="px-3 py-2 text-xs font-bold text-slate-800 bg-white border rounded-xl border-slate-200 hover:bg-slate-50 transition-colors cursor-pointer"
          >
            <option value="all">🏢 All Campus Locations</option>
            {offices.map((off) => (
              <option key={off.id} value={String(off.id)}>
                📍 {off.name} ({off.code})
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Table */}
      {loading ? (
        <div className="bg-white rounded-2xl border border-slate-200/80 p-8 text-center text-slate-400">
          <Loader2 className="w-6 h-6 animate-spin mx-auto mb-2 text-cobalt-600" />
          <p className="text-xs font-medium">Loading corporate entities...</p>
        </div>
      ) : filteredEntities.length === 0 ? (
        <EmptyState
          art="tray"
          title="No company entities found"
          hint={
            searchTerm || officeFilter !== 'all'
              ? 'No entities match your active filters. Try adjusting search or campus filter.'
              : 'No company entities registered yet. Click "New Company Entity" to add your first business unit.'
          }
        />
      ) : (
        <div className="overflow-x-auto rounded-2xl border border-slate-200/90 bg-white shadow-2xs">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50/70 text-slate-500 font-bold uppercase tracking-wider text-[11px]">
                <th className="py-3.5 px-4">Entity Name</th>
                <th className="py-3.5 px-4">Billing Code</th>
                <th className="py-3.5 px-4">Linked Office Location</th>
                <th className="py-3.5 px-4">Assigned Diners</th>
                <th className="py-3.5 px-4 text-center">Status</th>
                <th className="py-3.5 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filteredEntities.map((entity) => {
                const officeObj = offices.find((o) => o.id === entity.office);
                const officeName = entity.office_name || officeObj?.name;
                const officeCode = entity.office_code || officeObj?.code;

                return (
                  <tr key={entity.id} className="hover:bg-slate-50/60 transition-colors">
                    <td className="py-3.5 px-4">
                      <div className="flex items-center gap-2.5">
                        <div className="w-8 h-8 rounded-lg bg-cobalt-50 text-cobalt-700 flex items-center justify-center shrink-0 font-bold">
                          <Building2 size={16} />
                        </div>
                        <div>
                          <p className="font-bold text-slate-900">{entity.name}</p>
                          <p className="text-[10px] text-slate-400">ID: {entity.id}</p>
                        </div>
                      </div>
                    </td>

                    <td className="py-3.5 px-4 font-mono font-bold text-slate-700">
                      {entity.code ? (
                        <span className="px-2 py-0.5 rounded bg-slate-100 border border-slate-200">
                          {entity.code}
                        </span>
                      ) : (
                        <span className="text-slate-400 font-normal italic">—</span>
                      )}
                    </td>

                    <td className="py-3.5 px-4">
                      {officeName ? (
                        <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200">
                          <span>📍</span>
                          <span>{officeName}</span>
                          {officeCode && <span className="font-mono text-[10px]">({officeCode})</span>}
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium bg-slate-100 text-slate-600 border border-slate-200">
                          <span>🌐</span>
                          <span>Global / Unassigned</span>
                        </span>
                      )}
                    </td>

                    <td className="py-3.5 px-4 text-slate-600 font-medium">
                      {entity.user_count !== undefined ? (
                        <span>{entity.user_count} consumers</span>
                      ) : (
                        <span className="text-slate-400 italic">—</span>
                      )}
                    </td>

                    <td className="py-3.5 px-4 text-center">
                      <button
                        type="button"
                        onClick={() => handleToggleStatus(entity)}
                        disabled={togglingId === entity.id}
                        className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold transition-all border ${
                          entity.is_active
                            ? 'bg-emerald-50 text-emerald-700 border-emerald-300 hover:bg-emerald-100'
                            : 'bg-slate-100 text-slate-500 border-slate-200 hover:bg-slate-200'
                        }`}
                        title="Click to toggle active status"
                      >
                        {togglingId === entity.id ? (
                          <Loader2 size={12} className="animate-spin" />
                        ) : (
                          <span className={`w-2 h-2 rounded-full ${entity.is_active ? 'bg-emerald-500' : 'bg-slate-400'}`} />
                        )}
                        <span>{entity.is_active ? 'Active' : 'Inactive'}</span>
                      </button>
                    </td>

                    <td className="py-3.5 px-4 text-right">
                      <div className="flex items-center justify-end gap-1.5">
                        <button
                          type="button"
                          onClick={() => handleOpenEdit(entity)}
                          className="p-1.5 text-cobalt-600 hover:text-cobalt-800 hover:bg-cobalt-50 rounded-lg transition-colors"
                          title="Edit entity"
                        >
                          <Edit2 size={15} />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDelete(entity)}
                          className="p-1.5 text-red-500 hover:text-red-700 hover:bg-red-50 rounded-lg transition-colors"
                          title="Delete entity"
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
      )}

      {/* Entity Form Modal */}
      {showModal && (
        <Modal
          onClose={() => setShowModal(false)}
          title={editingEntity ? 'Edit Company Entity' : 'New Company Entity'}
          subtitle={
            editingEntity
              ? `Updating business unit "${editingEntity.name}".`
              : 'Register a corporate entity.'
          }
          maxWidth="max-w-md"
        >
          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block mb-1 text-xs font-bold text-slate-700 uppercase tracking-wider">
                Entity Name <span className="text-red-500">*</span>
              </label>
              <input
                type="text"
                required
                value={formData.name}
                onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                placeholder="e.g. Entity Name"
                className="w-full px-3 py-2 text-sm border border-slate-300 rounded-xl focus:ring-2 focus:ring-cobalt-500 focus:border-transparent font-medium"
              />
            </div>

            <div>
              <label className="block mb-1 text-xs font-bold text-slate-700 uppercase tracking-wider">
                Billing Code
              </label>
              <input
                type="text"
                maxLength={20}
                value={formData.code}
                onChange={(e) => setFormData({ ...formData, code: e.target.value.toUpperCase() })}
                placeholder="e.g. VDS"
                className="w-full px-3 py-2 text-sm font-mono uppercase font-bold tracking-wider border border-slate-300 rounded-xl focus:ring-2 focus:ring-cobalt-500 focus:border-transparent"
              />
            </div>

            <div className="flex justify-end gap-2 pt-3 border-t border-slate-200">
              <button
                type="button"
                onClick={() => setShowModal(false)}
                className="px-4 py-2 text-xs font-semibold text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-xl transition-colors"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="flex items-center gap-1.5 px-4 py-2 text-xs font-bold text-white bg-cobalt-600 hover:bg-cobalt-700 rounded-xl shadow-cobalt transition-colors disabled:opacity-50"
              >
                {submitting ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />}
                <span>{editingEntity ? 'Update Entity' : 'Create Entity'}</span>
              </button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}

