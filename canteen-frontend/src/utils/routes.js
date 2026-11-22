/**
 * Route resolution utilities
 */

export const getDefaultRoute = (role) => {
  switch (role) {
    case 'super_admin':
      return '/admin/dashboard';
    case 'admin':
      return '/admin/tokens';
    case 'finance':
      return '/finance/dashboard';
    case 'staff_admin':
      return '/staff-admin/dashboard';
    case 'staff':
      return '/staff/orders';
    case 'employee':
    case 'intern':
      return '/employee/menu';
    case 'guest':
      return '/guest/menu';
    default:
      return '/login';
  }
};
