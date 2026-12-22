import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../api.js';
import Layout from '../components/Layout.jsx';
import DeliveryTrips from '../pages/DeliveryTrips.jsx';
import Users from '../pages/Users.jsx';

vi.mock('../api.js', () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn() } }));
vi.mock('../auth.jsx', () => ({ useAuth: () => ({ user }) }));
vi.mock('../warehouse.jsx', () => ({ useWarehouse: () => ({ warehouseId: null }) }));
vi.mock('../components/TopBar.jsx', () => ({ default: () => null }));

const root = '/admin/delivery-trips';
const number = 'TRIP-001';
let user;

function response(data, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => data };
}

function wire({ allowed = true, canSettle = true, status = 'draft', hasTrip = true, declared = true, quotes } = {}) {
  const trip = {
    trip_id: 1, trip_number: number, warehouse_id: 4, warehouse_code: 'WH-A',
    carrier_name: 'Carrier A', vehicle_plate: null, status, planned_packages: 10,
    delivered_packages: status === 'delivered' || status === 'settled' ? 10 : 0,
    ...(declared && { declared_receivable_vnd: 100000, declared_payable_vnd: 80000 }),
  };
  const stop = {
    stop_id: 5, so_id: 21, so_number: 'SO-021', delivery_address: 'Destination A',
    planned_packages: 10, delivered_packages: trip.delivered_packages, attempts: [],
  };
  const fixture = { trip, stop, hasTrip };
  api.get.mockImplementation(async (path) => {
    if (path === `${root}/access`) return response({ allowed, can_settle: canSettle });
    if (path.startsWith(`${root}?`)) return response({ trips: fixture.hasTrip ? [trip] : [], page: 1, per_page: 25, total: +fixture.hasTrip });
    if (path === `${root}/1`) return response({
      trip: { ...trip }, stops: [{ ...stop, attempts: [...stop.attempts] }],
      can_dispatch: trip.status === 'draft', can_record_delivery: trip.status === 'dispatched',
      can_settle: canSettle && trip.status === 'delivered',
      rate_quotes: quotes,
    });
    if (path === `${root}/warehouses`) return response({ warehouses: [
      { warehouse_id: 4, warehouse_code: 'WH-A', warehouse_name: 'Source A' },
      { warehouse_id: 8, warehouse_code: 'WH-B', warehouse_name: 'Source B' },
    ] });
    if (path.startsWith(`${root}/eligible-orders?warehouse_id=4`)) return response({ orders: [
      { so_id: 21, so_number: 'SO-021', customer_name: 'Customer A', delivery_address: 'Destination A' },
    ] });
    if (path.startsWith(`${root}/eligible-orders?`)) return response({ orders: [] });
    if (path.startsWith(`${root}/rate-cards?`)) return response({ rate_cards: [] });
    if (path.startsWith(`${root}/settlements.csv`)) return { ...response({}), blob: async () => new Blob(['trip_number']) };
    return response({});
  });
  api.post.mockImplementation(async (path, payload) => {
    if (path === root) fixture.hasTrip = true;
    if (path.endsWith('/dispatch')) trip.status = 'dispatched';
    if (path.endsWith('/deliveries')) {
      stop.delivered_packages += payload.delivered_packages;
      trip.delivered_packages += payload.delivered_packages;
      stop.attempts.push({ ...payload, recorded_by: 'staff', created_at: '2026-12-18T08:00:00Z' });
      if (trip.delivered_packages === 10) trip.status = 'delivered';
    }
    if (path.endsWith('/settle')) Object.assign(trip, payload, { status: 'settled', settled_by: 'billing' });
    return response({ trip_id: 1, status: trip.status });
  });
  return fixture;
}

function opening() {
  return render(<MemoryRouter initialEntries={['/delivery-trips']}>
    <Routes><Route element={<Layout />}>
      <Route path="/delivery-trips" element={<DeliveryTrips />} />
    </Route></Routes>
  </MemoryRouter>);
}

async function openDetail() {
  fireEvent.click(await screen.findByRole('button', { name: number }));
  return within(await screen.findByRole('dialog', { name: number }));
}

function change(form, label, value) {
  fireEvent.change(form.getByLabelText(label), { target: { value } });
}

describe('Delivery trips Admin', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    user = { role: 'ADMIN', user_id: 5, allowed_pages: [] };
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('hides the menu and business requests when the pilot is disabled', async () => {
    wire({ allowed: false, canSettle: false });
    opening();
    expect(await screen.findByRole('alert')).toHaveTextContent('unavailable');
    expect(screen.queryByRole('link', { name: 'Delivery trips' })).not.toBeInTheDocument();
    expect(api.get.mock.calls.filter(([path]) => path.startsWith(root)).map(([path]) => path)).toEqual([`${root}/access`]);
  });

  it('saves the delivery-trips grant through the existing user permissions form', async () => {
    api.get.mockImplementation(async (path) => {
      if (path === '/admin/users') return response({ users: [
        { user_id: 7, username: 'dispatch', full_name: 'Dispatcher', role: 'USER', warehouse_ids: [4] },
      ] });
      if (path === '/admin/users/7/permissions') return response({ page_keys: [] });
      return response({ warehouses: [] });
    });
    api.put.mockResolvedValue(response({ user_id: 7 }));
    render(<Users />);
    fireEvent.click(await screen.findByRole('button', { name: 'Edit' }));
    const dialog = within(await screen.findByRole('dialog'));
    const grant = dialog.getByRole('checkbox', { name: 'Delivery trips' });
    expect(grant).not.toBeChecked();
    fireEvent.click(grant);
    fireEvent.click(dialog.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/admin/users/7/permissions', {
      page_keys: ['delivery-trips'],
    }));
  });

  it('creates a draft using eligible orders from the chosen warehouse, then dispatches separately', async () => {
    wire({ hasTrip: false, declared: false });
    opening();
    expect(await screen.findByRole('link', { name: 'Delivery trips' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Create trip' }));
    const form = within(await screen.findByRole('dialog', { name: 'Create trip' }));
    await form.findByRole('option', { name: /WH-A/ });
    change(form, 'Source warehouse', '4');
    fireEvent.click(await form.findByRole('button', { name: 'Add SO-021' }));
    change(form, 'Source warehouse', '8');
    expect(form.queryByLabelText('Planned packages for SO-021')).not.toBeInTheDocument();
    expect(await form.findByText('No eligible orders found in this warehouse.')).toBeInTheDocument();
    change(form, 'Source warehouse', '4');
    fireEvent.click(await form.findByRole('button', { name: 'Add SO-021' }));
    change(form, 'Planned packages for SO-021', '10');
    change(form, 'Carrier', 'Carrier A');
    fireEvent.click(form.getByRole('button', { name: 'Create trip' }));
    const detail = within(await screen.findByRole('dialog', { name: number }));
    expect(api.post).toHaveBeenCalledExactlyOnceWith(root, {
      request_id: expect.any(String), warehouse_id: 4, carrier_name: 'Carrier A',
      stops: [{ so_id: 21, planned_packages: 10 }],
    });
    expect(detail.getByText('Draft')).toBeInTheDocument();
    fireEvent.click(detail.getByRole('button', { name: 'Dispatch trip' }));
    expect(await detail.findByRole('form', { name: 'Delivery for SO-021' })).toBeInTheDocument();
    expect(api.post).toHaveBeenNthCalledWith(2, `${root}/1/dispatch`, {});
  });

  it('prints the upcoming and recorded PODs without saving a delivery', async () => {
    const { stop } = wire({ status: 'dispatched', canSettle: false });
    stop.delivered_packages = 8;
    stop.delivery_address = '<img src=x>';
    stop.attempts.push({
      delivered_packages: 8, pod_reference: 'POD-8', exception_reason: 'Deliver two later',
      created_at: '2026-12-18T08:00:00Z',
    });
    opening();
    const detail = await openDetail();

    function printSheet(button) {
      fireEvent.click(button);
      const frame = document.getElementById('delivery-pod-print-frame');
      const sheet = new DOMParser().parseFromString(frame.srcdoc, 'text/html');
      const print = vi.spyOn(frame.contentWindow, 'print').mockImplementation(() => {});
      fireEvent.load(frame);
      expect(print).toHaveBeenCalledOnce();
      frame.contentWindow.dispatchEvent(new Event('afterprint'));
      expect(frame).not.toBeInTheDocument();
      return (key) => sheet.querySelector(`[data-value="${key}"]`).textContent;
    }

    const upcoming = printSheet(detail.getByRole('button', { name: 'Print POD', exact: true }));
    expect(['order', 'attempt', 'before', 'delivered', 'after'].map(upcoming)).toEqual(['SO-021', '2', '2', '', '']);
    expect(upcoming('address')).toBe('<img src=x>');
    const recorded = printSheet(detail.getByRole('button', { name: 'Print POD for SO-021, attempt 1' }));
    expect(['reference', 'before', 'delivered', 'after', 'reason'].map(recorded))
      .toEqual(['POD-8', '10', '8', '2', 'Deliver two later']);
    expect(api.post).not.toHaveBeenCalled();
  });

  it('records 8 and then 2 packages, requires POD and a reason, and settles once delivered', async () => {
    wire({ status: 'dispatched' });
    opening();
    const detail = await openDetail();
    const delivery = within(detail.getByRole('form', { name: 'Delivery for SO-021' }));
    change(delivery, 'Packages delivered this attempt', '8');
    fireEvent.click(delivery.getByRole('button', { name: 'Record delivery' }));
    expect(detail.getByRole('alert')).toHaveTextContent('Enter a POD');
    expect(api.post).not.toHaveBeenCalled();
    change(delivery, 'POD reference', 'POD-8');
    change(delivery, 'Reason for incomplete delivery', 'Two packages pending');
    fireEvent.click(delivery.getByRole('button', { name: 'Record delivery' }));
    expect(await detail.findByText('8 of 10 packages delivered · 2 remaining')).toBeInTheDocument();
    expect(detail.queryByRole('button', { name: 'Settle freight' })).not.toBeInTheDocument();
    expect(detail.getByText('POD-8')).toBeInTheDocument();
    change(delivery, 'Packages delivered this attempt', '2');
    change(delivery, 'POD reference', 'POD-2');
    fireEvent.click(delivery.getByRole('button', { name: 'Record delivery' }));
    const settlement = within(await detail.findByRole('form', { name: 'Freight settlement' }));
    change(settlement, 'Final customer charge (VND)', '110000');
    change(settlement, 'Final carrier payment (VND)', '80000');
    fireEvent.click(settlement.getByRole('button', { name: 'Settle freight' }));
    expect(detail.getByRole('alert')).toHaveTextContent('Enter a reason');
    change(settlement, 'Reason for change', 'Extra waiting');
    fireEvent.click(settlement.getByRole('button', { name: 'Settle freight' }));
    expect(await detail.findByText('Settled')).toBeInTheDocument();
    expect(detail.queryByRole('button', { name: 'Settle freight' })).not.toBeInTheDocument();
    expect(api.post).toHaveBeenNthCalledWith(3, `${root}/1/settle`, {
      request_id: expect.any(String), final_receivable_vnd: 110000,
      final_payable_vnd: 80000, settlement_reason: 'Extra waiting',
    });
  });

  it('captures missing declared amounts in the same settlement form', async () => {
    wire({ status: 'delivered', declared: false });
    opening();
    const detail = await openDetail();
    const form = within(detail.getByRole('form', { name: 'Freight settlement' }));
    change(form, 'Declared customer charge (VND)', '20');
    change(form, 'Declared carrier payment (VND)', '0');
    change(form, 'Final customer charge (VND)', '20');
    change(form, 'Final carrier payment (VND)', '0');
    fireEvent.click(form.getByRole('button', { name: 'Settle freight' }));
    expect(await detail.findByText('Settled')).toBeInTheDocument();
    expect(api.post).toHaveBeenCalledExactlyOnceWith(`${root}/1/settle`, {
      request_id: expect.any(String), declared_receivable_vnd: 20, declared_payable_vnd: 0,
      final_receivable_vnd: 20, final_payable_vnd: 0,
    });
  });

  it('hides freight figures, settlement and CSV for a delivery-only user', async () => {
    user = { role: 'USER', user_id: 8, allowed_pages: ['delivery-trips'] };
    wire({ status: 'delivered', canSettle: false });
    opening();
    const detail = await openDetail();
    expect(detail.getByText('Delivered')).toBeInTheDocument();
    expect(detail.queryByText('Declared customer charge (VND)')).not.toBeInTheDocument();
    expect(detail.queryByRole('button', { name: 'Settle freight' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Download settlements CSV' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Customer rate cards' })).not.toBeInTheDocument();
  });

  it('publishes a customer rate version in the source warehouse', async () => {
    wire();
    opening();
    fireEvent.click(await screen.findByRole('button', { name: 'Customer rate cards' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Customer rate cards' }));
    await dialog.findByRole('option', { name: /WH-A/ });
    change(dialog, 'Source warehouse', '4');
    fireEvent.click(dialog.getByRole('button', { name: 'Add rate version' }));
    change(dialog, 'Rate card code', 'RATE-1');
    change(dialog, 'Customer code on sales orders', 'CUST-1');
    change(dialog, 'Carrier', 'Carrier A');
    change(dialog, 'Route code', 'ROUTE-1');
    change(dialog, 'Effective from', '2026-12-01');
    change(dialog, 'Customer per package (VND)', '12000');
    change(dialog, 'Carrier per package (VND)', '8000');
    fireEvent.click(dialog.getByRole('button', { name: 'Save rate version' }));
    await waitFor(() => expect(api.post).toHaveBeenCalledExactlyOnceWith(`${root}/rate-cards`, {
      warehouse_id: 4, rate_card_code: 'RATE-1', customer_code: 'CUST-1', carrier_name: 'Carrier A',
      route_code: 'ROUTE-1', effective_from: '2026-12-01', effective_to: null,
      package_receivable_vnd: 12000, package_payable_vnd: 8000, redelivery_receivable_vnd: 0, redelivery_payable_vnd: 0,
    }));
  });

  it('prefills the selected route, charges approved redelivery once and requires a reason for overriding the quote', async () => {
    wire({ status: 'delivered', declared: false, quotes: [{
      rate_card_id: 7, rate_card_code: 'RATE-1', route_code: 'ROUTE-1', dispatch_date: '2026-12-18',
      packages: 10, package_receivable_vnd: 12000, package_payable_vnd: 8000, base_receivable_vnd: 120000,
      base_payable_vnd: 80000, redelivery_receivable_vnd: 5000, redelivery_payable_vnd: 2000, can_add_redelivery: true,
    }] });
    opening();
    const detail = await openDetail();
    const form = within(detail.getByRole('form', { name: 'Freight settlement' }));
    change(form, 'Customer rate cards', '7');
    expect(form.getByLabelText('Final customer charge (VND)')).toHaveValue(120000);
    fireEvent.click(form.getByRole('checkbox', { name: /Approve redelivery surcharge/ }));
    expect(form.getByLabelText('Final carrier payment (VND)')).toHaveValue(82000);
    change(form, 'Final customer charge (VND)', '126000');
    fireEvent.click(form.getByRole('button', { name: 'Settle freight' }));
    expect(detail.getByRole('alert')).toHaveTextContent('Enter a reason');
    expect(api.post).not.toHaveBeenCalled();
    change(form, 'Final customer charge (VND)', '125000');
    fireEvent.click(form.getByRole('button', { name: 'Settle freight' }));
    expect(await detail.findByText('Settled')).toBeInTheDocument();
    expect(api.post).toHaveBeenCalledExactlyOnceWith(`${root}/1/settle`, {
      request_id: expect.any(String), rate_card_id: 7, include_redelivery: true,
      final_receivable_vnd: 125000, final_payable_vnd: 82000,
    });
  });

  it('reuses the request ID after an ambiguous delivery and reloads the remaining count on 409', async () => {
    const fixture = wire({ status: 'dispatched' });
    api.post.mockRejectedValueOnce(new Error());
    api.post.mockImplementationOnce(async () => {
      fixture.stop.delivered_packages = 6;
      fixture.trip.delivered_packages = 6;
      return response({}, 409);
    });
    opening();
    const detail = await openDetail();
    const delivery = within(detail.getByRole('form', { name: 'Delivery for SO-021' }));
    change(delivery, 'Packages delivered this attempt', '0');
    change(delivery, 'Reason for incomplete delivery', 'No recipient');
    fireEvent.click(delivery.getByRole('button', { name: 'Record delivery' }));
    expect(await detail.findByRole('alert')).toHaveTextContent('Retry with the same information');
    fireEvent.click(delivery.getByRole('button', { name: 'Record delivery' }));
    await waitFor(() => expect(detail.getByRole('alert')).toHaveTextContent('The data changed'));
    expect(detail.getByText('6 of 10 packages delivered · 4 remaining')).toBeInTheDocument();
    expect(api.post.mock.calls[1]).toEqual(api.post.mock.calls[0]);
    expect(api.post.mock.calls[0][1]).toMatchObject({ delivered_packages: 0, exception_reason: 'No recipient' });
  });

  it('requests the settlement CSV with both Vietnam date bounds', async () => {
    wire({ status: 'settled' });
    const createObjectURL = vi.fn(() => 'blob:synthetic');
    vi.stubGlobal('URL', class extends URL {
      static createObjectURL = createObjectURL;
      static revokeObjectURL = vi.fn();
    });
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    opening();
    await screen.findByRole('button', { name: 'Download settlements CSV' });
    change(screen, 'Settled from date (Vietnam time)', '2026-12-01');
    change(screen, 'Settled through date (Vietnam time)', '2026-12-18');
    fireEvent.click(screen.getByRole('button', { name: 'Download settlements CSV' }));
    await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
    expect(api.get).toHaveBeenCalledWith(`${root}/settlements.csv?date_from=2026-12-01&date_to=2026-12-18`);
    expect(click.mock.instances[0].download).toBe('delivery-trip-settlements.csv');
  });
});
