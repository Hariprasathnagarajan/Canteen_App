import { useCallback, useEffect, useMemo, useState } from 'react';
import { CalendarClock, ChevronDown, Download, Loader2, Pencil, Play, Plus, Trash2, Users, X, Zap } from 'lucide-react';
import { toast } from 'react-toastify';
import { api } from '../../utils/api';
import { useAuth } from '../../context/AuthContext';
import { useOffice } from '../../context/OfficeContext';
import { downloadAuthenticatedExport } from '../../utils/exportFile';

const fieldClass = 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-slate-900 focus:outline-none focus:ring-1 focus:ring-slate-900';
const labelClass = 'mb-1.5 block text-xs font-medium text-slate-600';
const headerClass = 'text-left text-xs font-medium text-slate-500';

const SHIFTS = [
  { value: 'day', label: 'Day shift' },
  { value: 'mid', label: 'Mid shift' },
  { value: 'night', label: 'Night shift' },
];

const ROLES = [
  { value: 'employee', label: 'Employee' },
  { value: 'intern', label: 'Intern' },
  { value: 'guest', label: 'Guest' },
];

const emptyPlan = {
  matched_users_count: 0,
  planned_total_tokens: 0,
  rule_plans: [],
};

const makeEmptyRule = () => ({
  entity_id: '',
  work_shift: '',
  diner_type: '',
  tokens_per_user: '2000',
});

const formatNumber = (value) => Number(value || 0).toLocaleString('en-IN');

const formatDateTime = (value) => (value
  ? new Date(value).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata' })
  : '—');

const toDateInput = (value) => {
  if (!value) return '';
  const date = new Date(value);
  const pad = (number) => String(number).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
};

const toTimeInput = (value) => {
  if (!value) return '';
  const date = new Date(value);
  const pad = (number) => String(number).padStart(2, '0');
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`;
};

const statusClass = (status) => {
  if (status === 'completed') return 'bg-blue-50 text-blue-800';
  if (status === 'cancelled') return 'bg-rose-50 text-rose-800';
  if (status === 'failed') return 'bg-red-50 text-red-800';
  if (status === 'scheduled' || status === 'locked') return 'bg-amber-50 text-amber-800';
  return 'bg-slate-100 text-slate-700';
};

const errorMessage = (error) => error?.response?.data?.detail
  || error?.response?.data?.error
  || 'Something went wrong. Please try again.';

export default function AdminTokens() {
  const { user } = useAuth();
  const { offices } = useOffice();
  const isSuperAdmin = user?.role === 'super_admin' || user?.is_superuser;

  const [officeId, setOfficeId] = useState('all');
  const [entities, setEntities] = useState([]);
  const [scheduleDate, setScheduleDate] = useState('');
  const [scheduleTime, setScheduleTime] = useState('');
  const [rules, setRules] = useState([]);
  const [ruleDraft, setRuleDraft] = useState(makeEmptyRule);
  const [editingRuleIndex, setEditingRuleIndex] = useState(-1);
  const [editingBatchId, setEditingBatchId] = useState(null);
  const [plan, setPlan] = useState(emptyPlan);
  const [planLoading, setPlanLoading] = useState(false);
  const [batches, setBatches] = useState({ scheduled_batches: [], past_batches: [] });
  const [batchesLoading, setBatchesLoading] = useState(true);
  const [expandedPast, setExpandedPast] = useState({});
  const [saving, setSaving] = useState(false);

  const effectiveOfficeId = useMemo(() => {
    if (isSuperAdmin) return officeId || 'all';
    return user?.office_id ? String(user.office_id) : 'all';
  }, [isSuperAdmin, officeId, user?.office_id]);

  const officeName = useMemo(() => {
    if (effectiveOfficeId === 'all') return 'All offices';
    return offices.find((office) => String(office.id) === String(effectiveOfficeId))?.name
      || user?.office_name
      || 'Your office';
  }, [effectiveOfficeId, offices, user?.office_name]);

  const entityName = useCallback((id) => (
    entities.find((entity) => String(entity.id) === String(id))?.name || 'All entities'
  ), [entities]);

  const loadPlan = useCallback(async (signal) => {
    if (!rules.length) {
      setPlan(emptyPlan);
      setPlanLoading(false);
      return;
    }
    setPlanLoading(true);
    try {
      const response = await api.post('/admin/tokens/groups/preview/', {
        office_id: effectiveOfficeId,
        rules: rules.map((rule) => ({
          ...(rule.id ? { id: rule.id } : {}),
          entity_id: rule.entity_id || null,
          work_shift: rule.work_shift || '',
          diner_type: rule.diner_type || '',
          tokens_per_user: Number(rule.tokens_per_user),
        })),
      }, { signal });
      setPlan(response.data);
    } catch (error) {
      if (signal?.aborted || error.code === 'ERR_CANCELED') return;
      setPlan(emptyPlan);
      toast.error(errorMessage(error));
    } finally {
      if (!signal?.aborted) setPlanLoading(false);
    }
  }, [effectiveOfficeId, rules]);

  const loadBatches = useCallback(async (signal) => {
    setBatchesLoading(true);
    try {
      const response = await api.get('/admin/tokens/batches/', {
        params: { office_id: effectiveOfficeId },
        signal,
      });
      setBatches({
        scheduled_batches: response.data?.scheduled_batches || [],
        past_batches: response.data?.past_batches || [],
      });
    } catch (error) {
      if (signal?.aborted || error.code === 'ERR_CANCELED') return;
      setBatches({ scheduled_batches: [], past_batches: [] });
      toast.error(errorMessage(error));
    } finally {
      if (!signal?.aborted) setBatchesLoading(false);
    }
  }, [effectiveOfficeId]);

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => loadPlan(controller.signal), 200);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [loadPlan]);

  useEffect(() => {
    const controller = new AbortController();
    loadBatches(controller.signal);
    return () => controller.abort();
  }, [loadBatches]);

  useEffect(() => {
    const controller = new AbortController();
    api.get('/admin/entities/', { params: { office: effectiveOfficeId, active: true }, signal: controller.signal })
      .then((response) => {
        if (!controller.signal.aborted) setEntities(Array.isArray(response.data) ? response.data : response.data?.results || []);
      })
      .catch((error) => {
        if (!controller.signal.aborted && error.code !== 'ERR_CANCELED') {
          setEntities([]);
          toast.error(errorMessage(error));
        }
      });
    return () => controller.abort();
  }, [effectiveOfficeId]);

  const resetBuilder = () => {
    setRuleDraft(makeEmptyRule());
    setEditingRuleIndex(-1);
  };

  const resetEditor = () => {
    setEditingBatchId(null);
    setRules([]);
    setScheduleDate('');
    setScheduleTime('');
    setOfficeId('all');
    resetBuilder();
  };

  const handleRuleSubmit = () => {
    const tokens = Number(ruleDraft.tokens_per_user);
    if (!Number.isInteger(tokens) || tokens <= 0) {
      toast.error('Enter a positive number of tokens per user.');
      return;
    }
    const nextRule = {
      ...(editingRuleIndex >= 0 ? rules[editingRuleIndex] : {}),
      entity_id: ruleDraft.entity_id || null,
      work_shift: ruleDraft.work_shift || '',
      diner_type: ruleDraft.diner_type || '',
      tokens_per_user: tokens,
    };
    setRules((current) => (editingRuleIndex >= 0
      ? current.map((rule, index) => (index === editingRuleIndex ? nextRule : rule))
      : [...current, nextRule]));
    resetBuilder();
  };

  const handleEditRule = (index) => {
    const rule = rules[index];
    setRuleDraft({
      entity_id: rule.entity_id || '',
      work_shift: rule.work_shift || '',
      diner_type: rule.diner_type || '',
      tokens_per_user: String(rule.tokens_per_user),
    });
    setEditingRuleIndex(index);
  };

  const handleRemoveRule = (index) => {
    setRules((current) => current.filter((_, itemIndex) => itemIndex !== index));
    if (editingRuleIndex === index) resetBuilder();
    else if (editingRuleIndex > index) setEditingRuleIndex((current) => current - 1);
  };

  const handleEditBatch = (batch) => {
    setEditingBatchId(batch.id);
    if (isSuperAdmin) setOfficeId(batch.office_id ? String(batch.office_id) : 'all');
    setScheduleDate(toDateInput(batch.scheduled_datetime));
    setScheduleTime(toTimeInput(batch.scheduled_datetime));
    setRules((batch.rules || []).map((rule) => ({
      id: rule.id,
      entity_id: rule.entity_id || '',
      work_shift: rule.work_shift || '',
      diner_type: rule.diner_type || '',
      tokens_per_user: rule.tokens_per_user,
    })));
    resetBuilder();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const handleSubmitGroup = async () => {
    if (!rules.length) return toast.error('Add at least one rule.');
    if (!scheduleDate || !scheduleTime) return toast.error('Choose a distribution date and time.');

    const payload = {
      office_id: effectiveOfficeId,
      scheduled_datetime: `${scheduleDate}T${scheduleTime}:00`,
      rules: rules.map((rule) => ({
        ...(rule.id ? { id: rule.id } : {}),
        entity_id: rule.entity_id || null,
        work_shift: rule.work_shift || '',
        diner_type: rule.diner_type || '',
        tokens_per_user: Number(rule.tokens_per_user),
      })),
    };

    setSaving(true);
    try {
      if (editingBatchId) {
        await api.put(`/admin/tokens/batch/${editingBatchId}/update-group/`, payload);
        toast.success('Group rules updated.');
      } else {
        await api.post('/admin/tokens/batches/schedule-group/', payload);
        toast.success('Group batch scheduled.');
      }
      resetEditor();
      await loadBatches();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setSaving(false);
    }
  };

  const handleDistributeNow = async (batch) => {
    if (!window.confirm(`Distribute this group to ${formatNumber(batch.matched_users_count)} matched diners now?`)) return;
    setSaving(true);
    try {
      const response = await api.post(`/admin/tokens/batch/${batch.id}/execute-now/`, {});
      toast.success(`${response.data.users_impacted} diners credited with ${formatNumber(response.data.tokens_allocated)} tokens.`);
      await loadBatches();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setSaving(false);
    }
  };

  const handleCancelBatch = async (batch) => {
    if (!window.confirm(`Cancel group batch ${batch.batch_name}? It will not be distributed.`)) return;
    setSaving(true);
    try {
      await api.post(`/admin/tokens/batch/${batch.id}/cancel-group/`, {});
      toast.success('Group batch cancelled.');
      await loadBatches();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setSaving(false);
    }
  };

  const handleExport = async (batch) => {
    try {
      await downloadAuthenticatedExport(
        '/exports/token_allocations/',
        { batch_id: batch.id, format: 'xlsx', office_id: effectiveOfficeId },
        `token-allocation-${batch.id}.xlsx`,
      );
    } catch {
      toast.error('Could not download this allocation report.');
    }
  };

  const togglePast = (batchId) => {
    setExpandedPast((current) => ({ ...current, [batchId]: !current[batchId] }));
  };

  return (
    <div className="min-h-full bg-slate-50 px-4 py-6 sm:px-6 lg:px-8">
      <div className="mx-auto max-w-7xl space-y-6">
        <header className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Token allocation</h1>
            <p className="mt-1 text-sm text-slate-600">
              Group rules into one batch, edit them before distribution, then credit everyone at once.
            </p>
          </div>
          {isSuperAdmin ? (
            <label className="block">
              <span className={labelClass}>Office scope</span>
              <select
                aria-label="Office scope"
                value={effectiveOfficeId}
                onChange={(event) => setOfficeId(event.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-slate-900 focus:outline-none"
              >
                <option value="all">All offices</option>
                {offices.filter((office) => office.is_active !== false).map((office) => (
                  <option key={office.id} value={String(office.id)}>{office.name}</option>
                ))}
              </select>
            </label>
          ) : (
            <span className="rounded-lg bg-slate-100 px-3 py-2 text-sm font-medium text-slate-700">{officeName}</span>
          )}
        </header>

        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-slate-900">Create or edit a grouped batch</h2>
              <p className="mt-1 text-xs text-slate-600">Rules combine into one schedule; the most specific rule wins for each diner.</p>
            </div>
            {editingBatchId && (
              <div className="flex items-center gap-3">
                <span className="rounded-lg bg-blue-50 px-3 py-1.5 text-xs font-medium text-blue-800">
                  Editing batch #{editingBatchId}
                </span>
                <button type="button" onClick={resetEditor} className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-slate-900">
                  <X size={14} />Cancel edit
                </button>
              </div>
            )}
          </div>

          <div className="mt-5 grid grid-cols-1 gap-4 md:grid-cols-2">
            <label>
              <span className={labelClass}>Distribution date</span>
              <input type="date" value={scheduleDate} onChange={(event) => setScheduleDate(event.target.value)} className={fieldClass} />
            </label>
            <label>
              <span className={labelClass}>Distribution time</span>
              <input type="time" value={scheduleTime} onChange={(event) => setScheduleTime(event.target.value)} className={fieldClass} />
            </label>
          </div>

          <div className="mt-5 rounded-lg bg-slate-50 p-4">
            <p className="text-sm font-medium text-slate-900">Rule builder</p>
            <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-5">
              <label>
                <span className={labelClass}>Entity</span>
                <select value={ruleDraft.entity_id} onChange={(event) => setRuleDraft({ ...ruleDraft, entity_id: event.target.value })} className={fieldClass}>
                  <option value="">All entities</option>
                  {entities.map((entity) => (
                    <option key={entity.id} value={entity.id}>{entity.name}</option>
                  ))}
                </select>
              </label>
              <label>
                <span className={labelClass}>Shift</span>
                <select value={ruleDraft.work_shift} onChange={(event) => setRuleDraft({ ...ruleDraft, work_shift: event.target.value })} className={fieldClass}>
                  <option value="">All shifts</option>
                  {SHIFTS.map((item) => (
                    <option key={item.value} value={item.value}>{item.label}</option>
                  ))}
                </select>
              </label>
              <label>
                <span className={labelClass}>Role</span>
                <select value={ruleDraft.diner_type} onChange={(event) => setRuleDraft({ ...ruleDraft, diner_type: event.target.value })} className={fieldClass}>
                  <option value="">All roles</option>
                  {ROLES.map((item) => (
                    <option key={item.value} value={item.value}>{item.label}</option>
                  ))}
                </select>
              </label>
              <label>
                <span className={labelClass}>Tokens per user</span>
                <input
                  type="number"
                  min="1"
                  value={ruleDraft.tokens_per_user}
                  onChange={(event) => setRuleDraft({ ...ruleDraft, tokens_per_user: event.target.value })}
                  className={fieldClass}
                />
              </label>
              <div className="flex items-end gap-2">
                <button
                  type="button"
                  onClick={handleRuleSubmit}
                  className="inline-flex h-[38px] flex-1 items-center justify-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 text-sm font-medium text-slate-800 hover:border-slate-900"
                >
                  {editingRuleIndex >= 0 ? <Pencil size={14} /> : <Plus size={14} />}
                  {editingRuleIndex >= 0 ? 'Update rule' : 'Add rule'}
                </button>
                {editingRuleIndex >= 0 && (
                  <button type="button" onClick={resetBuilder} aria-label="Cancel rule edit" className="h-[38px] rounded-lg px-2 text-slate-500 hover:bg-slate-100">
                    <X size={16} />
                  </button>
                )}
              </div>
            </div>
          </div>

          <div className="mt-5 overflow-x-auto rounded-lg border border-slate-200">
            <table className="w-full min-w-[760px]">
              <thead className="bg-white">
                <tr>
                  {['Rule', 'Entity', 'Shift', 'Role', 'Tokens / user', 'Matched', 'Planned tokens', 'Actions'].map((heading) => (
                    <th key={heading} className={`px-4 py-3 ${heading === 'Tokens / user' || heading === 'Matched' || heading === 'Planned tokens' ? 'text-right' : ''} ${headerClass}`}>
                      {heading}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rules.length ? rules.map((rule, index) => {
                  const planned = plan.rule_plans?.[index] || {};
                  return (
                    <tr key={`${rule.id || 'new'}-${index}`}>
                      <td className="px-4 py-3 text-sm text-slate-900">Rule {index + 1}</td>
                      <td className="px-4 py-3 text-sm text-slate-600">{entityName(rule.entity_id)}</td>
                      <td className="px-4 py-3 text-sm capitalize text-slate-600">{rule.work_shift || 'All shifts'}</td>
                      <td className="px-4 py-3 text-sm capitalize text-slate-600">{rule.diner_type || 'All roles'}</td>
                      <td className="px-4 py-3 text-right text-sm font-medium tabular-nums text-slate-900">{formatNumber(rule.tokens_per_user)}</td>
                      <td className="px-4 py-3 text-right text-sm tabular-nums text-slate-600">{formatNumber(planned.matched_users_count)}</td>
                      <td className="px-4 py-3 text-right text-sm font-medium tabular-nums text-slate-900">{formatNumber(planned.planned_tokens)}</td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-3">
                          <button type="button" onClick={() => handleEditRule(index)} className="inline-flex items-center gap-1 text-xs font-medium text-slate-700 hover:text-slate-900">
                            <Pencil size={13} />Edit
                          </button>
                          <button type="button" onClick={() => handleRemoveRule(index)} className="inline-flex items-center gap-1 text-xs font-medium text-rose-700 hover:text-rose-900">
                            <Trash2 size={13} />Remove
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                }) : (
                  <tr>
                    <td colSpan="8" className="px-4 py-8 text-center text-sm text-slate-500">
                      Add a rule to stage this grouped batch.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
            <div className="flex items-center gap-2 text-sm text-slate-700">
              {planLoading && <Loader2 size={15} className="animate-spin text-slate-500" />}
              <Users size={15} className="text-slate-500" />
              <span className="font-medium tabular-nums">{formatNumber(plan.matched_users_count)} unique users matched</span>
              <span className="text-slate-300">·</span>
              <span className="font-medium tabular-nums">{formatNumber(plan.planned_total_tokens)} total tokens</span>
            </div>
            <button
              type="button"
              onClick={handleSubmitGroup}
              disabled={saving || !rules.length || !scheduleDate || !scheduleTime}
              className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-40"
            >
              {saving ? <Loader2 size={15} className="animate-spin" /> : <CalendarClock size={15} />}
              {editingBatchId ? 'Save group changes' : 'Schedule group batch'}
            </button>
          </div>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white">
          <header className="px-5 py-4">
            <h2 className="text-base font-semibold text-slate-900">Scheduled group allocations</h2>
            <p className="mt-1 text-xs text-slate-600">Every upcoming batch can be edited or distributed from here.</p>
          </header>
          <div className="divide-y divide-slate-100 border-t border-slate-100">
            {batchesLoading ? (
              <div className="px-5 py-10 text-center text-sm text-slate-500">Loading scheduled batches…</div>
            ) : batches.scheduled_batches.length ? batches.scheduled_batches.map((batch) => (
              <div key={batch.id} className="px-5 py-4">
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div>
                    <p className="text-sm font-semibold tabular-nums text-slate-900">{formatDateTime(batch.scheduled_datetime)}</p>
                    <p className="mt-1 text-xs text-slate-600">{batch.office_scope}</p>
                  </div>
                  <div className="text-right">
                    <p className="text-sm font-semibold tabular-nums text-slate-900">{formatNumber(batch.matched_users_count)} users</p>
                    <p className="mt-1 text-xs tabular-nums text-slate-600">{formatNumber(batch.planned_total_tokens)} tokens planned</p>
                  </div>
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  {(batch.rules || []).map((rule) => (
                    <span key={rule.id} className="rounded-md bg-slate-100 px-2 py-1 text-xs text-slate-700">{rule.summary}</span>
                  ))}
                </div>
                <div className="mt-3 flex flex-wrap items-center gap-4">
                  <button
                    type="button"
                    onClick={() => handleDistributeNow(batch)}
                    disabled={saving}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-800 hover:bg-emerald-100 disabled:opacity-50"
                  >
                    <Zap size={14} />Distribute now
                  </button>
                  <button
                    type="button"
                    onClick={() => handleEditBatch(batch)}
                    disabled={!batch.status_can_edit || saving}
                    className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700 hover:text-slate-900 disabled:opacity-40"
                  >
                    <Pencil size={13} />Edit rules
                  </button>
                  <button
                    type="button"
                    onClick={() => handleCancelBatch(batch)}
                    disabled={saving}
                    className="text-xs font-medium text-rose-700 hover:text-rose-900"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )) : (
              <div className="px-5 py-10 text-center text-sm text-slate-500">No grouped batches are waiting for distribution.</div>
            )}
          </div>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white">
          <header className="px-5 py-4">
            <h2 className="text-base font-semibold text-slate-900">Past allocation details</h2>
            <p className="mt-1 text-xs text-slate-600">Open a batch to see the rules it contained.</p>
          </header>
          <div className="divide-y divide-slate-100 border-t border-slate-100">
            {batchesLoading ? (
              <div className="px-5 py-10 text-center text-sm text-slate-500">Loading past batches…</div>
            ) : batches.past_batches.length ? batches.past_batches.map((batch) => {
              const expanded = Boolean(expandedPast[batch.id]);
              return (
                <div key={batch.id}>
                  <div className="flex flex-wrap items-center justify-between gap-4 px-5 py-4">
                    <button type="button" onClick={() => togglePast(batch.id)} className="flex flex-1 items-center gap-3 text-left">
                      <ChevronDown size={16} className={`text-slate-500 transition-transform ${expanded ? 'rotate-180' : ''}`} />
                      <div>
                        <p className="text-sm font-semibold tabular-nums text-slate-900">{formatDateTime(batch.executed_at || batch.scheduled_datetime || batch.created_at)}</p>
                        <p className="mt-1 text-xs text-slate-600">{batch.office_scope} · {batch.rules?.length || 0} rules</p>
                      </div>
                    </button>
                    <div className="text-right">
                      <p className="text-sm font-semibold tabular-nums text-slate-900">{formatNumber(batch.total_tokens_allocated)} tokens</p>
                      <p className="mt-1 text-xs text-slate-600">{formatNumber(batch.total_users_impacted)} users credited</p>
                    </div>
                    <span className={`rounded-md px-2 py-1 text-[11px] font-medium ${statusClass(batch.status)}`}>{batch.status}</span>
                    <button
                      type="button"
                      onClick={() => handleExport(batch)}
                      className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700 hover:text-slate-900"
                    >
                      <Download size={13} />Export Excel
                    </button>
                  </div>
                  {expanded && (
                    <div className="overflow-x-auto border-t border-slate-100 bg-slate-50 px-5 py-4">
                      <table className="w-full min-w-[640px]">
                        <thead>
                          <tr>
                            {['Rule', 'Scope', 'Tokens / user', 'Matched', 'Planned tokens'].map((heading) => (
                              <th key={heading} className={`px-3 py-2 ${heading === 'Tokens / user' || heading === 'Matched' || heading === 'Planned tokens' ? 'text-right' : ''} ${headerClass}`}>
                                {heading}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-200">
                          {(batch.rules || []).map((rule, index) => (
                            <tr key={rule.id || index}>
                              <td className="px-3 py-2 text-sm text-slate-900">Rule {index + 1}</td>
                              <td className="px-3 py-2 text-sm text-slate-600">{rule.summary}</td>
                              <td className="px-3 py-2 text-right text-sm tabular-nums text-slate-700">{formatNumber(rule.tokens_per_user)}</td>
                              <td className="px-3 py-2 text-right text-sm tabular-nums text-slate-700">{formatNumber(rule.matched_users_count)}</td>
                              <td className="px-3 py-2 text-right text-sm font-medium tabular-nums text-slate-900">{formatNumber(rule.planned_tokens)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              );
            }) : (
              <div className="px-5 py-10 text-center text-sm text-slate-500">No past grouped allocations yet.</div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
