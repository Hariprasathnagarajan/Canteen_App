import { useState, useEffect, useCallback } from 'react';
import {
  Users,
  Building2,
  Clock,
  Coins,
  RotateCcw,
  ShoppingBag,
  FileText,
  UtensilsCrossed,
  Calendar,
  Sparkles,
  ShieldCheck,
  ChevronRight
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { adminAPI } from '../../utils/api';
import { toast } from 'react-toastify';
import RoleExportCenter from '../../components/common/RoleExportCenter';

// Timezone-safe date and time formatters
export const formatDateStr = (iso, options = {}) => {
  if (!iso) return '—';
  const str = String(iso).split('T')[0];
  const parts = str.split('-');
  if (parts.length === 3) {
    const [y, m, d] = parts.map(Number);
    const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    if (options.fullMonth) {
      const fullMonths = [
        'January', 'February', 'March', 'April', 'May', 'June',
        'July', 'August', 'September', 'October', 'November', 'December'
      ];
      return `${fullMonths[m - 1]} ${d}, ${y}`;
    }
    return `${months[m - 1]} ${d}, ${y}`;
  }
  try {
    const dt = new Date(iso);
    return dt.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
  } catch {
    return String(iso);
  }
};

const AdminDashboard = () => {
  const navigate = useNavigate();

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [stats, setStats] = useState({
    totalUsers: 0,
    activeOffices: 0,
    pendingOrders: 0,
    monthlyTokensDistributed: 0,
    cycleData: null,
    activeCycleLabel: null,
    cycleStatus: 'unscheduled',
  });

  const loadDashboard = useCallback(async (isManualRefresh = false, signal) => {
    try {
      if (isManualRefresh) setRefreshing(true);
      else setLoading(true);

      const statsRes = await adminAPI.getDashboardStats({ signal });

      if (statsRes?.data) {
        const d = statsRes.data;
        setStats({
          totalUsers: d.totalUsers ?? d.total_users ?? 0,
          activeOffices: d.activeOffices ?? d.active_offices ?? 0,
          pendingOrders: d.pendingOrders ?? d.pending_orders ?? 0,
          monthlyTokensDistributed: d.monthlyTokensDistributed ?? d.monthly_tokens_distributed ?? 0,
          cycleData: d.cycleData || null,
          activeCycleLabel: d.active_cycle_label ?? null,
          cycleStatus: d.cycle_status || 'unscheduled',
        });

      }
    } catch (err) {
      if (signal?.aborted || err.code === 'ERR_CANCELED') return;
      console.error('Failed to load executive dashboard:', err);
      toast.error('Failed to load dashboard data. Please try again.');
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadDashboard(false, controller.signal);
    return () => controller.abort();
  }, [loadDashboard]);

  const quickActions = [
    {
      title: 'User Accounts',
      desc: 'Employees, guests & permissions',
      icon: Users,
      to: '/admin/users',
      color: 'text-blue-600 bg-blue-50 border-blue-200',
    },
    {
      title: 'Menu Items',
      desc: 'Dishes, pricing & availability',
      icon: UtensilsCrossed,
      to: '/staff/menu',
      color: 'text-emerald-600 bg-emerald-50 border-emerald-200',
    },
    {
      title: 'Order Station',
      desc: 'Live orders & status tracker',
      icon: ShoppingBag,
      to: '/staff/orders',
      color: 'text-amber-600 bg-amber-50 border-amber-200',
    },
    {
      title: 'Token Allocation',
      desc: 'Shift quotas & schedule cycles',
      icon: Coins,
      to: '/admin/tokens',
      color: 'text-purple-600 bg-purple-50 border-purple-200',
    },
    {
      title: 'Reports & Ledger',
      desc: 'Cafeteria transaction audits',
      icon: FileText,
      to: '/staff-admin/dashboard',
      color: 'text-slate-600 bg-slate-100 border-slate-200',
    },
  ];

  const todayLabel = new Date().toLocaleDateString('en-US', {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    year: 'numeric'
  });

  return (
    <div className="space-y-6 sm:space-y-8 animate-fadeIn">
      {/* Top Header / Welcome */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 pb-2 border-b border-slate-200/80">
        <div>
          <div className="flex items-center space-x-2.5">
            <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">
              Admin Dashboard
            </h1>
            <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-cobalt-50 text-cobalt-700 border border-cobalt-200">
              <Sparkles className="w-3 h-3 mr-1" />
              Executive Overview
            </span>
          </div>
          <p className="text-sm text-slate-500 mt-1 flex items-center space-x-2">
            <Calendar className="w-3.5 h-3.5 text-slate-400" />
            <span>{todayLabel}</span>
            {(stats.activeCycleLabel || stats.cycleStatus === 'unscheduled') && (
              <>
                <span>•</span>
                <span className="font-medium text-slate-600">
                  {stats.activeCycleLabel ? `Cycle: ${stats.activeCycleLabel}` : 'Cycle: Unscheduled'}
                </span>
              </>
            )}
          </p>
        </div>

        <div className="flex items-center space-x-3">
          <button
            type="button"
            onClick={() => loadDashboard(true)}
            disabled={loading || refreshing}
            className="inline-flex items-center px-3.5 py-2 rounded-xl text-xs sm:text-sm font-semibold text-slate-700 bg-white hover:bg-slate-50 border border-slate-200 shadow-sm active:scale-95 transition-all disabled:opacity-50"
            title="Refresh dashboard metrics"
          >
            <RotateCcw className={`w-3.5 h-3.5 mr-1.5 ${refreshing ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Top-Level Metric Cards (KPI Cards) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 sm:gap-5">
        {/* Metric 1: Total Users */}
        <div
          onClick={() => navigate('/admin/users')}
          className="group cursor-pointer bg-white rounded-2xl p-5 border border-slate-200/80 shadow-sm hover:shadow-md hover:border-cobalt-300 transition-all"
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Total Users
            </span>
            <div className="w-10 h-10 rounded-xl bg-cobalt-50 text-cobalt-600 flex items-center justify-center group-hover:scale-105 transition-transform">
              <Users className="w-5 h-5" />
            </div>
          </div>
          <div className="mt-3">
            <span className="text-2xl sm:text-3xl font-extrabold text-slate-900 tracking-tight">
              {loading ? '—' : Number(stats.totalUsers).toLocaleString()}
            </span>
          </div>
          <div className="mt-2 text-xs text-slate-500 flex items-center justify-between">
            <span>Registered System Diners & Staff</span>
            <ChevronRight className="w-3.5 h-3.5 text-slate-400 group-hover:text-cobalt-600 group-hover:translate-x-0.5 transition-all" />
          </div>
        </div>

        {/* Metric 2: Active Offices */}
        <div
          onClick={() => navigate('/admin/users')}
          className="group cursor-pointer bg-white rounded-2xl p-5 border border-slate-200/80 shadow-sm hover:shadow-md hover:border-emerald-300 transition-all"
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Active Offices
            </span>
            <div className="w-10 h-10 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center group-hover:scale-105 transition-transform">
              <Building2 className="w-5 h-5" />
            </div>
          </div>
          <div className="mt-3">
            <span className="text-2xl sm:text-3xl font-extrabold text-slate-900 tracking-tight">
              {loading ? '—' : Number(stats.activeOffices).toLocaleString()}
            </span>
          </div>
          <div className="mt-2 text-xs text-slate-500 flex items-center justify-between">
            <span>Operational Campus Locations</span>
            <ChevronRight className="w-3.5 h-3.5 text-slate-400 group-hover:text-emerald-600 group-hover:translate-x-0.5 transition-all" />
          </div>
        </div>

        {/* Metric 3: Pending Orders */}
        <div
          onClick={() => navigate('/staff/orders?status=pending')}
          className="group cursor-pointer bg-white rounded-2xl p-5 border border-slate-200/80 shadow-sm hover:shadow-md hover:border-amber-300 transition-all"
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Pending Orders
            </span>
            <div className="w-10 h-10 rounded-xl bg-amber-50 text-amber-600 flex items-center justify-center group-hover:scale-105 transition-transform">
              <Clock className="w-5 h-5" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline space-x-2">
            <span className="text-2xl sm:text-3xl font-extrabold text-slate-900 tracking-tight">
              {loading ? '—' : Number(stats.pendingOrders).toLocaleString()}
            </span>
            {stats.pendingOrders > 0 && (
              <span className="text-xs font-bold text-amber-600 animate-pulse">Action needed</span>
            )}
          </div>
          <div className="mt-2 text-xs text-slate-500 flex items-center justify-between">
            <span>Awaiting Preparation</span>
            <ChevronRight className="w-3.5 h-3.5 text-slate-400 group-hover:text-amber-600 group-hover:translate-x-0.5 transition-all" />
          </div>
        </div>

        {/* Metric 4: Monthly Tokens Distributed */}
        <div
          onClick={() => navigate('/admin/tokens')}
          className="group cursor-pointer bg-white rounded-2xl p-5 border border-slate-200/80 shadow-sm hover:shadow-md hover:border-purple-300 transition-all"
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Monthly Tokens Distributed
            </span>
            <div className="w-10 h-10 rounded-xl bg-purple-50 text-purple-600 flex items-center justify-center group-hover:scale-105 transition-transform">
              <Coins className="w-5 h-5" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline space-x-2">
            <span className="text-2xl sm:text-3xl font-extrabold text-slate-900 tracking-tight">
              {loading ? '—' : Number(stats.monthlyTokensDistributed).toLocaleString()}
            </span>
            <span className="text-xs font-bold text-slate-600 uppercase">Tokens</span>
          </div>
          <div className="mt-2 text-xs text-slate-500 flex items-center justify-between">
            <span>Active Cycle Token Volume</span>
            <ChevronRight className="w-3.5 h-3.5 text-slate-400 group-hover:text-purple-600 group-hover:translate-x-0.5 transition-all" />
          </div>
        </div>
      </div>

      {/* Quick Actions */}
      <div className="bg-white rounded-2xl p-5 sm:p-6 border border-slate-200/80 shadow-sm space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-base sm:text-lg font-bold text-slate-900 flex items-center space-x-2">
            <ShieldCheck className="w-5 h-5 text-cobalt-600" />
            <span>Quick Navigation</span>
          </h2>
          <span className="text-xs text-slate-400">Direct station shortcuts</span>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
          {quickActions.map((action) => {
            const Icon = action.icon;
            return (
              <button
                key={action.title}
                type="button"
                onClick={() => navigate(action.to)}
                className="group flex flex-col items-start p-3.5 rounded-xl border border-slate-200/80 bg-slate-50/50 hover:bg-white hover:border-cobalt-400 hover:shadow-sm transition-all text-left"
              >
                <div className={`w-8 h-8 rounded-lg flex items-center justify-center mb-2.5 border ${action.color} group-hover:scale-105 transition-transform`}>
                  <Icon className="w-4 h-4" />
                </div>
                <span className="text-xs sm:text-sm font-bold text-slate-900 group-hover:text-cobalt-700 transition-colors">
                  {action.title}
                </span>
                <span className="text-[11px] text-slate-500 line-clamp-1 mt-0.5">
                  {action.desc}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <RoleExportCenter compact />
    </div>
  );
};

export default AdminDashboard;
