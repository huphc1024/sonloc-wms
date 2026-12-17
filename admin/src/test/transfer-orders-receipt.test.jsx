import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { api } from '../api.js';
import TransferOrders from '../pages/TransferOrders.jsx';

vi.mock('../api.js', () => ({ api: { get: vi.fn(), post: vi.fn() } }));

const orderPath = '/admin/transfer-orders/42';
const order = {
  to_id: 42, to_number: 'TO-42', status: 'APPROVED', receipt_mode: 'partial',
  receipt_phase: 'awaiting_receipt', can_receive: true,
};
const firstLine = {
  to_line_id: 11, sku: 'SKU-11', item_name: 'First item', status: 'APPROVED',
  requested_qty: 7, committed_qty: 7, picked_qty: 7, approved_qty: 7,
  received_good_qty: 2, received_damaged_qty: 1, remaining_qty: 4,
};
const secondLine = { ...firstLine, to_line_id: 12, sku: 'SKU-12' };

function response(status = 200, body = {}) {
  return { status, ok: status >= 200 && status < 300, json: async () => body };
}

function mockOrder(fields = {}, receiptExceptions = []) {
  const detail = {
    transfer_order: { ...order, ...fields },
    lines: [{ ...firstLine }, { ...secondLine }],
    receipt_exceptions: receiptExceptions,
  };
  api.get.mockImplementation(async (path) => {
    if (path === orderPath) return response(200, detail);
    if (path.startsWith('/admin/transfer-orders?')) {
      return response(200, { transfer_orders: [detail.transfer_order], page: 1, pages: 1, total: 1 });
    }
    return response(200, { warehouses: [] });
  });
  return detail;
}

async function openOrder() {
  render(<TransferOrders />);
  fireEvent.click(await screen.findByRole('cell', { name: 'TO-42' }));
  return within(await screen.findByRole('dialog'));
}

function enter(dialog, kind, value) {
  fireEvent.change(dialog.getByRole('spinbutton', { name: `SKU-11 — ${kind} this receipt` }), {
    target: { value },
  });
}

describe('Transfer order receipts', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    api.post.mockResolvedValue(response());
  });

  it('retains the full-receipt action and request for legacy orders', async () => {
    mockOrder({ receipt_mode: 'legacy', receipt_phase: null });
    const dialog = await openOrder();
    expect(dialog.queryByRole('spinbutton')).not.toBeInTheDocument();
    expect(dialog.queryByRole('button', { name: 'Confirm dispatch' })).not.toBeInTheDocument();
    fireEvent.click(dialog.getByRole('button', { name: 'Confirm full receipt' }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${orderPath}/receive`, {}));
  });

  it('dispatches in one action and refreshes detail and list', async () => {
    const detail = mockOrder({ receipt_phase: 'awaiting_dispatch', can_dispatch: true, can_receive: false });
    const dialog = await openOrder();
    expect(dialog.getByText('Awaiting dispatch')).toBeInTheDocument();
    expect(dialog.queryByRole('button', { name: 'Record receipt' })).not.toBeInTheDocument();
    api.post.mockImplementationOnce(async () => {
      Object.assign(detail.transfer_order, { receipt_phase: 'awaiting_receipt', can_dispatch: false });
      return response();
    });
    fireEvent.click(dialog.getByRole('button', { name: 'Confirm dispatch' }));
    expect(await dialog.findByText('Awaiting destination receipt')).toBeInTheDocument();
    expect(api.post).toHaveBeenCalledExactlyOnceWith(`${orderPath}/dispatch`, {});
    await waitFor(() => expect(screen.getByRole('cell', { name: 'Awaiting destination receipt' })).toBeInTheDocument());
  });

  it('sends explicit quantities, skips empty lines and reuses the UUID after a failed request', async () => {
    const detail = mockOrder();
    const dialog = await openOrder();
    expect(dialog.getByRole('columnheader', { name: 'Remaining' })).toBeInTheDocument();
    enter(dialog, 'Good', '2');
    enter(dialog, 'Damaged', '1');
    enter(dialog, 'Excess', '3');
    api.post.mockRejectedValueOnce(new Error('Connection interrupted'));
    api.post.mockImplementationOnce(async () => {
      detail.transfer_order.receipt_phase = 'partially_received';
      Object.assign(detail.lines[0], { received_good_qty: 4, received_damaged_qty: 2, remaining_qty: 1 });
      return response();
    });
    const submit = dialog.getByRole('button', { name: 'Record receipt' });
    fireEvent.click(submit);
    await dialog.findByRole('alert');
    fireEvent.click(submit);
    await dialog.findByText('Partially received');
    const [path, payload] = api.post.mock.calls[0];
    expect(path).toBe(`${orderPath}/receive`);
    expect(payload).toEqual({
      receipt_key: expect.stringMatching(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/),
      close_short: false,
      lines: [{ to_line_id: 11, good_qty: 2, damaged_qty: 1, excess_qty: 3 }],
    });
    expect(api.post.mock.calls[1]).toEqual([path, payload]);
    const row = dialog.getByRole('cell', { name: 'SKU-11' }).parentElement;
    expect(within(row).getByRole('cell', { name: '1' })).toBeInTheDocument();
    expect(dialog.getByRole('spinbutton', { name: 'SKU-11 — Good this receipt' })).toHaveValue(null);
  });

  it('rejects invalid quantities and allows final shortage without new goods', async () => {
    mockOrder();
    const dialog = await openOrder();
    const submit = dialog.getByRole('button', { name: 'Record receipt' });
    for (const invalid of ['-1', '1.5', '5']) {
      enter(dialog, 'Good', invalid);
      fireEvent.click(submit);
      expect(dialog.getByRole('alert')).toHaveTextContent('SKU-11');
    }
    expect(api.post).not.toHaveBeenCalled();
    enter(dialog, 'Good', '');
    fireEvent.click(dialog.getByRole('checkbox', { name: /Finish counting/ }));
    fireEvent.click(submit);
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${orderPath}/receive`, {
      receipt_key: expect.any(String), close_short: true, lines: [],
    }));
  });

  it('uses a new UUID for a second identical receipt and shows when the order closes', async () => {
    const detail = mockOrder();
    detail.lines[1].remaining_qty = 0;
    const dialog = await openOrder();
    api.post.mockImplementationOnce(async () => {
      detail.transfer_order.receipt_phase = 'partially_received';
      detail.lines[0].remaining_qty = 2;
      return response();
    });
    api.post.mockImplementationOnce(async () => {
      Object.assign(detail.transfer_order, { status: 'CLOSED', receipt_phase: 'closed', can_receive: false });
      detail.lines[0].remaining_qty = 0;
      return response();
    });
    enter(dialog, 'Good', '2');
    fireEvent.click(dialog.getByRole('button', { name: 'Record receipt' }));
    await dialog.findByText('Partially received');
    enter(dialog, 'Good', '2');
    fireEvent.click(dialog.getByRole('button', { name: 'Record receipt' }));
    expect(await dialog.findByText('Closed')).toBeInTheDocument();
    expect(dialog.queryByRole('button', { name: 'Record receipt' })).not.toBeInTheDocument();
    expect(dialog.queryByRole('button', { name: 'Review discrepancy' })).not.toBeInTheDocument();
    expect(api.post.mock.calls[1][1].receipt_key).not.toBe(api.post.mock.calls[0][1].receipt_key);
  });

  it('reloads a conflict and requires review before using a new key for changed quantities', async () => {
    const detail = mockOrder();
    const dialog = await openOrder();
    enter(dialog, 'Good', '4');
    api.post.mockImplementationOnce(async () => {
      detail.lines[0].remaining_qty = 2;
      return response(409);
    });
    const submit = dialog.getByRole('button', { name: 'Record receipt' });
    fireEvent.click(submit);
    expect(await dialog.findByRole('alert')).toHaveTextContent('Transfer updated');
    expect(dialog.getByRole('spinbutton', { name: 'SKU-11 — Good this receipt' })).toHaveValue(null);
    expect(api.post).toHaveBeenCalledTimes(1);
    enter(dialog, 'Good', '2');
    fireEvent.click(submit);
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(2));
    expect(api.post.mock.calls[1][1].receipt_key).not.toBe(api.post.mock.calls[0][1].receipt_key);
  });

  it('blocks resubmission when conflict refresh fails and lets the operator reload', async () => {
    mockOrder();
    const dialog = await openOrder();
    enter(dialog, 'Good', '2');
    api.post.mockResolvedValueOnce(response(409));
    api.get.mockResolvedValueOnce(response(503));
    const submit = dialog.getByRole('button', { name: 'Record receipt' });
    fireEvent.click(submit);
    const reload = await dialog.findByRole('button', { name: 'Reload transfer' });
    expect(submit).toBeDisabled();
    fireEvent.click(reload);
    await waitFor(() => expect(submit).toBeEnabled());
    expect(api.post).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['short', 'keep_waiting', ['Write off shortage', 'Await replacement delivery']],
    ['over', 'accept_extra', ['Accept excess into inventory', 'Exclude excess from receipt']],
    ['damaged', 'keep_quarantined', ['Keep in quarantine']],
  ])('offers only permitted pending %s decisions and requires a reason', async (kind, resolution, options) => {
    const record = { exception_id: 21, to_line_id: 11, quantity: 1, kind, status: 'pending', can_resolve: true };
    mockOrder({ receipt_phase: 'pending_exception', can_receive: false, can_resolve_exceptions: true }, [
      record,
      { ...record, exception_id: 22, can_resolve: false },
      { ...record, exception_id: 23, status: 'resolved' },
    ]);
    const dialog = await openOrder();
    expect(dialog.getByText('Awaiting discrepancy approval')).toBeInTheDocument();
    expect(dialog.queryByRole('button', { name: 'Record receipt' })).not.toBeInTheDocument();
    expect(dialog.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument();
    fireEvent.click(dialog.getByRole('button', { name: 'Review discrepancy' }));
    const select = dialog.getByRole('combobox', { name: 'Decision' });
    expect(within(select).getAllByRole('option').slice(1).map(({ textContent }) => textContent)).toEqual(options);
    fireEvent.change(select, { target: { value: resolution } });
    const approve = dialog.getByRole('button', { name: 'Approve' });
    expect(approve).toBeDisabled();
    fireEvent.change(dialog.getByRole('textbox', { name: resolution === 'accept_extra' ? 'Evidence of origin' : 'Reason' }), {
      target: { value: '  Checked delivery manifest  ' },
    });
    fireEvent.click(approve);
    await waitFor(() => expect(api.post).toHaveBeenCalledExactlyOnceWith(`${orderPath}/receipt-exceptions/21/resolve`, {
      resolution, reason: 'Checked delivery manifest',
    }));
  });

  it('hides discrepancy actions without transfer-level permission', async () => {
    mockOrder({ can_resolve_exceptions: false }, [
      { exception_id: 21, to_line_id: 11, quantity: 1, kind: 'short', status: 'pending', can_resolve: true },
    ]);
    const dialog = await openOrder();
    expect(dialog.getByText('Receipt discrepancies')).toBeInTheDocument();
    expect(dialog.queryByRole('button', { name: 'Review discrepancy' })).not.toBeInTheDocument();
  });
});
