import {
  LayoutGrid,
  Users,
  Coins,
  Wallet,
  UtensilsCrossed,
  ClipboardList,
  BarChart3,
  Building2,
  ReceiptText,
} from 'lucide-react';

export const SUPER_ADMIN_GROUPS = [
  {
    id: 'dashboard',
    label: 'Dashboard',
    name: 'Dashboard',
    path: '/admin/dashboard',
    icon: LayoutGrid,
  },
  {
    id: 'user_module',
    label: 'User Module',
    name: 'User Module',
    children: [
      { id: 'users', label: 'Users', name: 'Users', path: '/admin/users', icon: Users },
      { id: 'tokens', label: 'Tokens', name: 'Tokens', path: '/admin/tokens', icon: Coins },
    ],
  },
  {
    id: 'cafeteria',
    label: 'Cafeteria',
    name: 'Cafeteria',
    children: [
      { id: 'orders', label: 'Order Queue', name: 'Order Queue', path: '/admin/orders', icon: ClipboardList },
      { id: 'menu', label: 'Menu Management', name: 'Menu Management', path: '/admin/menu', icon: UtensilsCrossed },
      { id: 'analytics', label: 'Cafeteria Analytics', name: 'Cafeteria Analytics', path: '/admin/analytics', icon: BarChart3 },
      { id: 'claims', label: 'Claims', name: 'Claims', path: '/claims', icon: ReceiptText },
    ],
  },
  {
    id: 'finance',
    label: 'Finance',
    name: 'Finance',
    path: '/finance',
    icon: Wallet,
  },
];

export const NAV_CONFIG = {
  super_admin: SUPER_ADMIN_GROUPS,
  admin: [
    { id: 'dashboard', name: 'Dashboard', label: 'Dashboard', path: '/admin/dashboard', icon: LayoutGrid },
    { id: 'orders', name: 'Orders', label: 'Orders', path: '/admin/orders', icon: ClipboardList },
    { id: 'menu', name: 'Menu', label: 'Menu', path: '/admin/menu', icon: UtensilsCrossed },
    { id: 'tokens', name: 'Tokens', label: 'Tokens', path: '/admin/tokens', icon: Coins },
    { id: 'users', name: 'Users', label: 'Users', path: '/admin/users', icon: Users },
    { id: 'claims', name: 'Claims', label: 'Claims', path: '/claims', icon: ReceiptText },
  ],
  finance: [
    { id: 'finance', name: 'Finance & Claims Hub', label: 'Finance & Claims Hub', path: '/finance/dashboard', icon: Wallet },
  ],
  staff_admin: [
    { id: 'analytics', name: 'Cafeteria Analytics', label: 'Cafeteria Analytics', path: '/staff-admin/dashboard', icon: LayoutGrid },
    { id: 'crew', name: 'Staff Crew', label: 'Staff Crew', path: '/admin/users', icon: Users },
    { id: 'orders', name: 'Order Queue', label: 'Order Queue', path: '/staff/orders', icon: ClipboardList },
    { id: 'menu', name: 'Menu', label: 'Menu', path: '/staff/menu', icon: UtensilsCrossed },
    { id: 'claims', name: 'Claims', label: 'Claims', path: '/staff-admin/claims', icon: ReceiptText },
  ],
  staff: [
    { id: 'orders', name: 'Orders', label: 'Orders', path: '/staff/orders', icon: ClipboardList },
    { id: 'menu', name: 'Menu', label: 'Menu', path: '/staff/menu', icon: UtensilsCrossed },
  ],
  employee: [
    { id: 'menu', name: 'Menu', label: 'Menu', path: '/employee/menu', icon: UtensilsCrossed },
    { id: 'orders', name: 'My Orders', label: 'My Orders', path: '/employee/orders', icon: ClipboardList },
  ],
  intern: [
    { id: 'menu', name: 'Menu', label: 'Menu', path: '/employee/menu', icon: UtensilsCrossed },
    { id: 'orders', name: 'My Orders', label: 'My Orders', path: '/employee/orders', icon: ClipboardList },
  ],
  guest: [
    { id: 'menu', name: 'Menu', label: 'Menu', path: '/guest/menu', icon: UtensilsCrossed },
    { id: 'orders', name: 'My Orders', label: 'My Orders', path: '/guest/orders', icon: ClipboardList },
  ],
};

export const getNavConfigForRole = (role) => {
  return NAV_CONFIG[role] || [];
};

