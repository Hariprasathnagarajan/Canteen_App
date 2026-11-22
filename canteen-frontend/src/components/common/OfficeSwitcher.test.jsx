import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import OfficeSwitcher from './OfficeSwitcher';
import * as AuthContextModule from '../../context/AuthContext';

vi.mock('../../context/AuthContext', () => ({
  useAuth: vi.fn(),
}));

describe('OfficeSwitcher Component', () => {
  it('renders null for super_admin role (no office dropdown or badge)', () => {
    vi.mocked(AuthContextModule.useAuth).mockReturnValue({
      user: { role: 'super_admin', is_superuser: false, username: 'superadmin' },
    });

    const { container } = render(<OfficeSwitcher />);
    expect(container.firstChild).toBeNull();
  });

  it('renders null when is_superuser is true', () => {
    vi.mocked(AuthContextModule.useAuth).mockReturnValue({
      user: { role: 'admin', is_superuser: true, username: 'rootadmin' },
    });

    const { container } = render(<OfficeSwitcher />);
    expect(container.firstChild).toBeNull();
  });

  it('renders campus badge for admin with assigned office name', () => {
    vi.mocked(AuthContextModule.useAuth).mockReturnValue({
      user: {
        role: 'admin',
        is_superuser: false,
        office_name: 'Trichy Campus',
        office_code: 'TRV',
      },
    });

    render(<OfficeSwitcher />);
    expect(screen.getByText('Trichy Campus')).toBeInTheDocument();
  });

  it('renders campus badge for staff with fallback campus code', () => {
    vi.mocked(AuthContextModule.useAuth).mockReturnValue({
      user: {
        role: 'staff',
        is_superuser: false,
        office_name: null,
        office_code: 'CHN',
      },
    });

    render(<OfficeSwitcher />);
    expect(screen.getByText('Campus (CHN)')).toBeInTheDocument();
  });

  it('renders null for diners (employee, intern, guest)', () => {
    for (const role of ['employee', 'intern', 'guest']) {
      vi.mocked(AuthContextModule.useAuth).mockReturnValue({
        user: { role, is_superuser: false, office_name: 'Trichy Campus' },
      });

      const { container } = render(<OfficeSwitcher />);
      expect(container.firstChild).toBeNull();
    }
  });

  it('renders null when user is null / unauthenticated', () => {
    vi.mocked(AuthContextModule.useAuth).mockReturnValue({
      user: null,
    });

    const { container } = render(<OfficeSwitcher />);
    expect(container.firstChild).toBeNull();
  });
});
