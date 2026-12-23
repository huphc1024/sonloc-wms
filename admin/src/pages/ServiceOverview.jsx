import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api.js';
import { useAuth } from '../auth.jsx';
import PageHeader from '../components/PageHeader.jsx';
import { useLocale } from '../i18n/locale.jsx';
import { formatDateOnly } from '../utils/date.js';
import './serviceOverview.css';

const STATE_STYLES = {
  active: 'success',
  renewal_due: 'warning',
  grace: 'warning',
  overdue: 'danger',
  read_only: 'info',
};

async function fetchOverview() {
  const response = await api.get('/admin/service-overview');
  if (response?.status === 404) return { error: 'serviceOverview.unavailable' };
  if (response?.status === 403) return { error: 'serviceOverview.denied' };
  if (!response?.ok) return { error: 'serviceOverview.loadFailed', retryable: true };
  return { data: await response.json() };
}

function WarehouseSetup({ setup, readOnly, refresh }) {
  const { t } = useLocale();
  const steps = [
    ['warehouse', Boolean(setup.warehouse_code), [['/data/warehouses', 'nav.warehouses']]],
    ['locations', setup.receiving_bin && setup.storage_bin, [['/data/zones', 'nav.zones'], ['/data/bins', 'nav.bins']]],
    ['items', setup.item, [['/items', 'nav.items'], ['/imports', 'nav.import']]],
    ['staff', setup.staff, [['/users', 'nav.users']]],
    ['order', setup.first_order, [['/purchase-orders', 'nav.purchaseOrders'], ['/sales-orders', 'nav.salesOrders']]],
  ];
  return (
    <section className="card service-setup" aria-labelledby="warehouse-setup-title">
      <div className="service-setup-heading">
        <div>
          <h2 id="warehouse-setup-title">{t('serviceOverview.setup.title')}</h2>
          {setup.warehouse_code && <p>{t('serviceOverview.setup.warehouseCode', { code: setup.warehouse_code })}</p>}
        </div>
        <button type="button" className="btn" onClick={refresh}>{t('serviceOverview.setup.refresh')}</button>
      </div>
      {readOnly && <p>{t('serviceOverview.setup.readOnly')}</p>}
      <ol>
        {steps.map(([step, completed, links]) => (
          <li key={step}>
            <div className="service-setup-step">
              <strong>{t(`serviceOverview.setup.${step}`)}</strong>
              <span className={`tag ${completed ? 'tag-success' : 'tag-gray'}`}>
                {t(completed ? 'serviceOverview.setup.done' : 'serviceOverview.setup.pending')}
              </span>
            </div>
            {step === 'locations' && !completed && <p>{t('serviceOverview.setup.locationsHint')}</p>}
            {step === 'staff' && !completed && <p>{t('serviceOverview.setup.staffHint')}</p>}
            {!completed && !readOnly && (setup.warehouse_code || ['warehouse', 'items'].includes(step)) && (
              <div className="page-header-actions">
                {links.map(([path, label]) => <Link key={path} className="btn btn-sm" to={path}>{t(label)}</Link>)}
              </div>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}

function OverviewDetails() {
  const { locale, t } = useLocale();
  const request = useRef(null);
  const [result, setResult] = useState(null);
  const [attempt, setAttempt] = useState(0);

  function refresh() {
    setResult(null);
    setAttempt((previous) => previous + 1);
  }

  useEffect(() => {
    let current = true;
    // Reuse the same request when StrictMode repeats the effect setup.
    if (request.current?.attempt !== attempt) {
      request.current = {
        attempt,
        promise: fetchOverview().catch(() => ({ error: 'serviceOverview.loadFailed', retryable: true })),
      };
    }
    request.current.promise.then((value) => { if (current) setResult(value); });
    return () => { current = false; };
  }, [attempt]);

  if (!result) return <p role="status">{t('common.loading')}</p>;
  if (result.error) {
    return (
      <div className="card">
        <p role="alert">{t(result.error)}</p>
        {result.retryable && (
          <button type="button" className="btn" onClick={refresh}>
            {t('common.retry')}
          </button>
        )}
      </div>
    );
  }

  const { tenant, plan, usage, subscription, warehouse_setup: setup } = result.data;
  const { active_warehouses: active, active_warehouse_limit: limit } = usage;
  const state = subscription?.state;
  const stateStyle = Object.hasOwn(STATE_STYLES, state) ? STATE_STYLES[state] : null;
  const renewalDate = formatDateOnly(subscription?.renewal_date);
  const displayedDate = locale === 'vi' && renewalDate
    ? renewalDate.replace(/^(\d{2})\/(\d{2})\//, '$2/$1/')
    : renewalDate;

  return (
    <div className="service-overview">
      <div className="card service-overview-summary">
        <dl className="service-overview-metrics">
          <div>
            <dt>{t('serviceOverview.company')}</dt>
            <dd>{tenant}</dd>
          </div>
          <div>
            <dt>{t('serviceOverview.plan')}</dt>
            <dd>{plan.name || plan.code}</dd>
          </div>
          <div>
            <dt>{t('serviceOverview.warehouseUsage')}</dt>
            <dd>{limit == null
              ? t('serviceOverview.unlimitedUsage', { active })
              : t('serviceOverview.usage', { active, limit })}</dd>
          </div>
        </dl>
        <div className="service-overview-footer">
          {subscription ? (
            <dl className="detail-grid">
              <dt className="detail-label">{t('serviceOverview.renewalDate')}</dt>
              <dd>{displayedDate || '—'}</dd>
              <dt className="detail-label">{t('serviceOverview.lifecycle')}</dt>
              <dd>
                {stateStyle
                  ? <span className={`tag tag-${stateStyle}`}>{t(`serviceOverview.state.${state}`)}</span>
                  : t('serviceOverview.stateUnknown')}
              </dd>
            </dl>
          ) : <p>{t('serviceOverview.noPolicy')}</p>}
          <div className="page-header-actions">
            <Link className="btn" to="/data/warehouses">{t('nav.warehouses')}</Link>
            <Link className="btn" to="/users">{t('nav.users')}</Link>
          </div>
        </div>
      </div>
      {setup && <WarehouseSetup setup={setup} readOnly={state === 'read_only'} refresh={refresh} />}
    </div>
  );
}

export default function ServiceOverview() {
  const { user } = useAuth();
  const { t } = useLocale();
  return (
    <>
      <PageHeader title={t('nav.serviceOverview')} />
      {user?.role === 'ADMIN'
        ? <OverviewDetails key={user.user_id} />
        : <p role="alert">{t('serviceOverview.denied')}</p>}
    </>
  );
}
