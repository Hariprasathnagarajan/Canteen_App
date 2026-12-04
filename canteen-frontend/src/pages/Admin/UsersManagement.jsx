import { useCallback, useEffect, useMemo, useState } from 'react';
import { Building2, Coins, Loader2, MapPin, Plus, Search, ShieldCheck, Trash2, Users } from 'lucide-react';
import { toast } from 'react-toastify';
import { adminAPI } from '../../utils/api';
import { useAuth } from '../../context/AuthContext';
import { useOffice } from '../../context/OfficeContext';
import Modal from '../../components/Modal';
import CreateOfficeModal from '../../components/canteen/CreateOfficeModal';
import CreateEntityModal from '../../components/canteen/CreateEntityModal';
import TopUpModal from '../../components/canteen/TopUpModal';

const OPERATIONS_ROLES = [
  { value: 'admin', label: 'Admin' },
  { value: 'staff_admin', label: 'Staff Admin' },
  { value: 'staff', label: 'Kitchen Staff' },
  { value: 'finance', label: 'Finance' },
  { value: 'super_admin', label: 'Super Admin' },
];
const DINER_TYPES = [
  { value: 'employee', label: 'Employee' },
  { value: 'intern', label: 'Intern' },
  { value: 'guest', label: 'Guest' },
];
const SHIFTS = [
  { value: 'day', label: 'Day' },
  { value: 'mid', label: 'Mid' },
  { value: 'night', label: 'Night' },
];

function EditOperationsModal({ account, offices, isSuperAdmin, isStaffAdmin, onClose, onSave, submitting }) {
  const [values, setValues] = useState({
    full_name: account.full_name || '', username: account.username || '', email: account.email || '',
    role: account.role || 'staff', office: String(account.office_id ?? account.office ?? ''),
    is_active: account.is_active !== false, password: '',
  });
  const update = (key, value) => setValues((previous) => ({ ...previous, [key]: value }));
  const roleOptions = isSuperAdmin
    ? OPERATIONS_ROLES
    : OPERATIONS_ROLES.filter(({ value }) => ['staff_admin', 'staff', 'finance'].includes(value));
  return <Modal onClose={onClose} title="Edit operations user" subtitle={`Update ${account.username}'s account and campus assignment.`} maxWidth="max-w-xl">
    <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); onSave({ ...values, office: isSuperAdmin ? (values.office ? Number(values.office) : null) : (account.office_id ? Number(account.office_id) : null), password: values.password || undefined }); }}>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="space-y-1.5 text-sm font-medium text-slate-700">Full name<input value={values.full_name} onChange={(event) => update('full_name', event.target.value)} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" /></label>
        <label className="space-y-1.5 text-sm font-medium text-slate-700">Username<input required value={values.username} onChange={(event) => update('username', event.target.value)} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" /></label>
        <label className="space-y-1.5 text-sm font-medium text-slate-700">Email<input type="email" value={values.email} onChange={(event) => update('email', event.target.value)} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" /></label>
        {isStaffAdmin ? (
          <div className="space-y-1.5 text-sm font-medium text-slate-700">Role<div className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 font-semibold text-slate-700">Kitchen Staff (staff)</div></div>
        ) : (
          <label className="space-y-1.5 text-sm font-medium text-slate-700">Role<select value={values.role} onChange={(event) => update('role', event.target.value)} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5">{roleOptions.map((role) => <option key={role.value} value={role.value}>{role.label}</option>)}</select></label>
        )}
        {isSuperAdmin && (
          <label className="space-y-1.5 text-sm font-medium text-slate-700">Assigned office<select required={['staff', 'staff_admin'].includes(values.role)} value={values.office} onChange={(event) => update('office', event.target.value)} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5"><option value="">Global / unassigned</option>{offices.map((office) => <option key={office.id} value={office.id}>{office.name}</option>)}</select></label>
        )}
        <label className="space-y-1.5 text-sm font-medium text-slate-700">New password (optional)<input type="password" autoComplete="new-password" value={values.password} onChange={(event) => update('password', event.target.value)} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" /></label>
      </div>
      <label className="flex items-center gap-2 text-sm font-medium text-slate-700"><input type="checkbox" checked={values.is_active} onChange={(event) => update('is_active', event.target.checked)} className="h-4 w-4 rounded border-slate-300" />Account active</label>
      <div className="flex justify-end gap-2 border-t border-slate-100 pt-4"><button type="button" onClick={onClose} className="rounded-xl px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-100">Cancel</button><button disabled={submitting} className="rounded-xl bg-indigo-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">{submitting ? 'Saving…' : 'Save changes'}</button></div>
    </form>
  </Modal>;
}

function EditDinerModal({ diner, offices, entities, isSuperAdmin, onClose, onSave, submitting }) {
  const [values, setValues] = useState({
    full_name: diner.full_name || diner.name || '', badge_id: diner.badge_id || diner.employee_id || diner.user_id || '', email: diner.email || '',
    diner_type: diner.diner_type || 'employee', office: String(diner.office_id ?? diner.office ?? ''),
    entity: String(diner.entity_id ?? diner.entity ?? ''), work_shift: diner.work_shift || diner.shift || 'day', is_active: diner.is_active !== false,
  });
  const update = (key, value) => setValues((previous) => ({ ...previous, [key]: value }));
  const options = entities.filter((entity) => !values.office || Number(entity.office_id ?? entity.office) === Number(values.office));
  return <Modal onClose={onClose} title={`Edit diner ${diner.badge_id}`} subtitle="Update the account, campus, and cafeteria profile together." maxWidth="max-w-2xl">
    <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); onSave({ ...values, office_id: isSuperAdmin ? Number(values.office) : Number(diner.office_id || values.office), entity_id: values.entity ? Number(values.entity) : null, full_name: values.full_name.trim() }); }}>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="space-y-1.5 text-sm font-medium text-slate-700">Full name<input value={values.full_name} onChange={(event) => update('full_name', event.target.value)} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" /></label>
        <label className="space-y-1.5 text-sm font-medium text-slate-700">Badge ID<input required value={values.badge_id} onChange={(event) => update('badge_id', event.target.value)} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" /></label>
        <label className="space-y-1.5 text-sm font-medium text-slate-700">Email<input type="email" value={values.email} onChange={(event) => update('email', event.target.value)} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" /></label>
        <label className="space-y-1.5 text-sm font-medium text-slate-700">Category<select value={values.diner_type} onChange={(event) => update('diner_type', event.target.value)} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5">{DINER_TYPES.map((type) => <option key={type.value} value={type.value}>{type.label}</option>)}</select></label>
        {isSuperAdmin && (
          <label className="space-y-1.5 text-sm font-medium text-slate-700">Office<select required value={values.office} onChange={(event) => setValues((previous) => ({ ...previous, office: event.target.value, entity: '' }))} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5">{offices.map((office) => <option key={office.id} value={office.id}>{office.name}</option>)}</select></label>
        )}
        <label className="space-y-1.5 text-sm font-medium text-slate-700">Entity<select value={values.entity} onChange={(event) => update('entity', event.target.value)} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5"><option value="">No entity</option>{options.map((entity) => <option key={entity.id} value={entity.id}>{entity.name}</option>)}</select></label>
        <label className="space-y-1.5 text-sm font-medium text-slate-700">Work shift<select value={values.work_shift} onChange={(event) => update('work_shift', event.target.value)} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5">{SHIFTS.map((shift) => <option key={shift.value} value={shift.value}>{shift.label}</option>)}</select></label>
      </div>
      <label className="flex items-center gap-2 text-sm font-medium text-slate-700"><input type="checkbox" checked={values.is_active} onChange={(event) => update('is_active', event.target.checked)} className="h-4 w-4 rounded border-slate-300" />Diner active</label>
      <div className="flex justify-end gap-2 border-t border-slate-100 pt-4"><button type="button" onClick={onClose} className="rounded-xl px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-100">Cancel</button><button disabled={submitting} className="rounded-xl bg-indigo-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">{submitting ? 'Saving…' : 'Save changes'}</button></div>
    </form>
  </Modal>;
}

function EditEntityModal({ entity, onClose, onSave, submitting }) {
  const [values, setValues] = useState({ name: entity.name || '', code: entity.code || '', is_active: entity.is_active !== false });
  const update = (key, value) => setValues((previous) => ({ ...previous, [key]: value }));
  return <Modal onClose={onClose} title={`Edit entity ${entity.name}`} subtitle="Update the entity name, code, and status." maxWidth="max-w-lg"><form className="space-y-4" onSubmit={(event) => { event.preventDefault(); onSave(values); }}>
    <label className="block space-y-1.5 text-sm font-medium text-slate-700">Name<input required value={values.name} onChange={(event) => update('name', event.target.value)} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" /></label>
    <label className="block space-y-1.5 text-sm font-medium text-slate-700">Code<input value={values.code} onChange={(event) => update('code', event.target.value.toUpperCase())} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" /></label>
    <label className="flex items-center gap-2 text-sm font-medium text-slate-700"><input type="checkbox" checked={values.is_active} onChange={(event) => update('is_active', event.target.checked)} className="h-4 w-4 rounded border-slate-300" />Entity active</label>
    <div className="flex justify-end gap-2 border-t border-slate-100 pt-4"><button type="button" onClick={onClose} className="rounded-xl px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-100">Cancel</button><button disabled={submitting} className="rounded-xl bg-indigo-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">{submitting ? 'Saving…' : 'Save changes'}</button></div>
  </form></Modal>;
}

function BulkDinerModal({ selectedCount, offices, entities, isSuperAdmin, onClose, onSave, submitting }) {
  const [values, setValues] = useState({ office_id: '', entity_id: '', work_shift: '', diner_type: '', is_active: '' });
  const update = (key, value) => setValues((previous) => ({ ...previous, [key]: value }));
  const availableEntities = entities.filter((entity) => !values.office_id || Number(entity.office_id ?? entity.office) === Number(values.office_id));
  return <Modal onClose={onClose} title="Bulk edit diners" subtitle={`Apply optional changes to ${selectedCount} selected diners.`} maxWidth="max-w-xl"><form className="space-y-4" onSubmit={(event) => { event.preventDefault(); const payload = {}; Object.entries(values).forEach(([key, value]) => { if (value === '') return; payload[key] = key === 'is_active' ? value === 'true' : key === 'entity_id' && value === 'null' ? null : ['office_id', 'entity_id'].includes(key) ? Number(value) : value; }); if (!isSuperAdmin) delete payload.office_id; onSave(payload); }}>
    {isSuperAdmin && (
      <label className="block space-y-1.5 text-sm font-medium text-slate-700">Assign / change office<select value={values.office_id} onChange={(event) => setValues((previous) => ({ ...previous, office_id: event.target.value, entity_id: '' }))} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5"><option value="">Keep unchanged</option>{offices.map((office) => <option key={office.id} value={office.id}>{office.name}</option>)}</select></label>
    )}
    <label className="block space-y-1.5 text-sm font-medium text-slate-700">Assign / change entity<select value={values.entity_id} onChange={(event) => update('entity_id', event.target.value)} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5"><option value="">Keep unchanged</option><option value="null">No entity</option>{availableEntities.map((entity) => <option key={entity.id} value={entity.id}>{entity.name}</option>)}</select></label>
    <div className="grid gap-4 sm:grid-cols-3"><label className="space-y-1.5 text-sm font-medium text-slate-700">Shift<select value={values.work_shift} onChange={(event) => update('work_shift', event.target.value)} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5"><option value="">Keep</option>{SHIFTS.map((shift) => <option key={shift.value} value={shift.value}>{shift.label}</option>)}</select></label><label className="space-y-1.5 text-sm font-medium text-slate-700">Category<select value={values.diner_type} onChange={(event) => update('diner_type', event.target.value)} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5"><option value="">Keep</option>{DINER_TYPES.map((type) => <option key={type.value} value={type.value}>{type.label}</option>)}</select></label><label className="space-y-1.5 text-sm font-medium text-slate-700">Status<select value={values.is_active} onChange={(event) => update('is_active', event.target.value)} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5"><option value="">Keep</option><option value="true">Active</option><option value="false">Inactive</option></select></label></div>
    <div className="flex justify-end gap-2 border-t border-slate-100 pt-4"><button type="button" onClick={onClose} className="rounded-xl px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-100">Cancel</button><button disabled={submitting} className="rounded-xl bg-indigo-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">{submitting ? 'Updating…' : 'Apply changes'}</button></div>
  </form></Modal>;
}

const rowsFrom = (data) => Array.isArray(data) ? data : data?.results || [];
const errorMessage = (error) => {
  const data = error?.response?.data;
  if (typeof data === 'string') return data;
  if (data?.detail || data?.error || data?.message) return data.detail || data.error || data.message;
  if (data && typeof data === 'object') {
    return Object.entries(data).map(([field, messages]) =>
      `${field.replaceAll('_', ' ')}: ${Array.isArray(messages) ? messages.join(' ') : messages}`
    ).join(' · ');
  }
  return error?.message || 'The request could not be completed.';
};

function OfficeAssignmentModal({ account, offices, onClose, onSave, submitting }) {
  const [officeId, setOfficeId] = useState(String(account.office_id ?? account.office ?? ''));
  const officeRequired = ['staff_admin', 'staff'].includes(account.role);
  return (
    <Modal onClose={onClose} title="Assign operations office" subtitle="Staff Admin and Staff accounts operate under the selected office." maxWidth="max-w-md">
      <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); onSave(officeId ? Number(officeId) : null); }}>
        <label className="block space-y-1.5 text-sm font-medium text-slate-700">
          Office
          <select value={officeId} onChange={(event) => setOfficeId(event.target.value)} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5">
            {!officeRequired && <option value="">Unassigned / Global</option>}
            {offices.map((office) => <option key={office.id} value={office.id}>{office.name}{office.code ? ` (${office.code})` : ''}</option>)}
          </select>
        </label>
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="rounded-xl px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-100">Cancel</button>
          <button disabled={submitting || (officeRequired && !officeId)} className="inline-flex min-h-10 items-center gap-2 rounded-xl bg-indigo-700 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-800 disabled:opacity-60">
            {submitting && <Loader2 size={15} className="animate-spin" />} Save assignment
          </button>
        </div>
      </form>
    </Modal>
  );
}

function DinerAssignmentModal({ diner, offices, entities, onClose, onSave, submitting }) {
  const [officeId, setOfficeId] = useState(String(diner.office_id || diner.office || ''));
  const [entityId, setEntityId] = useState(String(diner.entity_id || diner.entity || ''));
  const [workShift, setWorkShift] = useState(diner.work_shift || diner.shift || 'day');
  const availableEntities = entities.filter((entity) =>
    !officeId || Number(entity.office_id ?? entity.office) === Number(officeId)
  );

  return (
    <Modal onClose={onClose} title={`Assign ${diner.name || diner.username}`} subtitle="Update the diner’s campus, entity, and work shift together." maxWidth="max-w-lg">
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          onSave({
            office_id: Number(officeId),
            entity_id: entityId ? Number(entityId) : null,
            work_shift: workShift,
          });
        }}
      >
        <label className="block space-y-1.5 text-sm font-medium text-slate-700">
          Office <span className="text-rose-600">*</span>
          <select required value={officeId} onChange={(event) => { setOfficeId(event.target.value); setEntityId(''); }} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5">
            <option value="">Select an office</option>
            {offices.map((office) => <option key={office.id} value={office.id}>{office.name}{office.code ? ` (${office.code})` : ''}</option>)}
          </select>
        </label>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block space-y-1.5 text-sm font-medium text-slate-700">
            Entity
            <select value={entityId} onChange={(event) => setEntityId(event.target.value)} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5">
              <option value="">No entity</option>
              {availableEntities.map((entity) => <option key={entity.id} value={entity.id}>{entity.name}</option>)}
            </select>
          </label>
          <label className="block space-y-1.5 text-sm font-medium text-slate-700">
            Work shift
            <select value={workShift} onChange={(event) => setWorkShift(event.target.value)} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5">
              {SHIFTS.map((shift) => <option key={shift.value} value={shift.value}>{shift.label}</option>)}
            </select>
          </label>
        </div>
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="rounded-xl px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-100">Cancel</button>
          <button disabled={submitting || !officeId} className="inline-flex min-h-10 items-center gap-2 rounded-xl bg-indigo-700 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-800 disabled:opacity-60">
            {submitting && <Loader2 size={15} className="animate-spin" />} Save assignment
          </button>
        </div>
      </form>
    </Modal>
  );
}

function AccountModal({ kind, offices, entities, currentUser, onClose, onSave, onCreateOffice, submitting }) {
  const isDiner = kind === 'diner';
  const isSuperAdmin = currentUser?.role === 'super_admin' || currentUser?.is_superuser;
  const isStaffAdmin = currentUser?.role === 'staff_admin';
  const roleOptions = isSuperAdmin
    ? OPERATIONS_ROLES
    : OPERATIONS_ROLES.filter(({ value }) => ['staff_admin', 'staff', 'finance'].includes(value));
  const [values, setValues] = useState({
    username: '',
    email: '',
    password: '',
    role: 'staff',
    diner_type: 'employee',
    badge_id: '',
    office: isSuperAdmin ? '' : String(currentUser?.office_id || ''),
    entity: '',
    work_shift: 'day',
  });
  const operationsOfficeRequired = !isDiner && ['staff_admin', 'staff'].includes(values.role);
  const update = (key, value) => setValues((previous) => ({ ...previous, [key]: value }));

  return (
    <Modal
      onClose={onClose}
      title={isDiner ? 'Add cafeteria diner' : 'Add operations staff'}
      subtitle={isDiner ? 'Create a login and its separate diner wallet profile.' : 'Create an operations account without diner wallet fields.'}
      maxWidth="max-w-xl"
    >
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          const targetOffice = isSuperAdmin ? (values.office ? Number(values.office) : null) : (currentUser?.office_id ? Number(currentUser.office_id) : null);
          const payload = isDiner
            ? {
              username: values.username.trim(),
              email: values.email.trim(),
              password: values.password || undefined,
              diner_type: values.diner_type,
              badge_id: values.badge_id.trim(),
              office: targetOffice,
              entity: values.entity ? Number(values.entity) : null,
              work_shift: values.work_shift,
            }
            : {
              username: values.username.trim(),
              email: values.email.trim(),
              password: values.password || undefined,
              role: values.role,
              office: targetOffice,
            };
          onSave(payload);
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block space-y-1.5 text-sm font-medium text-slate-700">
            Username <span className="text-rose-600">*</span>
            <input required value={values.username} onChange={(event) => update('username', event.target.value)} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" autoComplete="off" />
          </label>
          {isDiner ? (
            <label className="block space-y-1.5 text-sm font-medium text-slate-700">
              Badge ID <span className="text-rose-600">*</span>
              <input required maxLength={50} value={values.badge_id} onChange={(event) => update('badge_id', event.target.value)} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" />
            </label>
          ) : (
            <label className="block space-y-1.5 text-sm font-medium text-slate-700">
              Role <span className="text-rose-600">*</span>
              {isStaffAdmin ? (
                <div className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 font-semibold text-slate-700">Kitchen Staff (staff)</div>
              ) : (
                <select required value={values.role} onChange={(event) => update('role', event.target.value)} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5">
                  {roleOptions.map((role) => (
                    <option key={role.value} value={role.value}>{role.label}</option>
                  ))}
                </select>
              )}
            </label>
          )}
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block space-y-1.5 text-sm font-medium text-slate-700">
            Email
            <input type="email" value={values.email} onChange={(event) => update('email', event.target.value)} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" />
          </label>
          <label className="block space-y-1.5 text-sm font-medium text-slate-700">
            Initial password <span className="text-xs font-normal text-slate-500">(optional; defaults to username or badge)</span>
            <input type="password" value={values.password} onChange={(event) => update('password', event.target.value)} className="w-full rounded-xl border border-slate-300 px-3 py-2.5" autoComplete="new-password" />
          </label>
        </div>
        {isDiner && (
          <div className={`grid gap-4 ${isSuperAdmin ? 'sm:grid-cols-3' : 'sm:grid-cols-2'}`}>
            <label className="block space-y-1.5 text-sm font-medium text-slate-700">
              Diner type
              <select value={values.diner_type} onChange={(event) => update('diner_type', event.target.value)} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5">
                {DINER_TYPES.map((type) => <option key={type.value} value={type.value}>{type.label}</option>)}
              </select>
            </label>
            {isSuperAdmin && (
              <label className="block space-y-1.5 text-sm font-medium text-slate-700">
                Office <span className="text-rose-600">*</span>
                <select required value={values.office} onChange={(event) => setValues((previous) => ({ ...previous, office: event.target.value, entity: '' }))} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5">
                  <option value="">Select an office</option>
                  {offices.map((office) => <option key={office.id} value={office.id}>{office.name}</option>)}
                </select>
              </label>
            )}
            <label className="block space-y-1.5 text-sm font-medium text-slate-700">
              Work shift
              <select value={values.work_shift} onChange={(event) => update('work_shift', event.target.value)} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5">
                {SHIFTS.map((shift) => <option key={shift.value} value={shift.value}>{shift.label}</option>)}
              </select>
            </label>
          </div>
        )}
        {isDiner && (
          <label className="block space-y-1.5 text-sm font-medium text-slate-700">
            Entity
            <select value={values.entity} onChange={(event) => update('entity', event.target.value)} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5">
              <option value="">No entity</option>
              {entities
                .filter((entity) => {
                  const targetOffice = values.office || (!isSuperAdmin ? currentUser?.office_id : null);
                  return !targetOffice || Number(entity.office_id ?? entity.office) === Number(targetOffice);
                })
                .map((entity) => <option key={entity.id} value={entity.id}>{entity.name}</option>)}
            </select>
          </label>
        )}
        {!isDiner && isSuperAdmin && (
          <>
            <label className="block space-y-1.5 text-sm font-medium text-slate-700">
              Assigned office {operationsOfficeRequired && <span className="text-rose-600">*</span>}
              <select required={operationsOfficeRequired} value={values.office} onChange={(event) => update('office', event.target.value)} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5">
                {!operationsOfficeRequired && <option value="">Global / no office assignment</option>}
                {offices.map((office) => <option key={office.id} value={office.id}>{office.name}{office.code ? ` (${office.code})` : ''}</option>)}
              </select>
            </label>
            {operationsOfficeRequired && offices.length === 0 && <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900"><p>This role requires an active office. Create an office first.</p><button type="button" onClick={onCreateOffice} className="mt-2 font-semibold text-indigo-700 underline underline-offset-2">Create office</button></div>}
          </>
        )}
        <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
          <button type="button" onClick={onClose} className="min-h-10 rounded-xl px-4 text-sm font-semibold text-slate-700 hover:bg-slate-100">Cancel</button>
          <button disabled={submitting || (isSuperAdmin && operationsOfficeRequired && !values.office)} className="inline-flex min-h-10 items-center gap-2 rounded-xl bg-indigo-700 px-4 text-sm font-semibold text-white hover:bg-indigo-800 disabled:opacity-60">
            {submitting ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} Create account
          </button>
        </div>
      </form>
    </Modal>
  );
}

export default function UsersManagement() {
  const { user: currentUser } = useAuth();
  const { offices: sharedOffices, refreshOffices } = useOffice();
  const isSuperAdmin = Boolean(currentUser?.role === 'super_admin' || currentUser?.is_superuser);
  const isStaffAdmin = currentUser?.role === 'staff_admin';
  const [activeTab, setActiveTab] = useState('operations');
  const [operations, setOperations] = useState([]);
  const [diners, setDiners] = useState([]);
  const [offices, setOffices] = useState(sharedOffices);
  const [entities, setEntities] = useState([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [search, setSearch] = useState('');
  const [officeFilter, setOfficeFilter] = useState('all');
  const [dinerTypeFilter, setDinerTypeFilter] = useState('all');
  const [entityFilter, setEntityFilter] = useState('all');
  const [shiftFilter, setShiftFilter] = useState('all');
  const [showAccountModal, setShowAccountModal] = useState(false);
  const [showOfficeModal, setShowOfficeModal] = useState(false);
  const [showEntityModal, setShowEntityModal] = useState(false);
  const [officeTarget, setOfficeTarget] = useState(null);
  const [dinerTarget, setDinerTarget] = useState(null);
  const [topUpTarget, setTopUpTarget] = useState(null);
  const [officeEditTarget, setOfficeEditTarget] = useState(null);
  const [entityEditTarget, setEntityEditTarget] = useState(null);
  const [operationEditTarget, setOperationEditTarget] = useState(null);
  const [dinerEditTarget, setDinerEditTarget] = useState(null);
  const [selectedDinerIds, setSelectedDinerIds] = useState([]);
  const [bulkDinerOpen, setBulkDinerOpen] = useState(false);

  const loadData = useCallback(async (signal) => {
    setLoading(true);
    try {
      const [operationsResponse, dinersResponse, entitiesResponse] = await Promise.all([
        adminAPI.getOperationsUsers({}, { signal }),
        adminAPI.getDiners({}, { signal }),
        adminAPI.getEntities({}, { signal }),
      ]);
      setOperations(rowsFrom(operationsResponse.data));
      setDiners(rowsFrom(dinersResponse.data));
      setEntities(rowsFrom(entitiesResponse.data));
    } catch (error) {
      if (signal?.aborted || error.code === 'ERR_CANCELED') return;
      toast.error(errorMessage(error), { toastId: 'users-directory-load' });
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    setOffices(sharedOffices);
  }, [sharedOffices]);

  useEffect(() => {
    const controller = new AbortController();
    loadData(controller.signal);
    return () => controller.abort();
  }, [loadData]);

  const visibleOperations = useMemo(() => operations.filter((account) => {
    const term = search.trim().toLowerCase();
    const officeId = account.office_id ?? account.office;
    return (!term || [account.username, account.email, account.role, account.office_name].some((value) => String(value || '').toLowerCase().includes(term)))
      && (officeFilter === 'all' || Number(officeId) === Number(officeFilter));
  }), [operations, search, officeFilter]);

  const visibleDiners = useMemo(() => diners.filter((diner) => {
    const term = search.trim().toLowerCase();
    const officeId = diner.office_id ?? diner.office;
    return (!term || [diner.name, diner.username, diner.badge_id, diner.email, diner.entity_name].some((value) => String(value || '').toLowerCase().includes(term)))
      && (officeFilter === 'all' || Number(officeId) === Number(officeFilter))
      && (dinerTypeFilter === 'all' || diner.diner_type === dinerTypeFilter)
      && (entityFilter === 'all' || String(diner.entity_id ?? diner.entity ?? '') === entityFilter)
      && (shiftFilter === 'all' || diner.work_shift === shiftFilter);
  }), [diners, search, officeFilter, dinerTypeFilter, entityFilter, shiftFilter]);

  const saveAccount = async (payload) => {
    setSubmitting(true);
    try {
      if (activeTab === 'diners') await adminAPI.createDiner(payload);
      else await adminAPI.createOperationsUser(payload);
      toast.success(activeTab === 'diners' ? 'Cafeteria diner created.' : 'Operations account created.');
      setShowAccountModal(false);
      await loadData();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setSubmitting(false);
    }
  };

  const saveOfficeAssignment = async (officeId) => {
    setSubmitting(true);
    try {
      await adminAPI.assignStaffOffice(officeTarget.id, { office_id: officeId });
      toast.success('Office assignment updated.');
      setOfficeTarget(null);
      await loadData();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setSubmitting(false);
    }
  };

  const saveDinerAssignment = async (payload) => {
    setSubmitting(true);
    try {
      await adminAPI.assignDinerOffice(dinerTarget.id, payload);
      toast.success('Diner campus assignment updated.');
      setDinerTarget(null);
      await loadData();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setSubmitting(false);
    }
  };

  const saveOperationEdit = async (payload) => {
    setSubmitting(true);
    try {
      await adminAPI.updateOperationsUser(operationEditTarget.id, payload);
      toast.success('Operations account updated.');
      setOperationEditTarget(null);
      await loadData();
    } catch (error) { toast.error(errorMessage(error)); }
    finally { setSubmitting(false); }
  };

  const saveDinerEdit = async (payload) => {
    setSubmitting(true);
    try {
      await adminAPI.updateDiner(dinerEditTarget.id, payload);
      toast.success('Diner profile updated.');
      setDinerEditTarget(null);
      setSelectedDinerIds((ids) => ids.filter((id) => id !== dinerEditTarget.id));
      await loadData();
    } catch (error) { toast.error(errorMessage(error)); }
    finally { setSubmitting(false); }
  };

  const saveBulkDiners = async (changes) => {
    if (!Object.keys(changes).length) { toast.error('Choose at least one field to update.'); return; }
    setSubmitting(true);
    try {
      const response = await adminAPI.bulkUpdateDiners(selectedDinerIds, changes);
      toast.success(`${response.data?.updated ?? selectedDinerIds.length} diner profiles updated.`);
      setBulkDinerOpen(false);
      setSelectedDinerIds([]);
      await loadData();
    } catch (error) { toast.error(errorMessage(error)); }
    finally { setSubmitting(false); }
  };

  const saveEntityEdit = async (payload) => {
    setSubmitting(true);
    try {
      await adminAPI.updateEntity(entityEditTarget.id, payload);
      toast.success('Entity updated.');
      setEntityEditTarget(null);
      await loadData();
    } catch (error) { toast.error(errorMessage(error)); }
    finally { setSubmitting(false); }
  };

  const deleteOperation = async (account) => {
    if (account.id === currentUser?.id) {
      toast.error('You cannot delete your own active account.');
      return;
    }
    if (!window.confirm(`Are you sure you want to delete operations user "${account.username}"? This action cannot be undone.`)) {
      return;
    }
    setSubmitting(true);
    try {
      await adminAPI.deleteOperationsUser(account.id);
      toast.success(`User "${account.username}" deleted successfully.`);
      setOperations((prev) => prev.filter((u) => u.id !== account.id));
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setSubmitting(false);
    }
  };

  const deleteDiner = async (diner) => {
    const label = diner.badge_id || diner.username || 'this diner';
    if (!window.confirm(`Are you sure you want to delete diner "${label}"? This will remove the diner profile and login account. This action cannot be undone.`)) {
      return;
    }
    setSubmitting(true);
    try {
      await adminAPI.deleteDiner(diner.id);
      toast.success(`Diner "${label}" deleted successfully.`);
      setDiners((prev) => prev.filter((d) => d.id !== diner.id));
      setSelectedDinerIds((ids) => ids.filter((id) => id !== diner.id));
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setSubmitting(false);
    }
  };

  const toggleAllVisibleDiners = () => {
    const ids = visibleDiners.map((diner) => diner.id);
    setSelectedDinerIds((selected) => ids.length && ids.every((id) => selected.includes(id))
      ? selected.filter((id) => !ids.includes(id))
      : Array.from(new Set([...selected, ...ids])));
  };

  const displayRows = activeTab === 'operations' ? visibleOperations : visibleDiners;

  return (
    <main className="space-y-5 p-4 sm:p-6">
      <header className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-indigo-700">Directory</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-950">People & access</h1>
          <p className="mt-1 max-w-2xl text-sm text-slate-600">Operations access and cafeteria wallets live in separate records, with campus assignments managed here.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {isSuperAdmin && (
            <button type="button" onClick={() => setShowOfficeModal(true)} className="inline-flex min-h-10 items-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 text-sm font-semibold text-slate-700 hover:bg-slate-50">
              <Building2 size={16} /> Create Office
            </button>
          )}
          <button type="button" onClick={() => setShowEntityModal(true)} className="inline-flex min-h-10 items-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 text-sm font-semibold text-slate-700 hover:bg-slate-50">
            <MapPin size={16} /> Create Entity
          </button>
          <button type="button" onClick={() => setShowAccountModal(true)} className="inline-flex min-h-10 items-center gap-2 rounded-xl bg-indigo-700 px-3.5 text-sm font-semibold text-white shadow-sm hover:bg-indigo-800">
            <Plus size={16} /> {activeTab === 'operations' ? 'Add Operations Staff' : 'Add Cafeteria Diner'}
          </button>
        </div>
      </header>

      <section className="grid gap-4 xl:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
          <div className="mb-3 flex items-center justify-between"><h2 className="text-sm font-bold text-slate-900">Offices</h2><span className="text-xs text-slate-500">{offices.length} locations</span></div>
          <div className="space-y-2">{offices.map((office) => <article key={office.id} className="flex items-center justify-between gap-3 rounded-xl border border-slate-100 px-3 py-2.5"><div className="min-w-0"><p className="truncate text-sm font-semibold text-slate-900">{office.name} <span className="font-mono text-xs text-slate-500">{office.code}</span></p><p className="mt-0.5 text-xs text-slate-500">{office.entities?.length || 0} entities · {office.is_active ? 'Active' : 'Inactive'}</p></div>{isSuperAdmin && <button type="button" onClick={() => setOfficeEditTarget(office)} className="min-h-9 shrink-0 rounded-lg border border-slate-200 px-3 text-xs font-semibold text-indigo-700 hover:bg-indigo-50">✎ Edit</button>}</article>)}{!offices.length && <p className="py-5 text-center text-sm text-slate-500">No offices found.</p>}</div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
          <div className="mb-3 flex items-center justify-between"><h2 className="text-sm font-bold text-slate-900">Entities</h2><span className="text-xs text-slate-500">{entities.length} companies</span></div>
          <div className="space-y-2">{entities.map((entity) => <article key={entity.id} className="flex items-center justify-between gap-3 rounded-xl border border-slate-100 px-3 py-2.5"><div className="min-w-0"><p className="truncate text-sm font-semibold text-slate-900">{entity.name} <span className="font-mono text-xs text-slate-500">{entity.code}</span></p><p className="mt-0.5 text-xs text-slate-500">{entity.office_name || 'No office'} · {entity.is_active ? 'Active' : 'Inactive'}</p></div><button type="button" onClick={() => setEntityEditTarget(entity)} className="min-h-9 shrink-0 rounded-lg border border-slate-200 px-3 text-xs font-semibold text-indigo-700 hover:bg-indigo-50">✎ Edit</button></article>)}{!entities.length && <p className="py-5 text-center text-sm text-slate-500">No entities found.</p>}</div>
        </div>
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white shadow-sm">
        <div className="flex flex-col gap-4 border-b border-slate-100 p-4 sm:p-5 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex w-fit rounded-xl bg-slate-100 p-1" role="tablist" aria-label="People categories">
            <button type="button" role="tab" aria-selected={activeTab === 'operations'} onClick={() => { setActiveTab('operations'); setSearch(''); }} className={`inline-flex min-h-10 items-center gap-2 rounded-lg px-3.5 text-sm font-semibold ${activeTab === 'operations' ? 'bg-white text-slate-950 shadow-sm' : 'text-slate-600 hover:text-slate-900'}`}>
              <ShieldCheck size={16} /> Operations & Admin Staff <span className="tabular-nums text-xs text-slate-500">{operations.length}</span>
            </button>
            <button type="button" role="tab" aria-selected={activeTab === 'diners'} onClick={() => { setActiveTab('diners'); setSearch(''); }} className={`inline-flex min-h-10 items-center gap-2 rounded-lg px-3.5 text-sm font-semibold ${activeTab === 'diners' ? 'bg-white text-slate-950 shadow-sm' : 'text-slate-600 hover:text-slate-900'}`}>
              <Users size={16} /> Cafeteria Diners <span className="tabular-nums text-xs text-slate-500">{diners.length}</span>
            </button>
          </div>
          <div className="flex flex-wrap gap-2">
            <label className="relative min-w-56 flex-1 lg:flex-none">
              <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search name, ID, email…" className="min-h-10 w-full rounded-xl border border-slate-200 bg-slate-50 pl-9 pr-3 text-sm outline-none focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100" />
            </label>
            <select aria-label="Filter by office" value={officeFilter} onChange={(event) => setOfficeFilter(event.target.value)} className="min-h-10 rounded-xl border border-slate-200 bg-white px-3 text-sm font-medium text-slate-700">
              <option value="all">All offices</option>
              {offices.map((office) => <option key={office.id} value={office.id}>{office.name}</option>)}
            </select>
            {activeTab === 'diners' && (
              <>
                <select aria-label="Filter by diner type" value={dinerTypeFilter} onChange={(event) => setDinerTypeFilter(event.target.value)} className="min-h-10 rounded-xl border border-slate-200 bg-white px-3 text-sm font-medium text-slate-700">
                  <option value="all">All diner types</option>
                  {DINER_TYPES.map((type) => <option key={type.value} value={type.value}>{type.label}</option>)}
                </select>
                <select aria-label="Filter by entity" value={entityFilter} onChange={(event) => setEntityFilter(event.target.value)} className="min-h-10 rounded-xl border border-slate-200 bg-white px-3 text-sm font-medium text-slate-700">
                  <option value="all">All entities</option>
                  {entities.map((entity) => <option key={entity.id} value={entity.id}>{entity.name}</option>)}
                </select>
                <select aria-label="Filter by shift" value={shiftFilter} onChange={(event) => setShiftFilter(event.target.value)} className="min-h-10 rounded-xl border border-slate-200 bg-white px-3 text-sm font-medium text-slate-700">
                  <option value="all">All shifts</option>
                  {SHIFTS.map((shift) => <option key={shift.value} value={shift.value}>{shift.label}</option>)}
                </select>
              </>
            )}
          </div>
        </div>

        {activeTab === 'diners' && selectedDinerIds.length > 0 && <div className="mx-4 mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-indigo-100 bg-indigo-50 px-4 py-3 sm:mx-5"><p className="text-sm font-semibold text-indigo-950">{selectedDinerIds.length} Diners Selected</p><div className="flex gap-2"><button type="button" onClick={() => setBulkDinerOpen(true)} className="rounded-lg bg-indigo-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-800">Bulk Edit</button><button type="button" onClick={() => setSelectedDinerIds([])} className="rounded-lg px-3 py-2 text-xs font-semibold text-indigo-700 hover:bg-indigo-100">Clear</button></div></div>}

        {loading ? (
          <div className="flex min-h-56 items-center justify-center gap-2 text-sm font-medium text-slate-500"><Loader2 size={18} className="animate-spin" /> Loading directory…</div>
        ) : displayRows.length === 0 ? (
          <div className="px-6 py-16 text-center">
            <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-2xl bg-slate-100 text-slate-500">{activeTab === 'operations' ? <ShieldCheck size={20} /> : <Users size={20} />}</div>
            <h2 className="mt-4 text-sm font-semibold text-slate-900">{search ? 'No matching accounts' : 'No accounts in this view'}</h2>
            <p className="mt-1 text-sm text-slate-500">{search ? 'Try another name, badge ID, email, or office.' : 'Create an account to populate this directory.'}</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500">
                {activeTab === 'operations' ? (
                  <tr><th className="px-5 py-3.5">Staff name & username</th><th className="px-5 py-3.5">Email</th><th className="px-5 py-3.5">Role</th><th className="px-5 py-3.5">Assigned office</th><th className="px-5 py-3.5">Status</th><th className="px-5 py-3.5 text-right">Actions</th></tr>
                ) : (
                  <tr><th className="px-5 py-3.5"><input type="checkbox" aria-label="Select all visible diners" checked={visibleDiners.length > 0 && visibleDiners.every((diner) => selectedDinerIds.includes(diner.id))} onChange={toggleAllVisibleDiners} className="h-4 w-4 rounded border-slate-300" /></th><th className="px-5 py-3.5">Diner & badge ID</th><th className="px-5 py-3.5">Category</th><th className="px-5 py-3.5">Office / entity</th><th className="px-5 py-3.5">Shift</th><th className="px-5 py-3.5 text-right">Wallet</th><th className="px-5 py-3.5 text-right">Actions</th></tr>
                )}
              </thead>
              <tbody className="divide-y divide-slate-100">
                {activeTab === 'operations' ? visibleOperations.map((account) => (
                  <tr key={account.id} className="hover:bg-slate-50/70">
                    <td className="px-5 py-4"><p className="font-semibold text-slate-900">{account.full_name || account.username}</p><p className="mt-0.5 text-xs text-slate-500">@{account.username}</p></td>
                    <td className="px-5 py-4 text-slate-600">{account.email || '—'}</td>
                    <td className="px-5 py-4"><span className="rounded-full bg-indigo-50 px-2.5 py-1 text-xs font-semibold capitalize text-indigo-800">{account.role.replaceAll('_', ' ')}</span></td>
                    <td className="px-5 py-4 text-slate-700">{account.office_name || (account.office_id || account.office ? offices.find((office) => office.id === Number(account.office_id ?? account.office))?.name : 'All Offices (Global)')}</td>
                    <td className="px-5 py-4"><span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${account.is_active ? 'bg-emerald-50 text-emerald-800' : 'bg-slate-100 text-slate-600'}`}>{account.is_active ? 'Active' : 'Inactive'}</span></td>
                    <td className="px-5 py-4 text-right"><div className="flex justify-end gap-2"><button type="button" onClick={() => setOperationEditTarget(account)} className="min-h-9 rounded-lg border border-slate-200 px-3 text-xs font-semibold text-indigo-700 hover:bg-indigo-50">✎ Edit</button>{isSuperAdmin && <button type="button" onClick={() => setOfficeTarget(account)} className="min-h-9 rounded-lg border border-slate-200 px-3 text-xs font-semibold text-slate-700 hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-800">Assign Office</button>}<button type="button" onClick={() => deleteOperation(account)} disabled={submitting || account.id === currentUser?.id} className="min-h-9 rounded-lg border border-rose-200 px-2.5 text-xs font-semibold text-rose-600 hover:bg-rose-50 hover:border-rose-300 disabled:opacity-40 transition-colors" title="Delete operations user"><Trash2 size={14} /></button></div></td>
                  </tr>
                )) : visibleDiners.map((diner) => (
                  <tr key={diner.id} className="hover:bg-slate-50/70">
                    <td className="px-5 py-4"><input type="checkbox" aria-label={`Select ${diner.full_name || diner.name || diner.username}`} checked={selectedDinerIds.includes(diner.id)} onChange={() => setSelectedDinerIds((ids) => ids.includes(diner.id) ? ids.filter((id) => id !== diner.id) : [...ids, diner.id])} className="h-4 w-4 rounded border-slate-300" /></td>
                    <td className="px-5 py-4"><p className="font-semibold text-slate-900">{diner.full_name || diner.name || diner.username}</p><p className="mt-0.5 text-xs text-slate-500">{diner.badge_id}</p></td>
                    <td className="px-5 py-4"><span className="rounded-full bg-sky-50 px-2.5 py-1 text-xs font-semibold capitalize text-sky-800">{diner.diner_type}</span></td>
                    <td className="px-5 py-4"><p className="font-medium text-slate-800">{diner.office_name || 'Unassigned'}</p><p className="mt-0.5 text-xs text-slate-500">{diner.entity_name || 'No entity'}</p></td>
                    <td className="px-5 py-4 capitalize text-slate-700">{diner.work_shift || 'day'}</td>
                    <td className="px-5 py-4 text-right"><span className="inline-flex items-center justify-end gap-1.5 font-semibold tabular-nums text-slate-900"><Coins size={15} className="text-amber-600" />{diner.monthly_tokens ?? 0}</span></td>
                    <td className="px-5 py-4"><div className="flex justify-end gap-2"><button type="button" onClick={() => setDinerEditTarget(diner)} className="min-h-9 rounded-lg border border-slate-200 px-3 text-xs font-semibold text-indigo-700 hover:bg-indigo-50">✎ Edit</button><button type="button" onClick={() => setTopUpTarget({ id: diner.id, diner_id: diner.id, username: diner.full_name || diner.name || diner.username, user_id: diner.badge_id, tokens: diner.monthly_tokens, monthly_tokens: diner.monthly_tokens })} className="min-h-9 rounded-lg bg-emerald-700 px-3 text-xs font-semibold text-white hover:bg-emerald-800">Top-Up</button>{isSuperAdmin && <button type="button" onClick={() => setDinerTarget(diner)} className="min-h-9 rounded-lg border border-slate-200 px-3 text-xs font-semibold text-slate-700 hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-800">Assign Office</button>}<button type="button" onClick={() => deleteDiner(diner)} disabled={submitting} className="min-h-9 rounded-lg border border-rose-200 px-2.5 text-xs font-semibold text-rose-600 hover:bg-rose-50 hover:border-rose-300 disabled:opacity-40 transition-colors" title="Delete cafeteria diner"><Trash2 size={14} /></button></div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <footer className="flex items-center justify-between border-t border-slate-100 px-5 py-3 text-xs text-slate-500">
          <span>{displayRows.length} {activeTab === 'operations' ? 'operations accounts' : 'diners'}</span>
          <span>Wallets are stored on CafeteriaDiner profiles.</span>
        </footer>
      </section>

      {showAccountModal && <AccountModal kind={activeTab === 'diners' ? 'diner' : 'operations'} offices={offices.filter((office) => office.is_active !== false)} entities={entities.filter((entity) => entity.is_active !== false)} currentUser={currentUser} onClose={() => setShowAccountModal(false)} onCreateOffice={() => { setShowAccountModal(false); setShowOfficeModal(true); }} onSave={saveAccount} submitting={submitting} />}
      {officeTarget && <OfficeAssignmentModal account={officeTarget} offices={offices} onClose={() => setOfficeTarget(null)} onSave={saveOfficeAssignment} submitting={submitting} />}
      {dinerTarget && <DinerAssignmentModal diner={dinerTarget} offices={offices} entities={entities} onClose={() => setDinerTarget(null)} onSave={saveDinerAssignment} submitting={submitting} />}
      {officeEditTarget && <CreateOfficeModal isOpen onClose={() => setOfficeEditTarget(null)} officeToEdit={officeEditTarget} onOfficeCreated={async () => { setOfficeEditTarget(null); await refreshOffices(); await loadData(); }} />}
      {entityEditTarget && <EditEntityModal entity={entityEditTarget} onClose={() => setEntityEditTarget(null)} onSave={saveEntityEdit} submitting={submitting} />}
      {operationEditTarget && <EditOperationsModal account={operationEditTarget} offices={offices.filter((office) => office.is_active)} isSuperAdmin={isSuperAdmin} isStaffAdmin={isStaffAdmin} onClose={() => setOperationEditTarget(null)} onSave={saveOperationEdit} submitting={submitting} />}
      {dinerEditTarget && <EditDinerModal diner={dinerEditTarget} offices={offices.filter((office) => office.is_active)} entities={entities.filter((entity) => entity.is_active)} isSuperAdmin={isSuperAdmin} onClose={() => setDinerEditTarget(null)} onSave={saveDinerEdit} submitting={submitting} />}
      {bulkDinerOpen && <BulkDinerModal selectedCount={selectedDinerIds.length} offices={offices.filter((office) => office.is_active)} entities={entities.filter((entity) => entity.is_active)} isSuperAdmin={isSuperAdmin} onClose={() => setBulkDinerOpen(false)} onSave={saveBulkDiners} submitting={submitting} />}
      <CreateOfficeModal isOpen={showOfficeModal} onClose={() => setShowOfficeModal(false)} onOfficeCreated={async () => { setShowOfficeModal(false); await refreshOffices(); await loadData(); }} />
      <CreateEntityModal isOpen={showEntityModal} onClose={() => setShowEntityModal(false)} onEntityCreated={loadData} />
      <TopUpModal
        isOpen={Boolean(topUpTarget)}
        user={topUpTarget}
        onClose={() => setTopUpTarget(null)}
        onSuccess={(...args) => {
          setDiners((current) => current.map((diner) => diner.id === args[1] ? { ...diner, monthly_tokens: args[2] } : diner));
        }}
      />
    </main>
  );
}
