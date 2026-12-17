/**
 * RMA admin receipts use eligible bins from the detail API and classify a
 * line in one request.
 */

import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

const apiGetMock = vi.fn();
const apiPostMock = vi.fn();
const apiPatchMock = vi.fn();
let authUser;

vi.mock('../api.js', () => ({
  api: {
    get: (...args) => apiGetMock(...args),
    post: (...args) => apiPostMock(...args),
    patch: (...args) => apiPatchMock(...args),
    put: vi.fn(),
    delete: vi.fn(),
  },
}));

// RMA.jsx reads the current user (useAuth) to ADMIN-gate the Delete button.
// Mock it like the other admin-page tests so the component renders under test.
vi.mock('../auth.jsx', () => ({
  useAuth: () => ({ user: authUser }),
}));

import RMA from '../pages/RMA.jsx';

function jsonResponse(body, status = 200) {
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(body),
  });
}

const RMA_ROW = {
  so_id: 5,
  so_number: 'POS-5-RMA',
  customer_name: 'Jane Angler',
  status: 'OPEN',
  order_type: 'return',
  parent_so_id: 1,
  warehouse_id: 1,
  created_at: '2026-06-08T12:00:00',
};

const RMA_DETAIL = {
  sales_order: { so_id: 5, so_number: 'POS-5-RMA', status: 'OPEN', customer_name: 'Jane Angler', warehouse_id: 1 },
  lines: [
    { so_line_id: 11, item_id: 42, sku: 'ROD-100', item_name: 'Rod', quantity_ordered: 3, quantity_received: 0 },
  ],
  rma_receiving: {
    warehouse_id: 1, can_receive: true,
    good_bins: [{ bin_id: 11, bin_code: 'STAGE-A' }],
    quarantine_bins: [{ bin_id: 12, bin_code: 'QUAR-A' }],
  },
  rma_receipts: [],
};

function wireDefaults(detail = structuredClone(RMA_DETAIL)) {
  apiGetMock.mockImplementation((path) => {
    if (path.startsWith('/admin/sales-orders?')) {
      return jsonResponse({ sales_orders: [RMA_ROW] });
    }
    if (path === '/admin/sales-orders/5') {
      return jsonResponse(detail);
    }
    return jsonResponse({ error: 'Permission denied' }, 403);
  });
  apiPostMock.mockReturnValue(
    jsonResponse({ message: 'Return received', inventory_adjustment_id: 1, quantity_on_hand: 50 }),
  );
  apiPatchMock.mockReturnValue(jsonResponse({ so_id: 5, memo: 'note' }));
}

async function openRma() {
  render(<MemoryRouter><RMA /></MemoryRouter>);
  fireEvent.click(await screen.findByText('POS-5-RMA'));
  return within(await screen.findByRole('dialog'));
}

function lineForm(dialog, item = 'Rod') {
  return within(dialog.getByRole('cell', { name: item }).closest('tr'));
}

function enter(form, label, value) {
  fireEvent.change(form.getByLabelText(label), { target: { value } });
}

const receivePath = '/admin/sales-orders/5/receive-return';

describe('RMA admin page', () => {
  beforeEach(() => {
    authUser = { role: 'ADMIN', allowed_overrides: [] };
    apiGetMock.mockReset();
    apiPostMock.mockReset();
    apiPatchMock.mockReset();
    wireDefaults();
  });

  it('lists return SOs on mount', async () => {
    const { getByText } = render(
      <MemoryRouter><RMA /></MemoryRouter>,
    );
    await waitFor(() => expect(getByText('POS-5-RMA')).toBeInTheDocument());
    // The list query scopes to return SOs.
    expect(
      apiGetMock.mock.calls.some(
        ([p]) => p.includes('/admin/sales-orders?') && p.includes('order_type=return'),
      ),
    ).toBe(true);
  });

  it('receives mixed stock in one request with singleton bins as a user with only RMA access', async () => {
    authUser = { role: 'USER', allowed_pages: ['rma'], allowed_overrides: [] };
    const detail = structuredClone(RMA_DETAIL);
    wireDefaults(detail);
    apiPostMock.mockImplementationOnce(() => {
      detail.sales_order.status = 'RECEIVED';
      detail.lines[0].quantity_received = 3;
      detail.rma_receiving.can_receive = false;
      detail.rma_receipts = [
        { receipt_id: 20, so_line_id: 11, quantity: 2, disposition: 'good', bin_code: 'STAGE-A' },
        { receipt_id: 21, so_line_id: 11, quantity: 1, disposition: 'quarantine', bin_code: 'QUAR-A', reason: 'Broken tip' },
      ];
      return jsonResponse({ status: 'RECEIVED', receipt_ids: [20, 21] });
    });
    const dialog = await openRma();
    const form = lineForm(dialog);
    expect(dialog.getByText('Inspect the item and verify the SKU.')).toBeInTheDocument();
    expect(dialog.queryByRole('button', { name: 'Delete RMA' })).not.toBeInTheDocument();
    expect(form.getByLabelText('Good qty')).toHaveValue(0);
    enter(form, 'Qty received', '3');
    enter(form, 'Good qty', '2');
    expect(form.getByText('Quarantine qty: 1')).toBeInTheDocument();
    expect(form.getByLabelText('Staging bin')).toHaveDisplayValue('STAGE-A');
    expect(form.getByLabelText('Quarantine bin')).toHaveDisplayValue('QUAR-A');
    enter(form, 'Quarantine reason', ' Broken tip ');
    fireEvent.click(form.getByRole('button', { name: 'Receive' }));
    expect(await dialog.findByText('Receipt history')).toBeInTheDocument();
    expect(dialog.getByText('Quarantined')).toBeInTheDocument();
    expect(dialog.getByText('Broken tip')).toBeInTheDocument();
    expect(apiPostMock).toHaveBeenCalledExactlyOnceWith(receivePath, {
      so_line_id: 11, receipt_key: expect.stringMatching(/^[0-9a-f-]{36}$/),
      received_qty: 3, good_qty: 2, good_bin_id: 11, quarantine_bin_id: 12,
      quarantine_reason: 'Broken tip',
    });
    expect(apiGetMock.mock.calls.every(([path]) => path.startsWith('/admin/sales-orders'))).toBe(true);
  });

  it('requires valid bins for groups with quantity and lets an all-quarantine receipt omit staging', async () => {
    const detail = structuredClone(RMA_DETAIL);
    detail.rma_receiving.good_bins = [];
    detail.rma_receiving.quarantine_bins.push({ bin_id: 13, bin_code: 'QUAR-B' });
    wireDefaults(detail);
    const dialog = await openRma();
    const form = lineForm(dialog);
    enter(form, 'Qty received', '2');
    enter(form, 'Good qty', '1');
    expect(form.getByText('No eligible staging bins in this warehouse.')).toBeInTheDocument();
    expect(form.getByRole('button', { name: 'Receive' })).toBeDisabled();
    enter(form, 'Good qty', '0');
    expect(form.getByLabelText('Quarantine bin')).toHaveValue('');
    enter(form, 'Quarantine reason', 'Inspection pending');
    fireEvent.click(form.getByRole('button', { name: 'Receive' }));
    expect(form.getByRole('alert')).toHaveTextContent('Select a bin');
    expect(apiPostMock).not.toHaveBeenCalled();
    enter(form, 'Quarantine bin', '13');
    fireEvent.click(form.getByRole('button', { name: 'Receive' }));
    await waitFor(() => expect(apiPostMock).toHaveBeenCalledExactlyOnceWith(receivePath, {
      so_line_id: 11, receipt_key: expect.any(String), received_qty: 2, good_qty: 0,
      quarantine_bin_id: 13, quarantine_reason: 'Inspection pending',
    }));
  });

  it('allows all-good receipt without quarantine but blocks a quarantine remainder when no bin is eligible', async () => {
    const detail = structuredClone(RMA_DETAIL);
    detail.rma_receiving.quarantine_bins = [];
    wireDefaults(detail);
    const form = lineForm(await openRma());
    enter(form, 'Qty received', '1');
    expect(form.getByText('No eligible quarantine bins in this warehouse.')).toBeInTheDocument();
    expect(form.getByRole('button', { name: 'Receive' })).toBeDisabled();
    enter(form, 'Good qty', '1');
    fireEvent.click(form.getByRole('button', { name: 'Receive' }));
    await waitFor(() => expect(apiPostMock).toHaveBeenCalledExactlyOnceWith(receivePath, {
      so_line_id: 11, receipt_key: expect.any(String), received_qty: 1, good_qty: 1, good_bin_id: 11,
    }));
  });

  it('keeps drafts separate for duplicate SKUs and reloads a 409 before another receipt', async () => {
    const detail = structuredClone(RMA_DETAIL);
    detail.lines.push({ ...detail.lines[0], so_line_id: 12, item_name: 'Rod second line' });
    wireDefaults(detail);
    apiPostMock.mockImplementationOnce(() => {
      detail.lines[1].quantity_received = 2;
      return jsonResponse({ error: 'remaining_quantity_changed' }, 409);
    });
    const dialog = await openRma();
    const first = lineForm(dialog);
    const second = lineForm(dialog, 'Rod second line');
    enter(first, 'Qty received', '1');
    enter(first, 'Quarantine reason', 'First line');
    expect(second.getByLabelText('Qty received')).toHaveValue(null);
    enter(second, 'Qty received', '2');
    enter(second, 'Quarantine reason', 'Second line');
    fireEvent.click(second.getByRole('button', { name: 'Receive' }));
    expect(await dialog.findByRole('alert')).toHaveTextContent('The return has been reloaded');
    expect(first.getByLabelText('Quarantine reason')).toHaveValue('First line');
    expect(second.getByLabelText('Qty received')).toHaveValue(null);
    expect(second.getByLabelText('Qty received')).toHaveAttribute('max', '1');
    expect(apiPostMock).toHaveBeenCalledExactlyOnceWith(receivePath, expect.objectContaining({
      so_line_id: 12, received_qty: 2, quarantine_reason: 'Second line',
    }));
  });

  it('reuses the UUID for a failed, unchanged submission', async () => {
    apiPostMock.mockRejectedValueOnce(new Error('Connection interrupted'));
    const form = lineForm(await openRma());
    enter(form, 'Qty received', '1');
    enter(form, 'Quarantine reason', 'Needs inspection');
    fireEvent.click(form.getByRole('button', { name: 'Receive' }));
    await form.findByRole('alert');
    fireEvent.click(form.getByRole('button', { name: 'Receive' }));
    await waitFor(() => expect(apiPostMock).toHaveBeenCalledTimes(2));
    expect(apiPostMock.mock.calls[1]).toEqual(apiPostMock.mock.calls[0]);
  });

  it('renders old history without inferring a disposition and obeys can_receive', async () => {
    const detail = structuredClone(RMA_DETAIL);
    detail.rma_receiving.can_receive = false;
    detail.rma_receipts = [
      { receipt_id: 19, so_line_id: 11, quantity: 1, disposition: null, bin_code: 'OLD-A', received_at: null },
      { receipt_id: 20, so_line_id: 11, quantity: 1, bin_code: 'OLD-B', received_at: 'invalid' },
    ];
    wireDefaults(detail);
    const dialog = await openRma();
    expect(dialog.getAllByText('Unclassified (legacy)')).toHaveLength(2);
    expect(dialog.getByText('OLD-A')).toBeInTheDocument();
    expect(dialog.getByText('OLD-B')).toBeInTheDocument();
    expect(dialog.queryByText('Invalid Date')).not.toBeInTheDocument();
    expect(dialog.queryByRole('button', { name: 'Receive' })).not.toBeInTheDocument();
  });

  it('explains when the return warehouse has no eligible bins', async () => {
    const detail = structuredClone(RMA_DETAIL);
    detail.rma_receiving = { warehouse_id: 1, can_receive: false, good_bins: [], quarantine_bins: [] };
    wireDefaults(detail);
    const dialog = await openRma();
    expect(dialog.getByText('No eligible staging or quarantine bins in this warehouse.')).toBeInTheDocument();
    expect(dialog.queryByRole('button', { name: 'Receive' })).not.toBeInTheDocument();
  });

  it('saves an operator note on the RMA via the memo PATCH', async () => {
    const { getByText, getByTestId } = render(
      <MemoryRouter><RMA /></MemoryRouter>,
    );
    await waitFor(() => expect(getByText('POS-5-RMA')).toBeInTheDocument());
    fireEvent.click(getByText('POS-5-RMA'));
    await waitFor(() => expect(getByTestId('rma-memo')).toBeInTheDocument());

    fireEvent.change(getByTestId('rma-memo'), { target: { value: 'customer kept the reel' } });
    fireEvent.click(getByTestId('rma-memo-save'));

    await waitFor(() => expect(apiPatchMock).toHaveBeenCalled());
    const [path, body] = apiPatchMock.mock.calls[0];
    expect(path).toBe('/admin/sales-orders/5/memo');
    expect(body).toEqual({ memo: 'customer kept the reel' });
  });
});
