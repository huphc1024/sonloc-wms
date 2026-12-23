import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { api } from '../api.js';
import { LocaleProvider } from '../i18n/locale.jsx';
import Rentals from '../pages/Rentals.jsx';

vi.mock('../api.js', () => ({ api: { get: vi.fn(), post: vi.fn() } }));

const base = '/admin/billing/rentals';
const options = {
  warehouses: [{ warehouse_id: 2, warehouse_code: 'WH-02', warehouse_name: 'West' }],
  contracts: [{ contract_id: 3, contract_number: 'C-03', contract_name: 'Storage' }],
  zones: [{ zone_id: 4, zone_code: 'Z-04', zone_name: 'Secure' }],
  pallets: [{ pallet_id: 5, pallet_code: 'PL-05' }],
};
const rental = {
  rental_id: 6, kind: 'pallet', warehouse_id: 2, warehouse_code: 'WH-02', pallet_id: 5,
  pallet_code: 'PL-05', contract_id: 3, contract_number: 'C-03', customer_name: 'Example customer',
  starts_on: '2020-04-01', unit: 'PALLET_DAY', unit_price_vnd: 14000, status: 'ACTIVE',
};

function response(json, status = 200) {
  return { status, ok: status >= 200 && status < 300, json: async () => json };
}

function open(vi = false) {
  localStorage.setItem('sentry_admin_locale', vi ? 'vi' : 'en');
  render(<MemoryRouter><LocaleProvider><Rentals /></LocaleProvider></MemoryRouter>);
}

describe('Billing rentals', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    api.get.mockImplementation(async (path) => response(path.includes('/options') ? options : { rentals: [rental] }));
  });

  it('creates a zone rental priced by area and includes pallet storage', async () => {
    api.post.mockResolvedValue(response({ rental }, 201));
    open();
    await screen.findByRole('option', { name: /WH-02/ });
    fireEvent.change(screen.getByLabelText('Warehouse'), { target: { value: '2' } });
    const add = screen.getByRole('button', { name: 'New rental' });
    await waitFor(() => expect(add).toBeEnabled());
    fireEvent.click(add);
    const dialog = within(await screen.findByRole('dialog'));
    expect(screen.getByRole('link', { name: 'Invoices', hidden: true })).toHaveAttribute('href', '/invoices');
    fireEvent.change(dialog.getByLabelText('Contract'), { target: { value: '3' } });
    fireEvent.change(dialog.getByLabelText('Space'), { target: { value: '4' } });
    fireEvent.change(dialog.getByLabelText('Pricing basis'), { target: { value: 'M2_DAY' } });
    fireEvent.change(dialog.getByLabelText('Area (m²)'), { target: { value: '20.50' } });
    fireEvent.change(dialog.getByLabelText('Unit price (VND)'), { target: { value: '2000' } });
    fireEvent.change(dialog.getByLabelText('Start date'), { target: { value: '2027-02-01' } });
    fireEvent.click(dialog.getByLabelText('Pallet storage is included in the space rent'));
    fireEvent.click(dialog.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(base, {
      kind: 'space', warehouse_id: 2, zone_id: 4, contract_id: 3, starts_on: '2027-02-01',
      unit: 'M2_DAY', area_m2: '20.50', unit_price_vnd: 2000, includes_storage: true,
    }));
  });

  it('uses a pallet-specific rate and keeps the details after an overlap', async () => {
    api.post.mockResolvedValue(response({ error: 'rental_overlap' }, 409));
    open();
    await screen.findByRole('option', { name: /WH-02/ });
    fireEvent.change(screen.getByLabelText('Warehouse'), { target: { value: '2' } });
    const add = screen.getByRole('button', { name: 'New rental' });
    await waitFor(() => expect(add).toBeEnabled());
    fireEvent.click(add);
    const dialog = within(await screen.findByRole('dialog'));
    fireEvent.change(dialog.getByLabelText('Rental type'), { target: { value: 'pallet' } });
    expect(dialog.queryByLabelText(/storage is included/)).not.toBeInTheDocument();
    fireEvent.change(dialog.getByLabelText('Contract'), { target: { value: '3' } });
    fireEvent.change(dialog.getByLabelText('Pallet'), { target: { value: '5' } });
    fireEvent.change(dialog.getByLabelText('Unit price (VND)'), { target: { value: '1000' } });
    fireEvent.click(dialog.getByRole('button', { name: 'Save' }));
    expect(await dialog.findByRole('alert')).toHaveTextContent(/already booked/);
    expect(api.post).toHaveBeenCalledWith(base, expect.objectContaining({ kind: 'pallet', unit: 'PALLET_DAY', pallet_id: 5 }));
    expect(dialog.getByLabelText('Pallet')).toHaveValue('5');
  });

  it('records charges and a pallet return on their chosen dates', async () => {
    api.post.mockResolvedValueOnce(response({ created_days: 2, amount_vnd: 28000 }));
    api.post.mockResolvedValueOnce(response({ rental: { ...rental, status: 'RETURNED' } }));
    open();
    fireEvent.click(await screen.findByRole('button', { name: 'Record rental charges' }));
    const bill = within(await screen.findByRole('dialog'));
    fireEvent.change(bill.getByLabelText('Bill through'), { target: { value: '2020-04-02' } });
    fireEvent.click(bill.getByRole('button', { name: 'Record rental charges' }));
    expect(await screen.findByText(/Created charges for 2 day/)).toBeInTheDocument();
    expect(api.post).toHaveBeenCalledWith(base + '/6/bill', { through: '2020-04-02' });
    fireEvent.click(screen.getByRole('button', { name: 'Record return' }));
    const returned = within(await screen.findByRole('dialog'));
    fireEvent.change(returned.getByLabelText('Return date'), { target: { value: '2020-04-03' } });
    fireEvent.click(returned.getByRole('button', { name: 'Record return' }));
    expect(await screen.findByText('Return recorded.')).toBeInTheDocument();
    expect(api.post).toHaveBeenCalledWith(base + '/6/return', { returned_on: '2020-04-03' });
  });

  it('blocks the create form when warehouse billing access is denied', async () => {
    api.get.mockResolvedValue(response({}, 403));
    open(true);
    expect(await screen.findByRole('alert')).toHaveTextContent('Bạn chưa có quyền tính phí cho kho này.');
    expect(screen.getByRole('button', { name: 'Lập phiếu thuê' })).toBeDisabled();
    expect(api.post).not.toHaveBeenCalled();
  });
});
