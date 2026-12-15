import { useEffect, useState } from 'react';
import { api } from '../api.js';
import DataTable from '../components/DataTable.jsx';
import PageHeader from '../components/PageHeader.jsx';
import { useLocale } from '../i18n/locale.jsx';

const EMPTY = { tenant: '', renewal_date: '', payment_status: 'pending', plan_code: null, revision: 0, note: '' };
const DAY_MS = 24 * 60 * 60 * 1000;
const RENEWAL_TERMS = ['expired', 'due', 'upcoming', 'active'];
const PAYMENT_STATUSES = ['pending', 'paid', 'failed'];
const LABELS = {
  vi: {
    plan: 'Gói thuê bao', unassigned: 'Chưa gán gói',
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
    plan: 'Subscription plan', unassigned: 'Unassigned',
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

  useEffect(() => {
    let cancelled = false;
    const query = tenant ? '?tenant=' + encodeURIComponent(tenant) : '';
    api.get('/admin/subscriptions' + query).then(async (response) => {
      if (response?.ok) {
        const body = await response.json();
        if (!cancelled) setData({ ...body, tenant });
      } else if (!cancelled) {
        setError(response?.status === 403 ? 'denied' : 'loadError');
      }
    }).catch(() => {
      if (!cancelled) setError('loadError');
    }).finally(() => {
      if (!cancelled) setPending(false);
    });
    return () => { cancelled = true; };
  }, [tenant, revision]);

  function select(row) {
    setTenant(row.tenant);
    setForm({ ...row, note: '' });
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
        setError(response?.status === 409 ? 'conflict' : 'saveError');
        return;
      }
      setTenant(form.tenant);
      setForm(null);
      setSaved(true);
      setPending(true);
      setRevision((value) => value + 1);
    } catch {
      setError('saveError');
    } finally {
      setSaving(false);
    }
  }

  const plans = data?.plans ?? [];
  const planLabel = (code) => plans.find((plan) => plan.code === code)?.name ?? code ?? labels.unassigned;
  const describe = (record) => {
    if (!record) return labels.create;
    const details = [record.renewal_date, labels[record.payment_status]];
    if (Object.hasOwn(record, 'plan_code')) details.push(planLabel(record.plan_code));
    return details.join(' · ');
  };
  const tenantQuery = search.trim().toLowerCase();
  const filtered = data?.subscriptions.filter((row) => (
    row.tenant.includes(tenantQuery)
    && (!term || renewalTerm(row.renewal_date, data.today) === term)
    && (!payment || row.payment_status === payment)
  ));
  const columns = [
    { key: 'tenant', label: labels.tenant, render: (row) => <button type="button" className="btn btn-sm" disabled={pending || saving} onClick={() => select(row)}>{row.tenant}</button> },
    { key: 'plan_code', label: labels.plan, render: (row) => planLabel(row.plan_code) },
    { key: 'renewal_date', label: labels.renewal },
    { key: 'payment_status', label: labels.payment, render: (row) => labels[row.payment_status] },
    { key: 'term', label: labels.term, render: (row) => labels[renewalTerm(row.renewal_date, data.today)] },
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
          onChange={(event) => setForm({ ...form, plan_code: event.target.value || null })}
        >
          <option value="" disabled={Boolean(data?.subscriptions.find((row) => row.tenant === form.tenant)?.plan_code)}>{labels.unassigned}</option>
          {plans.map((plan) => <option key={plan.code} value={plan.code}>{plan.name}</option>)}
        </select>
      </label>
      <label className="form-group">{labels.note}<textarea className="form-input" maxLength={500} value={form.note} onChange={(event) => setForm({ ...form, note: event.target.value })} /></label>
      <button type="submit" className="btn btn-primary" disabled={saving}>{t('common.save')}</button>{' '}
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
