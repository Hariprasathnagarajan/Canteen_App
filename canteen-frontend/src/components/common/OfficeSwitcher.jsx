import { Building2 } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useOffice } from '../../context/OfficeContext';

const OfficeSwitcher = () => {
  const { user } = useAuth();
  const { offices, selectedOfficeId, setSelectedOfficeId, canSwitchOffice } = useOffice();
  const isGlobalOfficeUser = canSwitchOffice || user?.role === 'super_admin' || user?.is_superuser;

  if (isGlobalOfficeUser) {
    if (offices.length === 0) return null;
    return (
      <div className="inline-flex min-w-0 items-center gap-1.5 rounded-xl border border-cobalt-200 bg-cobalt-50/70 px-2.5 py-1.5 text-xs font-semibold text-cobalt-800 shadow-2xs">
        <Building2 className="h-4 w-4 shrink-0 text-cobalt-700" aria-hidden="true" />
        <select
          aria-label="Filter by office"
          value={selectedOfficeId}
          onChange={(event) => setSelectedOfficeId(event.target.value)}
          className="max-w-[160px] cursor-pointer bg-transparent text-xs font-semibold text-cobalt-800 outline-none"
        >
          <option value="all">All Offices</option>
          {offices.map((office) => (
            <option key={office.id} value={String(office.id)}>{office.name} ({office.code})</option>
          ))}
        </select>
      </div>
    );
  }

  if (['admin', 'staff_admin', 'staff', 'finance'].includes(user?.role)) {
    return (
      <div className="inline-flex min-w-0 items-center gap-1.5 rounded-xl border border-cobalt-200 bg-cobalt-50/70 px-3 py-1.5 text-xs font-semibold text-cobalt-800 shadow-2xs">
        <Building2 className="h-4 w-4 shrink-0 text-cobalt-700" aria-hidden="true" />
        <span className="truncate">{user?.office_name || (user?.office_code ? `Campus (${user.office_code})` : 'Assigned Campus')}</span>
      </div>
    );
  }

  return null;
};

export default OfficeSwitcher;
