import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../api.js';
import CreateTrip from '../pages/deliveryTrips/CreateTrip.jsx';

vi.mock('../api.js', () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn() } }));

const root = '/admin/delivery-trips';
const delivery = '2027-01-15';
const order = { so_id: 21, so_number: 'SO-021', customer_name: 'Customer A' };
const stop = { so_id: 21, so_number: 'SO-021', planned_packages: 3, version: 1, weight_kg: 50, volume_m3: 2 };
const capacities = { delivery_on: delivery, max_weight_kg: 200, max_volume_m3: 10 };

function response(data, status = 200) {
  return { ok: status < 400, status, json: async () => data };
}

function edit(label, value) {
  fireEvent.change(screen.getByLabelText(label, { exact: true }), { target: { value } });
}

async function setup() {
  render(<CreateTrip canSettle={false} onClose={vi.fn()} onCreated={vi.fn()} refreshList={vi.fn()}
    requestIds={{ current: new Map() }} />);
  await screen.findByRole('option', { name: 'WH-A Source A' });
  fireEvent.change(screen.getByRole('combobox'), { target: { value: '4' } });
  await screen.findByRole('button', { name: /add SO-021/i });
  edit('Carrier', 'Carrier A');
  fireEvent.click(screen.getByRole('button', { name: 'Load grouping' }));
}

describe('Load grouping in delivery trip creation', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    api.get.mockImplementation(async (path) => path === root + '/warehouses'
      ? response({ warehouses: [{ warehouse_id: 4, warehouse_code: 'WH-A', warehouse_name: 'Source A' }] })
      : response({ orders: [order] }));
    api.post.mockImplementation(async (path) => path.endsWith('/consolidation-suggestion')
      ? response({ suggestion: { area: 'Bình Tân', window_start: '09:00', window_end: '11:00',
        total_weight_kg: 100, total_volume_m3: 4, stops: [stop, { ...stop, so_id: 22, so_number: 'SO-022' }] } })
      : response({ trip_id: 1 }));
  });

  it('saves an eligible order plan and applies an explicit replacement to the trip payload', async () => {
    await setup();
    api.put.mockResolvedValue(response({ load_plan: { version: 1 } }));
    fireEvent.click(screen.getByRole('button', { name: 'Plan SO-021' }));
    edit('Delivery area', 'Bình Tân');
    edit('Delivery date', delivery);
    edit('Window start', '09:00');
    edit('Window end', '11:00');
    edit('Packages', '3');
    edit('Weight (kg)', '50');
    edit('Volume (m³)', '2');
    fireEvent.click(screen.getByRole('button', { name: 'Save order data' }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(root + '/eligible-orders/21/load-plan', {
      warehouse_id: 4, version: 0, area: 'Bình Tân', delivery_on: delivery, window_start: '09:00',
      window_end: '11:00', packages: 3, weight_kg: 50, volume_m3: 2,
    }));
    fireEvent.click(await screen.findByRole('button', { name: /add SO-021/i }));
    edit('Delivery date', delivery);
    edit('Truck capacity (kg)', '200');
    edit('Truck capacity (m³)', '10');
    fireEvent.click(screen.getByRole('button', { name: 'Get suggestion' }));
    const apply = await screen.findByRole('button', { name: 'Replace selected orders with this group' });
    expect(api.post).toHaveBeenCalledTimes(1);
    fireEvent.click(apply);
    expect(screen.getByText(/Suggested group selected/)).toBeInTheDocument();
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Create trip', exact: true }));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith(root, expect.objectContaining({
      carrier_name: 'Carrier A', warehouse_id: 4, stops: [
        { so_id: 21, planned_packages: 3 }, { so_id: 22, planned_packages: 3 },
      ],
      consolidation: { ...capacities, versions: { 21: 1, 22: 1 } },
    })));
  });
});
