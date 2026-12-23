import { useEffect, useRef, useState } from 'react';
import { api } from '../api.js';
import { useLocale } from '../i18n/locale.jsx';
import { discountVnd, percentageToBps } from '../utils/discount.js';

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
  const [override, setOverride] = useState('');
  const [pricingDraft, setPricingDraft] = useState(null);
  const [pricingSaved, setPricingSaved] = useState(false);
  const [sales, setSales] = useState('');
  const [salesReference, setSalesReference] = useState('');
  const [salesMonth, setSalesMonth] = useState('');
  const [salesReport, setSalesReport] = useState(null);
  const [policy, setPolicy] = useState(null);
  const [policySaved, setPolicySaved] = useState(false);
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
    if (busy || ledgerLoading || !result?.enabled || pricingDraft || (refreshFailed && !attempt)) return;
    const amountVnd = gross;
    if (!attempt && (!Number.isSafeInteger(amountVnd) || amountVnd <= 0
        || !date || date <= today || date <= subscription.renewal_date)) {
      setError('renewalPayment.invalid');
      return;
    }
    if (!attempt && pricingPolicy?.mode === 'revenue' && !salesReference.trim()) {
      setError('renewalPayment.salesReferenceRequired');
      return;
    }
    if (!attempt && rate == null) {
      setError('renewalPayment.discountInvalid');
      return;
    }
    if (!attempt && amountVnd - discountVnd(amountVnd, rate) <= 0) {
      setError('renewalPayment.zeroCharge');
      return;
    }
    const payload = attempt ?? { amount_vnd: amountVnd, next_renewal_date: date, revision: subscription.revision,
      ...((override !== '' || rate > 0) && { discount_bps: rate }),
      ...(pricingPolicy && { pricing: { revision: pricingPolicy.revision,
        ...(pricingPolicy.mode === 'revenue' && { net_sales_vnd: Number(sales), sales_reference: salesReference.trim(),
          ...(salesReport && { period: salesReport.period }),
        }),
      } }),
    };
    await updatePayment(payload);
  }

  function clearSalesReport() {
    setSalesReport(null);
    setSales('');
    setSalesReference('');
  }

  async function loadTenantSales() {
    if (disabled || attempt || !salesMonth || salesMonth >= today.slice(0, 7)) return;
    setBusy(true);
    setError('');
    clearSalesReport();
    try {
      const response = await api.get(endpoint.replace(/renewal-payment$/, 'renewal-sales')
        + '?' + new URLSearchParams({ period: salesMonth }));
      if (!response?.ok) throw new Error();
      const report = await response.json();
      if (report.excluded > 0) {
        setError('renewalPayment.salesIncomplete');
      } else if (report.period !== salesMonth || !Number.isSafeInteger(report.net_sales_vnd)) {
        throw new Error();
      } else if (report.net_sales_vnd < 0) {
        setError('renewalPayment.salesNegative');
      } else {
        setSalesReport(report);
        setSales(String(report.net_sales_vnd));
        setSalesReference(`WMS:${report.period}`);
      }
    } catch {
      setError('renewalPayment.salesUnavailable');
    } finally {
      setBusy(false);
    }
  }

  function updatePricingDraft(update) {
    setPricingDraft({ ...pricingForm, ...update });
    setPricingSaved(false);
  }

  async function savePricing(event) {
    event.preventDefault();
    if (disabled || !pricingDraft) return;
    const { mode, revision } = pricingDraft;
    const fixed = mode === 'fixed';
    const value = fixed ? Number(pricingDraft.value) : percentageToBps(pricingDraft.value);
    if (!['fixed', 'revenue'].includes(mode) || !Number.isSafeInteger(value) || value <= 0) {
      setError('renewalPayment.pricingInvalid');
      return;
    }
    setBusy(true);
    setPricingSaved(false);
    setError('');
    try {
      const response = await api.put(endpoint.replace(/renewal-payment$/, 'renewal-pricing'), {
        mode, revision, ...(fixed ? { fixed_vnd: value } : { rate_bps: value }),
      });
      if (response?.status === 409) {
        if (await reloadPayment()) {
          setPricingDraft(null);
          setError('renewalPayment.pricingConflict');
        }
        return;
      }
      if (!response?.ok) throw new Error();
      const data = await response.json();
      setResult((current) => ({ ...current, pricing_policy: data.pricing_policy }));
      setPricingDraft(null);
      setPricingSaved(true);
    } catch {
      setError('renewalPayment.requestFailed');
    } finally {
      setBusy(false);
    }
  }

  async function savePolicy(event) {
    event.preventDefault();
    const value = percentageToBps(policy ?? String(defaultRate / 100));
    if (value == null) {
      setError('renewalPayment.discountInvalid');
      return;
    }
    setBusy(true);
    setError('');
    setPolicySaved(false);
    try {
      const response = await api.put(`/admin/subscriptions/${encodeURIComponent(subscription.tenant)}/renewal-discount`,
        { discount_bps: value });
      if (!response?.ok) throw new Error();
      setResult((current) => ({ ...current, discount_policy_bps: value }));
      setPolicy(null);
      setPolicySaved(true);
    } catch {
      setError('renewalPayment.requestFailed');
    } finally {
      setBusy(false);
    }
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
          if (payload?.pricing?.period) clearSalesReport();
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
        setSales('');
        setSalesReference('');
        setSalesReport(null);
        setOverride('');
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
  const defaultRate = result?.discount_policy_bps ?? 0;
  const rate = override === '' ? defaultRate : percentageToBps(override);
  const pricingPolicy = result?.pricing_policy;
  const pricingForm = pricingDraft ?? {
    mode: pricingPolicy?.mode ?? '', revision: pricingPolicy?.revision ?? 0,
    value: pricingPolicy?.mode === 'revenue' ? String(pricingPolicy.rate_bps / 100) : String(pricingPolicy?.fixed_vnd ?? ''),
  };
  const salesAmount = Number(sales);
  const gross = pricingPolicy?.mode === 'revenue'
    ? (sales !== '' && Number.isSafeInteger(salesAmount) && salesAmount >= 0
      ? discountVnd(salesAmount, pricingPolicy.rate_bps) : NaN)
    : (pricingPolicy?.fixed_vnd ?? Number(amount));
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
      {result && (
        <form onSubmit={savePricing}>
          <div className="form-row">
            <label className="form-group">{t('renewalPayment.pricingMode')}
              <select className="form-input" required value={pricingForm.mode} disabled={disabled || Boolean(attempt)}
                onChange={(event) => updatePricingDraft({ mode: event.target.value, value: '' })}>
                <option value="" disabled>{t('renewalPayment.pricingLegacy')}</option>
                <option value="fixed">{t('renewalPayment.pricingFixed')}</option>
                <option value="revenue">{t('renewalPayment.pricingRevenue')}</option>
              </select>
            </label>
            {pricingForm.mode && <label className="form-group">
              {t(pricingForm.mode === 'fixed' ? 'renewalPayment.fixedFee' : 'renewalPayment.pricingRate')}
              <input className="form-input" type="number" required value={pricingForm.value}
                min={pricingForm.mode === 'fixed' ? 1 : 0.01}
                max={pricingForm.mode === 'revenue' ? 100 : Number.MAX_SAFE_INTEGER}
                step={pricingForm.mode === 'fixed' ? 1 : 0.01}
                disabled={disabled || Boolean(attempt)}
                onChange={(event) => updatePricingDraft({ value: event.target.value })} />
            </label>}
          </div>
          {pricingDraft && <button className="btn" type="submit" disabled={disabled || Boolean(attempt)}>
            {t('renewalPayment.savePricing')}
          </button>}
          {pricingSaved && <p role="status">{t('renewalPayment.pricingSaved')}</p>}
        </form>
      )}
      {result && (
        <form onSubmit={savePolicy}>
          <label className="form-group">{t('renewalPayment.defaultDiscount')}
            <input className="form-input" type="number" min={0} max={100} step="0.01" required
              value={policy ?? defaultRate / 100} disabled={disabled}
              onChange={(event) => { setPolicy(event.target.value); setPolicySaved(false); }} />
          </label>
          {policy !== null && <button className="btn" type="submit" disabled={disabled}>{t('renewalPayment.saveDiscount')}</button>}
          {policySaved && <p role="status">{t('renewalPayment.discountSaved')}</p>}
        </form>
      )}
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
            {payment.gross_vnd != null && <>
              <dt>{t('renewalPayment.beforeDiscount')}</dt><dd>{amountFormat.format(payment.gross_vnd)}</dd>
              <dt>{t('renewalPayment.discount', { rate: payment.discount_bps / 100 })}</dt>
              <dd>{amountFormat.format(payment.discount_vnd)}</dd>
            </>}
            {payment.pricing && <>
              <dt>{t('renewalPayment.pricingMode')}</dt>
              <dd>{t(payment.pricing_mode === 'revenue' ? 'renewalPayment.pricingRevenue' : 'renewalPayment.pricingFixed')}</dd>
              {payment.pricing_mode === 'revenue' && <>
                {payment.pricing.period && <><dt>{t('renewalPayment.salesMonth')}</dt><dd>{payment.pricing.period}</dd></>}
                <dt>{t('renewalPayment.netSales')}</dt><dd>{amountFormat.format(payment.pricing.net_sales_vnd)}</dd>
                <dt>{t('renewalPayment.pricingRate')}</dt><dd>{payment.pricing_rate_bps / 100}%</dd>
                <dt>{t('renewalPayment.salesReference')}</dt><dd>{payment.pricing.sales_reference}</dd>
              </>}
            </>}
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
          amount_vnd: payment.gross_vnd ?? payment.amount_vnd, next_renewal_date: payment.next_renewal_date,
          revision: subscription.revision,
          ...(payment.gross_vnd != null && payment.discount_bps != null && { discount_bps: payment.discount_bps }),
          ...(payment.pricing && { pricing: payment.pricing }),
        })}>
          {t('renewalPayment.retryCreate')}
        </button>
      )}
      {result?.enabled && !eligible && !pending && !review && <p>{t('renewalPayment.ineligible')}</p>}
      {(result?.enabled || pricingPolicy) && !pending && canStart && (eligible || attempt) && (
        <form onSubmit={submit}>
          <div className="form-row">
            {!pricingPolicy && <label className="form-group">{t('renewalPayment.amount')}
              <input className="form-input" type="number" min={1} step={1} required value={amount}
                readOnly={Boolean(attempt)} disabled={disabled} onChange={(event) => setAmount(event.target.value)} />
            </label>}
            {pricingPolicy?.mode === 'revenue' && <>
              <label className="form-group">{t('renewalPayment.salesMonth')}
                <input className="form-input" type="month" value={salesMonth} disabled={disabled || Boolean(attempt)}
                  onChange={(event) => {
                    if (salesReport) clearSalesReport();
                    setSalesMonth(event.target.value);
                  }} />
              </label>
              <button type="button" className="btn"
                disabled={disabled || Boolean(attempt) || !salesMonth || salesMonth >= today.slice(0, 7)}
                onClick={loadTenantSales}>{t('renewalPayment.loadSales')}</button>
              <label className="form-group">{t('renewalPayment.netSales')}
                <input className="form-input" type="number" min={0} max={Number.MAX_SAFE_INTEGER} step={1}
                  required value={sales} aria-describedby="renewal-net-sales-help" readOnly={Boolean(attempt || salesReport)}
                  disabled={disabled} onChange={(event) => setSales(event.target.value)} />
              </label>
              <label className="form-group">{t('renewalPayment.salesReference')}
                <input className="form-input" type="text" required maxLength={120} value={salesReference}
                  readOnly={Boolean(attempt || salesReport)} disabled={disabled} onChange={(event) => setSalesReference(event.target.value)} />
              </label>
              {salesReport && <button type="button" className="btn" disabled={disabled || Boolean(attempt)}
                onClick={clearSalesReport}>{t('renewalPayment.enterSalesManually')}</button>}
            </>}
            {result.enabled && <label className="form-group">{t('renewalPayment.nextDate')}
              <input className="form-input" type="date" required value={date}
                readOnly={Boolean(attempt)} disabled={disabled} onChange={(event) => setDate(event.target.value)} />
            </label>}
            <label className="form-group">{t('renewalPayment.overrideDiscount')}
              <input className="form-input" type="number" min={0} max={100} step="0.01"
                placeholder={String(defaultRate / 100)} value={override} readOnly={Boolean(attempt)}
                disabled={disabled} onChange={(event) => setOverride(event.target.value)} />
            </label>
          </div>
          {pricingPolicy?.mode === 'revenue' && <p id="renewal-net-sales-help">{t('renewalPayment.netSalesHelp')}</p>}
          {pricingPolicy?.mode === 'revenue' && salesReport &&
            <p role="status">{t('renewalPayment.salesLoaded', { count: salesReport.records })}</p>}
          {(pricingPolicy || amount) && Number.isSafeInteger(gross) && gross >= 0 && rate != null && (
            <>
              {pricingPolicy && <p>{t('renewalPayment.beforeDiscount')} {amountFormat.format(gross)}</p>}
              <p>{t('renewalPayment.afterDiscount')} {amountFormat.format(gross - discountVnd(gross, rate))}</p>
            </>
          )}
          {result.enabled && <button type="submit" className="btn btn-primary"
            disabled={disabled || Boolean(pricingDraft) || (refreshFailed && !attempt)}>
            {t(attempt ? 'renewalPayment.retryCreate' : 'renewalPayment.create')}
          </button>}
        </form>
      )}
    </section>
  );
}
