import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  CheckCircle2,
  Clock3,
  ExternalLink,
  FileText,
  Plus,
  Receipt,
  RefreshCw,
  UploadCloud,
  XCircle,
} from 'lucide-react';
import { toast } from 'react-toastify';
import { claimsAPI, adminAPI } from '../../utils/api';
import { useAuth } from '../../context/AuthContext';
import { useOffice } from '../../context/OfficeContext';
import Modal from '../../components/Modal';
import StatusBadge from '../../components/StatusBadge';
import { useRealtimeResource } from '../../hooks/useRealtimeResource';

const STATUS_TABS = [
  { id: 'all', label: 'All' },
  { id: 'pending', label: 'Pending Review' },
  { id: 'approved', label: 'Approved' },
  { id: 'paid', label: 'Paid' },
  { id: 'rejected', label: 'Rejected' },
];

const normalizeStatus = (status) => (status === 'pending_admin' ? 'pending' : status);

const formatMoney = (amount) =>
  `₹${Number(amount || 0).toLocaleString('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

export default function StaffClaims() {
  const { user } = useAuth();
  const { selectedOfficeId } = useOffice();
  const role = user?.role;
  const isSuperAdmin = role === 'super_admin';
  const canSubmit = ['staff_admin', 'super_admin'].includes(role);

  const [activeStatus, setActiveStatus] = useState('all');
  const [showSubmitModal, setShowSubmitModal] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  // Office choices for super_admin
  const [offices, setOffices] = useState([]);
  const [claimOfficeId, setClaimOfficeId] = useState('');

  const officeParams = useMemo(() => {
    return isSuperAdmin && selectedOfficeId && selectedOfficeId !== 'all'
      ? { office_id: selectedOfficeId }
      : {};
  }, [isSuperAdmin, selectedOfficeId]);

  const fetchClaims = useCallback(async () => {
    const response = await claimsAPI.list(officeParams);
    const results = response.data?.results || response.data || [];
    return Array.isArray(results) ? results : [];
  }, [officeParams]);
  const {
    data: claimData,
    loading,
    error: claimsError,
    refetch: loadClaims,
  } = useRealtimeResource({
    fetcher: fetchClaims,
    eventTypes: ['claim_updated'],
    deps: [fetchClaims],
    cacheKey: `claims:${user?.id || role}:${selectedOfficeId || 'all'}`,
  });
  const claims = Array.isArray(claimData) ? claimData : [];

  useEffect(() => {
    if (claimsError) {
      toast.error(claimsError.response?.data?.detail || 'Could not load claims.');
    }
  }, [claimsError]);

  useEffect(() => {
    if (isSuperAdmin) {
      adminAPI
        .getFilterOptions()
        .then(({ data }) => {
          const rows = data?.offices || [];
          setOffices(rows);
          if (rows.length > 0 && !claimOfficeId) {
            setClaimOfficeId(String(selectedOfficeId && selectedOfficeId !== 'all' ? selectedOfficeId : rows[0].id));
          }
        })
        .catch((error) => {
          toast.error(error.response?.data?.detail || 'Could not load offices.');
        });
    }
  }, [isSuperAdmin, selectedOfficeId, claimOfficeId]);

  const filteredClaims = useMemo(() => {
    if (activeStatus === 'all') return claims;
    return claims.filter((claim) => normalizeStatus(claim.status) === activeStatus);
  }, [claims, activeStatus]);

  const metrics = useMemo(() => {
    const totalCount = claims.length;
    const pendingCount = claims.filter(
      (c) => c.status === 'pending' || c.status === 'pending_admin'
    ).length;
    const approvedCount = claims.filter((c) => c.status === 'approved').length;
    const paidList = claims.filter((c) => c.status === 'paid');
    const paidCount = paidList.length;
    const paidTotalInr = paidList.reduce((acc, c) => acc + Number(c.total_amount_inr || 0), 0);

    return {
      total: totalCount,
      pending: pendingCount,
      approved: approvedCount,
      paidCount,
      paidTotal: paidTotalInr,
    };
  }, [claims]);

  const handleSubmitClaim = async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);

    if (isSuperAdmin) {
      if (!claimOfficeId) {
        toast.error('Please select an Office.');
        return;
      }
      form.set('office_id', String(claimOfficeId));
    }

    setSubmitting(true);
    try {
      await claimsAPI.create(form);
      toast.success('Claim submitted successfully. Awaiting Finance review.');
      setShowSubmitModal(false);
      await loadClaims();
    } catch (error) {
      const errData = error.response?.data;
      const msg =
        errData?.detail ||
        errData?.total_amount_inr?.[0] ||
        errData?.office_id?.[0] ||
        'Could not submit claim.';
      toast.error(msg);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6 pb-16">
      {/* Header */}
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <div className="flex items-center gap-2">
            <span className="rounded-md bg-indigo-50 px-2 py-0.5 text-[11px] font-bold uppercase tracking-wider text-indigo-700">
              Cafeteria Operations
            </span>
            {user?.office_name && !isSuperAdmin && (
              <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                {user.office_name}
              </span>
            )}
          </div>
          <h1 className="mt-1 text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">
            Grocery &amp; Expense Claims
          </h1>
          <p className="mt-1 text-xs text-slate-500 sm:text-sm">
            Raise cafeteria procurement bills and monitor reimbursement progress from Finance.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={loadClaims}
            disabled={loading}
            className="inline-flex min-h-10 items-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 text-xs font-semibold text-slate-700 shadow-xs hover:bg-slate-50 disabled:opacity-60"
            title="Refresh Claims"
          >
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
            <span>Refresh</span>
          </button>
          {canSubmit && (
            <button
              type="button"
              onClick={() => setShowSubmitModal(true)}
              className="inline-flex min-h-10 items-center gap-2 rounded-xl bg-indigo-600 px-4 text-xs font-bold text-white shadow-xs hover:bg-indigo-700 focus:outline-hidden"
            >
              <Plus size={16} />
              <span>Raise New Claim</span>
            </button>
          )}
        </div>
      </header>

      {/* KPI Cards Strip */}
      <section className="grid grid-cols-2 gap-3 sm:grid-cols-4 sm:gap-4">
        <article className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xs">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
              Total Raised
            </p>
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
              <FileText size={16} />
            </span>
          </div>
          <p className="mt-2 text-2xl font-black text-slate-900">{metrics.total}</p>
          <p className="mt-0.5 text-xs text-slate-500">All submissions</p>
        </article>

        <article className="rounded-2xl border border-amber-200/80 bg-white p-4 shadow-xs">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-bold uppercase tracking-wider text-amber-700">
              Pending Finance
            </p>
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-amber-50 text-amber-600">
              <Clock3 size={16} />
            </span>
          </div>
          <p className="mt-2 text-2xl font-black text-amber-900">{metrics.pending}</p>
          <p className="mt-0.5 text-xs text-amber-700/80">Awaiting approval</p>
        </article>

        <article className="rounded-2xl border border-blue-200/80 bg-white p-4 shadow-xs">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-bold uppercase tracking-wider text-blue-700">
              Approved
            </p>
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-50 text-blue-600">
              <CheckCircle2 size={16} />
            </span>
          </div>
          <p className="mt-2 text-2xl font-black text-blue-900">{metrics.approved}</p>
          <p className="mt-0.5 text-xs text-blue-700/80">Awaiting payout</p>
        </article>

        <article className="rounded-2xl border border-emerald-200/80 bg-white p-4 shadow-xs">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-bold uppercase tracking-wider text-emerald-700">
              Settled / Paid
            </p>
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-50 text-emerald-600">
              <Receipt size={16} />
            </span>
          </div>
          <p className="mt-2 text-2xl font-black text-emerald-900">{metrics.paidCount}</p>
          <p className="mt-0.5 text-xs font-semibold text-emerald-700">
            {formatMoney(metrics.paidTotal)}
          </p>
        </article>
      </section>

      {/* Main Claims List Section */}
      <section className="overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-xs">
        {/* Filter Pills */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 p-4">
          <div className="flex flex-wrap gap-1 rounded-xl bg-slate-100 p-1" role="tablist">
            {STATUS_TABS.map((tab) => {
              const active = activeStatus === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setActiveStatus(tab.id)}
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
            Showing <span className="font-bold text-slate-800">{filteredClaims.length}</span> of{' '}
            <span className="font-bold text-slate-800">{claims.length}</span> claims
          </p>
        </div>

        {/* Claims Table */}
        <div className="overflow-x-auto">
          <table className="w-full min-w-[850px] text-left text-sm">
            <thead className="bg-slate-50/75 text-[11px] font-bold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3.5">Claim ID &amp; Date</th>
                <th className="px-4 py-3.5">Expense Title</th>
                <th className="px-4 py-3.5">Bill Date</th>
                <th className="px-4 py-3.5 text-right">Amount (INR)</th>
                <th className="px-4 py-3.5 text-center">Status</th>
                <th className="px-4 py-3.5">Finance Remarks / UTR</th>
                <th className="px-4 py-3.5 text-center">Receipt</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-xs text-slate-700">
              {loading ? (
                <tr>
                  <td colSpan="7" className="px-4 py-12 text-center text-slate-500">
                    <RefreshCw size={20} className="mx-auto mb-2 animate-spin text-slate-400" />
                    Loading claims records...
                  </td>
                </tr>
              ) : filteredClaims.length === 0 ? (
                <tr>
                  <td colSpan="7" className="px-4 py-12 text-center text-slate-500">
                    <FileText size={24} className="mx-auto mb-2 text-slate-300" />
                    No claims found matching this status filter.
                  </td>
                </tr>
              ) : (
                filteredClaims.map((claim) => (
                  <tr key={claim.id} className="hover:bg-slate-50/60">
                    <td className="px-4 py-3.5">
                      <p className="font-mono font-bold text-slate-900">{claim.claim_number}</p>
                      <p className="mt-0.5 text-[11px] text-slate-400">
                        {claim.created_at
                          ? new Date(claim.created_at).toLocaleDateString('en-IN', {
                              day: 'numeric',
                              month: 'short',
                              year: 'numeric',
                            })
                          : '—'}
                      </p>
                    </td>

                    <td className="px-4 py-3.5">
                      <p className="font-semibold text-slate-900">{claim.title}</p>
                    </td>

                    <td className="px-4 py-3.5 whitespace-nowrap">
                      {claim.bill_date ? (
                        <span className="font-medium text-slate-700">{claim.bill_date}</span>
                      ) : (
                        <span className="text-slate-400">—</span>
                      )}
                    </td>

                    <td className="px-4 py-3.5 text-right whitespace-nowrap">
                      <p className="font-mono font-bold text-slate-900">
                        {formatMoney(claim.total_amount_inr)}
                      </p>
                      {claim.requested_amount_inr &&
                        Number(claim.requested_amount_inr) !== Number(claim.total_amount_inr) && (
                          <p className="mt-0.5 text-[10px] text-slate-400">
                            Requested: {formatMoney(claim.requested_amount_inr)}
                          </p>
                        )}
                    </td>

                    <td className="px-4 py-3.5 text-center whitespace-nowrap">
                      <StatusBadge status={claim.status} />
                    </td>

                    <td className="px-4 py-3.5 max-w-[240px]">
                      {claim.payment_reference ? (
                        <div>
                          <span className="inline-block rounded-md bg-emerald-50 px-2 py-0.5 font-mono text-[11px] font-bold text-emerald-800">
                            UTR: {claim.payment_reference}
                          </span>
                          {claim.finance_remarks && (
                            <p className="mt-1 line-clamp-2 text-[11px] text-slate-500">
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
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Modal: Raise New Claim */}
      {showSubmitModal && (
        <Modal
          isOpen
          onClose={() => setShowSubmitModal(false)}
          title="Raise Operational Claim"
          subtitle="Submit grocery or cafeteria expense bills for Finance review and payout."
          maxWidth="max-w-2xl"
        >
          <form onSubmit={handleSubmitClaim} className="space-y-4">
            {isSuperAdmin && (
              <div className="space-y-1.5">
                <label htmlFor="claim-office" className="block text-xs font-bold uppercase tracking-wider text-slate-600">
                  Target Office Campus <span className="text-rose-500">*</span>
                </label>
                <select
                  id="claim-office"
                  required
                  value={claimOfficeId}
                  onChange={(e) => setClaimOfficeId(e.target.value)}
                  name="office_id"
                  className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5 text-sm font-medium text-slate-900 focus:border-indigo-600 focus:outline-hidden"
                >
                  <option value="">-- Select Office --</option>
                  {offices.map((off) => (
                    <option key={off.id} value={off.id}>
                      {off.name} ({off.code})
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div className="space-y-1">
              <label htmlFor="claim-title" className="block text-xs font-semibold text-slate-700">
                Expense Title <span className="text-rose-500">*</span>
              </label>
              <input
                id="claim-title"
                required
                name="title"
                maxLength="150"
                placeholder="e.g. Weekly Grocery Restock"
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-indigo-600 focus:outline-hidden"
              />
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <label htmlFor="claim-amount" className="block text-xs font-semibold text-slate-700">
                  Amount (INR) <span className="text-rose-500">*</span>
                </label>
                <input
                  id="claim-amount"
                  required
                  type="number"
                  step="0.01"
                  min="0.01"
                  name="total_amount_inr"
                  placeholder="0.00"
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono text-slate-900 focus:border-indigo-600 focus:outline-hidden"
                />
              </div>

              <div className="space-y-1">
                <label htmlFor="claim-bill-date" className="block text-xs font-semibold text-slate-700">
                  Bill Date <span className="text-rose-500">*</span>
                </label>
                <input
                  id="claim-bill-date"
                  required
                  type="date"
                  name="bill_date"
                  defaultValue={new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10)}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-indigo-600 focus:outline-hidden"
                />
              </div>
            </div>

            <div className="space-y-1">
              <label htmlFor="claim-receipt" className="block text-xs font-semibold text-slate-700">
                Receipt / Invoice Attachment
              </label>
              <input
                id="claim-receipt"
                type="file"
                name="receipt_file"
                accept="image/*,.pdf"
                className="block w-full rounded-xl border border-dashed border-slate-300 p-2.5 text-xs text-slate-600 file:mr-2 file:rounded-lg file:border-0 file:bg-slate-100 file:px-2.5 file:py-1 file:text-xs file:font-semibold file:text-slate-700 hover:file:bg-slate-200"
              />
              <p className="flex items-center gap-1 text-[11px] text-slate-400">
                <UploadCloud size={12} />
                Upload scan or clear photo of bill / tax invoice (PNG, JPG, PDF).
              </p>
            </div>

            <div className="flex justify-end gap-2.5 border-t border-slate-100 pt-4">
              <button
                type="button"
                onClick={() => setShowSubmitModal(false)}
                className="rounded-xl px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-bold text-white shadow-xs hover:bg-indigo-700 disabled:opacity-60"
              >
                {submitting ? 'Submitting...' : 'Submit Claim'}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}
