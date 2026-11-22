import { useState, useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import { authAPI } from '../utils/api';
import { Mail, User, CheckCircle2, AlertCircle, Loader2, Send, KeyRound, Lock, ExternalLink } from 'lucide-react';
import { toast } from 'react-toastify';

const MIN_PASSWORD_LENGTH = 8;

const PasswordResetForm = ({ variant = 'page', onSuccess, onCancel }) => {
  const isModal = variant === 'modal';
  const [searchParams] = useSearchParams();
  const linkUid = searchParams.get('uid');
  const linkToken = searchParams.get('token');
  const hasLinkTokens = Boolean(linkUid && linkToken);

  const [activeTab, setActiveTab] = useState(hasLinkTokens ? 'confirm_link' : 'send_link');
  const [requestData, setRequestData] = useState({ identifier: '', email: '', reason: '' });
  const [linkPasswordData, setLinkPasswordData] = useState({
    new_password: '',
    confirm_password: '',
  });
  const [passwordData, setPasswordData] = useState({
    identifier: '',
    email: '',
    new_password: '',
    confirm_password: '',
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [needsApproval, setNeedsApproval] = useState(false);

  useEffect(() => {
    if (hasLinkTokens) {
      setActiveTab('confirm_link');
    }
  }, [hasLinkTokens]);

  const switchTab = (tab) => {
    setActiveTab(tab);
    setError('');
    setSuccess('');
    setNeedsApproval(false);
  };

  const handleRequestChange = (e) => {
    const { name, value } = e.target;
    setRequestData((prev) => ({ ...prev, [name]: value }));
    if (error) setError('');
    if (success) setSuccess('');
  };

  const handlePasswordChange = (e) => {
    const { name, value } = e.target;
    setPasswordData((prev) => ({ ...prev, [name]: value }));
    if (error) setError('');
    if (success) setSuccess('');
  };

  const handleLinkPasswordChange = (e) => {
    const { name, value } = e.target;
    setLinkPasswordData((prev) => ({ ...prev, [name]: value }));
    if (error) setError('');
    if (success) setSuccess('');
  };

  const handleSendLinkSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSuccess('');
    setNeedsApproval(false);

    if (!requestData.email.trim()) {
      setError('Please enter your registered email address');
      return;
    }

    setLoading(true);
    try {
      const response = await authAPI.sendPasswordResetLink({
        email: requestData.email.trim(),
        username: requestData.identifier.trim(),
      });

      const successMsg = response.data?.message || 'Password reset link sent to your registered email!';
      setSuccess(successMsg);
      toast.success(successMsg, { autoClose: 5000 });
    } catch (err) {
      console.error('Send reset link error:', err);
      const requiresApproval = err.response?.data?.requires_approval;
      const errMsg =
        err.response?.data?.error ||
        err.response?.data?.message ||
        'Failed to dispatch reset email. Please verify your details.';

      if (requiresApproval) {
        setNeedsApproval(true);
      }
      setError(errMsg);
      toast.error(errMsg, { autoClose: 4000 });
    } finally {
      setLoading(false);
    }
  };

  const handleRequestApprovalSubmit = async (e) => {
    if (e) e.preventDefault();
    setError('');
    setSuccess('');

    if (!requestData.identifier.trim()) {
      setError('Please enter your Username or Employee/Staff ID');
      return;
    }

    if (!requestData.email.trim()) {
      setError('Please enter your registered email address');
      return;
    }

    setLoading(true);
    try {
      const response = await authAPI.requestPasswordReset({
        identifier: requestData.identifier.trim(),
        email: requestData.email.trim(),
        reason: requestData.reason.trim() || 'Password reset requested by user.',
      });

      const successMsg = response.data?.message || 'Your reset request has been submitted to Super Admin for approval.';
      setSuccess(successMsg);
      setNeedsApproval(false);
      toast.success(successMsg, { autoClose: 4000 });
    } catch (err) {
      console.error('Password reset request error:', err);
      const errMsg =
        err.response?.data?.error ||
        err.response?.data?.message ||
        'Failed to submit reset request. Please verify your details.';
      setError(errMsg);
      toast.error(errMsg, { autoClose: 4000 });
    } finally {
      setLoading(false);
    }
  };

  const handleConfirmLinkSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSuccess('');

    if (linkPasswordData.new_password.length < MIN_PASSWORD_LENGTH) {
      setError(`Your new password must be at least ${MIN_PASSWORD_LENGTH} characters long`);
      return;
    }

    if (linkPasswordData.new_password !== linkPasswordData.confirm_password) {
      setError('New password and confirm password do not match');
      return;
    }

    setLoading(true);
    try {
      const response = await authAPI.confirmPasswordResetLink({
        uid: linkUid,
        token: linkToken,
        new_password: linkPasswordData.new_password,
        confirm_password: linkPasswordData.confirm_password,
      });

      const successMsg = response.data?.message || 'Your password has been reset successfully!';
      setSuccess(successMsg);
      toast.success(successMsg, { autoClose: 4000 });
      setLinkPasswordData({ new_password: '', confirm_password: '' });

      setTimeout(() => {
        if (onSuccess) onSuccess();
      }, 1500);
    } catch (err) {
      console.error('Confirm password reset error:', err);
      const errMsg =
        err.response?.data?.error ||
        err.response?.data?.message ||
        'This reset link is invalid, expired, or has already been used.';
      setError(errMsg);
      toast.error(errMsg, { autoClose: 4000 });
    } finally {
      setLoading(false);
    }
  };

  const handleSetPasswordSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSuccess('');

    if (!passwordData.identifier.trim()) {
      setError('Please enter your Username or Employee/Staff ID');
      return;
    }

    if (!passwordData.email.trim()) {
      setError('Please enter your registered email address');
      return;
    }

    if (passwordData.new_password.length < MIN_PASSWORD_LENGTH) {
      setError(`Your new password must be at least ${MIN_PASSWORD_LENGTH} characters long`);
      return;
    }

    if (passwordData.new_password !== passwordData.confirm_password) {
      setError('New password and confirm password do not match');
      return;
    }

    setLoading(true);
    try {
      const response = await authAPI.resetPassword({
        identifier: passwordData.identifier.trim(),
        email: passwordData.email.trim(),
        new_password: passwordData.new_password,
        confirm_password: passwordData.confirm_password,
      });

      const successMsg =
        response.data?.message || 'If this account is eligible, the new password has been applied.';
      setSuccess(successMsg);
      toast.success(successMsg, { autoClose: 4000 });
      setPasswordData((prev) => ({ ...prev, new_password: '', confirm_password: '' }));

      if (onSuccess) onSuccess(passwordData.identifier.trim());
    } catch (err) {
      console.error('Password reset error:', err);
      const errMsg =
        err.response?.data?.error ||
        err.response?.data?.message ||
        'Failed to set the new password. Please verify your details.';
      setError(errMsg);
      toast.error(errMsg, { autoClose: 4000 });
    } finally {
      setLoading(false);
    }
  };

  const inputClass =
    'w-full pl-10 pr-3.5 py-2.5 text-sm bg-slate-50/60 border border-slate-200 rounded-xl focus:bg-white focus:outline-none focus:ring-2 focus:ring-cobalt-500/20 focus:border-cobalt-500 transition-colors';

  const tabButtonClass = (tab) =>
    `flex-1 py-2 rounded-xl transition-all flex items-center justify-center space-x-1.5 ${
      activeTab === tab ? 'bg-white text-cobalt-700 shadow-sm' : 'text-slate-600 hover:text-slate-900'
    }`;

  return (
    <div className="space-y-4">
      {/* Mode: Email Link Received (uid & token present) */}
      {activeTab === 'confirm_link' ? (
        <form onSubmit={handleConfirmLinkSubmit} className="space-y-4">
          <div className="p-3 bg-cobalt-50 border border-cobalt-100 rounded-xl text-xs text-cobalt-800">
            <span className="font-semibold block mb-0.5">Verified Reset Link</span>
            Enter your new password below. It will immediately replace your old credentials.
          </div>

          {error && (
            <div className="p-3.5 rounded-xl bg-red-50 border border-red-200/80 text-red-700 text-sm flex items-start space-x-2.5">
              <AlertCircle className="w-5 h-5 flex-shrink-0 mt-0.5 text-red-500" />
              <span>{error}</span>
            </div>
          )}

          {success && (
            <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200/80 text-emerald-800 text-sm flex items-start space-x-2.5">
              <CheckCircle2 className="w-5 h-5 flex-shrink-0 mt-0.5 text-emerald-600" />
              <div>
                <span className="font-semibold block">Password Updated Successfully!</span>
                <span className="text-xs">{success}</span>
              </div>
            </div>
          )}

          <div>
            <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
              New Password
            </label>
            <div className="relative">
              <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-slate-400">
                <Lock className="w-4 h-4" />
              </div>
              <input
                type="password"
                name="new_password"
                value={linkPasswordData.new_password}
                onChange={handleLinkPasswordChange}
                placeholder={`At least ${MIN_PASSWORD_LENGTH} characters`}
                autoComplete="new-password"
                className={inputClass}
                required
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
              Confirm New Password
            </label>
            <div className="relative">
              <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-slate-400">
                <Lock className="w-4 h-4" />
              </div>
              <input
                type="password"
                name="confirm_password"
                value={linkPasswordData.confirm_password}
                onChange={handleLinkPasswordChange}
                placeholder="Repeat new password"
                autoComplete="new-password"
                className={inputClass}
                required
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={
              loading ||
              linkPasswordData.new_password.length < MIN_PASSWORD_LENGTH ||
              linkPasswordData.new_password !== linkPasswordData.confirm_password
            }
            className="w-full inline-flex items-center justify-center py-3 px-4 rounded-xl font-medium text-sm text-white bg-cobalt-600 hover:bg-cobalt-700 active:scale-[0.98] transition-all disabled:opacity-50 disabled:cursor-not-allowed shadow-md shadow-card"
          >
            {loading ? (
              <>
                <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                Updating Password...
              </>
            ) : (
              'Reset Password & Sign In'
            )}
          </button>
        </form>
      ) : (
        <>
          {/* Tab Navigation */}
          <div className="flex p-1 mb-1 bg-slate-100 rounded-2xl text-xs font-semibold">
            <button
              type="button"
              onClick={() => switchTab('send_link')}
              className={tabButtonClass('send_link')}
            >
              <Send className="w-3.5 h-3.5" />
              <span>Email Reset Link</span>
            </button>
            <button
              type="button"
              onClick={() => switchTab('request')}
              className={tabButtonClass('request')}
            >
              <KeyRound className="w-3.5 h-3.5" />
              <span>Request Approval</span>
            </button>
            <button
              type="button"
              onClick={() => switchTab('set')}
              className={tabButtonClass('set')}
            >
              <Lock className="w-3.5 h-3.5" />
              <span>Direct Set</span>
            </button>
          </div>

          {error && (
            <div className="p-3.5 rounded-xl bg-red-50 border border-red-200/80 text-red-700 text-sm flex items-start space-x-2.5">
              <AlertCircle className="w-5 h-5 flex-shrink-0 mt-0.5 text-red-500" />
              <div className="flex-1">
                <span>{error}</span>
                {needsApproval && (
                  <button
                    type="button"
                    onClick={() => {
                      setActiveTab('request');
                      setError('');
                    }}
                    className="mt-2 block text-xs font-semibold underline text-red-800 hover:text-red-900"
                  >
                    Click here to submit an approval request to Super Admin →
                  </button>
                )}
              </div>
            </div>
          )}

          {success && (
            <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200/80 text-emerald-800 text-sm flex items-start space-x-2.5">
              <CheckCircle2 className="w-5 h-5 flex-shrink-0 mt-0.5 text-emerald-600" />
              <div>
                <span className="font-semibold block">Done!</span>
                <span className="text-xs">{success}</span>
              </div>
            </div>
          )}

          {/* TAB: SEND RESET LINK */}
          {activeTab === 'send_link' && (
            <form onSubmit={handleSendLinkSubmit} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                  Registered Email Address
                </label>
                <div className="relative">
                  <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-slate-400">
                    <Mail className="w-4 h-4" />
                  </div>
                  <input
                    type="email"
                    name="email"
                    value={requestData.email}
                    onChange={handleRequestChange}
                    placeholder="name@company.com"
                    className={inputClass}
                    required
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                  Username or Employee ID (Optional)
                </label>
                <div className="relative">
                  <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-slate-400">
                    <User className="w-4 h-4" />
                  </div>
                  <input
                    type="text"
                    name="identifier"
                    value={requestData.identifier}
                    onChange={handleRequestChange}
                    placeholder="e.g. EMP001"
                    className={inputClass}
                  />
                </div>
              </div>

              <div className="p-3 bg-cobalt-50/80 border border-cobalt-200/80 rounded-xl text-xs text-cobalt-800 space-y-1">
                <div className="font-semibold flex items-center space-x-1.5">
                  <ExternalLink className="w-4 h-4 text-cobalt-600" />
                  <span>Secure Email Delivery</span>
                </div>
                <p>
                  We will send a time-limited, single-use password reset link to your email. If your account
                  requires approval, you will be prompted to request it.
                </p>
              </div>

              <button
                type="submit"
                disabled={loading || !requestData.email.trim()}
                className="w-full inline-flex items-center justify-center py-3 px-4 rounded-xl font-medium text-sm text-white bg-cobalt-600 hover:bg-cobalt-700 active:scale-[0.98] transition-all disabled:opacity-50 disabled:cursor-not-allowed shadow-md shadow-card"
              >
                {loading ? (
                  <>
                    <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                    Sending Link...
                  </>
                ) : (
                  'Send Reset Link'
                )}
              </button>
            </form>
          )}

          {/* TAB: REQUEST APPROVAL */}
          {activeTab === 'request' && (
            <form onSubmit={handleRequestApprovalSubmit} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                  Username or Employee / Staff ID
                </label>
                <div className="relative">
                  <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-slate-400">
                    <User className="w-4 h-4" />
                  </div>
                  <input
                    type="text"
                    name="identifier"
                    value={requestData.identifier}
                    onChange={handleRequestChange}
                    placeholder="e.g. employee_day, faizel, or EMP001"
                    className={inputClass}
                    required
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                  Registered Email Address
                </label>
                <div className="relative">
                  <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-slate-400">
                    <Mail className="w-4 h-4" />
                  </div>
                  <input
                    type="email"
                    name="email"
                    value={requestData.email}
                    onChange={handleRequestChange}
                    placeholder="name@company.com"
                    className={inputClass}
                    required
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                  Reason / Note (Optional)
                </label>
                <textarea
                  name="reason"
                  rows={2}
                  value={requestData.reason}
                  onChange={handleRequestChange}
                  placeholder="e.g. Forgot password, locked out of account"
                  className="w-full px-3.5 py-2 text-sm bg-slate-50/60 border border-slate-200 rounded-xl focus:bg-white focus:outline-none focus:ring-2 focus:ring-cobalt-500/20 focus:border-cobalt-500 transition-colors resize-none"
                />
              </div>

              <div className="p-3 bg-cobalt-50/80 border border-cobalt-200/80 rounded-xl text-xs text-cobalt-800 space-y-1">
                <div className="font-semibold flex items-center space-x-1.5">
                  <KeyRound className="w-4 h-4 text-cobalt-600" />
                  <span>Administrator Approval</span>
                </div>
                <p>
                  A Super Admin will review your reset request. Once approved, you can reset your password.
                </p>
              </div>

              <button
                type="submit"
                disabled={loading || !requestData.identifier.trim() || !requestData.email.trim()}
                className="w-full inline-flex items-center justify-center py-3 px-4 rounded-xl font-medium text-sm text-white bg-cobalt-600 hover:bg-cobalt-700 active:scale-[0.98] transition-all disabled:opacity-50 disabled:cursor-not-allowed shadow-md shadow-card"
              >
                {loading ? (
                  <>
                    <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                    Submitting Request...
                  </>
                ) : (
                  'Submit Request to Super Admin'
                )}
              </button>
            </form>
          )}

          {/* TAB: DIRECT SET (APPROVED USERS) */}
          {activeTab === 'set' && (
            <form onSubmit={handleSetPasswordSubmit} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                  Username or Employee / Staff ID
                </label>
                <div className="relative">
                  <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-slate-400">
                    <User className="w-4 h-4" />
                  </div>
                  <input
                    type="text"
                    name="identifier"
                    value={passwordData.identifier}
                    onChange={handlePasswordChange}
                    placeholder="e.g. employee_day, faizel, or EMP001"
                    className={inputClass}
                    required
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                  Registered Email Address
                </label>
                <div className="relative">
                  <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-slate-400">
                    <Mail className="w-4 h-4" />
                  </div>
                  <input
                    type="email"
                    name="email"
                    value={passwordData.email}
                    onChange={handlePasswordChange}
                    placeholder="name@company.com"
                    className={inputClass}
                    required
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                  New Password
                </label>
                <div className="relative">
                  <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-slate-400">
                    <Lock className="w-4 h-4" />
                  </div>
                  <input
                    type="password"
                    name="new_password"
                    value={passwordData.new_password}
                    onChange={handlePasswordChange}
                    placeholder={`At least ${MIN_PASSWORD_LENGTH} characters`}
                    autoComplete="new-password"
                    className={inputClass}
                    required
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                  Confirm New Password
                </label>
                <div className="relative">
                  <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-slate-400">
                    <Lock className="w-4 h-4" />
                  </div>
                  <input
                    type="password"
                    name="confirm_password"
                    value={passwordData.confirm_password}
                    onChange={handlePasswordChange}
                    placeholder="Repeat the new password"
                    autoComplete="new-password"
                    className={inputClass}
                    required
                  />
                </div>
              </div>

              <div className="p-3 bg-cobalt-50/80 border border-cobalt-200/80 rounded-xl text-xs text-cobalt-800 space-y-1">
                <div className="font-semibold flex items-center space-x-1.5">
                  <KeyRound className="w-4 h-4 text-cobalt-600" />
                  <span>Approval Check</span>
                </div>
                <p>
                  Direct password submission requires prior Super Admin approval. Once applied, permission
                  is consumed.
                </p>
              </div>

              <button
                type="submit"
                disabled={
                  loading ||
                  !passwordData.identifier.trim() ||
                  !passwordData.email.trim() ||
                  passwordData.new_password.length < MIN_PASSWORD_LENGTH ||
                  passwordData.new_password !== passwordData.confirm_password
                }
                className="w-full inline-flex items-center justify-center py-3 px-4 rounded-xl font-medium text-sm text-white bg-cobalt-600 hover:bg-cobalt-700 active:scale-[0.98] transition-all disabled:opacity-50 disabled:cursor-not-allowed shadow-md shadow-card"
              >
                {loading ? (
                  <>
                    <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                    Saving Password...
                  </>
                ) : (
                  'Set New Password'
                )}
              </button>
            </form>
          )}
        </>
      )}
    </div>
  );
};

export default PasswordResetForm;
