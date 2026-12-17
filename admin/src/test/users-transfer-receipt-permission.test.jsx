import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { api } from '../api.js';
import Users from '../pages/Users.jsx';

vi.mock('../api.js', () => ({ api: { get: vi.fn(), put: vi.fn() } }));
vi.mock('../auth.jsx', () => ({ useAuth: () => ({ user: { user_id: 1, role: 'ADMIN' } }) }));

const userPath = '/admin/users/7';
const permissionsPath = `${userPath}/permissions`;
const overrideKey = 'transfer-receipt-resolve';

function response(body) {
  return { ok: true, json: async () => body };
}

function mockUser(role) {
  const user = {
    user_id: 7, username: 'manager', full_name: 'Warehouse manager',
    role, warehouse_ids: [12], allowed_functions: [], is_active: true,
  };
  let pageKeys = ['transfer-orders', 'quarantine-release'];
  if (role === 'ADMIN') pageKeys = ['transfer-orders', 'warehouse-map-edit'];
  api.get.mockImplementation(async (path) => {
    if (path === '/admin/users') return response({ users: [user] });
    if (path === permissionsPath) return response({ page_keys: pageKeys, is_full_access: role === 'ADMIN' });
    if (path === '/admin/warehouses') {
      return response({ warehouses: [{ warehouse_id: 12, warehouse_code: 'DEST', warehouse_name: 'Destination' }] });
    }
  });
  api.put.mockImplementation(async (path, body) => {
    if (path === permissionsPath && role === 'USER') pageKeys = body.page_keys;
    return response({ user_id: 7 });
  });
}

async function openUser() {
  fireEvent.click(await screen.findByRole('button', { name: 'Edit' }));
  return within(await screen.findByRole('dialog'));
}

describe('Transfer receipt discrepancy permission', () => {
  beforeEach(() => vi.resetAllMocks());

  it('loads and saves the explicit override without changing the page grant or assigned warehouse', async () => {
    mockUser('USER');
    render(<Users />);
    let dialog = await openUser();
    const pageGrant = dialog.getByRole('checkbox', { name: 'Transfer Orders', exact: true });
    await waitFor(() => expect(pageGrant).toBeChecked());
    const overrides = within(dialog.getByText('Overrides').closest('.card'));
    const permission = overrides.getByRole('checkbox', { name: 'Receipt discrepancies' });
    expect(permission).not.toBeChecked();
    expect(overrides.getByRole('checkbox', { name: 'Release quarantined stock in assigned warehouses' })).toBeChecked();

    fireEvent.click(permission);
    fireEvent.click(dialog.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(permissionsPath, {
      page_keys: ['transfer-orders', 'quarantine-release', overrideKey],
    }));
    expect(api.put).toHaveBeenCalledWith(userPath, expect.objectContaining({ role: 'USER', warehouse_ids: [12] }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());

    dialog = await openUser();
    await waitFor(() => expect(dialog.getByRole('checkbox', { name: 'Receipt discrepancies' })).toBeChecked());
  });

  it('does not display or add the override when editing an ADMIN', async () => {
    mockUser('ADMIN');
    render(<Users />);
    const dialog = await openUser();
    expect(dialog.queryByRole('checkbox', { name: 'Receipt discrepancies' })).not.toBeInTheDocument();
    await waitFor(() => expect(api.get).toHaveBeenCalledWith(permissionsPath));
    fireEvent.click(dialog.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(permissionsPath, {
      page_keys: ['transfer-orders', 'warehouse-map-edit'],
    }));
  });
});
