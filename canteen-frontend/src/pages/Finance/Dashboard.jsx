import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  ArrowDownRight,
  ArrowUpRight,
  Building2,
  CheckCircle2,
  Clock3,
  Download,
  ExternalLink,
  FileSpreadsheet,
  FileText,
  Filter,
  Receipt,
  RefreshCw,
  Search,
  Wallet,
  XCircle,
} from 'lucide-react';
import { toast } from 'react-toastify';
import { claimsAPI, financeAPI } from '../../utils/api';
import { useAuth } from '../../context/AuthContext';
import { useOffice } from '../../context/OfficeContext';
import { downloadAuthenticatedExport } from '../../utils/exportFile';
import Modal from '../../components/Modal';
import StatusBadge from '../../components/StatusBadge';

const CLAIM_FILTER_TABS = [
  { id: 'pending', label: 'Pending Approval' },
  { id: 'approved', label: 'Approved (Ready to Pay)' },
  { id: 'paid', label: 'Paid' },
  { id: 'rejected', label: 'Rejected' },
  { id: 'all', label: 'All Claims' },
];

const LEDGER_TYPES = [
  { id: 'all', label: 'All Types' },
  { id: 'manual_payment', label: 'Token Allocations' },
  { id: 'top_up', label: 'Ad-Hoc Top-Ups' },
  { id: 'order_debit', label: 'Order Debits' },
  { id: 'expense_claim', label: 'Expense Claims' },
  { id: 'refund', label: 'Refunds / Reversals' },
];

const normalizeStatus = (status) => (status === 'pending_admin' ? 'pending' : status);

const formatMoney = (amount) =>
  `₹${Number(amount || 0).toLocaleString('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

export default function FinanceDashboard() {
  const { user } = useAuth();
  const { selectedOfficeId } = useOffice();
  const isSuperAdmin = Boolean(user?.role === 'super_admin' || user?.is_superuser);
  const canManageClaims = Boolean(isSuperAdmin || user?.role === 'finance');

  // Active view tab: 'claims' | 'ledger'
  const [activeView, setActiveView] = useState('claims');

  // KPI Overview
  const [overview, setOverview] = useState(null);
  const [loadingOverview, setLoadingOverview] = useState(true);

  // Claims state
  const [claimStatusFilter, setClaimStatusFilter] = useState('pending');
  const [claims, setClaims] = useState([]);
  const [loadingClaims, setLoadingClaims] = useState(true);
  const [claimsError, setClaimsError] = useState(null);

  // Ledger state
  const [transactions, setTransactions] = useState([]);
  const [loadingTransactions, setLoadingTransactions] = useState(false);
  const [ledgerTypeFilter, setLedgerTypeFilter] = useState('all');
  const [ledgerSearch, setLedgerSearch] = useState('');

  // Modals for Finance Actions
  const [approveTarget, setApproveTarget] = useState(null);
  const [approveAmount, setApproveAmount] = useState('');
  const [approveRemarks, setApproveRemarks] = useState('');

  const [rejectTarget, setRejectTarget] = useState(null);
  const [rejectRemarks, setRejectRemarks] = useState('');

  const [payTarget, setPayTarget] = useState(null);
  const [paymentUtr, setPaymentUtr] = useState('');
  const [paymentMode, setPaymentMode] = useState('bank_transfer');
  const [paymentRemarks, setPaymentRemarks] = useState('');

  const [actionLoading, setActionLoading] = useState(false);

  const officeParams = useMemo(() => {
    return isSuperAdmin && selectedOfficeId && selectedOfficeId !== 'all'
      ? { office_id: selectedOfficeId }
      : {};
  }, [isSuperAdmin, selectedOfficeId]);

  // Load KPI overview
  const loadOverview = useCallback(async (signal) => {
    setLoadingOverview(true);
    try {
      const { data } = await financeAPI.getOverview(officeParams, { signal });
      setOverview(data);
    } catch (error) {
      if (!signal?.aborted && error.code !== 'ERR_CANCELED') {
        toast.error('Could not load finance KPI metrics.');
      }
    } finally {
      if (!signal?.aborted) setLoadingOverview(false);
    }
  }, [officeParams]);

  const loadClaims = useCallback(async (signal) => {
    setLoadingClaims(true);
    try {
      const response = await claimsAPI.list(officeParams, { signal });
      const results = response.data?.results || response.data || [];
      setClaims(Array.isArray(results) ? results : []);
      setClaimsError(null);
    } catch (error) {
      if (signal?.aborted || error.code === 'ERR_CANCELED') return;
      setClaimsError(error);
    } finally {
      if (!signal?.aborted) setLoadingClaims(false);
    }
  }, [officeParams]);

  useEffect(() => {
    const controller = new AbortController();
    loadClaims(controller.signal);
    return () => controller.abort();
  }, [loadClaims]);

  useEffect(() => {
    if (claimsError) {
      toast.error(claimsError.response?.data?.detail || 'Could not load claims approval queue.');
    }
  }, [claimsError]);

  // Load Ledger
  const loadLedger = useCallback(async (signal) => {
    setLoadingTransactions(true);
    try {
      const params = { ...officeParams };
      if (ledgerTypeFilter !== 'all') params.transaction_type = ledgerTypeFilter;
      if (ledgerSearch.trim()) params.search = ledgerSearch.trim();
      const response = await financeAPI.getTransactions(params, { signal });
      const results = response.data?.results || response.data || [];
      setTransactions(Array.isArray(results) ? results : []);
    } catch {
      if (!signal?.aborted) toast.error('Could not load financial transactions.');
    } finally {
      if (!signal?.aborted) setLoadingTransactions(false);
    }
  }, [officeParams, ledgerTypeFilter, ledgerSearch]);

  const refreshAll = useCallback(() => {
    loadOverview();
    loadClaims();
    if (activeView === 'ledger') loadLedger();
  }, [loadOverview, loadClaims, loadLedger, activeView]);

  useEffect(() => {
    const controller = new AbortController();
    loadOverview(controller.signal);
    return () => controller.abort();
  }, [loadOverview]);

  useEffect(() => {
    if (activeView === 'ledger') {
      const controller = new AbortController();
      loadLedger(controller.signal);
      return () => controller.abort();
    }
    return undefined;
  }, [activeView, loadLedger]);

  // Filtered Claims
  const filteredClaims = useMemo(() => {
    if (claimStatusFilter === 'all') return claims;
    return claims.filter((claim) => normalizeStatus(claim.status) === claimStatusFilter);
  }, [claims, claimStatusFilter]);

  // Handle Approve Claim
  const handleApprove = async (e) => {
    e.preventDefault();
    if (!canManageClaims || !approveTarget) return;

    setActionLoading(true);
    try {
      const payload = {
        action: 'approve',
        approved_amount: approveAmount ? Number(approveAmount) : Number(approveTarget.total_amount_inr),
        finance_remarks: approveRemarks.trim(),
      };
      await claimsAPI.review(approveTarget.id, payload);
      toast.success(`Claim ${approveTarget.claim_number} approved successfully.`);
      setApproveTarget(null);
      setApproveAmount('');
      setApproveRemarks('');
      refreshAll();
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Could not approve claim.');
    } finally {
      setActionLoading(false);
    }
  };

  // Handle Reject Claim
  const handleReject = async (e) => {
    e.preventDefault();
    if (!canManageClaims || !rejectTarget) return;
    if (!rejectRemarks.trim()) {
      toast.error('Please enter a rejection remark.');
      return;
    }

    setActionLoading(true);
    try {
      const payload = {
        action: 'reject',
        finance_remarks: rejectRemarks.trim(),
      };
      await claimsAPI.review(rejectTarget.id, payload);
      toast.success(`Claim ${rejectTarget.claim_number} rejected.`);
      setRejectTarget(null);
      setRejectRemarks('');
      refreshAll();
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Could not reject claim.');
    } finally {
      setActionLoading(false);
    }
  };

  // Handle Mark Claim as Paid
  const handleMarkPaid = async (e) => {
    e.preventDefault();
    if (!canManageClaims || !payTarget) return;
    if (!paymentUtr.trim()) {
      toast.error('Payment Reference (UTR / Bank Transaction ID) is required.');
      return;
    }

    setActionLoading(true);
    try {
      const payload = {
        payment_reference: paymentUtr.trim(),
        payment_mode: paymentMode,
        finance_remarks: paymentRemarks.trim(),
      };
      await claimsAPI.markPaid(payTarget.id, payload);
      toast.success(`Claim ${payTarget.claim_number} marked as Paid.`);
      setPayTarget(null);
      setPaymentUtr('');
      setPaymentRemarks('');
      refreshAll();
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Could not mark claim as paid.');
    } finally {
      setActionLoading(false);
    }
  };

  // Export Excel Handlers
  const handleExportLedger = async () => {
    try {
      toast.info('Generating Finance Ledger Report (.xlsx)...');
      await downloadAuthenticatedExport(
        '/exports/financial_ledger/',
        { format: 'xlsx', ...officeParams },
        'finance_ledger_report.xlsx'
      );
      toast.success('Finance report downloaded successfully.');
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Could not download finance report.');
    }
  };

  const handleExportClaims = async () => {
    try {
      toast.info('Generating Claims Report (.xlsx)...');
      await downloadAuthenticatedExport(
        '/exports/grocery_claims/',
        { format: 'xlsx', status: claimStatusFilter, ...officeParams },
        'claims_report.xlsx'
      );
      toast.success('Claims report downloaded successfully.');
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Could not download claims report.');
    }
  };

  return (
    <div className="space-y-6 pb-16">
      {/* Top Header Bar */}
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <div className="flex items-center gap-2">
            <span className="rounded-md bg-emerald-50 px-2 py-0.5 text-[11px] font-bold uppercase tracking-wider text-emerald-800">
              Corporate Finance &amp; Accounting
            </span>
            {user?.office_name && !isSuperAdmin && (
              <span className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                <Building2 size={11} />
                {user.office_name}
              </span>
            )}
          </div>
          <h1 className="mt-1 text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">
            Finance &amp; Claims Hub
          </h1>
          <p className="mt-1 text-xs text-slate-500 sm:text-sm">
            Review procurement claims, approve payouts, and audit cafeteria ledger transactions.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={refreshAll}
            disabled={loadingOverview || loadingClaims || loadingTransactions}
            className="inline-flex min-h-10 items-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 text-xs font-semibold text-slate-700 shadow-xs hover:bg-slate-50 disabled:opacity-60"
            title="Refresh Data"
          >
            <RefreshCw
              size={14}
              className={loadingOverview || loadingClaims || loadingTransactions ? 'animate-spin' : ''}
            />
            <span>Refresh</span>
          </button>

          <button
            type="button"
            onClick={handleExportLedger}
            className="inline-flex min-h-10 items-center gap-2 rounded-xl bg-emerald-600 px-4 text-xs font-bold text-white shadow-xs hover:bg-emerald-700 focus:outline-hidden"
          >
            <FileSpreadsheet size={15} />
            <span>Export Finance Report (.xlsx)</span>
          </button>
        </div>
      </header>

      {/* Section 1 — Top Financial KPI Strip */}
      <section className="grid grid-cols-2 gap-3 sm:grid-cols-4 sm:gap-4">
        {/* Total Token Spend */}
        <article className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xs">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
              Total Token Spend (Cycle)
            </p>
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
              <Wallet size={16} />
            </span>
          </div>
          <p className="mt-2 text-2xl font-black text-slate-900">
            {Number(overview?.total_token_spend || overview?.total_revenue_tokens || 0).toLocaleString()}
          </p>
          <p className="mt-0.5 text-xs text-slate-500">
            ≈ {formatMoney(overview?.total_revenue_inr || 0)} order volume
          </p>
        </article>

        {/* Pending Claims Count & Amount */}
        <article className="rounded-2xl border border-amber-200/80 bg-white p-4 shadow-xs">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-bold uppercase tracking-wider text-amber-700">
              Pending Approval
            </p>
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-amber-50 text-amber-600">
              <Clock3 size={16} />
            </span>
          </div>
          <p className="mt-2 text-2xl font-black text-amber-900">
            {overview?.pending_claims_count ?? 0}
          </p>
          <p className="mt-0.5 text-xs font-semibold text-amber-700">
            {formatMoney(overview?.pending_claims_amount || 0)}
          </p>
        </article>

        {/* Approved Awaiting Payout */}
        <article className="rounded-2xl border border-blue-200/80 bg-white p-4 shadow-xs">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-bold uppercase tracking-wider text-blue-700">
              Approved (Awaiting Payout)
            </p>
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-50 text-blue-600">
              <CheckCircle2 size={16} />
            </span>
          </div>
          <p className="mt-2 text-2xl font-black text-blue-900">
            {overview?.approved_claims_count ?? overview?.pending_payout_count ?? 0}
          </p>
          <p className="mt-0.5 text-xs font-semibold text-blue-700">
            {formatMoney(overview?.approved_claims_amount || overview?.pending_payout_inr || 0)}
          </p>
        </article>

        {/* Total Paid Out (INR) */}
        <article className="rounded-2xl border border-emerald-200/80 bg-white p-4 shadow-xs">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-bold uppercase tracking-wider text-emerald-700">
              Total Paid Out (INR)
            </p>
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-50 text-emerald-600">
              <Receipt size={16} />
            </span>
          </div>
          <p className="mt-2 text-2xl font-black text-emerald-900">
            {formatMoney(overview?.paid_claims_amount || overview?.settled_claims_inr || 0)}
          </p>
          <p className="mt-0.5 text-xs text-emerald-700/80">
            {overview?.paid_claims_count ?? overview?.settled_claims_count ?? 0} settled claims
          </p>
        </article>
      </section>

      {/* In-Page Navigation: Claims Queue vs Ledger Summary */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
        <div className="inline-flex rounded-xl bg-slate-100 p-1" role="tablist">
          <button
            type="button"
            onClick={() => setActiveView('claims')}
            className={`flex items-center gap-2 rounded-lg px-4 py-2 text-xs font-bold transition-all ${
              activeView === 'claims'
                ? 'bg-white text-indigo-700 shadow-xs'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Receipt size={15} />
            <span>Claims Approval &amp; Payout Queue</span>
            {overview?.pending_claims_count ? (
              <span className="ml-1 rounded-full bg-amber-500 px-1.5 py-0.2 text-[10px] text-white">
                {overview.pending_claims_count}
              </span>
            ) : null}
          </button>

          <button
            type="button"
            onClick={() => setActiveView('ledger')}
            className={`flex items-center gap-2 rounded-lg px-4 py-2 text-xs font-bold transition-all ${
              activeView === 'ledger'
                ? 'bg-white text-emerald-700 shadow-xs'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <FileSpreadsheet size={15} />
            <span>Token &amp; Order Financial Ledger</span>
          </button>
        </div>

        {activeView === 'claims' && (
          <button
            type="button"
            onClick={handleExportClaims}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Download size={13} />
            <span>Export Claims (.xlsx)</span>
          </button>
        )}
      </div>

      {/* Section 2 — Claims Approval & Payout Queue */}
      {activeView === 'claims' && (
        <section className="overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-xs">
          {/* Claim Filter Pills */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 p-4">
            <div className="flex flex-wrap gap-1 rounded-xl bg-slate-100 p-1">
              {CLAIM_FILTER_TABS.map((tab) => {
                const active = claimStatusFilter === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => setClaimStatusFilter(tab.id)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all ${
                      active
                        ? 'bg-white text-slate-900 shadow-xs'
                        : 'text-slate-600 hover:text-slate-900'
                    }`}
                  >
                    {tab.label}
                  </button>
                );
              })}
            </div>

            <p className="text-xs font-medium text-slate-500">
              Showing <span className="font-bold text-slate-800">{filteredClaims.length}</span> claims
            </p>
          </div>

          {/* Claims Table */}
          <div className="overflow-x-auto">
            <table className="w-full min-w-[950px] text-left text-sm">
              <thead className="bg-slate-50/75 text-[11px] font-bold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-4 py-3.5">Claim ID &amp; Date</th>
                  <th className="px-4 py-3.5">Campus &amp; Submitter</th>
                  <th className="px-4 py-3.5">Expense Title</th>
                  <th className="px-4 py-3.5 text-right">Requested</th>
                  <th className="px-4 py-3.5 text-right">Approved / Paid</th>
                  <th className="px-4 py-3.5 text-center">Status</th>
                  <th className="px-4 py-3.5">UTR / Remarks</th>
                  <th className="px-4 py-3.5 text-center">Receipt</th>
                  <th className="px-4 py-3.5 text-center">Finance Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-xs text-slate-700">
                {loadingClaims ? (
                  <tr>
                    <td colSpan="9" className="px-4 py-12 text-center text-slate-500">
                      <RefreshCw size={20} className="mx-auto mb-2 animate-spin text-slate-400" />
                      Loading claims queue...
                    </td>
                  </tr>
                ) : filteredClaims.length === 0 ? (
                  <tr>
                    <td colSpan="9" className="px-4 py-12 text-center text-slate-500">
                      <CheckCircle2 size={24} className="mx-auto mb-2 text-emerald-400" />
                      No claims found in this status queue.
                    </td>
                  </tr>
                ) : (
                  filteredClaims.map((claim) => {
                    const isPending = claim.status === 'pending' || claim.status === 'pending_admin';
                    const isApproved = claim.status === 'approved';
                    const isPaid = claim.status === 'paid';

                    return (
                      <tr key={claim.id} className="hover:bg-slate-50/60">
                        <td className="px-4 py-3.5">
                          <p className="font-mono font-bold text-slate-900">{claim.claim_number}</p>
                          <p className="mt-0.5 text-[11px] text-slate-400">
                            {claim.created_at
                              ? new Date(claim.created_at).toLocaleDateString('en-IN')
                              : '—'}
                          </p>
                        </td>

                        <td className="px-4 py-3.5">
                          <p className="font-medium text-slate-900">{claim.office_name || '—'}</p>
                          <p className="mt-0.5 text-[11px] text-slate-500">
                            {claim.submitted_by_name || 'Staff Admin'}
                          </p>
                        </td>

                        <td className="px-4 py-3.5">
                          <p className="font-semibold text-slate-900">{claim.title}</p>
                          {claim.bill_date && (
                            <p className="mt-0.5 text-[11px] text-slate-500">
                              Bill: {claim.bill_date}
                            </p>
                          )}
                        </td>

                        <td className="px-4 py-3.5 text-right font-mono font-semibold text-slate-700 whitespace-nowrap">
                          {formatMoney(claim.requested_amount_inr || claim.total_amount_inr)}
                        </td>

                        <td className="px-4 py-3.5 text-right font-mono font-bold text-slate-900 whitespace-nowrap">
                          {isApproved || isPaid ? formatMoney(claim.total_amount_inr) : '—'}
                        </td>

                        <td className="px-4 py-3.5 text-center whitespace-nowrap">
                          <StatusBadge status={claim.status} />
                        </td>

                        <td className="px-4 py-3.5 max-w-[200px]">
                          {claim.payment_reference ? (
                            <div>
                              <span className="rounded-md bg-emerald-50 px-2 py-0.5 font-mono text-[11px] font-bold text-emerald-800">
                                {claim.payment_reference}
                              </span>
                              {claim.finance_remarks && (
                                <p className="mt-1 line-clamp-1 text-[11px] text-slate-500">
                                  {claim.finance_remarks}
                                </p>
                              )}
                            </div>
                          ) : claim.finance_remarks || claim.admin_remarks ? (
                            <p className="line-clamp-2 text-[11px] text-slate-600">
                              {claim.finance_remarks || claim.admin_remarks}
                            </p>
                          ) : (
                            <span className="text-slate-400">—</span>
                          )}
                        </td>

                        <td className="px-4 py-3.5 text-center whitespace-nowrap">
                          {claim.receipt_url || claim.receipt_file ? (
                            <a
                              href={claim.receipt_url || claim.receipt_file}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 rounded-lg bg-slate-100 px-2.5 py-1 text-xs font-semibold text-indigo-700 hover:bg-indigo-50"
                            >
                              <ExternalLink size={12} />
                              <span>View</span>
                            </a>
                          ) : (
                            <span className="text-slate-400">—</span>
                          )}
                        </td>

                        <td className="px-4 py-3.5 text-center whitespace-nowrap">
                          {canManageClaims && isPending && (
                            <div className="flex items-center justify-center gap-1.5">
                              <button
                                type="button"
                                onClick={() => {
                                  setApproveTarget(claim);
                                  setApproveAmount(String(claim.total_amount_inr || claim.requested_amount_inr || ''));
                                  setApproveRemarks('');
                                }}
                                className="rounded-lg bg-indigo-600 px-2.5 py-1.5 text-xs font-bold text-white hover:bg-indigo-700"
                              >
                                Accept / Approve
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  setRejectTarget(claim);
                                  setRejectRemarks('');
                                }}
                                className="rounded-lg bg-rose-50 px-2.5 py-1.5 text-xs font-bold text-rose-700 hover:bg-rose-100"
                              >
                                Reject
                              </button>
                            </div>
                          )}

                          {canManageClaims && isApproved && (
                            <button
                              type="button"
                              onClick={() => {
                                setPayTarget(claim);
                                setPaymentUtr('');
                                setPaymentMode('bank_transfer');
                                setPaymentRemarks('');
                              }}
                              className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-emerald-700 shadow-xs"
                            >
                              Mark as Paid
                            </button>
                          )}

                          {isPaid && (
                            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-700">
                              <CheckCircle2 size={13} />
                              Settled
                            </span>
                          )}

                          {claim.status === 'rejected' && (
                            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-rose-600">
                              <XCircle size={13} />
                              Rejected
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Section 3 — Token Distribution & Ledger Summary */}
      {activeView === 'ledger' && (
        <section className="space-y-4">
          <div className="overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-xs">
            {/* Filters Bar */}
            <div className="flex flex-col justify-between gap-3 border-b border-slate-100 p-4 sm:flex-row sm:items-center">
              <div className="flex flex-wrap items-center gap-1 rounded-xl bg-slate-100 p-1">
                {LEDGER_TYPES.map((type) => {
                  const active = ledgerTypeFilter === type.id;
                  return (
                    <button
                      key={type.id}
                      type="button"
                      onClick={() => setLedgerTypeFilter(type.id)}
                      className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all ${
                        active
                          ? 'bg-white text-slate-900 shadow-xs'
                          : 'text-slate-600 hover:text-slate-900'
                      }`}
                    >
                      {type.label}
                    </button>
                  );
                })}
              </div>

              <div className="flex items-center gap-2">
                <div className="relative">
                  <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
                  <input
                    type="text"
                    value={ledgerSearch}
                    onChange={(e) => setLedgerSearch(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && loadLedger()}
                    placeholder="Search user, order, UTR..."
                    className="w-48 rounded-xl border border-slate-200 py-1.5 pl-8 pr-3 text-xs text-slate-900 focus:border-indigo-600 focus:outline-hidden sm:w-64"
                  />
                </div>
                <button
                  type="button"
                  onClick={loadLedger}
                  className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  Search
                </button>
              </div>
            </div>

            {/* Ledger Table */}
            <div className="overflow-x-auto">
              <table className="w-full min-w-[900px] text-left text-sm">
                <thead className="bg-slate-50/75 text-[11px] font-bold uppercase tracking-wider text-slate-500">
                  <tr>
                    <th className="px-4 py-3.5">Tx ID &amp; Time</th>
                    <th className="px-4 py-3.5">Diner / Account</th>
                    <th className="px-4 py-3.5">Transaction Type</th>
                    <th className="px-4 py-3.5 text-right">Tokens</th>
                    <th className="px-4 py-3.5 text-right">Amount (INR)</th>
                    <th className="px-4 py-3.5">Reference / Order</th>
                    <th className="px-4 py-3.5">Notes</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 text-xs text-slate-700">
                  {loadingTransactions ? (
                    <tr>
                      <td colSpan="7" className="px-4 py-12 text-center text-slate-500">
                        <RefreshCw size={20} className="mx-auto mb-2 animate-spin text-slate-400" />
                        Loading ledger transactions...
                      </td>
                    </tr>
                  ) : transactions.length === 0 ? (
                    <tr>
                      <td colSpan="7" className="px-4 py-12 text-center text-slate-500">
                        <FileSpreadsheet size={24} className="mx-auto mb-2 text-slate-300" />
                        No ledger transactions found matching this filter.
                      </td>
                    </tr>
                  ) : (
                    transactions.map((tx) => {
                      const isCredit = ['manual_payment', 'top_up', 'refund'].includes(tx.transaction_type);
                      const isDebit = tx.transaction_type === 'order_debit';

                      return (
                        <tr key={tx.id} className="hover:bg-slate-50/60">
                          <td className="px-4 py-3.5 whitespace-nowrap">
                            <span className="font-mono font-bold text-slate-900">#TX-{tx.id}</span>
                            <p className="mt-0.5 text-[11px] text-slate-400">
                              {tx.created_at
                                ? new Date(tx.created_at).toLocaleString('en-IN', {
                                    day: 'numeric',
                                    month: 'short',
                                    hour: '2-digit',
                                    minute: '2-digit',
                                  })
                                : '—'}
                            </p>
                          </td>

                          <td className="px-4 py-3.5">
                            <p className="font-semibold text-slate-900">
                              {tx.user_username || tx.user_id || 'System'}
                            </p>
                            {tx.diner_badge_id && (
                              <p className="text-[11px] text-slate-400">Badge: {tx.diner_badge_id}</p>
                            )}
                          </td>

                          <td className="px-4 py-3.5 whitespace-nowrap">
                            <span
                              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                                isDebit
                                  ? 'bg-rose-50 text-rose-700'
                                  : isCredit
                                  ? 'bg-emerald-50 text-emerald-700'
                                  : 'bg-slate-100 text-slate-700'
                              }`}
                            >
                              {isDebit && <ArrowDownRight size={12} />}
                              {isCredit && <ArrowUpRight size={12} />}
                              {tx.transaction_type_display || tx.transaction_type}
                            </span>
                          </td>

                          <td className="px-4 py-3.5 text-right font-mono font-bold whitespace-nowrap">
                            <span className={isDebit ? 'text-rose-600' : isCredit ? 'text-emerald-600' : 'text-slate-800'}>
                              {isDebit ? '-' : isCredit ? '+' : ''}
                              {tx.amount_tokens} tk
                            </span>
                          </td>

                          <td className="px-4 py-3.5 text-right font-mono text-slate-700 whitespace-nowrap">
                            {formatMoney(tx.amount_inr)}
                          </td>

                          <td className="px-4 py-3.5 font-mono text-[11px] text-slate-600">
                            {tx.order_number ? (
                              <span className="rounded-md bg-slate-100 px-1.5 py-0.5 text-slate-800">
                                {tx.order_number}
                              </span>
                            ) : tx.payment_reference ? (
                              <span className="rounded-md bg-emerald-50 px-1.5 py-0.5 font-bold text-emerald-800">
                                {tx.payment_reference}
                              </span>
                            ) : (
                              '—'
                            )}
                          </td>

                          <td className="px-4 py-3.5 max-w-[220px] text-[11px] text-slate-500">
                            <p className="line-clamp-2">{tx.notes || '—'}</p>
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      )}

      {/* Modal: Approve Claim */}
      {approveTarget && (
        <Modal
          isOpen
          onClose={() => setApproveTarget(null)}
          title="Approve Procurement Claim"
          subtitle={`Review and set approved reimbursement amount for ${approveTarget.claim_number}.`}
          maxWidth="max-w-md"
        >
          <form onSubmit={handleApprove} className="space-y-4">
            <div className="rounded-xl bg-slate-50 p-3 text-xs space-y-1.5 border border-slate-200">
              <div className="flex justify-between">
                <span className="text-slate-500">Claim Title:</span>
                <span className="font-bold text-slate-900">{approveTarget.title}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Submitted Amount:</span>
                <span className="font-mono font-bold text-slate-900">
                  {formatMoney(approveTarget.requested_amount_inr || approveTarget.total_amount_inr)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Submitted By:</span>
                <span className="text-slate-800">{approveTarget.submitted_by_name} ({approveTarget.office_name})</span>
              </div>
            </div>

            <div className="space-y-1">
              <label className="block text-xs font-semibold text-slate-700">
                Approved Amount (INR) <span className="text-rose-500">*</span>
              </label>
              <input
                required
                type="number"
                step="0.01"
                min="0.01"
                value={approveAmount}
                onChange={(e) => setApproveAmount(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono text-slate-900 focus:border-indigo-600 focus:outline-hidden"
              />
              <p className="text-[11px] text-slate-400">
                You can adjust the approved amount to match verified receipt totals.
              </p>
            </div>

            <div className="space-y-1">
              <label className="block text-xs font-semibold text-slate-700">
                Finance Remarks / Verification Notes
              </label>
              <textarea
                rows="2"
                value={approveRemarks}
                onChange={(e) => setApproveRemarks(e.target.value)}
                placeholder="e.g. Verified with attached supermarket tax invoice."
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-indigo-600 focus:outline-hidden"
              />
            </div>

            <div className="flex justify-end gap-2.5 border-t border-slate-100 pt-4">
              <button
                type="button"
                onClick={() => setApproveTarget(null)}
                className="rounded-xl px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={actionLoading}
                className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-bold text-white shadow-xs hover:bg-indigo-700 disabled:opacity-60"
              >
                {actionLoading ? 'Approving...' : 'Confirm Approval'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {/* Modal: Reject Claim */}
      {rejectTarget && (
        <Modal
          isOpen
          onClose={() => setRejectTarget(null)}
          title="Reject Procurement Claim"
          subtitle={`Provide a mandatory remark explaining the reason for rejection.`}
          maxWidth="max-w-md"
        >
          <form onSubmit={handleReject} className="space-y-4">
            <div className="rounded-xl bg-rose-50 p-3 text-xs border border-rose-200 text-rose-900 flex items-start gap-2">
              <AlertCircle size={16} className="shrink-0 mt-0.5" />
              <span>
                Rejecting claim <strong>{rejectTarget.claim_number}</strong> ({formatMoney(rejectTarget.total_amount_inr)}).
                This action is final and the submitter will be notified.
              </span>
            </div>

            <div className="space-y-1">
              <label className="block text-xs font-semibold text-slate-700">
                Rejection Reason <span className="text-rose-500">*</span>
              </label>
              <textarea
                required
                rows="3"
                value={rejectRemarks}
                onChange={(e) => setRejectRemarks(e.target.value)}
                placeholder="e.g. Missing valid tax invoice, items not matching cafeteria procurement policy."
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-rose-600 focus:outline-hidden"
              />
            </div>

            <div className="flex justify-end gap-2.5 border-t border-slate-100 pt-4">
              <button
                type="button"
                onClick={() => setRejectTarget(null)}
                className="rounded-xl px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={actionLoading}
                className="rounded-xl bg-rose-600 px-4 py-2 text-xs font-bold text-white shadow-xs hover:bg-rose-700 disabled:opacity-60"
              >
                {actionLoading ? 'Rejecting...' : 'Confirm Rejection'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {/* Modal: Mark Claim as Paid */}
      {payTarget && (
        <Modal
          isOpen
          onClose={() => setPayTarget(null)}
          title="Disburse / Mark Claim as Paid"
          subtitle={`Record bank disbursement and transaction UTR for ${payTarget.claim_number}.`}
          maxWidth="max-w-md"
        >
          <form onSubmit={handleMarkPaid} className="space-y-4">
            <div className="rounded-xl bg-emerald-50 p-3 text-xs space-y-1.5 border border-emerald-200">
              <div className="flex justify-between">
                <span className="text-emerald-800">Claim:</span>
                <span className="font-bold text-emerald-950">{payTarget.claim_number} - {payTarget.title}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-emerald-800">Approved Payable:</span>
                <span className="font-mono text-base font-black text-emerald-950">
                  {formatMoney(payTarget.total_amount_inr)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-emerald-800">Payee:</span>
                <span className="text-emerald-900">{payTarget.submitted_by_name} ({payTarget.office_name})</span>
              </div>
            </div>

            <div className="space-y-1">
              <label className="block text-xs font-semibold text-slate-700">
                Payment Reference / UTR Number <span className="text-rose-500">*</span>
              </label>
              <input
                required
                value={paymentUtr}
                onChange={(e) => setPaymentUtr(e.target.value)}
                placeholder="e.g. NEFT-TRY-882201 / UPI-REF-449102"
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono text-slate-900 focus:border-emerald-600 focus:outline-hidden"
              />
            </div>

            <div className="space-y-1">
              <label className="block text-xs font-semibold text-slate-700">
                Payment Mode <span className="text-rose-500">*</span>
              </label>
              <select
                value={paymentMode}
                onChange={(e) => setPaymentMode(e.target.value)}
                className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-600 focus:outline-hidden"
              >
                <option value="bank_transfer">Bank Transfer (NEFT / RTGS / IMPS)</option>
                <option value="upi">UPI / Instant Transfer</option>
                <option value="corporate_card">Corporate Card</option>
                <option value="cheque">Bank Cheque</option>
                <option value="petty_cash">Petty Cash</option>
              </select>
            </div>

            <div className="space-y-1">
              <label className="block text-xs font-semibold text-slate-700">
                Finance Remarks
              </label>
              <textarea
                rows="2"
                value={paymentRemarks}
                onChange={(e) => setPaymentRemarks(e.target.value)}
                placeholder="Optional transfer note or internal reference..."
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-emerald-600 focus:outline-hidden"
              />
            </div>

            <div className="flex justify-end gap-2.5 border-t border-slate-100 pt-4">
              <button
                type="button"
                onClick={() => setPayTarget(null)}
                className="rounded-xl px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={actionLoading}
                className="rounded-xl bg-emerald-600 px-4 py-2 text-xs font-bold text-white shadow-xs hover:bg-emerald-700 disabled:opacity-60"
              >
                {actionLoading ? 'Recording Payout...' : 'Mark as Paid'}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}
