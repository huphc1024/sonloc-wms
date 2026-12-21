import { StrictMode } from 'react';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Outlet } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App.jsx';
import { api } from '../api.js';
import Sidebar from '../components/Sidebar.jsx';
import { LocaleProvider } from '../i18n/locale.jsx';
import ServiceOverview from '../pages/ServiceOverview.jsx';

vi.mock('../api.js', () => ({ api: { get: vi.fn() } }));
vi.mock('../auth.jsx', () => ({ useAuth: () => ({ user }) }));
vi.mock('../warehouse.jsx', () => ({ useWarehouse: () => ({ warehouseId: null }) }));
vi.mock('../components/Layout.jsx', () => ({ default: () => <><Sidebar /><Outlet /></> }));

const endpoint = '/admin/service-overview';
const overview = {
  tenant: 'alpha',
  plan: { code: 'warehouse', name: 'WMS Kho' },
  usage: { active_warehouses: 1, active_warehouse_limit: 2 },
  subscription: { renewal_date: '2027-02-01', state: 'active' },
};
let user;

function response(status, data = {}) {
  return { status, ok: status >= 200 && status < 300, json: async () => data };
}

function renderPage(element = <ServiceOverview />) {
  return render(
    <StrictMode>
      <MemoryRouter initialEntries={['/service/overview?tenant=beta']}>
        <LocaleProvider>{element}</LocaleProvider>
      </MemoryRouter>
    </StrictMode>,
  );
}

describe('Service overview', () => {
  beforeEach(() => {
    user = { user_id: 1, role: 'ADMIN' };
    api.get.mockReset();
    api.get.mockImplementation(async (path) => path === endpoint
      ? response(200, overview)
      : response(200, { allowed: false }));
  });

  it('mounts at the Admin route with the tenant sidebar and existing shortcuts', async () => {
    renderPage(<App />);
    expect(await screen.findByText('WMS Kho')).toBeInTheDocument();
    expect(screen.getByText('alpha')).toBeInTheDocument();
    expect(screen.getByText('1 of 2')).toBeInTheDocument();
    expect(screen.getByText('02/01/2027')).toBeInTheDocument();
    expect(screen.getByText('Active')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Service overview' })).toHaveAttribute('href', '/service/overview');
    expect(screen.getByRole('link', { name: 'Warehouses' })).toHaveAttribute('href', '/data/warehouses');
    expect(screen.getAllByRole('link', { name: 'Users' }).map((link) => link.getAttribute('href'))).toEqual(['/users', '/users']);
    expect(screen.queryByRole('link', { name: 'Subscriptions' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /environments/i })).not.toBeInTheDocument();
    expect(api.get.mock.calls.filter(([path]) => path.startsWith(endpoint))).toEqual([[endpoint]]);
  });

  it('does not show the link or request tenant service data for a USER on direct navigation', () => {
    user = { user_id: 2, role: 'USER', allowed_pages: ['users'] };
    renderPage(<App />);
    expect(screen.getByRole('alert')).toHaveTextContent('You do not have access');
    expect(screen.queryByRole('link', { name: 'Service overview' })).not.toBeInTheDocument();
    expect(api.get).not.toHaveBeenCalledWith(endpoint);
  });

  it('keeps operator navigation behind its existing access check', async () => {
    api.get.mockResolvedValue(response(200, { allowed: true }));
    renderPage(<Sidebar />);
    expect(await screen.findByRole('link', { name: 'Subscriptions' })).toHaveAttribute('href', '/service/subscriptions');
    expect(screen.getByRole('link', { name: /environments/i })).toHaveAttribute('href', '/service/environments');
    expect(api.get).not.toHaveBeenCalledWith(endpoint);
  });

  it('shows loading and a distinct message for environments returning 404', async () => {
    api.get.mockResolvedValue(response(404));
    renderPage();
    expect(screen.getByRole('status')).toHaveTextContent('Loading');
    expect(await screen.findByRole('alert')).toHaveTextContent('unavailable in this environment');
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument();
    expect(api.get).toHaveBeenCalledExactlyOnceWith(endpoint);
  });

  it('keeps plan and usage visible when the renewal policy is missing', async () => {
    api.get.mockResolvedValue(response(200, {
      ...overview, usage: { active_warehouses: 0, active_warehouse_limit: null }, subscription: null,
    }));
    renderPage();
    expect(await screen.findByText('Renewal policy has not been synced for this company.')).toBeInTheDocument();
    expect(screen.getByText('0 (no limit)')).toBeInTheDocument();
    expect(screen.getByText('WMS Kho')).toBeInTheDocument();
    expect(screen.queryByText('Renewal date')).not.toBeInTheDocument();
  });

  it('shows a read-only subscription in Vietnamese with the same calendar date', async () => {
    localStorage.setItem('sentry_admin_locale', 'vi');
    api.get.mockResolvedValue(response(200, {
      ...overview, subscription: { renewal_date: '2027-02-01', state: 'read_only' },
      warehouse_setup: { warehouse_code: 'WH-01', receiving_bin: true, storage_bin: false },
    }));
    renderPage();
    expect(await screen.findByText('Chỉ đọc')).toBeInTheDocument();
    expect(screen.getByText('01/02/2027')).toBeInTheDocument();
    expect(screen.getByText('1 trên 2')).toBeInTheDocument();
    const guide = within(screen.getByRole('region', { name: 'Thiết lập kho đầu tiên' }));
    expect(guide.getByText(/Thuê bao đang ở chế độ chỉ đọc/)).toBeInTheDocument();
    expect(guide.queryByRole('link')).not.toBeInTheDocument();
  });

  it('links to setup screens and refreshes progress in one overview request', async () => {
    api.get.mockResolvedValueOnce(response(200, {
      ...overview, warehouse_setup: { warehouse_code: null },
    })).mockResolvedValueOnce(response(200, {
      ...overview, warehouse_setup: {
        warehouse_code: 'WH-01', receiving_bin: true, storage_bin: false,
        item: true, staff: false, first_order: false,
      },
    }));
    renderPage();
    const guide = within(await screen.findByRole('region', { name: 'Set up your first warehouse' }));
    expect(guide.getByRole('link', { name: 'Warehouses' })).toHaveAttribute('href', '/data/warehouses');
    expect(guide.queryByRole('link', { name: 'Bins' })).not.toBeInTheDocument();
    fireEvent.click(guide.getByRole('button', { name: 'Refresh progress' }));
    const refreshed = within(await screen.findByRole('region', { name: 'Set up your first warehouse' }));
    expect(refreshed.getByText('Warehouse in setup: WH-01')).toBeInTheDocument();
    expect(refreshed.getByRole('link', { name: 'Bins' })).toHaveAttribute('href', '/data/bins');
    expect(refreshed.getByRole('link', { name: 'Purchase Orders' })).toHaveAttribute('href', '/purchase-orders');
    expect(refreshed.getAllByText('Done')).toHaveLength(2);
    expect(api.get.mock.calls).toEqual([[endpoint], [endpoint]]);
  });

  it.each([['server response', response(503)], ['network failure', new Error('offline')]])(
    'allows one retry after a %s',
    async (_, failure) => {
      if (failure instanceof Error) api.get.mockRejectedValueOnce(failure);
      else api.get.mockResolvedValueOnce(failure);
      renderPage();
      expect(await screen.findByRole('alert')).toHaveTextContent('Could not load the service overview');
      fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
      await waitFor(() => expect(screen.getByText('WMS Kho')).toBeInTheDocument());
      expect(api.get.mock.calls).toEqual([[endpoint], [endpoint]]);
    },
  );
});
