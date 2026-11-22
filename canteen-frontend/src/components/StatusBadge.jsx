export default function StatusBadge({ status }) {
  const STATUS_MAP = {
    pending: { label: 'Pending Finance Review', className: 'bg-amber-100 text-amber-800 border-amber-300' },
    pending_admin: { label: 'Pending Finance Review', className: 'bg-amber-100 text-amber-800 border-amber-300' },
    approved: { label: 'Approved - Pending Payout', className: 'bg-blue-100 text-blue-800 border-blue-300' },
    paid: { label: 'Paid / Disbursed', className: 'bg-emerald-100 text-emerald-800 border-emerald-300' },
    rejected: { label: 'Rejected', className: 'bg-rose-100 text-rose-800 border-rose-300' },
  };

  const value = STATUS_MAP[status] || {
    label: status || 'Unknown',
    className: 'bg-slate-100 text-slate-700 border-slate-300',
  };

  return (
    <span className={`inline-flex items-center rounded-full border px-2 py-1 text-[11px] font-semibold ${value.className}`}>
      {value.label}
    </span>
  );
}
