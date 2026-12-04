import { useState, useEffect, useCallback, useMemo } from 'react';
import { 
  FileSpreadsheet, 
  Download, 
  Search, 
  Loader2, 
  Coins, 
  Building2, 
  Calendar, 
  Sparkles,
  ArrowUpRight,
  User
} from 'lucide-react';
import { adminAPI } from '../../../utils/api';
import EmptyState from '../../../components/canteen/EmptyState';
import { toast } from 'react-toastify';

export default function TokenReportView({ offices = [] }) {
  // Default to current month YYYY-MM
  const currentMonthStr = useMemo(() => {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
  }, []);

  const [selectedMonth, setSelectedMonth] = useState(currentMonthStr);
  const [selectedOffice, setSelectedOffice] = useState('all');
  const [searchTerm, setSearchTerm] = useState('');
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [reportData, setReportData] = useState([]);

  const fetchReport = useCallback(async (month, officeId, signal) => {
    try {
      setLoading(true);
      const params = { month };
      if (officeId && officeId !== 'all') {
        params.office_id = officeId;
      }
      const res = await adminAPI.getTokenAllocationReport(params, { signal });
      const list = Array.isArray(res.data?.results) ? res.data.results : (Array.isArray(res.data) ? res.data : []);
      setReportData(list);
    } catch (err) {
      if (signal?.aborted || err.code === 'ERR_CANCELED') return;
      console.error('Failed to load token allocation report:', err);
      toast.error('Could not fetch token allocation report.');
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    fetchReport(selectedMonth, selectedOffice, controller.signal);
    return () => controller.abort();
  }, [fetchReport, selectedMonth, selectedOffice]);

  const handleExportCSV = async () => {
    try {
      setExporting(true);
      const res = await adminAPI.downloadTokenAllocationReportCSV(
        selectedMonth,
        selectedOffice !== 'all' ? selectedOffice : undefined
      );

      // Trigger browser download
      const blob = new Blob([res.data], { type: 'text/csv;charset=utf-8;' });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `Token_Report_${selectedMonth}.csv`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);

      toast.success(`Exported Token_Report_${selectedMonth}.csv`);
    } catch (err) {
      console.error('Failed to export CSV report:', err);
      toast.error('Failed to download CSV export.');
    } finally {
      setExporting(false);
    }
  };

  const filteredData = useMemo(() => {
    if (!searchTerm.trim()) return reportData;
    const term = searchTerm.toLowerCase();
    return reportData.filter(
      (row) =>
        (row.name && row.name.toLowerCase().includes(term)) ||
        (row.employee_id && row.employee_id.toLowerCase().includes(term)) ||
        (row.office && row.office.toLowerCase().includes(term)) ||
        (row.entity && row.entity.toLowerCase().includes(term))
    );
  }, [reportData, searchTerm]);

  // Aggregate stats
  const totals = useMemo(() => {
    return filteredData.reduce(
      (acc, r) => {
        acc.base += Number(r.base_allocated_tokens || 0);
        acc.topUpTokens += Number(r.top_up_tokens || 0);
        acc.topUpCount += Number(r.top_up_count || 0);
        acc.net += Number(r.net_total_tokens || 0);
        return acc;
      },
      { base: 0, topUpTokens: 0, topUpCount: 0, net: 0 }
    );
  }, [filteredData]);

  return (
    <div className="space-y-5">
      {/* Controls Bar */}
      <div className="flex flex-col md:flex-row gap-3 items-stretch md:items-center justify-between p-4 bg-white rounded-2xl border border-slate-200/90 shadow-2xs">
        <div className="flex flex-wrap items-center gap-3">
          {/* Month Picker */}
          <div className="flex items-center gap-2">
            <label className="text-xs font-bold text-slate-700 uppercase tracking-wider flex items-center gap-1.5">
              <Calendar size={14} className="text-cobalt-600" />
              <span>Month</span>
            </label>
            <input
              type="month"
              value={selectedMonth}
              onChange={(e) => setSelectedMonth(e.target.value)}
              className="px-3 py-1.5 text-xs font-semibold text-slate-800 bg-slate-50 border border-slate-300 rounded-xl focus:ring-2 focus:ring-cobalt-500 cursor-pointer"
            />
          </div>

          {/* Campus Filter */}
          {offices.length > 0 && (
            <div className="flex items-center gap-2">
              <select
                value={selectedOffice}
                onChange={(e) => setSelectedOffice(e.target.value)}
                className="px-3 py-1.5 text-xs font-semibold text-slate-800 bg-slate-50 border border-slate-300 rounded-xl focus:ring-2 focus:ring-cobalt-500 cursor-pointer"
              >
                <option value="all">🏢 All Campus Locations</option>
                {offices.map((off) => (
                  <option key={off.id} value={String(off.id)}>
                    📍 {off.name} ({off.code})
                  </option>
                ))}
              </select>
            </div>
          )}

          {/* Search Filter */}
          <div className="relative min-w-[200px]">
            <input
              type="text"
              placeholder="Search diner or badge ID..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="w-full px-3 py-1.5 pl-8 text-xs border border-slate-300 rounded-xl focus:ring-2 focus:ring-cobalt-500 font-medium"
            />
            <Search className="absolute w-3.5 h-3.5 text-slate-400 left-2.5 top-2.5" />
          </div>
        </div>

        {/* Export CSV Button */}
        <div>
          <button
            type="button"
            onClick={handleExportCSV}
            disabled={exporting || loading || filteredData.length === 0}
            className="w-full md:w-auto flex items-center justify-center gap-2 px-4 py-2 text-xs font-bold text-white bg-emerald-600 hover:bg-emerald-700 rounded-xl shadow-sm transition-colors disabled:opacity-50"
            title="Download CSV report with complete diner token and top-up allocations"
          >
            {exporting ? (
              <Loader2 size={14} className="animate-spin" />
            ) : (
              <Download size={14} />
            )}
            <span>Export CSV</span>
          </button>
        </div>
      </div>

      {/* KPI Highlights Bar */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="p-3.5 rounded-2xl bg-white border border-slate-200/90 shadow-2xs">
          <p className="text-[10px] font-bold uppercase tracking-wider text-slate-400">Total Diners</p>
          <p className="text-xl font-extrabold text-slate-900 mt-0.5">{filteredData.length}</p>
        </div>
        <div className="p-3.5 rounded-2xl bg-white border border-slate-200/90 shadow-2xs">
          <p className="text-[10px] font-bold uppercase tracking-wider text-indigo-500">Base Allocation</p>
          <p className="text-xl font-extrabold text-indigo-700 mt-0.5">{totals.base} tk</p>
        </div>
        <div className="p-3.5 rounded-2xl bg-white border border-slate-200/90 shadow-2xs">
          <p className="text-[10px] font-bold uppercase tracking-wider text-emerald-600">Top-Up Tokens</p>
          <div className="flex items-center gap-2 mt-0.5">
            <span className="text-xl font-extrabold text-emerald-700">+{totals.topUpTokens} tk</span>
            {totals.topUpCount > 0 && (
              <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-100 text-amber-800">
                {totals.topUpCount} top-ups
              </span>
            )}
          </div>
        </div>
        <div className="p-3.5 rounded-2xl bg-white border border-slate-200/90 shadow-2xs">
          <p className="text-[10px] font-bold uppercase tracking-wider text-slate-700">Net Distributed</p>
          <p className="text-xl font-extrabold text-slate-950 mt-0.5">{totals.net} tk</p>
        </div>
      </div>

      {/* Table */}
      {loading ? (
        <div className="bg-white rounded-2xl border border-slate-200/80 p-6 space-y-3">
          {[1, 2, 3, 4, 5].map((i) => (
            <div key={i} className="flex items-center justify-between py-2 border-b border-slate-100">
              <div className="flex items-center gap-3">
                <div className="skeleton-shimmer w-8 h-8 rounded-full" />
                <div className="space-y-1">
                  <div className="skeleton-shimmer w-32 h-3.5 rounded-full" />
                  <div className="skeleton-shimmer w-20 h-2.5 rounded-full" />
                </div>
              </div>
              <div className="skeleton-shimmer w-24 h-4 rounded-full" />
              <div className="skeleton-shimmer w-16 h-4 rounded-full" />
            </div>
          ))}
        </div>
      ) : filteredData.length === 0 ? (
        <EmptyState
          art="receipt"
          title={`No token distributions found for ${selectedMonth}`}
          hint="There are no monthly allocations or ad-hoc top-ups recorded for the selected period."
        />
      ) : (
        <div className="overflow-x-auto rounded-2xl border border-slate-200/90 bg-white shadow-2xs">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50/70 text-slate-500 font-bold uppercase tracking-wider text-[11px]">
                <th className="py-3.5 px-4">Employee</th>
                <th className="py-3.5 px-4">Campus Location</th>
                <th className="py-3.5 px-4">Company Entity</th>
                <th className="py-3.5 px-4">Shift</th>
                <th className="py-3.5 px-4 text-right">Base Allocation</th>
                <th className="py-3.5 px-4 text-center">Top-Up Count</th>
                <th className="py-3.5 px-4 text-right">Top-Up Tokens</th>
                <th className="py-3.5 px-4 text-right font-extrabold">Net Distributed</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filteredData.map((row, idx) => {
                const hasTopUps = Number(row.top_up_count || 0) > 0;
                return (
                  <tr key={idx} className="hover:bg-slate-50/60 transition-colors">
                    {/* Employee */}
                    <td className="py-3 px-4">
                      <div className="flex items-center gap-2.5">
                        <div className="w-7 h-7 rounded-lg bg-slate-100 text-slate-600 flex items-center justify-center shrink-0 font-bold text-[11px]">
                          <User size={14} />
                        </div>
                        <div>
                          <p className="font-bold text-slate-900">{row.name}</p>
                          <p className="text-[10px] font-mono font-semibold text-slate-500">
                            ID: {row.employee_id}
                          </p>
                        </div>
                      </div>
                    </td>

                    {/* Campus */}
                    <td className="py-3 px-4">
                      {row.office ? (
                        <span className="inline-flex items-center gap-1 text-slate-700 font-medium">
                          <span>📍</span>
                          <span>{row.office}</span>
                        </span>
                      ) : (
                        <span className="text-slate-400 italic">—</span>
                      )}
                    </td>

                    {/* Entity */}
                    <td className="py-3 px-4">
                      {row.entity ? (
                        <span className="inline-flex items-center gap-1 text-slate-700 font-medium">
                          <span>🏢</span>
                          <span>{row.entity}</span>
                        </span>
                      ) : (
                        <span className="text-slate-400 italic">—</span>
                      )}
                    </td>

                    {/* Shift */}
                    <td className="py-3 px-4">
                      <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-50 text-amber-800 border border-amber-200 capitalize">
                        {row.shift || 'Day'}
                      </span>
                    </td>

                    {/* Base Allocation */}
                    <td className="py-3 px-4 text-right font-bold text-slate-700 font-mono">
                      <span className="text-indigo-900">{row.base_allocated_tokens || 0}</span>
                      <span className="text-[10px] text-slate-400 ml-1">tk</span>
                    </td>

                    {/* Top-Up Count */}
                    <td className="py-3 px-4 text-center">
                      {hasTopUps ? (
                        <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-bold bg-amber-100 text-amber-800">
                          {row.top_up_count}×
                        </span>
                      ) : (
                        <span className="text-slate-300 font-mono text-[11px]">0</span>
                      )}
                    </td>

                    {/* Top-Up Tokens */}
                    <td className="py-3 px-4 text-right">
                      {Number(row.top_up_tokens || 0) > 0 ? (
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200">
                          +{row.top_up_tokens} tk
                        </span>
                      ) : (
                        <span className="text-slate-400 font-mono text-xs">0 tk</span>
                      )}
                    </td>

                    {/* Net Distributed Tokens */}
                    <td className="py-3 px-4 text-right font-mono font-extrabold text-slate-950 text-sm">
                      <span>{row.net_total_tokens || 0}</span>
                      <span className="text-[10px] font-normal text-slate-500 ml-1">tk</span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

