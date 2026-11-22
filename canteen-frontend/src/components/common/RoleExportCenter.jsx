import { useState } from 'react';
import { ChevronDown, Download, FileSpreadsheet, FileText } from 'lucide-react';
import { toast } from 'react-toastify';
import { useAuth } from '../../context/AuthContext';
import { downloadAuthenticatedExport } from '../../utils/exportFile';

const EXPORTS_BY_ROLE = {
  super_admin: [
    ['token_allocations', 'Token allocations'],
    ['allocation_audit_logs', 'Allocation audit logs'],
    ['system_activity_logs', 'System activity logs'],
    ['user_directory', 'User directory'],
    ['grocery_claims', 'Claims'],
    ['cafeteria_revenue', 'Cafeteria revenue'],
    ['financial_ledger', 'Financial ledger'],
    ['office_orders', 'Office orders'],
    ['menu_catalog', 'Menu catalogue'],
  ],
  admin: [
    ['token_allocations', 'Token allocations'],
    ['allocation_audit_logs', 'Allocation audit logs'],
    ['system_activity_logs', 'System activity logs'],
    ['user_directory', 'User directory'],
    ['grocery_claims', 'Claims'],
    ['cafeteria_revenue', 'Cafeteria revenue'],
    ['office_orders', 'Office orders'],
    ['menu_catalog', 'Menu catalogue'],
  ],
  finance: [
    ['token_allocations', 'Token allocations'],
    ['system_activity_logs', 'System activity logs'],
    ['grocery_claims', 'Claims'],
    ['cafeteria_revenue', 'Cafeteria revenue'],
    ['financial_ledger', 'Financial ledger'],
  ],
  staff_admin: [
    ['grocery_claims', 'Claims'],
    ['office_orders', 'Office orders'],
    ['menu_catalog', 'Menu catalogue'],
  ],
  staff: [
    ['office_orders', 'Office orders'],
    ['menu_catalog', 'Menu catalogue'],
  ],
};

export default function RoleExportCenter({ title = 'Role-scoped exports', compact = false }) {
  const { user } = useAuth();
  const [format, setFormat] = useState('xlsx');
  const [periodMode, setPeriodMode] = useState('all');
  const [month, setMonth] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [loadingType, setLoadingType] = useState('');
  const [isOpen, setIsOpen] = useState(false);
  const availableExports = EXPORTS_BY_ROLE[user?.is_superuser ? 'super_admin' : user?.role] || [];

  const download = async (type, label) => {
    if (periodMode === 'range' && startDate && endDate && startDate > endDate) {
      toast.error('The start date must be on or before the end date.');
      return;
    }
    const params = { format };
    if (periodMode === 'month' && month) {
      params.month = month;
    } else if (periodMode === 'range') {
      if (startDate) params.start_date = startDate;
      if (endDate) params.end_date = endDate;
    }
    try {
      setLoadingType(type);
      const filename = await downloadAuthenticatedExport(
        `/exports/${type}/`,
        params,
        `${type}.${format}`,
      );
      toast.success(`${label} downloaded.`);
      return filename;
    } catch (error) {
      toast.error(error.response?.data?.error || `Could not download ${label.toLowerCase()}.`);
    } finally {
      setLoadingType('');
    }
  };

  return (
    <section className="overflow-hidden rounded-lg border border-slate-200 bg-white" aria-label={title}>
      <button
        type="button"
        onClick={() => setIsOpen((open) => !open)}
        aria-expanded={isOpen}
        aria-controls="role-export-options"
        className="flex min-h-14 w-full items-center justify-between gap-3 px-4 py-3 text-left hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-slate-500"
      >
        <span className="flex min-w-0 items-center gap-2.5">
          <Download size={17} className="shrink-0 text-slate-600" aria-hidden="true" />
          <span className="truncate text-sm font-semibold text-slate-900">{title}</span>
          <span className="shrink-0 text-xs text-slate-600">
            {availableExports.length} {availableExports.length === 1 ? 'report' : 'reports'}
          </span>
        </span>
        <ChevronDown
          size={17}
          className={`shrink-0 text-slate-600 transition-transform ${isOpen ? 'rotate-180' : ''}`}
          aria-hidden="true"
        />
      </button>

      <div
        id="role-export-options"
        hidden={!isOpen}
        className="space-y-4 border-t border-slate-200 p-4"
      >
          <div className="flex flex-wrap items-end justify-between gap-4">
            <fieldset>
              <legend className="mb-1.5 text-xs font-medium text-slate-700">File format</legend>
              <div className="inline-flex rounded-md border border-slate-300 p-0.5" role="group" aria-label="Export format">
                {[
                  ['xlsx', FileSpreadsheet, 'Excel'],
                  ['csv', FileText, 'CSV'],
                ].map(([value, Icon, label]) => (
                  <button
                    key={value}
                    type="button"
                    onClick={() => setFormat(value)}
                    aria-pressed={format === value}
                    className={`inline-flex min-h-9 items-center gap-1.5 rounded px-3 text-sm font-medium transition-colors ${
                      format === value
                        ? 'bg-slate-800 text-white'
                        : 'text-slate-700 hover:bg-slate-100'
                    }`}
                  >
                    <Icon size={15} aria-hidden="true" />
                    {label}
                  </button>
                ))}
              </div>
            </fieldset>

            <div className="flex flex-wrap items-end gap-2">
              <label className="flex flex-col gap-1 text-xs font-medium text-slate-700">
                Date filter
                <select
                  value={periodMode}
                  onChange={(event) => setPeriodMode(event.target.value)}
                  className="min-h-10 rounded-md border border-slate-300 bg-white px-2.5 text-sm text-slate-900"
                >
                  <option value="all">All dates</option>
                  <option value="month">By month</option>
                  <option value="range">Date range</option>
                </select>
              </label>
              {periodMode === 'month' && (
                <div>
                  <label className="flex flex-col gap-1 text-xs font-medium text-slate-700">
                    Month
                    <input
                      type="month"
                      value={month}
                      onChange={(event) => setMonth(event.target.value)}
                      className="min-h-10 rounded-md border border-slate-300 px-2.5 text-sm text-slate-900"
                    />
                  </label>
                  {!month && <p className="mt-1 text-xs text-slate-700">Choose a month to continue.</p>}
                </div>
              )}
              {periodMode === 'range' && (
                <>
                  <label className="flex flex-col gap-1 text-xs font-medium text-slate-700">
                    From
                    <input
                      type="date"
                      value={startDate}
                      onChange={(event) => setStartDate(event.target.value)}
                      className="min-h-10 rounded-md border border-slate-300 px-2.5 text-sm text-slate-900"
                    />
                  </label>
                  <label className="flex flex-col gap-1 text-xs font-medium text-slate-700">
                    To
                    <input
                      type="date"
                      value={endDate}
                      onChange={(event) => setEndDate(event.target.value)}
                      className="min-h-10 rounded-md border border-slate-300 px-2.5 text-sm text-slate-900"
                    />
                  </label>
                </>
              )}
            </div>
          </div>

          <div className={`grid gap-x-6 ${compact ? 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-3' : 'grid-cols-1 sm:grid-cols-2'}`}>
            {availableExports.map(([type, label]) => (
              <button
                key={type}
                type="button"
                onClick={() => download(type, label)}
                disabled={Boolean(loadingType) || (periodMode === 'month' && !month)}
                className="flex min-h-11 items-center justify-between gap-3 border-b border-slate-100 py-2 text-left text-sm text-slate-800 transition-colors hover:text-slate-950 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-500 disabled:cursor-wait disabled:opacity-60"
              >
                <span>{label}</span>
                <span className="inline-flex shrink-0 items-center gap-1.5 text-xs font-medium text-slate-600">
                  {loadingType === type ? 'Preparing…' : `Download ${format.toUpperCase()}`}
                  <Download size={14} aria-hidden="true" />
                </span>
              </button>
            ))}
            {availableExports.length === 0 && (
              <p className="text-sm text-slate-700">No exports are available for this account role.</p>
            )}
          </div>
      </div>
    </section>
  );
}

