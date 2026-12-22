import { StrictMode } from 'react';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../api.js';
import { LocaleProvider } from '../i18n/locale.jsx';
import Subscriptions from '../pages/Subscriptions.jsx';

vi.mock('../api.js', () => ({ api: { get: vi.fn(), post: vi.fn(), delete: vi.fn(), put: vi.fn() } }));

const endpoint = '/admin/subscriptions/alpha/renewal-payment';
const tenantPath = '/admin/subscriptions?tenant=alpha';
const checkout = 'https://pay.payos.vn/web/synthetic';
const record = {
  tenant: 'alpha', renewal_date: '2027-01-10', payment_status: 'pending',
  plan_code: 'warehouse', active_warehouse_limit: null, grace_days: null,
  service_ended: false, revision: 2, lifecycle: 'active',
};
const pendingPayment = {
  id: 1, amount_vnd: 120000, next_renewal_date: '2027-02-01',
  checkout_url: checkout, status: 'pending',
};

function response(data, status = 200) {
  return { status, ok: status >= 200 && status < 300, json: async () => data };
}

function wire({ enabled = true, payment = null } = {}) {
  const ledger = {
    subscriptions: [{ ...record }],
    today: '2027-01-01',
    plans: [{ code: 'warehouse', name: 'WMS Kho', default_active_warehouse_limit: 2 }],
    history: [],
  };
  api.get.mockImplementation(async (path) => path === endpoint
    ? response({ enabled, payment })
    : response({ ...ledger }));
  return ledger;
}

async function openSubscription(language = 'en') {
  localStorage.setItem('sentry_admin_locale', language);
  render(<StrictMode><LocaleProvider><Subscriptions /></LocaleProvider></StrictMode>);
  fireEvent.click(await screen.findByRole('button', { name: 'alpha' }));
  return within(await screen.findByRole('region', {
    name: language === 'vi' ? 'Thanh toán gia hạn' : 'Renewal payment',
  }));
}

async function fillPayment(section, date = '2027-02-01') {
  fireEvent.change(await section.findByLabelText('Amount (VND)'), { target: { value: '120000' } });
  fireEvent.change(section.getByLabelText('New renewal date'), { target: { value: date } });
}

describe('Operator renewal payments', () => {
  beforeEach(() => { vi.resetAllMocks(); });

  it('saves a default discount and sends an explicit per-payment override', async () => {
    wire();
    api.put.mockResolvedValue(response({ discount_policy_bps: 1250 }));
    api.post.mockResolvedValue(response({ enabled: true, payment: pendingPayment }));
    const section = await openSubscription();
    const policy = await section.findByLabelText('Default renewal discount (%)');
    fireEvent.change(policy, { target: { value: '12.5' } });
    fireEvent.click(section.getByRole('button', { name: 'Save discount policy' }));
    expect(await section.findByText('Discount policy saved.')).toBeInTheDocument();
    expect(api.put).toHaveBeenCalledWith('/admin/subscriptions/alpha/renewal-discount', { discount_bps: 1250 });
    await fillPayment(section);
    fireEvent.change(section.getByLabelText('Discount for this transaction (%)'), { target: { value: '0' } });
    fireEvent.click(section.getByRole('button', { name: 'Create payment link' }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(endpoint, {
      amount_vnd: 120000, next_renewal_date: '2027-02-01', revision: 2, discount_bps: 0,
    }));
  });

  it('schedules and cancels a plan change without changing the current plan', async () => {
    const ledger = wire({ enabled: false });
    const planEndpoint = '/admin/subscriptions/alpha/plan-change';
    ledger.plans.push({ code: 'warehouse_transport', name: 'Kho + Vận tải', default_active_warehouse_limit: 2 });
    api.post.mockImplementationOnce(async (_, payload) => {
      ledger.plan_change = { ...payload, effective_date: record.renewal_date, status: 'scheduled' };
      return response({ plan_change: ledger.plan_change });
    });
    api.delete.mockImplementationOnce(async () => {
      ledger.plan_change = null;
      return response({ plan_change: null });
    });
    await openSubscription();
    fireEvent.change(screen.getByLabelText('New plan'), { target: { value: 'warehouse_transport' } });
    fireEvent.click(screen.getByRole('button', { name: 'Schedule plan change' }));
    expect(await screen.findByText(/Scheduled · Effective date.*2027-01-10/)).toBeInTheDocument();
    expect(api.post).toHaveBeenCalledExactlyOnceWith(planEndpoint, {
      plan_code: 'warehouse_transport', active_warehouse_limit: null, revision: 2,
    });
    expect(screen.getByLabelText('Subscription plan')).toHaveValue('warehouse');
    fireEvent.click(screen.getByRole('button', { name: 'Cancel scheduled change' }));
    expect(await screen.findByRole('button', { name: 'Schedule plan change' })).toBeEnabled();
    expect(api.delete).toHaveBeenCalledExactlyOnceWith(planEndpoint);
  });

  it('creates and copies a trusted link, then reconciles and refreshes the subscription and history', async () => {
    const ledger = wire();
    api.post.mockResolvedValueOnce(response({ enabled: true, payment: pendingPayment }));
    api.post.mockImplementationOnce(async () => {
      ledger.subscriptions = [{ ...record, renewal_date: pendingPayment.next_renewal_date, payment_status: 'paid', revision: 3 }];
      ledger.history = [{ id: 3, changed_at: '2027-01-01', operator: 'payment', current: ledger.subscriptions[0], note: 'Synthetic payment confirmed' }];
      return response({ enabled: true, payment: { ...pendingPayment, status: 'paid' } });
    });
    const copy = vi.fn().mockResolvedValue(undefined);
    const savedClipboard = Object.getOwnPropertyDescriptor(navigator, 'clipboard');
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: copy } });
    try {
      const section = await openSubscription();
      await fillPayment(section);
      fireEvent.click(section.getByRole('button', { name: 'Create payment link' }));
      expect(await section.findByText('Awaiting payment confirmation')).toBeInTheDocument();
      expect(api.post).toHaveBeenNthCalledWith(1, endpoint, {
        amount_vnd: 120000, next_renewal_date: '2027-02-01', revision: 2,
      });
      expect(section.queryByRole('button', { name: 'Create payment link' })).not.toBeInTheDocument();
      const link = section.getByRole('link', { name: 'Open payOS checkout' });
      expect(link).toHaveAttribute('href', checkout);
      expect(link).toHaveAttribute('rel', 'noopener noreferrer');
      fireEvent.click(section.getByRole('button', { name: 'Copy payment link' }));
      expect(await section.findByText('Payment link copied.')).toBeInTheDocument();
      expect(copy).toHaveBeenCalledWith(checkout);

      fireEvent.click(section.getByRole('button', { name: 'Reconcile payment' }));
      expect(await screen.findByText('Synthetic payment confirmed')).toBeInTheDocument();
      expect(api.post).toHaveBeenNthCalledWith(2, `${endpoint}/reconcile`, {});
      expect(section.getByText('Payment confirmed')).toBeInTheDocument();
      expect(section.getByText(/after the next sync/)).toBeInTheDocument();
      expect(section.queryByRole('link')).not.toBeInTheDocument();
      expect(screen.getByLabelText('Renewal date')).toHaveValue('2027-02-01');
      expect(api.get.mock.calls.filter(([path]) => path === tenantPath)).toHaveLength(2);
      expect(api.get.mock.calls.filter(([path]) => path === endpoint)).toHaveLength(1);
    } finally {
      if (savedClipboard) Object.defineProperty(navigator, 'clipboard', savedClipboard);
      else delete navigator.clipboard;
    }
  });

  it('keeps manual editing available when the payment feature is disabled', async () => {
    wire({ enabled: false });
    api.post.mockResolvedValue(response({}));
    const section = await openSubscription();
    expect(await section.findByText('Hosted renewal payments are disabled.')).toBeInTheDocument();
    expect(section.queryByRole('button')).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Renewal date'), { target: { value: '2027-03-01' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.post).toHaveBeenCalledExactlyOnceWith('/admin/subscriptions', expect.objectContaining({
      tenant: 'alpha', renewal_date: '2027-03-01', revision: 2,
    })));
  });

  it('shows confirmed money needing manual review in Vietnamese', async () => {
    wire({ payment: { ...pendingPayment, status: 'needs_review' } });
    const section = await openSubscription('vi');
    expect(await section.findByText('Cần đối soát thủ công')).toBeInTheDocument();
    expect(section.getByText(/Đã xác nhận tiền nhưng thuê bao chưa được cập nhật/)).toBeInTheDocument();
    expect(section.queryByRole('link')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Lưu' })).toBeEnabled();
  });

  it('refreshes history after reconciliation needs review and preserves a manual draft', async () => {
    const ledger = wire({ payment: pendingPayment });
    const section = await openSubscription();
    fireEvent.change(screen.getByLabelText('Change note'), { target: { value: 'Unsaved manual correction' } });
    api.post.mockImplementationOnce(async () => {
      ledger.subscriptions = [{ ...record, renewal_date: '2027-01-20', revision: 3 }];
      ledger.history = [{ id: 2, current: ledger.subscriptions[0], note: 'Recorded by another operator' }];
      return response({ enabled: true, payment: { ...pendingPayment, status: 'needs_review' } });
    });
    fireEvent.click(await section.findByRole('button', { name: 'Reconcile payment' }));
    expect(await screen.findByText('Recorded by another operator')).toBeInTheDocument();
    expect(section.getByText('Needs manual review')).toBeInTheDocument();
    expect(screen.getByLabelText('Change note')).toHaveValue('Unsaved manual correction');
    expect(screen.getByLabelText('Renewal date')).toHaveValue(record.renewal_date);
  });

  it.each([
    ['unsafe URL', 'https://pay.payos.vn.evil.test/web/synthetic', 'The checkout URL could not be verified.'],
    ['insecure scheme', 'http://pay.payos.vn/web/synthetic', 'The checkout URL could not be verified.'],
    ['URL with credentials', 'https://fake@pay.payos.vn/web/synthetic', 'The checkout URL could not be verified.'],
    ['missing URL', null, 'The checkout link is not available yet.'],
  ])('does not expose checkout actions with %s', async (_, checkoutUrl, warning) => {
    wire({ payment: { ...pendingPayment, checkout_url: checkoutUrl } });
    const section = await openSubscription();
    expect(await section.findByText(warning, { exact: false })).toBeInTheDocument();
    expect(section.queryByRole('button', { name: 'Copy payment link' })).not.toBeInTheDocument();
    expect(section.queryByRole('link')).not.toBeInTheDocument();
    expect(section.getByRole('button', { name: 'Reconcile payment' })).toBeEnabled();
  });

  it('recovers a pending creation with no URL using the saved amount and date', async () => {
    wire({ payment: { ...pendingPayment, checkout_url: null } });
    api.post.mockResolvedValue(response({ enabled: true, payment: pendingPayment }));
    const section = await openSubscription();
    fireEvent.click(await section.findByRole('button', { name: 'Retry the same request' }));
    expect(await section.findByRole('link', { name: 'Open payOS checkout' })).toHaveAttribute('href', checkout);
    expect(api.post).toHaveBeenCalledExactlyOnceWith(endpoint, {
      amount_vnd: 120000, next_renewal_date: '2027-02-01', revision: 2,
    });
  });

  it.each([['network failure', new Error('Timeout')], ['gateway response', response({}, 503)]])(
    'reports ambiguity after a %s and retries the exact amount, date and revision',
    async (_, failure) => {
      wire();
      if (failure instanceof Error) api.post.mockRejectedValueOnce(failure);
      else api.post.mockResolvedValueOnce(failure);
      api.post.mockResolvedValueOnce(response({ enabled: true, payment: pendingPayment }));
      const section = await openSubscription();
      await fillPayment(section);
      fireEvent.click(section.getByRole('button', { name: 'Create payment link' }));
      expect(await section.findByRole('alert')).toHaveTextContent('The result could not be confirmed.');
      expect(section.getByLabelText('Amount (VND)')).toHaveAttribute('readonly');
      expect(section.getByRole('button', { name: 'Reconcile payment' })).toBeEnabled();
      fireEvent.click(section.getByRole('button', { name: 'Retry the same request' }));
      expect(await section.findByText('Awaiting payment confirmation')).toBeInTheDocument();
      expect(api.post.mock.calls[1]).toEqual(api.post.mock.calls[0]);
    },
  );

  it('rejects an earlier date and refreshes a conflict without resending', async () => {
    wire();
    const section = await openSubscription();
    await fillPayment(section, record.renewal_date);
    fireEvent.click(section.getByRole('button', { name: 'Create payment link' }));
    expect(await section.findByRole('alert')).toHaveTextContent('after today and the current renewal date');
    expect(api.post).not.toHaveBeenCalled();

    fireEvent.change(section.getByLabelText('New renewal date'), { target: { value: '2027-02-01' } });
    api.post.mockResolvedValueOnce(response({}, 409));
    api.get.mockResolvedValueOnce(response({ enabled: true, payment: pendingPayment }));
    fireEvent.click(section.getByRole('button', { name: 'Create payment link' }));
    expect(await section.findByRole('alert')).toHaveTextContent('The subscription or open payment changed.');
    expect(section.getByText('Awaiting payment confirmation')).toBeInTheDocument();
    expect(api.post).toHaveBeenCalledTimes(1);
  });
});
