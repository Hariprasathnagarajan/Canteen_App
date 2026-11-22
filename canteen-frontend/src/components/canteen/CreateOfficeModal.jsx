import { useState, useEffect } from 'react';
import { Building2, Check, Loader2, Save, Plus } from 'lucide-react';
import { adminAPI } from '../../utils/api';
import Modal from '../Modal';
import { toast } from 'react-toastify';

export default function CreateOfficeModal({ isOpen, onClose, onOfficeCreated, officeToEdit = null }) {
  const [name, setName] = useState('');
  const [code, setCode] = useState('');
  const [location, setLocation] = useState('');
  const [isActive, setIsActive] = useState(true);
  const [selectedEntityIds, setSelectedEntityIds] = useState([]);
  const [entities, setEntities] = useState([]);
  const [loadingEntities, setLoadingEntities] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (isOpen) {
      if (officeToEdit) {
        setName(officeToEdit.name || '');
        setCode(officeToEdit.code || '');
        setLocation(officeToEdit.location || '');
        setIsActive(officeToEdit.is_active !== false);
        const preselected = Array.isArray(officeToEdit.entities)
          ? officeToEdit.entities.map((e) => (typeof e === 'object' ? e.id : e))
          : [];
        setSelectedEntityIds(preselected);
      } else {
        setName('');
        setCode('');
        setLocation('');
        setIsActive(true);
        setSelectedEntityIds([]);
      }
      fetchEntities();
    }
  }, [isOpen, officeToEdit]);

  const fetchEntities = async () => {
    try {
      setLoadingEntities(true);
      const res = await adminAPI.getEntities();
      const list = Array.isArray(res.data?.results) ? res.data.results : (Array.isArray(res.data) ? res.data : []);
      setEntities(list);
    } catch (err) {
      console.error('Failed to fetch entities for office selector:', err);
      toast.error('Could not load company entities.');
    } finally {
      setLoadingEntities(false);
    }
  };

  const toggleEntity = (entityId) => {
    setSelectedEntityIds((prev) =>
      prev.includes(entityId) ? prev.filter((id) => id !== entityId) : [...prev, entityId]
    );
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!name.trim() || !code.trim()) {
      toast.error('Office name and office code are required.');
      return;
    }

    try {
      setSubmitting(true);
      const payload = {
        name: name.trim(),
        code: code.trim().toUpperCase(),
        location: location.trim(),
        entity_ids: selectedEntityIds,
        is_active: isActive,
      };

      let res;
      if (officeToEdit?.id) {
        res = await adminAPI.updateOffice(officeToEdit.id, payload);
        toast.success(`Office "${res.data?.name || name}" updated successfully!`);
      } else {
        res = await adminAPI.createOffice(payload);
        toast.success(`Office "${res.data?.name || name}" created with ${selectedEntityIds.length} entities!`);
      }

      if (onOfficeCreated) {
        onOfficeCreated(res.data);
      }
      onClose();
    } catch (err) {
      console.error('Error saving office:', err);
      const errMsg =
        err.response?.data?.name?.[0] ||
        err.response?.data?.code?.[0] ||
        err.response?.data?.error ||
        err.response?.data?.detail ||
        'Failed to save office location.';
      toast.error(errMsg);
    } finally {
      setSubmitting(false);
    }
  };

  if (!isOpen) return null;

  const isEditing = Boolean(officeToEdit?.id);

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={isEditing ? 'Edit Office Location' : 'Provision Office Location'}
      subtitle={
        isEditing
          ? 'Update office details and entity assignments.'
          : 'Create a new campus workplace and business entity assignments.'
      }
      maxWidth="max-w-xl"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div className="sm:col-span-2">
            <label className="block mb-1 text-xs font-bold text-slate-700 uppercase tracking-wider">
              Office Name <span className="text-red-500">*</span>
            </label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Bengaluru Tech Park"
              disabled={submitting}
              className="w-full px-3 py-2 text-sm border border-slate-300 rounded-xl focus:ring-2 focus:ring-cobalt-500 focus:border-transparent font-medium"
            />
          </div>

          <div>
            <label className="block mb-1 text-xs font-bold text-slate-700 uppercase tracking-wider">
              Code <span className="text-red-500">*</span>
            </label>
            <input
              type="text"
              required
              maxLength={10}
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase())}
              placeholder="e.g. BLR"
              disabled={submitting}
              className="w-full px-3 py-2 text-sm font-mono uppercase font-bold tracking-wider border border-slate-300 rounded-xl focus:ring-2 focus:ring-cobalt-500 focus:border-transparent"
            />
          </div>
        </div>

        <div>
          <label className="block mb-1 text-xs font-bold text-slate-700 uppercase tracking-wider">
            Location / Address
          </label>
          <input
            type="text"
            value={location}
            onChange={(e) => setLocation(e.target.value)}
            placeholder="e.g. ITPL Main Road, Whitefield"
            disabled={submitting}
            className="w-full px-3 py-2 text-sm border border-slate-300 rounded-xl focus:ring-2 focus:ring-cobalt-500 focus:border-transparent font-medium"
          />
        </div>

        {isEditing && <label className="flex items-center gap-2 text-sm font-medium text-slate-700"><input type="checkbox" checked={isActive} onChange={(event) => setIsActive(event.target.checked)} disabled={submitting} className="h-4 w-4 rounded border-slate-300 text-cobalt-600" />Office active</label>}

        {/* Company Entities Multi-Selector Grid */}
        <div className="pt-1">
          <div className="flex items-center justify-between mb-1.5">
            <label className="text-xs font-bold text-slate-700 uppercase tracking-wider flex items-center gap-1.5">
              <span>Company Entities</span>
              <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-cobalt-100 text-cobalt-800">
                {selectedEntityIds.length} selected
              </span>
            </label>
            {entities.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  if (selectedEntityIds.length === entities.length) {
                    setSelectedEntityIds([]);
                  } else {
                    setSelectedEntityIds(entities.map((e) => e.id));
                  }
                }}
                className="text-xs font-semibold text-cobalt-600 hover:text-cobalt-800 transition-colors"
              >
                {selectedEntityIds.length === entities.length ? 'Deselect All' : 'Select All'}
              </button>
            )}
          </div>
          <p className="text-xs text-slate-500 mb-2.5">
            Select corporate entities operating from this campus location:
          </p>

          {loadingEntities ? (
            <div className="flex items-center justify-center py-6 text-slate-400">
              <Loader2 className="w-5 h-5 animate-spin mr-2" />
              <span className="text-xs">Loading entities...</span>
            </div>
          ) : entities.length === 0 ? (
            <div className="p-4 text-center rounded-xl bg-slate-50 border border-dashed border-slate-200">
              <p className="text-xs text-slate-500">
                No active entities found. You can create entities in the Company Entities registry.
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-52 overflow-y-auto p-1 border border-slate-200 rounded-xl bg-slate-50/50">
              {entities.map((entity) => {
                const isSelected = selectedEntityIds.includes(entity.id);
                return (
                  <button
                    key={entity.id}
                    type="button"
                    onClick={() => toggleEntity(entity.id)}
                    className={`flex items-center justify-between p-2.5 rounded-lg border text-left transition-all ${
                      isSelected
                        ? 'bg-cobalt-50/90 border-cobalt-400 text-cobalt-950 shadow-2xs font-semibold'
                        : 'bg-white border-slate-200 hover:border-slate-300 text-slate-700'
                    }`}
                  >
                    <div className="min-w-0 pr-2">
                      <p className="text-xs font-medium truncate">{entity.name}</p>
                      {entity.code && (
                        <p className="text-[10px] font-mono text-slate-500 uppercase">{entity.code}</p>
                      )}
                    </div>
                    <div
                      className={`w-4 h-4 rounded flex items-center justify-center shrink-0 transition-colors ${
                        isSelected ? 'bg-cobalt-600 text-white' : 'border border-slate-300 bg-white'
                      }`}
                    >
                      {isSelected && <Check size={12} strokeWidth={3} />}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        <div className="flex justify-end gap-2 pt-3 border-t border-slate-200">
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="px-4 py-2 text-xs font-semibold text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-xl transition-colors"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting || !name.trim() || !code.trim()}
            className="flex items-center gap-1.5 px-4 py-2 text-xs font-bold text-white bg-cobalt-600 hover:bg-cobalt-700 rounded-xl shadow-cobalt transition-colors disabled:opacity-50"
          >
            {submitting ? (
              <Loader2 size={14} className="animate-spin" />
            ) : isEditing ? (
              <Save size={14} />
            ) : (
              <Plus size={14} />
            )}
            <span>{isEditing ? 'Save Changes' : 'Provision Office'}</span>
          </button>
        </div>
      </form>
    </Modal>
  );
}
