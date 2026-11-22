import { describe, it, expect } from 'vitest';
import { getDefaultRoute } from './routes';

describe('getDefaultRoute', () => {
  it.each([
    ['super_admin', '/admin/dashboard'],
    ['admin', '/admin/tokens'],
    ['finance', '/finance/dashboard'],
    ['staff_admin', '/staff-admin/dashboard'],
    ['staff', '/staff/orders'],
    ['employee', '/employee/menu'],
    ['intern', '/employee/menu'],
    ['guest', '/guest/menu'],
    ['unknown_role', '/login'],
    [null, '/login'],
    [undefined, '/login'],
  ])('maps role "%s" to default route "%s"', (role, expectedRoute) => {
    expect(getDefaultRoute(role)).toBe(expectedRoute);
  });
});
