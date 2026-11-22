import { describe, it, expect } from 'vitest';
import { SUPER_ADMIN_GROUPS, NAV_CONFIG, getNavConfigForRole } from './navigation';

describe('navigation configuration', () => {
  it('defines all 4 required groups for super_admin', () => {
    expect(SUPER_ADMIN_GROUPS).toHaveLength(4);
    const groupIds = SUPER_ADMIN_GROUPS.map((g) => g.id);
    expect(groupIds).toEqual(['dashboard', 'user_module', 'cafeteria', 'finance']);
  });

  it('contains all previous Super Admin routes exactly once across groups', () => {
    const expectedRoutes = [
      '/admin/dashboard',
      '/admin/users',
      '/admin/tokens',
      '/admin/orders',
      '/admin/menu',
      '/admin/analytics',
      '/claims',
      '/finance',
    ];

    const collectedRoutes = [];
    SUPER_ADMIN_GROUPS.forEach((group) => {
      if (group.path) {
        collectedRoutes.push(group.path);
      }
      if (Array.isArray(group.children)) {
        group.children.forEach((child) => {
          if (child.path) {
            collectedRoutes.push(child.path);
          }
        });
      }
    });

    expect(collectedRoutes).toHaveLength(expectedRoutes.length);
    expectedRoutes.forEach((route) => {
      expect(collectedRoutes).toContain(route);
      const count = collectedRoutes.filter((r) => r === route).length;
      expect(count).toBe(1);
    });
  });

  it('provides expected navigation items for other roles matching flat lists', () => {
    expect(NAV_CONFIG.admin.map((i) => i.path)).toEqual([
      '/admin/dashboard',
      '/admin/orders',
      '/admin/menu',
      '/admin/tokens',
      '/admin/users',
      '/claims',
    ]);

    expect(NAV_CONFIG.finance.map((i) => i.path)).toEqual([
      '/finance/dashboard',
    ]);

    expect(NAV_CONFIG.staff_admin.map((i) => i.path)).toEqual([
      '/staff-admin/dashboard',
      '/admin/users',
      '/staff/orders',
      '/staff/menu',
      '/staff-admin/claims',
    ]);

    expect(NAV_CONFIG.staff.map((i) => i.path)).toEqual([
      '/staff/orders',
      '/staff/menu',
    ]);

    expect(NAV_CONFIG.employee.map((i) => i.path)).toEqual([
      '/employee/menu',
      '/employee/orders',
    ]);

    expect(NAV_CONFIG.guest.map((i) => i.path)).toEqual([
      '/guest/menu',
      '/guest/orders',
    ]);
  });

  it('returns empty list for unknown roles with getNavConfigForRole', () => {
    expect(getNavConfigForRole('unknown')).toEqual([]);
    expect(getNavConfigForRole(null)).toEqual([]);
    expect(getNavConfigForRole(undefined)).toEqual([]);
  });
});

