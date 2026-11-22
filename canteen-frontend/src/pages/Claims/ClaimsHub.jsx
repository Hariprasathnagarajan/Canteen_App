import { useCallback, useEffect, useMemo, useState } from 'react';
import { CheckCircle2, Clock3, Download, FileText, Plus, RefreshCw, UploadCloud } from 'lucide-react';
import { toast } from 'react-toastify';
import { claimsAPI, adminAPI } from '../../utils/api';
import { useAuth } from '../../context/AuthContext';
import { useOffice } from '../../context/OfficeContext';
import { downloadAuthenticatedExport } from '../../utils/exportFile';
import Modal from '../../components/Modal';
import { useRealtimeResource } from '../../hooks/useRealtimeResource';

const STATUS_TABS = [
  { id: 'all', label: 'All' }, { id: 'pending', label: 'Pending' },
  { id: 'approved', label: 'Approved' }, { id: 'paid', label: 'Paid' }, { id: 'rejected', label: 'Rejected' },
];
const normalizeStatus = (status) => status === 'pending_admin' ? 'pending' : status;
const statusClass = (status) => ({
  pending: 'bg-amber-50 text-amber-800', pending_admin: 'bg-amber-50 text-amber-800', approved: 'bg-blue-50 text-blue-800',
  paid: 'bg-emerald-50 text-emerald-800', rejected: 'bg-rose-50 text-rose-800',
}[status] || 'bg-slate-100 text-slate-700');
const money = (amount) => `₹${Number(amount || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export default function ClaimsHub() {
  const { user } = useAuth();
  const { selectedOfficeId } = useOffice();
  const role = user?.role;
  const isSuperAdmin = role === 'super_admin';
  const canSubmit = ['staff_admin', 'super_admin'].includes(role);
  const canReview = ['finance', 'super_admin'].includes(role);
  const canPay = ['finance', 'super_admin'].includes(role);
  const [offices, setOffices] = useState([]);
  const [claimOfficeId, setClaimOfficeId] = useState('');
  const [activeStatus, setActiveStatus] = useState('all');
  const [showSubmit, setShowSubmit] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [reviewTarget, setReviewTarget] = useState(null);
  const [reviewAction, setReviewAction] = useState('approve');
  const [paymentTarget, setPaymentTarget] = useState(null);
  const [reviewForm, setReviewForm] = useState({ amount: '', remarks: '' });
  const [paymentForm, setPaymentForm] = useState({ mode: '', reference: '', remarks: '' });

  const officeParams = useMemo(
    () => isSuperAdmin && selectedOfficeId && selectedOfficeId !== 'all' ? { office_id: selectedOfficeId } : {},
    [isSuperAdmin, selectedOfficeId]
  );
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
    if (claimsError) toast.error(claimsError.response?.data?.detail || 'Could not load claims.');
  }, [claimsError]);
  useEffect(() => {
    if (!isSuperAdmin) return;
    adminAPI.getFilterOptions().then(({ data }) => {
      const officeRows = data?.offices || [];
      setOffices(officeRows);
      if (officeRows.length > 0 && !claimOfficeId) {
        setClaimOfficeId(String(selectedOfficeId && selectedOfficeId !== 'all' ? selectedOfficeId : officeRows[0].id));
      }
    }).catch((error) => {
      toast.error(error.response?.data?.detail || 'Could not load offices.');
    });
  }, [isSuperAdmin, selectedOfficeId, claimOfficeId]);
  const filteredClaims = useMemo(() => activeStatus === 'all' ? claims : claims.filter((claim) => normalizeStatus(claim.status) === activeStatus), [claims, activeStatus]);
  const metrics = useMemo(() => ({
    total: claims.length,
    pending: claims.filter((claim) => ['pending', 'pending_admin'].includes(claim.status)).length,
    approved: claims.filter((claim) => claim.status === 'approved').length,
    paid: claims.filter((claim) => claim.status === 'paid').reduce((sum, claim) => sum + Number(claim.total_amount_inr || 0), 0),
  }), [claims]);

  const submitClaim = async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    if (isSuperAdmin && !form.get('office_id')) { toast.error('Select an office.'); return; }
    setSubmitting(true);
    try {
      await claimsAPI.create(form);
      toast.success('Claim submitted for review.');
      setShowSubmit(false);
      await loadClaims();
    } catch (error) { toast.error(error.response?.data?.detail || error.response?.data?.total_amount_inr?.[0] || 'Could not submit this claim.'); }
    finally { setSubmitting(false); }
  };

  const reviewClaim = async () => {
    if (!reviewTarget) return;
    if (reviewAction === 'reject' && !reviewForm.remarks.trim()) { toast.error('Enter a reason for rejecting the claim.'); return; }
    try {
      setSubmitting(true);
      const payload = { action: reviewAction, admin_remarks: reviewForm.remarks.trim() };
      if (reviewAction === 'approve' && reviewForm.amount) payload.approved_amount_inr = Number(reviewForm.amount);
      await claimsAPI.review(reviewTarget.id, payload);
      toast.success(reviewAction === 'approve' ? 'Claim approved.' : 'Claim rejected.');
      setReviewTarget(null);
      await loadClaims();
    } catch (error) { toast.error(error.response?.data?.detail || 'Could not update claim status.'); }
    finally { setSubmitting(false); }
  };

  const payClaim = async (event) => {
    event.preventDefault();
    if (!paymentTarget) return;
    try {
      setSubmitting(true);
      await claimsAPI.disburse(paymentTarget.id, { payment_mode: paymentForm.mode, payment_reference: paymentForm.reference, finance_remarks: paymentForm.remarks });
      toast.success('Claim payout recorded.');
      setPaymentTarget(null);
      setPaymentForm({ mode: '', reference: '', remarks: '' });
      await loadClaims();
    } catch (error) { toast.error(error.response?.data?.detail || 'Could not record the payout.'); }
    finally { setSubmitting(false); }
  };

  const exportClaims = async (format) => {
    try {
      await downloadAuthenticatedExport('/exports/grocery_claims/', { format, status: activeStatus, ...officeParams }, `claims.${format}`);
    } catch (error) { toast.error(error.response?.data?.detail || 'Could not export claims.'); }
  };

  return <main className="space-y-5 p-4 sm:p-6">
    <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end"><div><p className="text-xs font-bold uppercase tracking-[0.16em] text-indigo-700">Operations &amp; Finance</p><h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-950">Claims</h1><p className="mt-1 text-sm text-slate-600">Submit, review, and track office expense claims through payout.</p></div><div className="flex flex-wrap gap-2"><button type="button" onClick={() => exportClaims('csv')} className="inline-flex min-h-10 items-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"><Download size={15} />Export CSV</button><button type="button" onClick={() => exportClaims('xlsx')} className="inline-flex min-h-10 items-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"><Download size={15} />Export Excel</button>{canSubmit && <button type="button" onClick={() => setShowSubmit(true)} className="inline-flex min-h-10 items-center gap-2 rounded-xl bg-indigo-700 px-3.5 text-sm font-semibold text-white hover:bg-indigo-800"><Plus size={15} />Submit New Claim</button>}</div></header>

    <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      {[
        ['Total Claims', metrics.total, FileText, 'text-slate-700', 'bg-slate-100'],
        ['Pending Approval', metrics.pending, Clock3, 'text-amber-700', 'bg-amber-50'],
        ['Approved (Awaiting Payout)', metrics.approved, CheckCircle2, 'text-blue-700', 'bg-blue-50'],
        ['Paid Out (INR)', money(metrics.paid), CheckCircle2, 'text-emerald-700', 'bg-emerald-50'],
      ].map(([label, value, Icon, tone, surface]) => <article key={label} className="flex items-center justify-between rounded-2xl border border-slate-200/80 bg-white p-4 shadow-sm"><div><p className={`text-xs font-semibold ${tone}`}>{label}</p><p className="mt-2 text-2xl font-bold tabular-nums text-slate-950">{value}</p></div><span className={`flex h-10 w-10 items-center justify-center rounded-xl ${surface} ${tone}`}><Icon size={19} /></span></article>)}
    </section>

    <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
      <div className="flex flex-col justify-between gap-3 border-b border-slate-100 p-4 sm:flex-row sm:items-center sm:p-5"><div className="flex flex-wrap gap-1 rounded-xl bg-slate-100 p-1" role="tablist" aria-label="Filter claims by status">{STATUS_TABS.map((tab) => <button key={tab.id} type="button" role="tab" aria-selected={activeStatus === tab.id} onClick={() => setActiveStatus(tab.id)} className={`rounded-lg px-3 py-2 text-xs font-semibold ${activeStatus === tab.id ? 'bg-white text-slate-950 shadow-sm' : 'text-slate-600 hover:text-slate-900'}`}>{tab.label}</button>)}</div><button type="button" onClick={loadClaims} disabled={loading} className="inline-flex min-h-9 items-center gap-2 self-start rounded-lg border border-slate-200 px-3 text-xs font-semibold text-slate-600 hover:bg-slate-50 sm:self-auto"><RefreshCw size={14} className={loading ? 'animate-spin' : ''} />Refresh</button></div>
      <div className="overflow-x-auto"><table className="w-full min-w-[1040px] text-left text-sm"><thead className="bg-slate-50 text-[11px] font-semibold uppercase tracking-wide text-slate-500"><tr>{['Claim / Submitted', 'Office', 'Expense', 'Amount', 'Status', 'Approval remarks', 'Payout reference', 'Actions'].map((label) => <th key={label} className="px-4 py-3.5">{label}</th>)}</tr></thead><tbody className="divide-y divide-slate-100">
        {loading ? <tr><td colSpan="8" className="px-4 py-12 text-center text-slate-500">Loading claims…</td></tr> : filteredClaims.length === 0 ? <tr><td colSpan="8" className="px-4 py-12 text-center text-slate-500">No claims in this view.</td></tr> : filteredClaims.map((claim) => {
          const isPending = ['pending', 'pending_admin'].includes(claim.status);
          const openReview = (action) => {
            setReviewAction(action);
            setReviewForm({ amount: String(claim.total_amount_inr || ''), remarks: '' });
            setReviewTarget(claim);
          };
          return <tr key={claim.id} className="align-top hover:bg-slate-50/60"><td className="px-4 py-4"><p className="font-semibold text-slate-900">{claim.claim_number}</p><p className="mt-1 text-xs text-slate-500">{new Date(claim.created_at).toLocaleDateString()}</p></td><td className="px-4 py-4"><p className="font-medium text-slate-800">{claim.office_name}</p><p className="mt-1 text-[11px] text-slate-400">{claim.submitted_by_name}</p></td><td className="max-w-[220px] px-4 py-4"><p className="font-semibold text-slate-900">{claim.title}</p><p className="mt-1 text-xs text-slate-500">{claim.bill_date ? `Bill ${claim.bill_date}` : 'Expense'}</p>{claim.receipt_url && <a href={claim.receipt_url} target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-xs font-semibold text-indigo-700 hover:underline"><FileText size={13} />Receipt</a>}</td><td className="px-4 py-4 font-bold tabular-nums text-slate-900">{money(claim.total_amount_inr)}{Number(claim.requested_amount_inr) !== Number(claim.total_amount_inr) && <p className="mt-1 text-[11px] font-normal text-slate-500">Requested {money(claim.requested_amount_inr)}</p>}</td><td className="px-4 py-4"><span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${statusClass(claim.status)}`}>{claim.status_display || normalizeStatus(claim.status)}</span></td><td className="max-w-[180px] px-4 py-4 text-xs text-slate-600">{claim.admin_remarks || claim.finance_remarks || '—'}</td><td className="px-4 py-4 font-mono text-xs text-emerald-700">{claim.payment_reference || '—'}</td><td className="px-4 py-4"><div className="flex flex-wrap gap-2">{canReview && isPending && <><button type="button" onClick={() => openReview('approve')} className="rounded-lg bg-indigo-700 px-3 py-2 text-xs font-semibold text-white hover:bg-indigo-800">Accept / Approve</button><button type="button" onClick={() => openReview('reject')} className="rounded-lg border border-rose-200 px-3 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50">Reject</button></>}{canPay && claim.status === 'approved' && <button type="button" onClick={() => setPaymentTarget(claim)} className="rounded-lg bg-emerald-700 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-800">Mark Paid</button>}</div></td></tr>;
        })}
      </tbody></table></div>
    </section>

    {showSubmit && <Modal isOpen onClose={() => setShowSubmit(false)} title="Raise Operational Claim" subtitle="Add expense details and attach a bill or receipt." maxWidth="max-w-2xl"><form onSubmit={submitClaim} className="space-y-4">
      {isSuperAdmin && (
        <div className="space-y-1.5"><label className="block text-sm font-medium text-slate-700">Office<select required name="office_id" value={claimOfficeId} onChange={(event) => setClaimOfficeId(event.target.value)} className="mt-1.5 w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5"><option value="">-- Select Office --</option>{offices.map((office) => <option key={office.id} value={office.id}>{office.name}</option>)}</select></label></div>
      )}
      <label className="block space-y-1.5 text-sm font-medium text-slate-700">Expense Title<input required name="title" maxLength="150" className="w-full rounded-xl border border-slate-300 px-3 py-2.5" /></label>
      <div className="grid gap-4 sm:grid-cols-2"><label className="block space-y-1.5 text-sm font-medium text-slate-700">Amount (INR)<input required type="number" min="0.01" step="0.01" name="total_amount_inr" className="w-full rounded-xl border border-slate-300 px-3 py-2.5" /></label><label className="block space-y-1.5 text-sm font-medium text-slate-700">Bill Date<input required type="date" name="bill_date" defaultValue={new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10)} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" /></label></div>
      <label className="block space-y-1.5 text-sm font-medium text-slate-700">Receipt / Invoice Attachment<input type="file" name="receipt_file" accept="image/*,.pdf" className="block w-full rounded-xl border border-dashed border-slate-300 p-3 text-sm" /><span className="text-xs font-normal text-slate-500"><UploadCloud size={13} className="mr-1 inline" />Image or PDF</span></label>
      <div className="flex justify-end gap-2 border-t border-slate-100 pt-4"><button type="button" onClick={() => setShowSubmit(false)} className="rounded-xl px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-100">Cancel</button><button disabled={submitting} className="rounded-xl bg-indigo-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">{submitting ? 'Submitting…' : 'Submit claim'}</button></div>
    </form></Modal>}

    {reviewTarget && <Modal isOpen onClose={() => setReviewTarget(null)} title={reviewAction === 'approve' ? `Approve ${reviewTarget.claim_number}` : `Reject ${reviewTarget.claim_number}`} subtitle={reviewTarget.title} maxWidth="max-w-lg"><div className="space-y-4">{reviewAction === 'approve' && <label className="block space-y-1.5 text-sm font-medium text-slate-700">Approved amount (INR)<input type="number" min="0.01" step="0.01" value={reviewForm.amount} onChange={(event) => setReviewForm((previous) => ({ ...previous, amount: event.target.value }))} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" /></label>}<label className="block space-y-1.5 text-sm font-medium text-slate-700">{reviewAction === 'reject' ? 'Reason for rejection' : 'Remarks'}<textarea required={reviewAction === 'reject'} value={reviewForm.remarks} onChange={(event) => setReviewForm((previous) => ({ ...previous, remarks: event.target.value }))} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" /></label><div className="flex justify-end gap-2"><button type="button" disabled={submitting} onClick={() => setReviewTarget(null)} className="rounded-xl px-4 py-2 text-sm font-semibold text-slate-700">Cancel</button><button type="button" disabled={submitting || (reviewAction === 'approve' && !reviewForm.amount) || (reviewAction === 'reject' && !reviewForm.remarks.trim())} onClick={reviewClaim} className={`rounded-xl px-4 py-2 text-sm font-semibold text-white ${reviewAction === 'approve' ? 'bg-indigo-700' : 'bg-rose-700'}`}>{reviewAction === 'approve' ? 'Accept / Approve' : 'Reject Claim'}</button></div></div></Modal>}

    {paymentTarget && <Modal isOpen onClose={() => setPaymentTarget(null)} title={`Record payout ${paymentTarget.claim_number}`} subtitle={`Approved amount ${money(paymentTarget.total_amount_inr)}`} maxWidth="max-w-lg"><form onSubmit={payClaim} className="space-y-4"><label className="block space-y-1.5 text-sm font-medium text-slate-700">Payment mode<input required value={paymentForm.mode} onChange={(event) => setPaymentForm((previous) => ({ ...previous, mode: event.target.value }))} placeholder="Bank transfer, UPI…" className="w-full rounded-xl border border-slate-300 px-3 py-2.5" /></label><label className="block space-y-1.5 text-sm font-medium text-slate-700">UTR / payment reference<input required value={paymentForm.reference} onChange={(event) => setPaymentForm((previous) => ({ ...previous, reference: event.target.value }))} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" /></label><label className="block space-y-1.5 text-sm font-medium text-slate-700">Finance remarks<textarea value={paymentForm.remarks} onChange={(event) => setPaymentForm((previous) => ({ ...previous, remarks: event.target.value }))} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" /></label><div className="flex justify-end gap-2"><button type="button" onClick={() => setPaymentTarget(null)} className="rounded-xl px-4 py-2 text-sm font-semibold text-slate-700">Cancel</button><button disabled={submitting} className="rounded-xl bg-emerald-700 px-4 py-2 text-sm font-semibold text-white">{submitting ? 'Recording…' : 'Mark as Paid'}</button></div></form></Modal>}
  </main>;
}
