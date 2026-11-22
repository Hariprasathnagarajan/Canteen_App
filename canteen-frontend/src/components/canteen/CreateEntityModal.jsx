import { useState, useEffect } from 'react';
import { Layers, Loader2 } from 'lucide-react';
import { adminAPI } from '../../utils/api';
import Modal from '../Modal';
import { toast } from 'react-toastify';

export default function CreateEntityModal({ isOpen, onClose, onEntityCreated }) {
  const [name, setName] = useState('');
  const [code, setCode] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (isOpen) {
      setName('');
      setCode('');
    }
  }, [isOpen]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!name.trim()) {
      toast.error('Entity name is required.');
      return;
    }
    if (!code.trim()) {
      toast.error('Entity code is required.');
      return;
    }

    try {
      setSubmitting(true);
      const payload = {
        name: name.trim(),
        code: code.trim().toUpperCase(),
      };

      const res = await adminAPI.createEntity(payload);
      toast.success(`Entity "${res.data?.name || name}" created successfully!`);
      if (onEntityCreated) {
        onEntityCreated(res.data);
      }
      onClose();
    } catch (err) {
      console.error('Failed to create entity:', err);
      const detail = err.response?.data?.code?.[0] || err.response?.data?.name?.[0] || err.response?.data?.detail || err.response?.data?.error || 'Failed to create company entity.';
      toast.error(detail);
    } finally {
      setSubmitting(false);
    }
  };

  if (!isOpen) return null;

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Create Global Entity"
      subtitle="Register a company entity."
      maxWidth="max-w-lg"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {/* Entity Name */}
        <div>
          <label className="block text-xs font-bold uppercase tracking-wider text-slate-700 mb-1.5">
            Entity Name <span className="text-rose-500">*</span>
          </label>
          <input
            type="text"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Entity Name"
            disabled={submitting}
            className="w-full px-3.5 py-2.5 bg-white border border-slate-300 rounded-xl text-sm font-medium text-slate-900 placeholder:text-slate-400 focus:ring-2 focus:ring-primary focus:border-transparent transition-all shadow-xs"
          />
        </div>

        {/* Entity Code */}
        <div>
          <label className="block text-xs font-bold uppercase tracking-wider text-slate-700 mb-1.5">
            Entity Code <span className="text-rose-500">*</span>
          </label>
          <input
            type="text"
            required
            value={code}
            onChange={(e) => setCode(e.target.value.toUpperCase())}
            placeholder="e.g. VD-DIG, VD-TECH"
            disabled={submitting}
            className="w-full px-3.5 py-2.5 bg-white border border-slate-300 rounded-xl text-sm font-mono font-bold text-slate-900 uppercase placeholder:text-slate-400 focus:ring-2 focus:ring-primary focus:border-transparent transition-all shadow-xs"
          />
          <p className="mt-1 text-xs text-slate-500">
            Unique short code used in billing codes and token matrix filters.
          </p>
        </div>

        {/* Action Buttons */}
        <div className="flex items-center justify-end space-x-3 pt-4 border-t border-slate-100">
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="px-4 py-2 text-sm font-semibold text-slate-600 hover:text-slate-800 bg-slate-100 hover:bg-slate-200 rounded-xl transition-all"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting || !name.trim() || !code.trim()}
            className="inline-flex items-center px-4 py-2 text-sm font-bold text-white bg-indigo-600 hover:bg-indigo-700 rounded-xl shadow-xs active:scale-95 transition-all disabled:opacity-50 disabled:pointer-events-none"
          >
            {submitting ? (
              <>
                <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                <span>Creating...</span>
              </>
            ) : (
              <>
                <Layers className="w-4 h-4 mr-1.5" />
                <span>Create Entity</span>
              </>
            )}
          </button>
        </div>
      </form>
    </Modal>
  );
}
