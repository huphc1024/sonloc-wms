import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api.js';
import { useAuth } from '../auth.jsx';
import PageHeader from '../components/PageHeader.jsx';
import { useLocale } from '../i18n/locale.jsx';
import { formatDateOnly } from '../utils/date.js';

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

function OverviewDetails() {
  const { locale, t } = useLocale();
  const request = useRef(null);
  const [result, setResult] = useState(null);
  const [attempt, setAttempt] = useState(0);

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
          <button type="button" className="btn" onClick={() => {
            setResult(null);
            setAttempt((previous) => previous + 1);
          }}>
            {t('common.retry')}
          </button>
        )}
      </div>
    );
  }

  const { tenant, plan, usage, subscription } = result.data;
  const { active_warehouses: active, active_warehouse_limit: limit } = usage;
  const state = subscription?.state;
  const stateStyle = Object.hasOwn(STATE_STYLES, state) ? STATE_STYLES[state] : null;
  const renewalDate = formatDateOnly(subscription?.renewal_date);
  const displayedDate = locale === 'vi' && renewalDate
    ? renewalDate.replace(/^(\d{2})\/(\d{2})\//, '$2/$1/')
    : renewalDate;

  return (
    <div className="card">
      <dl className="detail-grid">
        <dt className="detail-label">{t('serviceOverview.company')}</dt>
        <dd className="mono">{tenant}</dd>
        <dt className="detail-label">{t('serviceOverview.plan')}</dt>
        <dd>{plan.name || plan.code}</dd>
        <dt className="detail-label">{t('serviceOverview.warehouseUsage')}</dt>
        <dd>{limit == null
          ? t('serviceOverview.unlimitedUsage', { active })
          : t('serviceOverview.usage', { active, limit })}</dd>
        {subscription && (
          <>
            <dt className="detail-label">{t('serviceOverview.renewalDate')}</dt>
            <dd>{displayedDate || '—'}</dd>
            <dt className="detail-label">{t('serviceOverview.lifecycle')}</dt>
            <dd>
              {stateStyle
                ? <span className={`tag tag-${stateStyle}`}>{t(`serviceOverview.state.${state}`)}</span>
                : t('serviceOverview.stateUnknown')}
            </dd>
          </>
        )}
      </dl>
      {!subscription && <p>{t('serviceOverview.noPolicy')}</p>}
      <div className="page-header-actions">
        <Link className="btn" to="/data/warehouses">{t('nav.warehouses')}</Link>
        <Link className="btn" to="/users">{t('nav.users')}</Link>
      </div>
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
