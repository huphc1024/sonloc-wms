import { useEffect, useRef, useState } from 'react';
import { api } from '../api.js';
import DataTable from '../components/DataTable.jsx';
import PageHeader from '../components/PageHeader.jsx';
import { useLocale } from '../i18n/locale.jsx';
import RenewalPayment from './RenewalPayment.jsx';

const EMPTY = { tenant: '', renewal_date: '', payment_status: 'pending', plan_code: null, active_warehouse_limit: null, grace_days: null, service_ended: false, revision: 0, note: '' };
const DAY_MS = 24 * 60 * 60 * 1000;
const RENEWAL_TERMS = ['expired', 'due', 'upcoming', 'active'];
const PAYMENT_STATUSES = ['pending', 'paid', 'failed'];
const LABELS = {
  vi: {
    lifecycle: 'Quyền sử dụng', graceDays: 'Số ngày ân hạn', grace: 'Đang ân hạn',
    graceHint: 'Để trống để chỉ theo dõi. Nhập 0 để chuyển sang chỉ đọc ngay sau ngày gia hạn.',
    read_only: 'Chỉ đọc', ended: 'Đã kết thúc', renewal_due: 'Sắp đến hạn',
    overdue: 'Quá hạn · đang theo dõi', serviceEnded: 'Kết thúc dịch vụ',
    lifecycleSync: 'Đồng bộ lại tenant để áp dụng thay đổi quyền sử dụng.',
    warehouseLimit: 'Hạn mức kho', planDefault: 'Theo gói',
    plan: 'Gói thuê bao', unassigned: 'Chưa gán gói',
    planChange: 'Đổi gói hoặc giảm hạn mức', nextPlan: 'Gói mới', nextLimit: 'Hạn mức kho mới',
    effectiveDate: 'Ngày hiệu lực (giờ Việt Nam)', schedulePlan: 'Lên lịch đổi gói',
    cancelPlan: 'Hủy lịch đổi gói', scheduled: 'Đã lên lịch', awaiting_sync: 'Chờ xác minh đồng bộ', applied: 'Đã áp dụng',
    planChangePast: 'Ngày gia hạn đã qua. Cập nhật kỳ gia hạn trước khi lên lịch mới.',
    planChangeRequired: 'Dùng mục Đổi gói hoặc giảm hạn mức để lên lịch thay đổi này.',
    planChangeNoDiff: 'Chọn gói hoặc hạn mức khác với cấu hình hiện tại.',
    tenant: 'Mã doanh nghiệp', renewal: 'Ngày gia hạn', payment: 'Thanh toán', term: 'Kỳ thuê bao',
    pending: 'Chờ thanh toán', paid: 'Đã thanh toán', failed: 'Thanh toán thất bại',
    expired: 'Quá hạn', due: 'Đến hạn hôm nay', upcoming: 'Đến hạn trong 7 ngày', active: 'Còn hạn', add: 'Thêm doanh nghiệp',
    search: 'Tìm mã doanh nghiệp', allTerms: 'Tất cả kỳ thuê bao', allPayments: 'Tất cả trạng thái thanh toán',
    noMatches: 'Không có thuê bao khớp bộ lọc.',
    create: 'Thêm hồ sơ thuê bao', edit: 'Cập nhật thuê bao', note: 'Ghi chú thay đổi',
    history: 'Lịch sử thay đổi', time: 'Thời điểm (UTC)', operator: 'Người sửa', before: 'Trước',
    after: 'Sau', denied: 'Bạn chưa được cấp quyền quản trị thuê bao.',
    loadError: 'Không tải được thuê bao.', saveError: 'Không lưu được thuê bao.',
    conflict: 'Hồ sơ đã thay đổi. Đóng biểu mẫu rồi mở lại để lấy dữ liệu mới.',
    saved: 'Đã lưu thuê bao.', empty: 'Chưa có hồ sơ thuê bao.',
  },
  en: {
    lifecycle: 'Service access', graceDays: 'Grace period in days', grace: 'In grace period',
    graceHint: 'Leave blank to track only. Enter 0 for read-only access starting the day after renewal is due.',
    read_only: 'Read-only', ended: 'Ended', renewal_due: 'Renewal due soon',
    overdue: 'Overdue · tracking only', serviceEnded: 'End service',
    lifecycleSync: 'Sync the tenant again to apply service access changes.',
    warehouseLimit: 'Warehouse limit', planDefault: 'Plan default',
    plan: 'Subscription plan', unassigned: 'Unassigned',
    planChange: 'Change plan or reduce limit', nextPlan: 'New plan', nextLimit: 'New warehouse limit',
    effectiveDate: 'Effective date (Vietnam time)', schedulePlan: 'Schedule plan change',
    cancelPlan: 'Cancel scheduled change', scheduled: 'Scheduled', awaiting_sync: 'Awaiting runtime verification', applied: 'Applied',
    planChangePast: 'The renewal date has passed. Update the renewal before scheduling a change.',
    planChangeRequired: 'Use Change plan or reduce limit to schedule this change.',
    planChangeNoDiff: 'Choose a different plan or warehouse limit.',
    tenant: 'Company code', renewal: 'Renewal date', payment: 'Payment', term: 'Term',
    pending: 'Pending', paid: 'Paid', failed: 'Payment failed',
    expired: 'Overdue', due: 'Due today', upcoming: 'Due in the next 7 days', active: 'Active', add: 'Add company',
    search: 'Find company code', allTerms: 'All renewal terms', allPayments: 'All payment statuses',
    noMatches: 'No subscriptions match the filters.',
    create: 'Add subscription', edit: 'Update subscription', note: 'Change note',
    history: 'Change history', time: 'Timestamp (UTC)', operator: 'Changed by', before: 'Before',
    after: 'After', denied: 'You do not have subscription management access.',
    loadError: 'Could not load subscriptions.', saveError: 'Could not save the subscription.',
    conflict: 'The subscription changed. Close and reopen the form to load the latest version.',
    saved: 'Subscription saved.', empty: 'No subscriptions yet.',
  },
};

function renewalTerm(date, today) {
  const days = (Date.parse(date) - Date.parse(today)) / DAY_MS;
  if (days < 0) return 'expired';
  if (days === 0) return 'due';
  if (days <= 7) return 'upcoming';
  return 'active';
}

function subscriptionPath(tenant) {
  return tenant ? '/admin/subscriptions?tenant=' + encodeURIComponent(tenant) : '/admin/subscriptions';
}

function subscriptionForm(row) {
  const { lifecycle: _LIFECYCLE, ...subscription } = row;
  return { ...subscription, note: '' };
}

function PlanChange({ subscription, change, plans, today, labels, refresh, locked }) {
  const [planCode, setPlanCode] = useState(subscription.plan_code);
  const [limit, setLimit] = useState(subscription.active_warehouse_limit ?? '');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const { tenant, revision, renewal_date: renewal } = subscription;
  const pending = change && change.status !== 'applied';
  const past = renewal < today;
  const endpoint = `/admin/subscriptions/${encodeURIComponent(tenant)}/plan-change`;

  async function update(cancel) {
    setSaving(true);
    setError('');
    try {
      const response = cancel ? await api.delete(endpoint) : await api.post(endpoint, {
        plan_code: planCode, active_warehouse_limit: limit === '' ? null : Number(limit), revision,
      });
      if (!response?.ok) {
        const code = (await response?.json())?.error;
        setError(code === 'plan_change_no_difference' ? 'planChangeNoDiff'
          : response?.status === 409 ? 'conflict' : 'saveError'); // i18n-ignore
      } else if (!await refresh(tenant)) {
        setError('loadError'); // i18n-ignore
      }
    } catch {
      setError('saveError'); // i18n-ignore
    } finally {
      setSaving(false);
    }
  }

  const plan = plans.find(({ code }) => code === (pending ? change.plan_code : planCode));
  return (
    <section className="card">
      <h2>{labels.planChange}</h2>
      {error && <p role="alert">{labels[error]}</p>}
      {change && (
        <p>{labels[change.status]} · {labels.effectiveDate} {change.effective_date}
          {pending && ` · ${plan?.name ?? change.plan_code} · ${labels.warehouseLimit} ${change.active_warehouse_limit ?? plan?.default_active_warehouse_limit}`}
        </p>
      )}
      {change?.status === 'scheduled' && (
        <button type="button" className="btn" disabled={saving || locked} onClick={() => update(true)}>
          {labels.cancelPlan}
        </button>
      )}
      {!pending && (past ? <p>{labels.planChangePast}</p> : (
        <form onSubmit={(event) => { event.preventDefault(); update(false); }}>
          <p>{labels.effectiveDate} {renewal}</p>
          <label className="form-group">{labels.nextPlan}
            <select className="form-input" value={planCode} disabled={saving || locked} onChange={(event) => {
              setPlanCode(event.target.value);
              setLimit('');
            }}>
              {plans.map(({ code, name }) => <option key={code} value={code}>{name}</option>)}
            </select>
          </label>
          <label className="form-group">{labels.nextLimit}
            <input className="form-input" type="number" min={1} max={2147483647} step={1}
              disabled={saving || locked} placeholder={String(plan?.default_active_warehouse_limit ?? '')}
              value={limit} onChange={(event) => setLimit(event.target.value)} />
          </label>
          <button type="submit" className="btn btn-primary" disabled={saving || locked}>{labels.schedulePlan}</button>
        </form>
      ))}
    </section>
  );
}

export default function Subscriptions() {
  const { locale, t } = useLocale();
  const labels = LABELS[locale];
  const [data, setData] = useState(null);
  const [tenant, setTenant] = useState('');
  const [revision, setRevision] = useState(0);
  const [form, setForm] = useState(null);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);
  const [pending, setPending] = useState(true);
  const [search, setSearch] = useState('');
  const [term, setTerm] = useState('');
  const [payment, setPayment] = useState('');
  const selectedTenant = useRef('');

  useEffect(() => {
    let cancelled = false;
    api.get(subscriptionPath(tenant)).then(async (response) => {
      if (response?.ok) {
        const body = await response.json();
        if (!cancelled) setData({ ...body, tenant });
      } else if (!cancelled) {
        setError(response?.status === 403 ? 'denied' : 'loadError');
      }
    }).catch(() => {
      if (!cancelled) setError('loadError'); // i18n-ignore
    }).finally(() => {
      if (!cancelled) setPending(false);
    });
    return () => { cancelled = true; };
  }, [tenant, revision]);

  function select(row) {
    selectedTenant.current = row.tenant;
    setTenant(row.tenant);
    setForm(subscriptionForm(row));
    setError('');
    setSaved(false);
  }

  async function save(event) {
    event.preventDefault();
    setError('');
    setSaved(false);
    setSaving(true);
    try {
      const response = await api.post('/admin/subscriptions', form);
      if (!response?.ok) {
        const code = response?.status === 409 ? (await response.json())?.error : null;
        setError(code === 'schedule_plan_change' ? 'planChangeRequired' : response?.status === 409 ? 'conflict' : 'saveError');
        return;
      }
      selectedTenant.current = form.tenant;
      setTenant(form.tenant);
      setForm(null);
      setSaved(true);
      setPending(true);
      setRevision((value) => value + 1);
    } catch {
      setError('saveError'); // i18n-ignore
    } finally {
      setSaving(false);
    }
  }

  async function refreshSubscription(tenantId) {
    if (selectedTenant.current !== tenantId) return false;
    setPending(true);
    try {
      const response = await api.get(subscriptionPath(tenantId));
      if (!response?.ok) return false;
      const body = await response.json();
      if (selectedTenant.current !== tenantId) return false;
      const current = body.subscriptions.find((row) => row.tenant === tenantId);
      if (!current) return false;
      const previous = data?.subscriptions.find((row) => row.tenant === tenantId);
      // Rebase an untouched manual form. Edits retain their original revision
      // so the existing save conflict check can preserve the operator's work.
      if (previous) {
        setForm((draft) => JSON.stringify(draft) === JSON.stringify(subscriptionForm(previous))
          ? subscriptionForm(current) : draft);
      }
      setData({ ...body, tenant: tenantId });
      return true;
    } catch {
      return false;
    } finally {
      if (selectedTenant.current === tenantId) setPending(false);
    }
  }

  const plans = data?.plans ?? [];
  const planLabel = (code) => plans.find((plan) => plan.code === code)?.name ?? code ?? labels.unassigned;
  const planLimit = (code) => plans.find((plan) => plan.code === code)?.default_active_warehouse_limit;
  const describe = (record) => {
    if (!record) return labels.create;
    const details = [record.renewal_date, labels[record.payment_status]];
    if (Object.hasOwn(record, 'plan_code')) details.push(planLabel(record.plan_code));
    if (Object.hasOwn(record, 'active_warehouse_limit')) {
      details.push(record.active_warehouse_limit ?? labels.planDefault);
    }
    if (record.grace_days != null) details.push(`${labels.graceDays} ${record.grace_days}`);
    if (record.service_ended) details.push(labels.ended);
    return details.join(' · ');
  };
  const tenantQuery = search.trim().toLowerCase();
  const filtered = data?.subscriptions.filter((row) => (
    row.tenant.includes(tenantQuery)
    && (!term || renewalTerm(row.renewal_date, data.today) === term)
    && (!payment || row.payment_status === payment)
  ));
  const selectedSubscription = tenant && data?.tenant === tenant
    ? data.subscriptions.find((row) => row.tenant === tenant) : null;
  const columns = [
    { key: 'tenant', label: labels.tenant, render: (row) => <button type="button" className="btn btn-sm" disabled={pending || saving} onClick={() => select(row)}>{row.tenant}</button> },
    { key: 'plan_code', label: labels.plan, render: (row) => planLabel(row.plan_code) },
    { key: 'active_warehouse_limit', label: labels.warehouseLimit,
      render: (row) => row.active_warehouse_limit ?? planLimit(row.plan_code) ?? '–' },
    { key: 'renewal_date', label: labels.renewal },
    { key: 'payment_status', label: labels.payment, render: (row) => labels[row.payment_status] },
    { key: 'term', label: labels.term, render: (row) => labels[renewalTerm(row.renewal_date, data.today)] },
    { key: 'lifecycle', label: labels.lifecycle, render: (row) => labels[row.lifecycle] },
  ];

  return <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr)', gap: 16 }}>
    <PageHeader title={t('nav.subscriptions')}>
      {data && <button type="button" className="btn btn-primary" disabled={pending || saving} onClick={() => select(EMPTY)}>{labels.add}</button>}
    </PageHeader>
    {error && <p role="alert">{labels[error]}</p>}
    {saved && <p role="status">{labels.saved}</p>}
    {data && <>
      <div className="form-row">
        <label className="form-group">{labels.search}
          <input className="form-input" type="search" value={search} onChange={(event) => setSearch(event.target.value)} />
        </label>
        <label className="form-group">{labels.term}
          <select className="form-input" value={term} onChange={(event) => setTerm(event.target.value)}>
            <option value="">{labels.allTerms}</option>
            {RENEWAL_TERMS.map((value) => <option key={value} value={value}>{labels[value]}</option>)}
          </select>
        </label>
        <label className="form-group">{labels.payment}
          <select className="form-input" value={payment} onChange={(event) => setPayment(event.target.value)}>
            <option value="">{labels.allPayments}</option>
            {PAYMENT_STATUSES.map((value) => <option key={value} value={value}>{labels[value]}</option>)}
          </select>
        </label>
      </div>
      <DataTable columns={columns} data={filtered} rowKey="tenant" emptyMessage={data.subscriptions.length ? labels.noMatches : labels.empty} />
    </>}
    {selectedSubscription && (
      <RenewalPayment key={tenant} subscription={selectedSubscription} today={data.today}
        refreshSubscription={refreshSubscription} ledgerLoading={pending || saving} />
    )}
    {selectedSubscription?.plan_code && !selectedSubscription.service_ended && (
      <PlanChange key={`${tenant}:${selectedSubscription.revision}:${data.plan_change?.status ?? ''}`}
        subscription={selectedSubscription} change={data.plan_change}
        plans={plans} today={data.today} labels={labels} refresh={refreshSubscription} locked={pending || saving} />
    )}
    {form && <form onSubmit={save} className="card">
      <h2>{form.revision ? labels.edit : labels.create}</h2>
      <div className="form-row">
        <label className="form-group">{labels.tenant}<input className="form-input" required pattern="[a-z][a-z0-9_]{1,30}" maxLength={31} value={form.tenant} readOnly={Boolean(form.revision)} onChange={(event) => setForm({ ...form, tenant: event.target.value })} /></label>
        <label className="form-group">{labels.renewal}<input className="form-input" type="date" required value={form.renewal_date} onChange={(event) => setForm({ ...form, renewal_date: event.target.value })} /></label>
        <label className="form-group">{labels.payment}<select className="form-input" value={form.payment_status} onChange={(event) => setForm({ ...form, payment_status: event.target.value })}>
          {PAYMENT_STATUSES.map((status) => <option key={status} value={status}>{labels[status]}</option>)}
        </select></label>
      </div>
      <label className="form-group">{labels.plan}
        <select
          className="form-input"
          value={form.plan_code ?? ''}
          disabled={Boolean(selectedSubscription?.plan_code)}
          onChange={(event) => setForm({ ...form, plan_code: event.target.value || null })}
        >
          <option value="" disabled={Boolean(data?.subscriptions.find((row) => row.tenant === form.tenant)?.plan_code)}>{labels.unassigned}</option>
          {plans.map((plan) => <option key={plan.code} value={plan.code}>{plan.name}</option>)}
        </select>
      </label>
      {form.plan_code && <label className="form-group">{labels.warehouseLimit}
        <input className="form-input" type="number" min={1} max={2147483647} step={1}
          placeholder={String(planLimit(form.plan_code) ?? '')}
          value={form.active_warehouse_limit ?? ''}
          onChange={(event) => setForm({
            ...form, active_warehouse_limit: event.target.value === '' ? null : event.target.valueAsNumber,
          })}
        />
      </label>}
      <label className="form-group">{labels.graceDays}
        <input className="form-input" type="number" min={0} max={90} step={1}
          value={form.grace_days ?? ''}
          aria-describedby="subscription-grace-hint"
          onChange={(event) => setForm({ ...form, grace_days: event.target.value === '' ? null : event.target.valueAsNumber })}
        />
        <small id="subscription-grace-hint">{labels.graceHint}</small>
      </label>
      <label className="form-group">
        <span><input type="checkbox" checked={form.service_ended}
          onChange={(event) => setForm({ ...form, service_ended: event.target.checked })}
        /> {labels.serviceEnded}</span>
        <small>{labels.lifecycleSync}</small>
      </label>
      <label className="form-group">{labels.note}<textarea className="form-input" maxLength={500} value={form.note} onChange={(event) => setForm({ ...form, note: event.target.value })} /></label>
      <button type="submit" className="btn btn-primary" disabled={pending || saving}>{t('common.save')}</button>{' '}
      <button type="button" className="btn" disabled={saving} onClick={() => { setForm(null); setError(''); setRevision((value) => value + 1); }}>{t('common.cancel')}</button>
    </form>}
    {tenant && data?.tenant === tenant && <section className="card">
      <h2>{labels.history} · {tenant}</h2>
      <DataTable rowKey="id" data={data.history} columns={[
        { key: 'changed_at', label: labels.time },
        { key: 'operator', label: labels.operator },
        { key: 'previous', label: labels.before, render: (row) => describe(row.previous) },
        { key: 'current', label: labels.after, render: (row) => describe(row.current) },
        { key: 'note', label: labels.note },
      ]} />
    </section>}
  </div>;
}
