import { useState, useEffect, useRef } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import { Menu as MenuIcon, X, ChevronRight, ChevronDown } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useProfileModal } from '../context/ProfileModalContext';
import vdartLogo from '../assets/vdart.svg';
import LogoutButton from './LogoutButton';
import TokenPill from './canteen/TokenPill';
import OfficeSwitcher from './common/OfficeSwitcher';
import { SUPER_ADMIN_GROUPS, getNavConfigForRole } from '../utils/navigation';

const DINER_ROLES = ['employee', 'intern', 'guest'];

const Navbar = () => {
  const { user, isAuthenticated, loading } = useAuth();
  const { openProfile } = useProfileModal();
  const location = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const [openDropdown, setOpenDropdown] = useState(null);
  const desktopNavRef = useRef(null);

  // Close menus on route navigation
  useEffect(() => {
    setMenuOpen(false);
    setOpenDropdown(null);
  }, [location.pathname]);

  // Close menus on Escape key
  useEffect(() => {
    const onKeyDown = (e) => {
      if (e.key === 'Escape') {
        setMenuOpen(false);
        setOpenDropdown(null);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  // Close dropdown on outside click
  useEffect(() => {
    if (!openDropdown) return undefined;
    const handleClickOutside = (e) => {
      if (desktopNavRef.current && !desktopNavRef.current.contains(e.target)) {
        setOpenDropdown(null);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [openDropdown]);

  const isSuperAdmin = user?.role === 'super_admin';
  const isDiner = DINER_ROLES.includes(user?.role);
  const standardNavItems = !isSuperAdmin && user ? getNavConfigForRole(user.role) : [];

  const isPathActive = (path) => {
    if (!path) return false;
    if (location.pathname === path) return true;
    if (path === '/admin/orders' && (location.pathname === '/staff/orders' || location.pathname.startsWith('/staff/orders/'))) return true;
    if (path === '/admin/menu' && (location.pathname === '/staff/menu' || location.pathname.startsWith('/staff/menu/'))) return true;
    if (path === '/admin/analytics' && (location.pathname === '/staff-admin/dashboard' || location.pathname.startsWith('/staff-admin/dashboard/'))) return true;
    if (path === '/finance' && location.pathname.startsWith('/finance')) return true;
    if (path === '/staff/claims' && (location.pathname === '/staff-admin/claims' || location.pathname === '/staff/claims')) return true;
    return location.pathname.startsWith(path + '/');
  };

  const isGroupActive = (item) => {
    if (item.path) return isPathActive(item.path);
    if (Array.isArray(item.children)) {
      return item.children.some((child) => isPathActive(child.path));
    }
    return false;
  };

  if (loading || !isAuthenticated) return null;

  const roleBadge = {
    super_admin: 'bg-ink text-white border-ink',
    admin: 'bg-cobalt-100 text-cobalt-800 border-cobalt-200',
    finance: 'bg-amber-100 text-amber-800 border-amber-200',
    staff_admin: 'bg-indigo-100 text-indigo-800 border-indigo-200',
    staff: 'bg-leaf-50 text-leaf-700 border-leaf-600/30',
    employee: 'bg-cobalt-50 text-cobalt-700 border-cobalt-200',
    intern: 'bg-teal-50 text-teal-700 border-teal-200',
    guest: 'bg-slate-100 text-slate-700 border-slate-200',
  };

  return (
    <header className="sticky top-0 z-40 px-2 pt-1.5 sm:px-4 sm:pt-2.5">
      <nav className="glass-nav mx-auto max-w-[1400px] rounded-xl sm:rounded-2xl shadow-card">
        <div className="flex h-12 sm:h-14 items-center justify-between gap-2.5 px-2.5 sm:px-4">
          {/* Brand Logo (wordmark contains "VDart" already) */}
          <Link to="/" className="flex shrink-0 items-center" aria-label="VDart Cafe home">
            <img src={vdartLogo} alt="VDart Cafe" className="h-7 w-auto sm:h-8" />
          </Link>

          {/* Desktop/Laptop Navigation Bar (Hidden on Mobile) */}
          <div
            ref={desktopNavRef}
            className="hidden items-center gap-1 rounded-full border border-slate-200/80 bg-white/70 p-1 lg:flex"
          >
            {isSuperAdmin ? (
              SUPER_ADMIN_GROUPS.map((item) => {
                const groupActive = isGroupActive(item);
                const Icon = item.icon;
                const hasChildren = Array.isArray(item.children) && item.children.length > 0;
                const isOpen = openDropdown === item.id;

                if (!hasChildren) {
                  return (
                    <Link
                      key={item.id}
                      to={item.path}
                      className={`relative inline-flex items-center gap-1.5 rounded-full px-3 py-2 text-[13px] font-semibold transition-colors duration-200 xl:px-4 xl:text-sm ${
                        groupActive ? 'text-white' : 'text-ink-soft hover:text-ink'
                      }`}
                    >
                      {groupActive && (
                        <motion.span
                          layoutId="nav-pill"
                          transition={{ type: 'spring', stiffness: 380, damping: 32 }}
                          className="absolute inset-0 rounded-full bg-cobalt-600"
                        />
                      )}
                      {Icon && <Icon className="relative z-10 h-4 w-4" strokeWidth={2} />}
                      <span className="relative z-10">{item.label || item.name}</span>
                    </Link>
                  );
                }

                return (
                  <div key={item.id} className="relative">
                    <button
                      type="button"
                      onClick={() => setOpenDropdown((prev) => (prev === item.id ? null : item.id))}
                      aria-haspopup="menu"
                      aria-expanded={isOpen}
                      className={`relative inline-flex items-center gap-1.5 rounded-full px-3 py-2 text-[13px] font-semibold transition-colors duration-200 xl:px-4 xl:text-sm ${
                        groupActive ? 'text-white' : 'text-ink-soft hover:text-ink'
                      }`}
                    >
                      {groupActive && (
                        <motion.span
                          layoutId="nav-pill"
                          transition={{ type: 'spring', stiffness: 380, damping: 32 }}
                          className="absolute inset-0 rounded-full bg-cobalt-600"
                        />
                      )}
                      <span className="relative z-10">{item.label || item.name}</span>
                      <ChevronDown
                        className={`relative z-10 h-3.5 w-3.5 transition-transform duration-200 ${
                          isOpen ? 'rotate-180' : ''
                        }`}
                        strokeWidth={2.2}
                      />
                    </button>

                    <AnimatePresence>
                      {isOpen && (
                        <motion.div
                          role="menu"
                          initial={{ opacity: 0, y: 6, scale: 0.96 }}
                          animate={{ opacity: 1, y: 0, scale: 1 }}
                          exit={{ opacity: 0, y: 4, scale: 0.96 }}
                          transition={{ duration: 0.15 }}
                          className="absolute left-0 mt-2 min-w-[200px] overflow-hidden rounded-2xl border border-slate-200/90 bg-white/95 p-1.5 shadow-xl backdrop-blur-md z-50"
                        >
                          {item.children.map((child) => {
                            const childActive = isPathActive(child.path);
                            const ChildIcon = child.icon;
                            return (
                              <Link
                                key={child.id}
                                to={child.path}
                                role="menuitem"
                                onClick={() => setOpenDropdown(null)}
                                className={`flex items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-semibold transition-colors ${
                                  childActive
                                    ? 'bg-cobalt-50 text-cobalt-700 font-bold'
                                    : 'text-slate-700 hover:bg-slate-100/80 hover:text-ink'
                                }`}
                              >
                                {ChildIcon && (
                                  <ChildIcon
                                    className={`h-4 w-4 ${childActive ? 'text-cobalt-600' : 'text-slate-400'}`}
                                    strokeWidth={2}
                                  />
                                )}
                                <span>{child.label || child.name}</span>
                              </Link>
                            );
                          })}
                        </motion.div>
                      )}
                    </AnimatePresence>
                  </div>
                );
              })
            ) : (
              standardNavItems.map((item) => {
                const active = isPathActive(item.path);
                const Icon = item.icon;
                return (
                  <Link
                    key={item.path}
                    to={item.path}
                    className={`relative inline-flex items-center gap-1.5 rounded-full px-3 py-2 text-[13px] font-semibold transition-colors duration-200 xl:px-4 xl:text-sm ${
                      active ? 'text-white' : 'text-ink-soft hover:text-ink'
                    }`}
                  >
                    {active && (
                      <motion.span
                        layoutId="nav-pill"
                        transition={{ type: 'spring', stiffness: 380, damping: 32 }}
                        className="absolute inset-0 rounded-full bg-cobalt-600"
                      />
                    )}
                    {Icon && <Icon className="relative z-10 h-4 w-4" strokeWidth={2} />}
                    <span className="relative z-10">{item.label || item.name}</span>
                  </Link>
                );
              })
            )}
          </div>

          {/* Right side items */}
          <div className="flex items-center gap-2 sm:gap-2.5">
            <OfficeSwitcher />

            {/* Monthly wallet pill: diners only */}
            {isDiner && (
              <TokenPill
                value={user?.diner_profile?.monthly_tokens ?? user?.monthly_tokens ?? user?.tokens ?? 0}
                tone="light"
              />
            )}

            {/* Desktop user profile badge (Hidden on mobile) → opens profile modal */}
            <button
              type="button"
              onClick={openProfile}
              aria-label="Open profile"
              className="hidden items-center gap-2.5 rounded-full border border-slate-200/80 bg-white/70 py-1 pl-1 pr-3 transition-colors hover:bg-white active:scale-[0.98] lg:flex"
            >
              <span className="flex h-8 w-8 items-center justify-center rounded-full bg-cobalt-600 text-xs font-extrabold text-white">
                {(user?.name || user?.username || 'U')[0].toUpperCase()}
              </span>
              <span className="hidden max-w-[140px] flex-col text-left leading-tight xl:flex">
                <span className="truncate text-[13px] font-bold text-ink">{user?.name || user?.username}</span>
                <span className="truncate text-[11px] text-ink-mute">
                  {user?.office_code || user?.office_name ? `${user?.office_code || user?.office_name} · ` : ''}{user?.role}
                </span>
              </span>
              <span className={`rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider ${roleBadge[user?.role] || 'bg-slate-100 text-slate-700 border-slate-200'}`}>
                {user?.role}
              </span>
            </button>

            {/* Logout button: desktop/laptop */}
            <div className="hidden lg:block">
              <LogoutButton variant="ghost" size="sm" showLabel={false} className="rounded-full" />
            </div>

            {/* Mobile hamburger menu trigger */}
            <button
              type="button"
              onClick={() => setMenuOpen((v) => !v)}
              className="flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200/80 bg-white/70 text-ink shadow-2xs transition-transform active:scale-95 lg:hidden"
              aria-label={menuOpen ? 'Close menu' : 'Open menu'}
              aria-expanded={menuOpen}
              aria-controls="mobile-menu"
            >
              {menuOpen ? <X className="h-4 w-4" strokeWidth={2.2} /> : <MenuIcon className="h-4 w-4" strokeWidth={2.2} />}
            </button>
          </div>
        </div>

        {/* Mobile menu dropdown */}
        <AnimatePresence>
          {menuOpen && (
            <motion.div
              id="mobile-menu"
              initial={{ opacity: 0, y: -8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ type: 'spring', stiffness: 380, damping: 32 }}
              className="lg:hidden"
            >
              <div className="max-h-[calc(100vh-5rem)] overflow-y-auto border-t border-slate-200/80 px-3 py-3">
                {/* Signed-in user → opens profile modal */}
                <button
                  type="button"
                  onClick={() => {
                    setMenuOpen(false);
                    openProfile();
                  }}
                  className="flex w-full items-center gap-3 rounded-2xl bg-paper/80 p-3 text-left transition-colors hover:bg-paper-dark active:scale-[0.99]"
                >
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-cobalt-600 text-sm font-extrabold text-white">
                    {(user?.name || user?.username || 'U')[0].toUpperCase()}
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-bold text-ink">{user?.name || user?.username}</p>
                    <p className="truncate text-xs text-ink-mute">
                      View profile · {user?.office_code || user?.office_name ? `${user?.office_code || user?.office_name} · ` : ''}{user?.role}
                    </p>
                  </div>
                  <ChevronRight className="h-4 w-4 shrink-0 text-slate-400" />
                </button>

                {/* Navigation links */}
                <div className="mt-2 space-y-1">
                  {isSuperAdmin ? (
                    SUPER_ADMIN_GROUPS.map((item) => {
                      const hasChildren = Array.isArray(item.children) && item.children.length > 0;
                      if (!hasChildren) {
                        const active = isPathActive(item.path);
                        const Icon = item.icon;
                        return (
                          <Link
                            key={item.id}
                            to={item.path}
                            onClick={() => setMenuOpen(false)}
                            className={`flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold transition-colors ${
                              active ? 'bg-cobalt-600 text-white' : 'text-ink-soft hover:bg-paper-dark hover:text-ink'
                            }`}
                          >
                            {Icon && <Icon className="h-4 w-4" strokeWidth={2} />}
                            <span>{item.label || item.name}</span>
                          </Link>
                        );
                      }

                      return (
                        <div key={item.id} className="pt-2 pb-1">
                          <div className="px-3 py-1 text-[11px] font-bold uppercase tracking-wider text-slate-400">
                            {item.label || item.name}
                          </div>
                          <div className="mt-0.5 space-y-0.5 pl-2 border-l-2 border-slate-200/60 ml-3">
                            {item.children.map((child) => {
                              const active = isPathActive(child.path);
                              const ChildIcon = child.icon;
                              return (
                                <Link
                                  key={child.id}
                                  to={child.path}
                                  onClick={() => setMenuOpen(false)}
                                  className={`flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm font-semibold transition-colors ${
                                    active ? 'bg-cobalt-600 text-white' : 'text-ink-soft hover:bg-paper-dark hover:text-ink'
                                  }`}
                                >
                                  {ChildIcon && <ChildIcon className="h-4 w-4" strokeWidth={2} />}
                                  <span>{child.label || child.name}</span>
                                </Link>
                              );
                            })}
                          </div>
                        </div>
                      );
                    })
                  ) : (
                    standardNavItems.map((item) => {
                      const active = isPathActive(item.path);
                      const Icon = item.icon;
                      return (
                        <Link
                          key={item.path}
                          to={item.path}
                          onClick={() => setMenuOpen(false)}
                          className={`flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold transition-colors ${
                            active ? 'bg-cobalt-600 text-white' : 'text-ink-soft hover:bg-paper-dark hover:text-ink'
                          }`}
                        >
                          {Icon && <Icon className="h-4 w-4" strokeWidth={2} />}
                          <span>{item.label || item.name}</span>
                        </Link>
                      );
                    })
                  )}
                </div>

                {/* Logout */}
                <div className="mt-2 border-t border-slate-200/80 pt-2">
                  <LogoutButton variant="ghost" size="sm" showLabel className="w-full justify-start px-3 py-2.5 text-sm" />
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </nav>

      {/* Backdrop behind the open mobile menu */}
      {menuOpen && (
        <button
          type="button"
          aria-label="Close menu"
          onClick={() => setMenuOpen(false)}
          className="fixed inset-0 z-[-1] cursor-default bg-slate-950/25 backdrop-blur-[2px] lg:hidden"
        />
      )}
    </header>
  );
};

export default Navbar;
