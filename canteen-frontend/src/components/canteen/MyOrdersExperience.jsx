import { useState, useEffect, useCallback, useMemo } from 'react';
import { Package, Clock, RefreshCw, CheckCircle2 } from 'lucide-react';
import { toast } from 'react-toastify';
import OrderCard, { normalizeOrderStatus } from './OrderCard';
import EmptyState from './EmptyState';
import { useAuth } from '../../context/AuthContext';
import { useMenuAndOrderSocket } from '../../utils/orderSync';

const IN_PROGRESS_STATUSES = ['pending', 'preparing', 'ready'];

const matchesStatus = (order, tab) => {
  const status = normalizeOrderStatus(order.status);
  if (tab === 'in_progress' || tab === 'pending') return IN_PROGRESS_STATUSES.includes(status);
  if (tab === 'completed' || tab === 'approved') return status === 'completed';
  if (tab === 'cancelled') return status === 'declined' || status === 'cancelled';
  return true;
};

export default function MyOrdersExperience({ api }) {
  const [orders, setOrders] = useState({ today_orders: [], past_orders: [] });
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [activeTab, setActiveTab] = useState('in_progress');
  const [range, setRange] = useState('today'); // 'today' | 'all'
  const { user, updateUser } = useAuth();

  const fetchOrders = useCallback(async (isSilent = false, signal) => {
    if (!isSilent) setSyncing(true);
    try {
      const res = await api.getOrders({ signal });
      setOrders(res.data);
      if (res.data?.tokens_balance !== undefined && updateUser) {
        const balance = res.data.tokens_balance;
        updateUser((prev) => ({
          ...prev,
          tokens: balance,
          monthly_tokens: balance,
          tokens_remaining: balance,
        }));
      }
    } catch (err) {
      if (!signal?.aborted && err.code !== 'ERR_CANCELED' && !isSilent) {
        toast.error('Could not load orders');
      }
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
        setSyncing(false);
      }
    }
  }, [api, updateUser]);

  // Initial load
  useEffect(() => {
    const controller = new AbortController();
    fetchOrders(false, controller.signal);
    return () => controller.abort();
  }, [fetchOrders]);

  const handleOrderUpdate = useCallback((event) => {
    const action = event?.action || '';
    const orderRef = event.order_number || event.data?.orderId || event.order_id || '';
    const messages = {
      order_accepted: { type: 'success', text: `🎉 Order #${orderRef} accepted!`, icon: '🍽️' },
      order_approved: { type: 'success', text: `🎉 Order #${orderRef} accepted!`, icon: '🍽️' },
      order_preparing: { type: 'info', text: `👨‍🍳 Order #${orderRef} is being prepared.`, icon: '🔥' },
      order_ready: { type: 'info', text: `🔔 Order #${orderRef} is ready for pickup.`, icon: '🍽️' },
      order_completed: { type: 'info', text: `✅ Order #${orderRef} is completed!`, icon: '✨' },
      order_declined: { type: 'error', text: `❌ Order #${orderRef} was declined. Tokens refunded.`, icon: '↩️' },
      order_cancelled: { type: 'error', text: `↩️ Order #${orderRef} was cancelled. Tokens refunded.`, icon: '↩️' },
    };
    const message = messages[action];
    if (message) toast[message.type](message.text, { icon: message.icon });

    const balance = event.wallet?.monthly_tokens ?? event.data?.wallet?.monthly_tokens;
    if (balance !== undefined && updateUser) {
      updateUser((previous) => ({
        ...previous,
        tokens: balance,
        monthly_tokens: balance,
        tokens_remaining: balance,
        diner_profile: previous?.diner_profile
          ? { ...previous.diner_profile, monthly_tokens: balance }
          : previous?.diner_profile,
      }));
    }
    fetchOrders(true);
  }, [fetchOrders, updateUser]);

  useMenuAndOrderSocket({
    enabled: Boolean(user?.id),
    onOrderUpdate: handleOrderUpdate,
  });

  const today = orders?.today_orders || [];
  const past = orders?.past_orders || [];
  const activeOrdersCount = today.filter((o) => matchesStatus(o, 'in_progress')).length;

  const allOrders = useMemo(() => {
    const seen = new Set();
    return [...today, ...past].filter((order) => {
      if (seen.has(order.id)) return false;
      seen.add(order.id);
      return true;
    });
  }, [today, past]);

  const scopedOrders = range === 'today' ? today : allOrders;

  const statusTabs = [
    { key: 'in_progress', label: 'Pending', count: scopedOrders.filter((o) => matchesStatus(o, 'in_progress')).length, tone: 'amber' },
    { key: 'completed', label: 'Completed', count: scopedOrders.filter((o) => matchesStatus(o, 'completed')).length, tone: 'emerald' },
    { key: 'cancelled', label: 'Cancelled', count: scopedOrders.filter((o) => matchesStatus(o, 'cancelled')).length, tone: 'rose' },
    { key: 'all', label: 'All', count: scopedOrders.length, tone: 'slate' },
  ];

  const filteredOrders = useMemo(
    () => scopedOrders.filter((order) => matchesStatus(order, activeTab)),
    [scopedOrders, activeTab]
  );

  const handleOrderCancelled = (result) => {
    if (result?.current_balance !== undefined && updateUser) {
      updateUser((prev) => ({
        ...prev,
        tokens: result.current_balance,
        monthly_tokens: result.current_balance,
        tokens_remaining: result.current_balance,
      }));
    }
    fetchOrders(false);
  };

  const handleActionError = () => {
    fetchOrders(false);
  };

  const emptyCopy = {
    in_progress: { title: 'No pending orders', hint: 'Pending orders will appear here while your order is being reviewed.' },
    completed: { title: 'No completed orders', hint: 'Completed and fulfilled orders will be kept here for your records.' },
    cancelled: { title: 'No cancelled orders', hint: 'Declined or cancelled orders will appear here.' },
    all: { title: 'No orders yet', hint: 'Order from the menu to get started.' },
  }[activeTab] || { title: 'No orders found', hint: 'No orders matching current filter.' };

  if (loading) {
    return (
      <div className="space-y-3 pb-16">
        <div className="skeleton-shimmer h-6 w-32 rounded-xl" />
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          {[0, 1].map((i) => (
            <div key={i} className="rounded-2xl border border-slate-200/80 bg-white p-3.5 shadow-2xs">
              <div className="skeleton-shimmer h-3.5 w-1/3 rounded-full" />
              <div className="skeleton-shimmer mt-2 h-3 w-3/4 rounded-full" />
            </div>
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-3 pb-16">
      {/* Compact Top Header */}
      <div className="flex items-center justify-between gap-2 pt-1 pb-1">
        <div>
          <h1 className="text-lg sm:text-xl font-extrabold text-ink tracking-tight flex items-center gap-2">
            <span>My Orders</span>
            {activeOrdersCount > 0 && (
              <span className="inline-flex items-center rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-bold text-emerald-900 border border-emerald-300">
                {activeOrdersCount} active
              </span>
            )}
          </h1>
          <p className="text-[11px] text-ink-mute">
            Track your meal passes in real time
          </p>
        </div>

        <button
          onClick={() => fetchOrders(false)}
          disabled={syncing}
          aria-label="Refresh orders"
          title="Refresh orders"
          className="btn-tactile flex h-8 w-8 items-center justify-center rounded-xl border border-slate-200 bg-white text-ink-mute hover:text-ink transition-colors shadow-2xs"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin text-cobalt-600' : ''}`} />
        </button>
      </div>

      {/* Range toggle: Today vs All Time */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex gap-1 rounded-xl border border-slate-200/80 bg-white p-1 shadow-2xs w-fit">
          {[
            { key: 'today', label: 'Today' },
            { key: 'all', label: 'All time' },
          ].map((option) => (
            <button
              key={option.key}
              onClick={() => setRange(option.key)}
              className={`btn-tactile rounded-lg px-3 py-1.5 text-xs font-bold transition-colors ${
                range === option.key ? 'bg-slate-900 text-white' : 'text-ink-mute hover:text-ink'
              }`}
            >
              {option.label}
            </button>
          ))}
        </div>
        <span className="text-[11px] font-bold text-ink-mute">
          {filteredOrders.length} order{filteredOrders.length === 1 ? '' : 's'}
        </span>
      </div>

      {/* Status tabs */}
      <div className="flex gap-1 overflow-x-auto pb-0.5">
        {statusTabs.map((tab) => {
          const active = activeTab === tab.key;
          const tones = {
            amber: active ? 'bg-amber-500 text-white' : 'bg-amber-50 text-amber-800 border border-amber-200',
            sky: active ? 'bg-sky-600 text-white' : 'bg-sky-50 text-sky-800 border border-sky-200',
            emerald: active ? 'bg-emerald-600 text-white' : 'bg-emerald-50 text-emerald-800 border border-emerald-200',
            rose: active ? 'bg-rose-600 text-white' : 'bg-rose-50 text-rose-800 border border-rose-200',
            slate: active ? 'bg-slate-900 text-white' : 'bg-white text-slate-700 border border-slate-200',
          }[tab.tone];

          return (
            <button
              key={tab.key}
              onClick={() => setActiveTab(tab.key)}
              className={`btn-tactile inline-flex shrink-0 items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-bold transition-colors ${tones}`}
            >
              <span>{tab.label}</span>
              <span className={`rounded-full px-1.5 py-0.5 text-[10px] font-mono-tokens ${active ? 'bg-white/20' : 'bg-slate-100 text-slate-600'}`}>
                {tab.count}
              </span>
            </button>
          );
        })}
      </div>

      {/* Orders List */}
      {filteredOrders.length > 0 ? (
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          {filteredOrders.map((o, i) => (
            <OrderCard
              key={o.id}
              order={o}
              index={i}
              api={api}
              onOrderCancelled={handleOrderCancelled}
              onActionError={handleActionError}
            />
          ))}
        </div>
      ) : (
        <EmptyState title={emptyCopy.title} hint={emptyCopy.hint} />
      )}
    </div>
  );
}
