import { useEffect, useRef, useState } from 'react';
import { api } from '../api.js';
import { useLocale } from '../i18n/locale.jsx';

const HOSTED_CHECKOUT_ORIGIN = 'https://pay.payos.vn';
const STATUS_KEYS = {
  pending: 'renewalPayment.pending',
  paid: 'renewalPayment.paid',
  needs_review: 'renewalPayment.needs_review',
  expired: 'renewalPayment.expired',
  cancelled: 'renewalPayment.cancelled',
};
const LOAD_FAILED = 'renewalPayment.loadFailed';

function trustedCheckoutUrl(value) {
  if (!value) return null;
  try {
    const url = new URL(value);
    if (url.protocol === 'https:' && url.origin === HOSTED_CHECKOUT_ORIGIN
        && !url.username && !url.password) return url.href;
  } catch {
    return null;
  }
  return null;
}

async function paymentData(response) {
  if (!response?.ok) throw new Error(LOAD_FAILED);
  const data = await response.json();
  if (typeof data?.enabled !== 'boolean' || !Object.hasOwn(data, 'payment')) {
    throw new Error(LOAD_FAILED);
  }
  return data;
}

export default function RenewalPayment({ subscription, today, refreshSubscription, ledgerLoading }) {
  const { t, locale } = useLocale();
  const [result, setResult] = useState(null);
  const [amount, setAmount] = useState('');
  const [date, setDate] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(null);
  const [copyMessage, setCopyMessage] = useState('');
  const [refreshFailed, setRefreshFailed] = useState(false);
  const initialRequest = useRef(null);
  const endpoint = `/admin/subscriptions/${encodeURIComponent(subscription.tenant)}/renewal-payment`;

  useEffect(() => {
    let current = true;
    if (initialRequest.current?.endpoint !== endpoint) {
      initialRequest.current = { endpoint, promise: api.get(endpoint).then(paymentData) };
    }
    initialRequest.current.promise.then((data) => {
      if (current) setResult(data);
    }).catch(() => {
      if (current) setError(LOAD_FAILED);
    });
    return () => { current = false; };
  }, [endpoint]);

  async function reloadSubscription() {
    const refreshed = await refreshSubscription(subscription.tenant);
    setRefreshFailed(!refreshed);
  }

  async function reloadPayment() {
    try {
      const data = await paymentData(await api.get(endpoint));
      setResult(data);
      return true;
    } catch {
      setError(LOAD_FAILED);
      return false;
    }
  }

  async function submit(event) {
    event.preventDefault();
    if (busy || ledgerLoading || (refreshFailed && !attempt)) return;
    const amountVnd = Number(amount);
    if (!attempt && (!Number.isSafeInteger(amountVnd) || amountVnd <= 0
        || !date || date <= today || date <= subscription.renewal_date)) {
      setError('renewalPayment.invalid');
      return;
    }
    const payload = attempt ?? { amount_vnd: amountVnd, next_renewal_date: date, revision: subscription.revision };
    await updatePayment(payload);
  }

  async function updatePayment(payload = null) {
    if (busy) return;
    if (payload) setAttempt(payload);
    setBusy(true);
    setError('');
    setCopyMessage('');
    try {
      const response = payload
        ? await api.post(endpoint, payload)
        : await api.post(`${endpoint}/reconcile`, {});
      if (response?.status === 409) {
        const refreshed = await reloadPayment();
        await reloadSubscription();
        if (refreshed) {
          setAttempt(null);
          setError('renewalPayment.conflict');
        }
        return;
      }
      if (response?.status >= 400 && response.status < 500 && response.status !== 408 && response.status !== 429) {
        setError(attempt ? 'renewalPayment.ambiguous' : 'renewalPayment.requestFailed');
        if (payload && !attempt) setAttempt(null);
        return;
      }
      const data = await paymentData(response);
      setResult(data);
      if ((data.payment && (data.payment.status !== 'pending' || data.payment.checkout_url)) || !data.enabled) {
        setAttempt(null);
        setAmount('');
        setDate('');
      } else if (!data.payment && (payload || attempt)) {
        setError('renewalPayment.ambiguous');
      }
      if (!payload || data.payment?.status === 'paid' || data.payment?.status === 'needs_review') {
        await reloadSubscription();
      }
    } catch {
      setError('renewalPayment.ambiguous');
    } finally {
      setBusy(false);
    }
  }

  const payment = result?.payment;
  const pending = payment?.status === 'pending';
  const review = payment?.status === 'needs_review';
  const checkoutUrl = pending ? trustedCheckoutUrl(payment.checkout_url) : null;
  const eligible = subscription.plan_code && !subscription.service_ended;
  const canStart = !review || subscription.renewal_date >= payment.next_renewal_date;
  const retryLink = pending && !payment.checkout_url && (eligible || attempt);
  const disabled = busy || ledgerLoading;
  const amountFormat = new Intl.NumberFormat(locale === 'vi' ? 'vi-VN' : 'en-US', {
    style: 'currency', currency: 'VND',
  });

  async function copyCheckout() {
    try {
      await navigator.clipboard.writeText(checkoutUrl);
      setCopyMessage('renewalPayment.copied');
    } catch {
      setCopyMessage('renewalPayment.copyFailed');
    }
  }

  return (
    <section className="card" aria-labelledby="renewal-payment-title">
      <h2 id="renewal-payment-title">{t('renewalPayment.title')}</h2>
      {error && <p role="alert">{t(error)}</p>}
      {refreshFailed && <p role="alert">{t('renewalPayment.refreshFailed')}</p>}
      {busy && <p role="status">{t('common.loading')}</p>}
      {copyMessage && <p role="status">{t(copyMessage)}</p>}
      {error === LOAD_FAILED && (
        <button type="button" className="btn" disabled={disabled} onClick={async () => {
          setBusy(true);
          if (await reloadPayment()) setError('');
          setBusy(false);
        }}>{t('common.retry')}</button>
      )}
      {refreshFailed && (
        <button type="button" className="btn" disabled={disabled} onClick={reloadSubscription}>{t('common.refresh')}</button>
      )}
      {!result && !error && !busy && <p role="status">{t('common.loading')}</p>}
      {result && !result.enabled && <p>{t('renewalPayment.disabled')}</p>}
      {result?.enabled && payment && (
        <>
          <dl className="detail-grid">
            <dt className="detail-label">{t('common.status')}</dt>
            <dd>{Object.hasOwn(STATUS_KEYS, payment.status) ? t(STATUS_KEYS[payment.status]) : '—'}</dd>
            <dt className="detail-label">{t('renewalPayment.amount')}</dt>
            <dd>{amountFormat.format(payment.amount_vnd)}</dd>
            <dt className="detail-label">{t('renewalPayment.nextDate')}</dt>
            <dd>{payment.next_renewal_date}</dd>
          </dl>
          {review && <p>{t('renewalPayment.reviewHint')}</p>}
          {payment.status === 'paid' && <p>{t('renewalPayment.syncHint')}</p>}
          {pending && !checkoutUrl && (
            <p>{t(payment.checkout_url ? 'renewalPayment.untrusted' : 'renewalPayment.recovering')}</p>
          )}
          {checkoutUrl && (
            <div className="page-header-actions">
              <button type="button" className="btn" disabled={busy} onClick={copyCheckout}>{t('renewalPayment.copy')}</button>
              <a className="btn" href={checkoutUrl} target="_blank" rel="noopener noreferrer">{t('renewalPayment.open')}</a>
            </div>
          )}
        </>
      )}
      {result?.enabled && (pending || attempt) && (
        <button type="button" className="btn" disabled={disabled} onClick={() => updatePayment()}>
          {t('renewalPayment.reconcile')}
        </button>
      )}
      {result?.enabled && retryLink && (
        <button type="button" className="btn" disabled={disabled || refreshFailed} onClick={() => updatePayment(attempt ?? {
          amount_vnd: payment.amount_vnd, next_renewal_date: payment.next_renewal_date, revision: subscription.revision,
        })}>
          {t('renewalPayment.retryCreate')}
        </button>
      )}
      {result?.enabled && !eligible && !pending && !review && <p>{t('renewalPayment.ineligible')}</p>}
      {result?.enabled && !pending && canStart && (eligible || attempt) && (
        <form onSubmit={submit}>
          <div className="form-row">
            <label className="form-group">{t('renewalPayment.amount')}
              <input className="form-input" type="number" min={1} step={1} required value={amount}
                readOnly={Boolean(attempt)} disabled={disabled} onChange={(event) => setAmount(event.target.value)} />
            </label>
            <label className="form-group">{t('renewalPayment.nextDate')}
              <input className="form-input" type="date" required value={date}
                readOnly={Boolean(attempt)} disabled={disabled} onChange={(event) => setDate(event.target.value)} />
            </label>
          </div>
          <button type="submit" className="btn btn-primary" disabled={disabled || (refreshFailed && !attempt)}>
            {t(attempt ? 'renewalPayment.retryCreate' : 'renewalPayment.create')}
          </button>
        </form>
      )}
    </section>
  );
}
