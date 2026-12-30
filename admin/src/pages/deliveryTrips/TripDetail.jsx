import { useEffect, useState } from 'react';
import { api } from '../../api.js';
import Modal from '../../components/Modal.jsx';
import { moveRoutePoint } from '../../components/routePlannerOrder.js';
import { useLocale } from '../../i18n/locale.jsx';
import { FareFields } from './CreateTrip.jsx';
import { printDeliveryPod } from './printPod.js';
import { discountVnd, percentageToBps } from '../../utils/discount.js';
import { integer, tripUrl, useTripRead, useTripWrite } from './requests.js';
import './tripDetail.css';

export const TRIP_STATUSES = {
  draft: ['deliveryTrips.draft', 'tag-gray'],
  dispatched: ['deliveryTrips.dispatched', 'tag-info'],
  delivered: ['deliveryTrips.delivered', 'tag-success'],
  settled: ['deliveryTrips.settled', 'tag-success'],
};

export function TripStatus({ status }) {
  const { t } = useLocale();
  const style = TRIP_STATUSES[status];
  return style ? <span className={`tag ${style[1]}`}>{t(style[0])}</span> : '—';
}

function stamp(value, locale) {
  const date = new Date(value);
  return value && Number.isFinite(date.getTime())
    ? date.toLocaleString(locale === 'vi' ? 'vi-VN' : 'en-US', { timeZone: 'Asia/Ho_Chi_Minh' }) : '—';
}

function Stop({ trip, stop, canRecord, save, disabled, setError }) {
  const { t, locale } = useLocale();
  const [qty, setQty] = useState('');
  const [pod, setPod] = useState('');
  const [reason, setReason] = useState('');
  const attempts = stop.attempts ?? [];
  const remaining = stop.planned_packages - stop.delivered_packages;

  function printPod(index = attempts.length) {
    const attempt = attempts[index];
    const before = stop.planned_packages - attempts.slice(0, index)
      .reduce((total, row) => total + row.delivered_packages, 0);
    printDeliveryPod({
      trip: trip.trip_number,
      order: stop.so_number,
      warehouse: trip.warehouse_code,
      carrier: [trip.carrier_name, trip.vehicle_plate].filter(Boolean).join(' / '),
      address: stop.delivery_address,
      attempt: index + 1,
      reference: attempt ? attempt.pod_reference : pod.trim(),
      time: attempt?.created_at && stamp(attempt.created_at, 'vi'),
      before,
      delivered: attempt?.delivered_packages,
      after: attempt && before - attempt.delivered_packages,
      reason: attempt?.exception_reason,
    });
  }

  return (
    <section className="section trip-detail-section">
      <h3 className="section-title">{stop.so_number}</h3>
      <p>{stop.delivery_address || '—'}</p>
      <p>{t('deliveryTrips.stopProgress', { done: stop.delivered_packages, total: stop.planned_packages, remaining })}</p>
      {remaining > 0 && (canRecord || trip.status === 'draft') && (
        <button type="button" className="btn" disabled={disabled} onClick={() => printPod()}>
          {t('deliveryTrips.printPod')}
        </button>
      )}
      {attempts.length > 0 && (
        <table className="lines-table">
          <thead>
            <tr>
              <th>{t('deliveryTrips.deliveredQuantity')}</th>
              <th>{t('deliveryTrips.pod')}</th>
              <th>{t('deliveryTrips.deliveryReason')}</th>
              <th>{t('deliveryTrips.recordedBy')}</th>
              <th>{t('deliveryTrips.recordedAt')}</th>
              <th scope="col">{t('deliveryTrips.printPod')}</th>
            </tr>
          </thead>
          <tbody>
            {attempts.map((attempt, index) => (
              <tr key={attempt.attempt_id ?? index}>
                <td>{attempt.delivered_packages}</td><td>{attempt.pod_reference || '—'}</td>
                <td>{attempt.exception_reason || '—'}</td><td>{attempt.recorded_by || '—'}</td>
                <td>{stamp(attempt.created_at, locale)}</td>
                <td>
                  <button type="button" className="btn" disabled={disabled} onClick={() => printPod(index)}
                    aria-label={t('deliveryTrips.printPodAttempt', { attempt: index + 1, order: stop.so_number })}>
                    {t('deliveryTrips.printPod')}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {canRecord && remaining > 0 && (
        <form aria-label={t('deliveryTrips.deliveryFor', { order: stop.so_number })} noValidate
          onSubmit={(event) => {
            event.preventDefault();
            const quantity = Number(qty);
            if (!integer(qty) || quantity > remaining || (quantity > 0 && !pod.trim())
                || (quantity < remaining && !reason.trim())) {
              setError('deliveryTrips.deliveryInvalid');
              return;
            }
            save(`/stops/${stop.stop_id}/deliveries`, {
              delivered_packages: quantity,
              ...(pod.trim() && { pod_reference: pod.trim() }),
              ...(reason.trim() && { exception_reason: reason.trim() }),
            }, () => {
              setQty('');
              setPod('');
              setReason('');
            });
          }}>
          <fieldset disabled={disabled} style={{ border: 0 }}>
            <div className="form-row">
              <label className="form-group">{t('deliveryTrips.deliveredQuantity')}
                <input className="form-input" type="number" min="0" max={remaining} step="1"
                  value={qty} onChange={(event) => setQty(event.target.value)} />
              </label>
              <label className="form-group">{t('deliveryTrips.pod')}
                <input className="form-input" maxLength={128} value={pod} onChange={(event) => setPod(event.target.value)} />
              </label>
              <label className="form-group">{t('deliveryTrips.deliveryReason')}
                <input className="form-input" maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
              </label>
            </div>
            <button type="submit" className="btn btn-primary">{t('deliveryTrips.recordDelivery')}</button>
          </fieldset>
        </form>
      )}
    </section>
  );
}

function Settlement({ trip, allowed, disabled, save, setError, policyRate = 0, quotes }) {
  const { t, locale } = useLocale();
  const [values, setValues] = useState({});
  const choice = values.rate_card_id ?? '';
  const quote = quotes?.find((row) => String(row.rate_card_id) === choice);
  const surcharge = Boolean(quote?.can_add_redelivery && values.include_redelivery);
  const quotedReceivable = quote && quote.base_receivable_vnd + (surcharge ? quote.redelivery_receivable_vnd : 0);
  const quotedPayable = quote && quote.base_payable_vnd + (surcharge ? quote.redelivery_payable_vnd : 0);
  const amounts = quote ? {
    final_receivable_vnd: String(quotedReceivable), final_payable_vnd: String(quotedPayable), ...values,
  } : values;
  const override = values.discount ?? '';
  const rate = override === '' ? policyRate : percentageToBps(override);
  const gross = amounts.final_receivable_vnd;
  const declared = trip.declared_receivable_vnd != null && trip.declared_payable_vnd != null;
  const money = new Intl.NumberFormat(locale === 'vi' ? 'vi-VN' : 'en-US', { style: 'currency', currency: 'VND' });

  function change(key, value) {
    setValues((previous) => ({ ...previous, [key]: value }));
  }

  function changeQuote(rateCard, includeRedelivery) {
    setValues((previous) => {
      const next = { ...previous, rate_card_id: rateCard, include_redelivery: includeRedelivery };
      delete next.final_receivable_vnd;
      delete next.final_payable_vnd;
      return next;
    });
  }

  function submit(event) {
    event.preventDefault();
    const fields = ['final_receivable_vnd', 'final_payable_vnd'];
    if (!declared && !quote) fields.push('declared_receivable_vnd', 'declared_payable_vnd');
    if (fields.some((field) => !integer(amounts[field] ?? ''))) {
      setError('deliveryTrips.faresInvalid');
      return;
    }
    const payload = Object.fromEntries(fields.map((field) => [field, Number(amounts[field])]));
    if (rate == null) {
      setError('renewalPayment.discountInvalid');
      return;
    }
    if (override !== '' || policyRate > 0) payload.discount_bps = rate;
    const reason = values.settlement_reason?.trim();
    if (quote) {
      payload.rate_card_id = quote.rate_card_id;
      payload.include_redelivery = surcharge;
    }
    const { declared_receivable_vnd: receivable, declared_payable_vnd: payable } = quote
      ? { declared_receivable_vnd: quotedReceivable, declared_payable_vnd: quotedPayable } : declared ? trip : payload;
    if (!reason && (payload.final_receivable_vnd !== receivable || payload.final_payable_vnd !== payable)) {
      setError('deliveryTrips.fareReasonRequired');
      return;
    }
    save('/settle', { ...payload, ...(reason && { settlement_reason: reason }) }, quote ? () => setValues({}) : undefined);
  }

  return (
    <section className="section trip-detail-section trip-detail-settlement">
      <h3 className="section-title">{t('deliveryTrips.settlement')}</h3>
      <dl className="detail-grid">
        {['declared_receivable_vnd', 'declared_payable_vnd', 'final_receivable_vnd', 'final_payable_vnd']
          .filter((field) => trip[field] != null).map((field) => (
            <div key={field} style={{ display: 'contents' }}>
              <dt className="detail-label">{t(`deliveryTrips.fare.${field}`)}</dt><dd>{money.format(trip[field])}</dd>
            </div>
          ))}
        {trip.status === 'settled' && (
          <>
            {trip.freight_rate_snapshot && <>
              <dt>{t('deliveryTrips.rateCards')}</dt>
              <dd>{trip.freight_rate_snapshot.rate_card_code} · {trip.freight_rate_snapshot.route_code}</dd>
              <dt>{t('deliveryTrips.rateQuote')}</dt>
              <dd>{money.format(trip.freight_rate_snapshot.quoted_receivable_vnd)} / {money.format(trip.freight_rate_snapshot.quoted_payable_vnd)}</dd>
              {trip.freight_rate_snapshot.redelivery_applied && <>
                <dt>{t('deliveryTrips.redelivery')}</dt>
                <dd>{money.format(trip.freight_rate_snapshot.redelivery_receivable_vnd)} / {money.format(trip.freight_rate_snapshot.redelivery_payable_vnd)}</dd>
              </>}
            </>}
            {trip.gross_receivable_vnd != null && <>
              <dt>{t('renewalPayment.beforeDiscount')}</dt><dd>{money.format(trip.gross_receivable_vnd)}</dd>
              <dt>{t('renewalPayment.discount', { rate: trip.freight_discount_bps / 100 })}</dt>
              <dd>{money.format(trip.freight_discount_vnd)}</dd>
            </>}
            <dt className="detail-label">{t('deliveryTrips.settlementReason')}</dt><dd>{trip.settlement_reason || '—'}</dd>
            <dt className="detail-label">{t('deliveryTrips.settledBy')}</dt><dd>{trip.settled_by || '—'}</dd>
            <dt className="detail-label">{t('deliveryTrips.settledAt')}</dt><dd>{stamp(trip.settled_at, locale)}</dd>
          </>
        )}
      </dl>
      {allowed && trip.status === 'delivered' && (
        <form aria-label={t('deliveryTrips.settlement')} noValidate onSubmit={submit}>
          <fieldset disabled={disabled} style={{ border: 0 }}>
            {quotes?.length > 0 && (
              <label className="form-group">{t('deliveryTrips.rateCards')}
                <select className="form-select" value={quote ? choice : ''} onChange={(event) => changeQuote(event.target.value, false)}>
                  <option value="">{t('deliveryTrips.manualRate')}</option>
                  {quotes.map((row) => <option key={row.rate_card_id} value={row.rate_card_id}>
                    {row.rate_card_code} · {row.route_code}
                  </option>)}
                </select>
              </label>
            )}
            {quotes?.length === 0 && <p>{t('deliveryTrips.noMatchingRate')}</p>}
            {quote && <>
              <p>{t('deliveryTrips.rateFormula', { packages: quote.packages, date: quote.dispatch_date,
                receivable: money.format(quote.package_receivable_vnd), payable: money.format(quote.package_payable_vnd) })}</p>
              {quote.can_add_redelivery && <label>
                <input type="checkbox" checked={surcharge} onChange={(event) => changeQuote(choice, event.target.checked)} />
                {' '}{t('deliveryTrips.approveRedelivery', {
                  receivable: money.format(quote.redelivery_receivable_vnd), payable: money.format(quote.redelivery_payable_vnd),
                })}
              </label>}
            </>}
            {!declared && !quote && <FareFields declared values={amounts} onChange={change} />}
            <FareFields values={amounts} onChange={change} />
            <p>{t('deliveryTrips.discountHint')}</p>
            <label className="form-group">{t('renewalPayment.overrideDiscount')}
              <input className="form-input" type="number" min={0} max={100} step="0.01"
                value={override} placeholder={String(policyRate / 100)}
                onChange={(event) => change('discount', event.target.value)} />
            </label>
            {integer(gross ?? '') && rate != null && (
              <p>{t('renewalPayment.afterDiscount')} {money.format(Number(gross) - discountVnd(Number(gross), rate))}</p>
            )}
            <label className="form-group">{t('deliveryTrips.settlementReason')}
              <textarea className="form-input" rows={2} maxLength={500} value={values.settlement_reason ?? ''}
                onChange={(event) => change('settlement_reason', event.target.value)} />
            </label>
            <button type="submit" className="btn btn-primary">{t('deliveryTrips.settle')}</button>
          </fieldset>
        </form>
      )}
    </section>
  );
}

function StopOrderEditor({ stops, disabled, save }) {
  const { t } = useLocale();
  const [ordered, setOrdered] = useState(null);
  const rows = ordered || stops;
  const changed = rows.some((stop, index) => stop.stop_id !== stops[index]?.stop_id);
  return (
    <section className="section trip-detail-section">
      <h3 className="section-title">{t('routePlanner.stops')}</h3>
      <ol>
        {rows.map((stop, index) => (
          <li key={stop.stop_id}>
            {stop.so_number}{' '}
            <button type="button" className="btn btn-sm" disabled={disabled || index === 0}
              aria-label={t('routePlanner.up', { name: stop.so_number })}
              onClick={() => setOrdered(moveRoutePoint(rows, index, -1))}>↑</button>{' '}
            <button type="button" className="btn btn-sm" disabled={disabled || index === rows.length - 1}
              aria-label={t('routePlanner.down', { name: stop.so_number })}
              onClick={() => setOrdered(moveRoutePoint(rows, index, 1))}>↓</button>
          </li>
        ))}
      </ol>
      <button type="button" className="btn" disabled={disabled || !changed} onClick={() => {
        save('/stop-order', {
          previous_order: stops.map((stop) => stop.stop_id),
          stop_order: rows.map((stop) => stop.stop_id),
        }, () => setOrdered(null));
      }}>{t('routePlanner.saveOrder')}</button>
    </section>
  );
}

function DriverAssignment({ trip, save, disabled }) {
  const { t } = useLocale();
  const [editing, setEditing] = useState(false);
  const [driver, setDriver] = useState(String(trip.driver_user_id ?? ''));
  const options = useTripRead(editing ? tripUrl(`/${trip.trip_id}/drivers`) : null);
  return (
    <section className="section trip-detail-section">
      <h3 className="section-title">{t('tripGps.driver')}</h3>
      <p>{trip.driver_name || '—'}</p>
      <button className="btn" type="button" aria-expanded={editing} disabled={disabled}
        onClick={() => setEditing((value) => !value)}>{t('tripGps.assign')}</button>
      {editing && options?.error && <p role="alert">{t('deliveryTrips.loadFailed')}</p>}
      {editing && options?.data && (
        <form onSubmit={(event) => {
          event.preventDefault();
          save('/driver', { driver_user_id: driver ? Number(driver) : null }, () => setEditing(false));
        }}>
          <label className="form-group">{t('tripGps.driver')}
            <select className="form-input" value={driver} disabled={disabled}
              onChange={(event) => setDriver(event.target.value)}>
              <option value="">{t('tripGps.unassigned')}</option>
              {options.data.drivers.map((row) => <option key={row.user_id} value={row.user_id}>{row.full_name}</option>)}
            </select>
          </label>
          <button type="submit" className="btn btn-primary" disabled={disabled || driver === String(trip.driver_user_id ?? '')}>
            {t('tripGps.assign')}
          </button>
        </form>
      )}
    </section>
  );
}

function LivePosition({ trip }) {
  const { t, locale } = useLocale();
  const [position, setPosition] = useState(null);
  useEffect(() => {
    const controller = new AbortController();
    let timer;
    async function poll() {
      try {
        const response = await api.get(tripUrl(`/${trip.trip_id}/location`), { signal: controller.signal });
        const value = response?.ok ? await response.json() : null;
        if (!controller.signal.aborted) setPosition(value?.position || null);
      } catch {
        if (!controller.signal.aborted) setPosition(null);
      }
      if (!controller.signal.aborted) timer = setTimeout(poll, 10000);
    }
    poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [trip.trip_id]);
  return (
    <section className="section trip-detail-section">
      <h3 className="section-title">{t('tripGps.location')}</h3>
      <p>{trip.driver_name}</p>
      {position ? <p>
        {stamp(position.updated_at, locale)}{' · '}
        <a href={`https://www.google.com/maps/search/?api=1&query=${position.latitude},${position.longitude}`}
          target="_blank" rel="noreferrer">{t('tripGps.map')}</a>
      </p> : <p>{t('tripGps.waiting')}</p>}
    </section>
  );
}

export default function TripDetail({ tripId, canSettle, onClose, refreshList, requestIds }) {
  const { t } = useLocale();
  const initial = useTripRead(tripUrl(`/${tripId}`));
  const [updated, setUpdated] = useState(null);
  const [refreshing, setRefreshing] = useState(false);
  const [stale, setStale] = useState(false);
  const { busy, error, setError, write } = useTripWrite(requestIds);
  const detail = updated || initial?.data;
  const trip = detail?.trip;
  const disabled = busy || refreshing || stale;

  async function refreshDetail() {
    setRefreshing(true);
    setStale(true);
    try {
      const response = await api.get(tripUrl(`/${tripId}`));
      if (!response?.ok) throw new Error();
      setUpdated(await response.json());
      setStale(false);
      refreshList();
    } finally {
      setRefreshing(false);
    }
  }

  function save(path, payload, reset) {
    if (disabled) return;
    write(`/${tripId}${path}`, payload, {
      requestId: path !== '/dispatch' && path !== '/driver',
      onSuccess: async () => {
        reset?.();
        await refreshDetail();
      },
      onConflict: async () => {
        await refreshDetail();
        reset?.();
      },
    });
  }

  return (
    <Modal title={trip?.trip_number || t('deliveryTrips.details')} size="wide"
      onClose={() => { if (!busy && !refreshing) onClose(); }}
      footer={<button type="button" className="btn" disabled={busy || refreshing} onClick={onClose}>{t('common.close')}</button>}>
      {!initial && <p role="status">{t('common.loading')}</p>}
      {initial?.error && <p role="alert">{t(initial.error === 404 ? 'deliveryTrips.notFound' : 'deliveryTrips.loadFailed')}</p>}
      {error && <p role="alert" className="form-error">{t(error)}</p>}
      {stale && !refreshing && !busy && (
        <button className="btn" type="button" onClick={async () => {
          try {
            await refreshDetail();
            setError('');
          } catch {
            setError('deliveryTrips.refreshFailed');
          }
        }}>{t('common.refresh')}</button>
      )}
      {trip && (
        <>
          <dl className="detail-grid trip-detail-summary">
            <dt className="detail-label">{t('common.status')}</dt><dd><TripStatus status={trip.status} /></dd>
            <dt className="detail-label">{t('deliveryTrips.source')}</dt><dd>{trip.warehouse_code}</dd>
            <dt className="detail-label">{t('deliveryTrips.carrier')}</dt><dd>{trip.carrier_name}</dd>
            <dt className="detail-label">{t('deliveryTrips.plate')}</dt><dd>{trip.vehicle_plate || '—'}</dd>
            <dt className="detail-label">{t('deliveryTrips.progress')}</dt>
            <dd>{t('deliveryTrips.packageProgress', { done: trip.delivered_packages, total: trip.planned_packages })}</dd>
          </dl>
          {detail.can_dispatch && <DriverAssignment key={trip.driver_user_id ?? 'unassigned'}
            trip={trip} save={save} disabled={disabled} />}
          {trip.status === 'dispatched' && trip.driver_user_id && <LivePosition trip={trip} />}
          {detail.can_dispatch && trip.status === 'draft' && (
            <button className="btn btn-primary" type="button" disabled={disabled} onClick={() => save('/dispatch', {})}>
              {t('deliveryTrips.dispatch')}
            </button>
          )}
          {detail.can_dispatch && detail.stops.length > 1 && (
            <StopOrderEditor key={detail.stops.map((stop) => stop.stop_id).join(',')}
              stops={detail.stops} disabled={disabled} save={save} />
          )}
          {detail.stops.map((stop) => (
            <Stop key={stop.stop_id} trip={trip} stop={stop} disabled={disabled} save={save} setError={setError}
              canRecord={detail.can_record_delivery && trip.status === 'dispatched'} />
          ))}
          {canSettle && (
            <Settlement trip={trip} disabled={disabled} save={save} setError={setError} allowed={detail.can_settle}
              policyRate={detail.discount_policy_bps} quotes={detail.rate_quotes} />
          )}
        </>
      )}
    </Modal>
  );
}
