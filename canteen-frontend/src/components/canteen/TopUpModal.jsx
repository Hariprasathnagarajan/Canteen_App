import { useState, useEffect } from 'react';
import { Coins, Loader2, ArrowUpRight, CheckCircle2 } from 'lucide-react';
import { adminAPI } from '../../utils/api';
import Modal from '../Modal';
import { toast } from 'react-toastify';
import { broadcastTokenEvent } from '../../utils/orderSync';

export default function TopUpModal({ isOpen, onClose, user, onSuccess }) {
  const [amount, setAmount] = useState(50);
  const [notes, setNotes] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (isOpen) {
      setAmount(50);
      setNotes('');
    }
  }, [isOpen]);

  if (!isOpen || !user) return null;

  const currentBalance = user.tokens || user.monthly_tokens || 0;
  const numAmount = parseInt(amount, 10) || 0;
  const newBalance = currentBalance + (numAmount > 0 ? numAmount : 0);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (numAmount <= 0) {
      toast.error('Top-up amount must be greater than zero.');
      return;
    }

    try {
      setSubmitting(true);
      const request = user.diner_id
        ? adminAPI.topUpDinerTokens(user.diner_id, {
          amount: numAmount,
          notes: notes.trim(),
        })
        : adminAPI.topUpUserTokens(user.id, {
          amount: numAmount,
          notes: notes.trim(),
        });
      const res = await request;

      const finalBalance = res.data?.balance_after ?? newBalance;
      broadcastTokenEvent('wallet_updated', {
        user_id: user.id,
        monthly_tokens: finalBalance,
        tokens: finalBalance,
        credited_tokens: numAmount,
      });

      toast.success(res.data?.message || `Successfully added ${numAmount} tokens to ${user.username}!`);
      if (onSuccess) {
        onSuccess(res.data, user.id, finalBalance);
      }
      onClose();
    } catch (err) {
      console.error('Error during token top-up:', err);
      const errMsg = err.response?.data?.error || err.response?.data?.message || 'Failed to top up tokens.';
      toast.error(errMsg);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      onClose={onClose}
      title="Ad-Hoc Token Top-Up"
      subtitle="Instantly credit diner wallet balance with automatic financial transaction and audit log registration."
      maxWidth="max-w-md"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {/* User Card */}
        <div className="p-3.5 bg-slate-50 border border-slate-200/90 rounded-2xl flex items-center justify-between">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-10 h-10 rounded-xl bg-cobalt-100 text-cobalt-700 flex items-center justify-center font-bold text-sm shrink-0">
              {user.username?.slice(0, 2).toUpperCase() || 'US'}
            </div>
            <div className="min-w-0">
              <p className="text-sm font-bold text-slate-900 truncate">
                {user.first_name ? `${user.first_name} ${user.last_name || ''}`.trim() : user.username}
              </p>
              <div className="flex items-center gap-1.5 text-xs text-slate-500 font-mono">
                <span>@{user.username}</span>
                {user.user_id && (
                  <>
                    <span>•</span>
                    <span className="bg-slate-200/70 text-slate-700 px-1 rounded text-[10px]">
                      {user.user_id}
                    </span>
                  </>
                )}
              </div>
            </div>
          </div>
          <div className="text-right shrink-0">
            <p className="text-[10px] uppercase font-bold text-slate-400 tracking-wider">Current</p>
            <p className="text-sm font-extrabold text-slate-800">{currentBalance} tk</p>
          </div>
        </div>

        {/* Top-up Amount */}
        <div>
          <label className="block mb-1 text-xs font-bold text-slate-700 uppercase tracking-wider">
            Top-Up Tokens Quantity <span className="text-red-500">*</span>
          </label>
          <div className="relative">
            <input
              type="number"
              min="1"
              required
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              placeholder="e.g. 50"
              className="w-full px-3 py-2 pl-9 text-base font-bold text-slate-900 border border-slate-300 rounded-xl focus:ring-2 focus:ring-emerald-500 focus:border-transparent"
            />
            <Coins className="absolute w-4 h-4 text-emerald-600 left-3 top-3" />
          </div>

          {/* Quick preset chips */}
          <div className="flex flex-wrap gap-1.5 mt-2">
            {[25, 50, 100, 200, 500].map((preset) => (
              <button
                key={preset}
                type="button"
                onClick={() => setAmount(preset)}
                className={`px-2.5 py-1 text-xs font-semibold rounded-lg border transition-all ${
                  Number(amount) === preset
                    ? 'bg-emerald-100 text-emerald-800 border-emerald-300 font-bold'
                    : 'bg-white text-slate-600 border-slate-200 hover:bg-slate-50'
                }`}
              >
                +{preset}
              </button>
            ))}
          </div>
        </div>

        {/* Balance Preview */}
        <div className="flex items-center justify-between p-3 rounded-xl bg-emerald-50/70 border border-emerald-200 text-emerald-950 text-xs font-semibold">
          <span className="flex items-center gap-1">
            <ArrowUpRight size={14} className="text-emerald-600" />
            Projected Wallet Balance
          </span>
          <span className="text-sm font-bold text-emerald-700">
            {newBalance} tokens (+{numAmount})
          </span>
        </div>

        {/* Reason / Notes */}
        <div>
          <label className="block mb-1 text-xs font-bold text-slate-700 uppercase tracking-wider">
            Reason / Audit Notes (Optional)
          </label>
          <input
            type="text"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="e.g. Client visit dinner allowance, overtime incentive..."
            className="w-full px-3 py-2 text-xs border border-slate-300 rounded-xl focus:ring-2 focus:ring-emerald-500 focus:border-transparent font-medium"
          />
        </div>

        <div className="flex justify-end gap-2 pt-3 border-t border-slate-200">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 text-xs font-semibold text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-xl transition-colors"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting || numAmount <= 0}
            className="flex items-center gap-1.5 px-4 py-2 text-xs font-bold text-white bg-emerald-600 hover:bg-emerald-700 rounded-xl shadow-sm transition-colors disabled:opacity-50"
          >
            {submitting ? <Loader2 size={14} className="animate-spin" /> : <Coins size={14} />}
            <span>Credit {numAmount > 0 ? `${numAmount} Tokens` : 'Tokens'}</span>
          </button>
        </div>
      </form>
    </Modal>
  );
}

