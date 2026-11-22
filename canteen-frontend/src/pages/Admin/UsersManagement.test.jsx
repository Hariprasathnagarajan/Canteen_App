import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import UsersManagement from './UsersManagement';
import { adminAPI } from '../../utils/api';

vi.mock('../../context/AuthContext', () => ({
  useAuth: () => ({ user: { role: 'super_admin' } }),
}));

vi.mock('../../utils/api', () => ({
  adminAPI: {
    getOperationsUsers: vi.fn(),
    getDiners: vi.fn(),
    getOffices: vi.fn(),
    getEntities: vi.fn(),
  },
}));

describe('UsersManagement account creation', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    adminAPI.getOperationsUsers.mockResolvedValue({ data: [] });
    adminAPI.getDiners.mockResolvedValue({ data: [] });
    adminAPI.getOffices.mockResolvedValue({ data: [{ id: 1, name: 'Main Office', code: 'HQ', is_active: true }] });
    adminAPI.getEntities.mockResolvedValue({ data: [] });
  });

  it('opens the operations account form and requires an office for staff roles', async () => {
    render(<UsersManagement />);
    await waitFor(() => expect(screen.getByText(/1 locations/)).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: 'Add Operations Staff' }));

    const officeSelect = screen.getByLabelText(/Assigned office/);
    expect(officeSelect).toBeRequired();
    expect(await screen.findByRole('option', { name: 'Main Office (HQ)' })).toBeInTheDocument();
  });

  it('opens the diner account form with its badge and office fields', async () => {
    render(<UsersManagement />);
    await waitFor(() => expect(adminAPI.getDiners).toHaveBeenCalled());
    fireEvent.click(screen.getByRole('tab', { name: /Cafeteria Diners/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Add Cafeteria Diner' }));

    expect(screen.getByLabelText(/Badge ID/)).toBeRequired();
    expect(screen.getByLabelText(/^Office/)).toBeRequired();
  });
});
