import { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Lock, KeyRound, Eye, EyeOff, Loader2, ShieldAlert } from 'lucide-react';
import { toast } from 'react-toastify';
import { authAPI } from '../utils/api';
import { useAuth } from '../context/AuthContext';

const ForcePasswordChangeModal = () => {
  const { user, setUser } = useAuth();
  const defaultPwdHint = user?.user_id || user?.username || '';

  const [formData, setFormData] = useState({
    old_password: defaultPwdHint,
    new_password: '',
    confirm_password: '',
  });

  const [showPasswords, setShowPasswords] = useState({
    old: false,
    new: false,
    confirm: false,
  });

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const toggleShow = (field) => {
    setShowPasswords((prev) => ({ ...prev, [field]: !prev[field] }));
  };

  const handleChange = (e) => {
    const { name, value } = e.target;
    setFormData((prev) => ({ ...prev, [name]: value }));
    if (error) setError('');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');

    if (!formData.old_password) {
      setError('Current password is required');
      return;
    }

    if (!formData.new_password) {
      setError('Please choose a new password');
      return;
    }

    if (formData.new_password.length < 6) {
      setError('New password must be at least 6 characters long');
      return;
    }

    if (formData.new_password !== formData.confirm_password) {
      setError('New password and confirmation do not match');
      return;
    }

    if (formData.old_password === formData.new_password) {
      setError('Your new password must be different from your default password');
      return;
    }

    setLoading(true);
    try {
      await authAPI.updatePassword({
        old_password: formData.old_password,
        new_password: formData.new_password,
        confirm_password: formData.confirm_password,
      });

      toast.success('Your custom password has been created! Welcome to VDart Cafe.');

      // Update in-memory user and localStorage so modal dismisses immediately
      const updatedUser = {
        ...user,
        must_change_password: false,
        is_password_changed: true,
        use_default_password: false,
      };
      setUser(updatedUser);

      try {
        const stored = localStorage.getItem('user');
        if (stored) {
          const parsed = JSON.parse(stored);
          localStorage.setItem('user', JSON.stringify({ ...parsed, must_change_password: false, use_default_password: false }));
        }
      } catch (err) {
        // Ignore storage errors
      }
    } catch (err) {
      const errMsg =
        err.response?.data?.error ||
        err.response?.data?.message ||
        'Failed to set new password. Please check your current password.';
      setError(errMsg);
      toast.error(errMsg);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="force-password-modal-title"
      className="fixed inset-0 z-[100] flex items-center justify-center p-4 bg-slate-900/75 backdrop-blur-md"
    >
      <motion.div
        initial={{ opacity: 0, scale: 0.94, y: 16 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        transition={{ type: 'spring', damping: 26, stiffness: 320 }}
        className="relative w-full max-w-md overflow-hidden rounded-3xl border border-amber-200/90 bg-white p-6 shadow-2xl"
      >
        <div className="flex items-center gap-3 pb-3 border-b border-slate-100">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-amber-100 text-amber-800">
            <ShieldAlert className="h-6 w-6" />
          </div>
          <div>
            <h2 id="force-password-modal-title" className="text-base font-extrabold text-ink tracking-tight">
              Create Your Custom Password
            </h2>
            <p className="text-xs text-ink-mute">
              Mandatory one-time account setup
            </p>
          </div>
        </div>

        <div className="mt-3.5 rounded-xl bg-amber-50/80 border border-amber-200/80 p-3 text-xs text-amber-950">
          <p className="font-semibold">Default Employee ID password detected</p>
          <p className="mt-0.5 text-amber-900/90 text-[11px]">
            You have logged in using your default Employee ID password. For security, you must set a personalized password before accessing the canteen.
          </p>
        </div>

        {error && (
          <div className="mt-3 rounded-xl border border-red-200 bg-red-50 p-2.5 text-xs text-red-800" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-4 space-y-3.5">
          <div>
            <label className="block text-xs font-bold text-ink mb-1">
              Current Default Password (Employee ID)
            </label>
            <div className="relative">
              <span className="pointer-events-none absolute inset-y-0 left-0 flex items-center pl-3 text-ink-mute">
                <Lock className="h-4 w-4" />
              </span>
              <input
                type={showPasswords.old ? 'text' : 'password'}
                name="old_password"
                required
                value={formData.old_password}
                onChange={handleChange}
                placeholder="Current default password"
                className="field-input pl-9 pr-9 py-2 text-xs"
              />
              <button
                type="button"
                onClick={() => toggleShow('old')}
                className="absolute inset-y-0 right-0 flex items-center pr-3 text-ink-mute hover:text-ink transition-colors"
                aria-label={showPasswords.old ? 'Hide password' : 'Show password'}
              >
                {showPasswords.old ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          <div>
            <label className="block text-xs font-bold text-ink mb-1">
              New Custom Password (min 6 characters)
            </label>
            <div className="relative">
              <span className="pointer-events-none absolute inset-y-0 left-0 flex items-center pl-3 text-ink-mute">
                <KeyRound className="h-4 w-4" />
              </span>
              <input
                type={showPasswords.new ? 'text' : 'password'}
                name="new_password"
                required
                value={formData.new_password}
                onChange={handleChange}
                placeholder="Enter new password"
                className="field-input pl-9 pr-9 py-2 text-xs"
              />
              <button
                type="button"
                onClick={() => toggleShow('new')}
                className="absolute inset-y-0 right-0 flex items-center pr-3 text-ink-mute hover:text-ink transition-colors"
                aria-label={showPasswords.new ? 'Hide password' : 'Show password'}
              >
                {showPasswords.new ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          <div>
            <label className="block text-xs font-bold text-ink mb-1">
              Confirm New Password
            </label>
            <div className="relative">
              <span className="pointer-events-none absolute inset-y-0 left-0 flex items-center pl-3 text-ink-mute">
                <KeyRound className="h-4 w-4" />
              </span>
              <input
                type={showPasswords.confirm ? 'text' : 'password'}
                name="confirm_password"
                required
                value={formData.confirm_password}
                onChange={handleChange}
                placeholder="Re-enter new password"
                className="field-input pl-9 pr-9 py-2 text-xs"
              />
              <button
                type="button"
                onClick={() => toggleShow('confirm')}
                className="absolute inset-y-0 right-0 flex items-center pr-3 text-ink-mute hover:text-ink transition-colors"
                aria-label={showPasswords.confirm ? 'Hide password' : 'Show password'}
              >
                {showPasswords.confirm ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="btn-tactile mt-2 w-full flex items-center justify-center gap-2 rounded-2xl bg-cobalt-600 px-4 py-2.5 text-xs font-bold text-white shadow-cobalt hover:bg-cobalt-700 disabled:opacity-50 transition-all"
          >
            {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <KeyRound className="h-4 w-4" />}
            <span>Set Custom Password & Continue</span>
          </button>
        </form>
      </motion.div>
    </div>
  );
};

export default ForcePasswordChangeModal;
