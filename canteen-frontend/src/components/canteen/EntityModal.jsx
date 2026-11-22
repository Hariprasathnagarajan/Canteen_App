import { useState, useEffect, useCallback } from 'react';
import { X, Plus, Edit2, Building2, Search, ChevronDown } from 'lucide-react';
import { adminAPI } from '../../utils/api';

export default function EntityModal({ open, onClose, offices = [], onSave }) {
  const [entities, setEntities] = useState([]);
  const [loading, setLoading] = useState(false);
  const [selectedOffice, setSelectedOffice] = useState('');
  const [search, setSearch] = useState('');
  const [form, setForm] = useState({ office: '', name: '', code: '' });
  const [editingId, setEditingId] = useState(null);
  const [showForm, setShowForm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const fetchEntities = useCallback(async () => {
    setLoading(true);
    try {
      const params = {};
      params.active = true;
      if (selectedOffice) params.office = selectedOffice;
      if (search) params.search = search;
      const res = await adminAPI.getEntities(params);
      setEntities(res.data?.results || res.data || []);
    } catch (e) {
      console.error('Failed to load entities', e);
    } finally {
      setLoading(false);
    }
  }, [selectedOffice, search]);

  useEffect(() => {
    if (open) fetchEntities();
  }, [open, fetchEntities]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    if (!form.office || !form.name) { setError('Office and name are required.'); return; }
    setSaving(true);
    try {
      if (editingId) {
        await adminAPI.updateEntity(editingId, { name: form.name, code: form.code });
      } else {
        await adminAPI.createEntity({ office: Number(form.office), name: form.name, code: form.code });
      }
      setForm({ office: '', name: '', code: '' });
      setEditingId(null);
      setShowForm(false);
      await fetchEntities();
      onSave?.();
    } catch (err) {
      const msg = err.response?.data?.name?.[0] || err.response?.data?.detail || err.response?.data?.non_field_errors?.[0] || 'Failed to save entity.';
      setError(msg);
    } finally {
      setSaving(false);
    }
  };

  const handleEdit = (entity) => {
    setForm({ office: String(entity.office), name: entity.name, code: entity.code || '' });
    setEditingId(entity.id);
    setShowForm(true);
    setError('');
  };

  const handleDeactivate = async (entity) => {
    if (!window.confirm(`Deactivate entity "${entity.name}"? Users will remain unassigned.`)) return;
    try {
      await adminAPI.deleteEntity(entity.id);
      await fetchEntities();
      onSave?.();
    } catch (e) {
      alert('Failed to deactivate entity.');
    }
  };

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/40 backdrop-blur-sm p-4">
      <div className="w-full max-w-2xl rounded-2xl bg-white shadow-2xl flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <div className="flex items-center gap-2">
            <Building2 className="h-5 w-5 text-cobalt-600" />
            <h2 className="text-base font-bold text-ink">Manage Entities</h2>
          </div>
          <button onClick={onClose} className="rounded-full p-1.5 text-slate-400 hover:bg-slate-100 hover:text-ink">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="overflow-y-auto flex-1 px-5 py-4 space-y-4">
          {/* Filters */}
          <div className="flex flex-wrap gap-2">
            <div className="relative">
              <select
                value={selectedOffice}
                onChange={e => { setSelectedOffice(e.target.value); }}
                className="appearance-none rounded-lg border border-slate-200 bg-white px-3 py-1.5 pr-7 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-cobalt-300"
              >
                <option value="">All Offices</option>
                {offices.filter(o => o.is_active).map(o => (
                  <option key={o.id} value={o.id}>{o.name}</option>
                ))}
              </select>
              <ChevronDown className="pointer-events-none absolute right-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            </div>
            <div className="relative flex-1 min-w-[140px]">
              <Search className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                placeholder="Search entities…"
                value={search}
                onChange={e => setSearch(e.target.value)}
                className="w-full rounded-lg border border-slate-200 bg-white pl-8 pr-3 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-cobalt-300"
              />
            </div>
            <button
              onClick={() => { setShowForm(true); setEditingId(null); setForm({ office: selectedOffice || '', name: '', code: '' }); setError(''); }}
              className="flex items-center gap-1.5 rounded-lg bg-cobalt-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-cobalt-700 active:scale-[0.98] transition-all"
            >
              <Plus className="h-3.5 w-3.5" /> Add Entity
            </button>
          </div>

          {/* Add/Edit Form */}
          {showForm && (
            <form onSubmit={handleSubmit} className="rounded-xl border border-cobalt-200 bg-cobalt-50/50 p-4 space-y-3">
              <h3 className="text-sm font-bold text-ink">{editingId ? 'Edit Entity' : 'New Entity'}</h3>
              {error && <p className="text-xs text-red-600 bg-red-50 rounded-lg px-3 py-2">{error}</p>}
              {!editingId && (
                <div>
                  <label className="block text-xs font-semibold text-ink-mute mb-1">Office *</label>
                  <select
                    value={form.office}
                    onChange={e => setForm(f => ({ ...f, office: e.target.value }))}
                    required
                    className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-cobalt-300"
                  >
                    <option value="">Select office…</option>
                    {offices.filter(o => o.is_active).map(o => (
                      <option key={o.id} value={o.id}>{o.name}</option>
                    ))}
                  </select>
                </div>
              )}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-ink-mute mb-1">Name *</label>
                  <input
                    type="text" required value={form.name}
                    onChange={e => setForm(f => ({ ...f, name: e.target.value }))}
                    className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-cobalt-300"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-ink-mute mb-1">Code</label>
                  <input
                    type="text" value={form.code}
                    onChange={e => setForm(f => ({ ...f, code: e.target.value }))}
                    maxLength={20}
                    className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-cobalt-300"
                  />
                </div>
              </div>
              <div className="flex gap-2 justify-end">
                <button type="button" onClick={() => { setShowForm(false); setEditingId(null); setError(''); }} className="rounded-lg px-3 py-1.5 text-sm text-ink-soft hover:bg-slate-100 transition-colors">Cancel</button>
                <button type="submit" disabled={saving} className="rounded-lg bg-cobalt-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-cobalt-700 disabled:opacity-50 transition-all active:scale-[0.98]">
                  {saving ? 'Saving…' : editingId ? 'Update' : 'Create'}
                </button>
              </div>
            </form>
          )}

          {/* Entity list */}
          {loading ? (
            <div className="py-8 text-center text-sm text-ink-mute">Loading entities…</div>
          ) : entities.length === 0 ? (
            <div className="py-8 text-center text-sm text-ink-mute">No entities found. Create one above.</div>
          ) : (
            <div className="space-y-2">
              {entities.map(entity => (
                <div key={entity.id} className={`rounded-xl border ${entity.is_active ? 'border-slate-200 bg-white' : 'border-slate-100 bg-slate-50 opacity-60'} px-4 py-3 flex items-center gap-3`}>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-sm text-ink truncate">{entity.name}</span>
                      {entity.code && <span className="rounded-md bg-cobalt-50 text-cobalt-700 border border-cobalt-200 px-1.5 py-0.5 text-[10px] font-bold font-mono">{entity.code}</span>}
                      {!entity.is_active && <span className="rounded-md bg-slate-100 text-slate-500 px-1.5 py-0.5 text-[10px] font-bold">INACTIVE</span>}
                    </div>
                    <div className="text-xs text-ink-mute mt-0.5">
                      {entity.office_name} · {entity.user_count || 0} diners
                      {entity.day_count > 0 && ` · D:${entity.day_count}`}
                      {entity.mid_count > 0 && ` · M:${entity.mid_count}`}
                      {entity.night_count > 0 && ` · N:${entity.night_count}`}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button onClick={() => handleEdit(entity)} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-ink transition-colors" title="Edit">
                      <Edit2 className="h-3.5 w-3.5" />
                    </button>
                    {entity.is_active && (
                      <button onClick={() => handleDeactivate(entity)} className="rounded-lg px-2 py-1 text-[11px] font-semibold text-red-600 hover:bg-red-50 transition-colors">Deactivate</button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
