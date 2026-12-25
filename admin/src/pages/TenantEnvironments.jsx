import { useEffect, useState } from 'react';
import { api } from '../api.js';
import DataTable from '../components/DataTable.jsx';
import PageHeader from '../components/PageHeader.jsx';
import { useLocale } from '../i18n/locale.jsx';

const ENVIRONMENTS = ['pilot', 'staging', 'production'];
const STATUSES = ['planned', 'ready', 'suspended', 'retired'];
const URL_FIELDS = ['admin_url', 'portal_url'];
const VERSION_FIELDS = ['app_version', 'schema_version'];
const AUDIT_FIELDS = ['company_name', 'environment', 'status', ...URL_FIELDS, ...VERSION_FIELDS];
const EMPTY = {
  tenant: '', company_name: '', environment: 'pilot', status: 'planned',
  admin_url: '', portal_url: '', app_version: '', schema_version: '', revision: 0, note: '',
};
const LABELS = {
  vi: {
    tenant: 'Mã doanh nghiệp', company_name: 'Tên doanh nghiệp', environment: 'Môi trường',
    status: 'Trạng thái ghi nhận', admin_url: 'Địa chỉ Admin', portal_url: 'Địa chỉ Portal',
    app_version: 'Phiên bản ứng dụng', schema_version: 'Phiên bản schema',
    renewal_date: 'Gia hạn', payment_status: 'Thanh toán', pending: 'Chờ thanh toán', paid: 'Đã thanh toán', failed: 'Thất bại',
    pilot: 'Pilot', staging: 'Staging', production: 'Production', planned: 'Dự kiến', ready: 'Sẵn sàng',
    suspended: 'Tạm ngưng', retired: 'Đã ngừng', add: 'Thêm doanh nghiệp', edit: 'Cập nhật môi trường',
    note: 'Ghi chú thay đổi', history: 'Lịch sử môi trường', time: 'Thời điểm (UTC)', operator: 'Người sửa',
    changes: 'Thay đổi', saved: 'Đã lưu hồ sơ môi trường.', denied: 'Bạn chưa có quyền quản trị môi trường.',
    loadError: 'Không tải được danh mục môi trường.', saveError: 'Không lưu được hồ sơ. Kiểm tra địa chỉ và phiên bản.',
    conflict: 'Hồ sơ đã thay đổi. Đóng biểu mẫu và mở lại từ danh sách đã làm mới.',
    tracking: 'Cập nhật hồ sơ chỉ ghi nhận thông tin vận hành.',
    operations: 'Vận hành', reachable: 'API phản hồi', unavailable: 'API không phản hồi',
    unverified: 'Chưa xác minh được API', unchecked: 'Chưa kiểm tra',
    checked_at: 'Lần kiểm tra API', runtime_version: 'Phiên bản API đang chạy', runtime_plan: 'Gói đang chạy',
    active_warehouse_limit: 'Hạn mức kho', expected_plan: 'Gói trong sổ thuê bao',
    plan_in_sync: 'Đồng bộ gói và hạn mức', synced: 'Khớp', mismatch: 'Lệch',
    backup_verified_at: 'Mốc sao lưu đã xác minh', backup_reference: 'Mã hồ sơ sao lưu',
    alerts: 'Cảnh báo', scheduled_checked_at: 'Lần kiểm tra định kỳ',
    monitor_stale: 'Thiếu kết quả kiểm tra định kỳ trong 45 phút',
    unconfigured: 'Thiếu cấu hình kiểm tra trên host',
    plan_mismatch: 'Gói hoặc hạn mức kho bị lệch',
    backup_missing: 'Chưa ghi mốc sao lưu đã xác minh', backup_due: 'Mốc sao lưu đã từ 18 giờ',
    backup_overdue: 'Mốc sao lưu đã từ 24 giờ',
  },
  en: {
    tenant: 'Company code', company_name: 'Company name', environment: 'Environment',
    status: 'Recorded status', admin_url: 'Admin URL', portal_url: 'Portal URL',
    app_version: 'App version', schema_version: 'Schema version',
    renewal_date: 'Renewal', payment_status: 'Payment', pending: 'Pending', paid: 'Paid', failed: 'Failed',
    pilot: 'Pilot', staging: 'Staging', production: 'Production', planned: 'Planned', ready: 'Ready',
    suspended: 'Suspended', retired: 'Retired', add: 'Add company', edit: 'Update environment',
    note: 'Change note', history: 'Environment history', time: 'Time (UTC)', operator: 'Changed by',
    changes: 'Changes', saved: 'Environment saved.', denied: 'You do not have environment management access.',
    loadError: 'Could not load environments.', saveError: 'Could not save the record. Check the URLs and versions.',
    conflict: 'The record has changed. Close the form and reopen it from the refreshed list.',
    tracking: 'Saving a record updates the operating inventory.',
    operations: 'Operations', reachable: 'API responded', unavailable: 'API did not respond',
    unverified: 'API could not be verified', unchecked: 'Not checked yet',
    checked_at: 'API checked at', runtime_version: 'Running API version', runtime_plan: 'Running plan',
    active_warehouse_limit: 'Warehouse limit', expected_plan: 'Plan in subscription registry',
    plan_in_sync: 'Plan and limit sync', synced: 'In sync', mismatch: 'Mismatch',
    backup_verified_at: 'Verified backup time', backup_reference: 'Backup record ID',
    alerts: 'Alerts', scheduled_checked_at: 'Last scheduled check',
    monitor_stale: 'No scheduled check in the last 45 minutes',
    unconfigured: 'Monitoring setup is missing on the host',
    plan_mismatch: 'Plan or warehouse limit mismatch',
    backup_missing: 'No verified backup recorded', backup_due: 'Verified backup is at least 18 hours old',
    backup_overdue: 'Verified backup is at least 24 hours old',
  },
};

export default function TenantEnvironments() {
  const { locale, t } = useLocale();
  const labels = LABELS[locale];
  const [data, setData] = useState(null);
  const [selected, setSelected] = useState('');
  const [reload, setReload] = useState(0);
  const [form, setForm] = useState(null);
  const [saving, setSaving] = useState(false);
  const [onboarding, setOnboarding] = useState(null);
  const provisionLabels = locale === 'vi' ? {
    add: 'Cấp khách mới', plan: 'Gói thuê bao', renewal: 'Ngày gia hạn đầu tiên', progress: 'Tiến độ cấp',
    requested: 'Chờ cấp', provisioned: 'Đã cấp DB và Admin', ready: 'Sẵn sàng', refresh: 'Cập nhật tiến độ',
    saved: 'Đã đặt yêu cầu cấp môi trường.',
  } : {
    add: 'Onboard customer', plan: 'Service plan', renewal: 'First renewal date', progress: 'Provisioning',
    requested: 'Awaiting provisioning', provisioned: 'Database and Admin provisioned', ready: 'Ready',
    refresh: 'Refresh progress', saved: 'Onboarding requested.',
  };
  const [loadError, setLoadError] = useState('');
  const [message, setMessage] = useState('');

  useEffect(() => {
    const timer = setInterval(() => setReload((value) => value + 1), 60000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const query = selected ? `?tenant=${encodeURIComponent(selected)}` : '';
    async function load() {
      try {
        const response = await api.get(`/admin/tenant-environments${query}`, { signal: controller.signal });
        if (!response?.ok) {
          if (!controller.signal.aborted) {
            setData(null);
            setLoadError(response?.status === 403 ? 'denied' : 'loadError');
          }
          return;
        }
        const result = await response.json();
        if (!controller.signal.aborted) {
          setData({ ...result, selected });
          setLoadError('');
        }
      } catch {
        if (!controller.signal.aborted) {
          setData(null);
          setLoadError('loadError');
        }
      }
    }
    load();
    return () => controller.abort();
  }, [selected, reload]);

  function edit(row) {
    const fields = Object.fromEntries(AUDIT_FIELDS.map((field) => [field, row[field] ?? '']));
    setSelected(row.tenant);
    setForm({ ...fields, tenant: row.tenant, revision: row.revision, note: '' });
    setOnboarding(null);
    setMessage('');
  }

  async function requestOnboarding(event) {
    event.preventDefault();
    setSaving(true);
    setMessage('');
    try {
      const response = await api.post('/admin/tenant-environments/onboarding', onboarding);
      if (!response?.ok) {
        setMessage(response?.status === 409 ? 'conflict' : response?.status === 403 ? 'denied' : 'saveError'); // i18n-ignore
        return;
      }
      setSelected(onboarding.tenant);
      setOnboarding(null);
      setMessage('onboardingSaved'); // i18n-ignore
      setReload((value) => value + 1);
    } catch {
      setMessage('saveError'); // i18n-ignore
    } finally {
      setSaving(false);
    }
  }

  function update(field, value) {
    setForm((current) => ({ ...current, [field]: value }));
  }

  async function save(event) {
    event.preventDefault();
    const payload = { ...form };
    for (const field of [...URL_FIELDS, ...VERSION_FIELDS]) payload[field] = payload[field].trim() || null;
    setSaving(true);
    setMessage('');
    try {
      const response = await api.post('/admin/tenant-environments', payload);
      if (response?.ok) {
        setSelected(payload.tenant);
        setForm(null);
        setMessage('saved'); // i18n-ignore
        setReload((value) => value + 1);
      } else {
        setMessage(response?.status === 409 ? 'conflict' : response?.status === 403 ? 'denied' : 'saveError');
        if (response?.status === 409) setReload((value) => value + 1);
      }
    } catch {
      setMessage('saveError'); // i18n-ignore
    } finally {
      setSaving(false);
    }
  }

  function display(field, value) {
    if (!value) return '—';
    return ['status', 'environment', 'payment_status'].includes(field) ? labels[value] : value;
  }

  const operatingTenant = data?.environments.find((row) => row.tenant === selected);
  const planName = (code) => data?.plans?.find((plan) => plan.code === code)?.name ?? code;
  const localTime = (stamp) => stamp ? new Intl.DateTimeFormat(locale, {
    dateStyle: 'medium', timeStyle: 'short',
  }).format(new Date(stamp)) : '—';
  const planSummary = (code, limit) => [planName(code), limit == null ? null : `${labels.active_warehouse_limit} ${limit}`]
    .filter(Boolean).join(' · ');

  const columns = [
    { key: 'tenant', label: labels.tenant, render: (row) => <button type="button" className="btn btn-sm" disabled={saving} onClick={() => edit(row)}>{row.tenant}</button> },
    { key: 'company_name', label: labels.company_name },
    { key: 'environment', label: labels.environment, render: (row) => display('environment', row.environment) }, // i18n-ignore
    { key: 'status', label: labels.status, render: (row) => display('status', row.status) }, // i18n-ignore
    { key: 'onboarding_status', label: provisionLabels.progress, render: (row) => provisionLabels[row.onboarding_status] || '—' },
    { key: 'probe_status', label: labels.operations, render: (row) => labels[row.probe_status] || labels.unchecked },
    { key: 'alert_codes', label: labels.alerts, render: (row) => row.alert_codes?.length
      ? <ul style={{ marginBlock: 0, paddingInlineStart: 18 }}>{row.alert_codes.map((code) => <li key={code}>{labels[code]}</li>)}</ul>
      : '—' },
    ...VERSION_FIELDS.map((field) => ({ key: field, label: labels[field], render: (row) => display(field, row[field]) })),
    { key: 'renewal_date', label: labels.renewal_date, render: (row) => display('renewal_date', row.renewal_date) },
    { key: 'payment_status', label: labels.payment_status, render: (row) => display('payment_status', row.payment_status) },
  ];

  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr)', gap: 16 }}>
      <PageHeader title={t('nav.tenantEnvironments')}>
        {data?.plans?.length > 0 && <button type="button" className="btn btn-primary" disabled={saving} onClick={() => {
          setForm(null);
          setMessage('');
          setOnboarding({ tenant: '', company_name: '', plan_code: data.plans[0].code, renewal_date: '' });
        }}>{provisionLabels.add}</button>}
        {data && <button type="button" className="btn" disabled={saving} onClick={() => edit(EMPTY)}>{labels.add}</button>}
        {data && <button type="button" className="btn" disabled={saving} onClick={() => setReload((value) => value + 1)}>
          {provisionLabels.refresh}
        </button>}
      </PageHeader>
      {loadError && <p role="alert">{labels[loadError]}</p>}
      {message && <p role={['saved', 'onboardingSaved'].includes(message) ? 'status' : 'alert'}>
        {message === 'onboardingSaved' ? provisionLabels.saved : labels[message]}
      </p>}
      {!data && !loadError && <p role="status">{t('common.loading')}</p>}
      {data && <DataTable columns={columns} data={data.environments} rowKey="tenant" />}
      {onboarding && <form className="card" onSubmit={requestOnboarding}>
        <h2>{provisionLabels.add}</h2>
        <fieldset disabled={saving} style={{ border: 0, padding: 0 }}>
          <div className="form-row">
            {[
              ['tenant', labels.tenant, { maxLength: 31, pattern: '[a-z][a-z0-9_]{1,30}' }],
              ['company_name', labels.company_name, { maxLength: 120 }],
              ['renewal_date', provisionLabels.renewal, { type: 'date' }],
            ].map(([field, label, props]) => (
              <label className="form-group" key={field}>{label}
                <input className="form-input" required {...props} value={onboarding[field]}
                  onChange={(event) => setOnboarding({ ...onboarding, [field]: event.target.value })} />
              </label>
            ))}
            <label className="form-group">{provisionLabels.plan}
              <select className="form-input" value={onboarding.plan_code}
                onChange={(event) => setOnboarding({ ...onboarding, plan_code: event.target.value })}>
                {data.plans.map((plan) => <option value={plan.code} key={plan.code}>{plan.name}</option>)}
              </select>
            </label>
          </div>
          <button type="submit" className="btn btn-primary">{t('common.save')}</button>{' '}
          <button type="button" className="btn" onClick={() => setOnboarding(null)}>{t('common.cancel')}</button>
        </fieldset>
      </form>}
      {form && (
        <form onSubmit={save} className="card">
          <h2>{form.revision ? labels.edit : labels.add}</h2>
          <p>{labels.tracking}</p>
          <fieldset disabled={saving} style={{ border: 0, margin: 0, padding: 0, minWidth: 0 }}>
            <div className="form-row">
              <label className="form-group">{labels.tenant}<input className="form-input" value={form.tenant} maxLength={31} required pattern="[a-z][a-z0-9_]{1,30}" readOnly={Boolean(form.revision)} onChange={(event) => update('tenant', event.target.value)} /></label>
              <label className="form-group">{labels.company_name}<input className="form-input" value={form.company_name} required maxLength={120} onChange={(event) => update('company_name', event.target.value)} /></label>
            </div>
            <div className="form-row">
              {[['environment', ENVIRONMENTS], ['status', STATUSES]].map(([field, options]) => (
                <label className="form-group" key={field}>{labels[field]}<select className="form-input" aria-label={labels[field]} value={form[field]} onChange={(event) => update(field, event.target.value)}>
                  {options.map((option) => <option key={option} value={option}>{labels[option]}</option>)}
                </select></label>
              ))}
            </div>
            <div className="form-row">
              {URL_FIELDS.map((field) => <label className="form-group" key={field}>{labels[field]}<input className="form-input" type="url" value={form[field]} maxLength={300} onChange={(event) => update(field, event.target.value)} /></label>)}
            </div>
            <div className="form-row">
              {VERSION_FIELDS.map((field) => <label className="form-group" key={field}>{labels[field]}<input className="form-input" value={form[field]} maxLength={80} onChange={(event) => update(field, event.target.value)} /></label>)}
            </div>
            <label className="form-group">{labels.note}<textarea className="form-input" value={form.note} maxLength={500} onChange={(event) => update('note', event.target.value)} /></label>
            <button type="submit" className="btn btn-primary">{t('common.save')}</button>{' '}
            <button type="button" className="btn" onClick={() => { setForm(null); setMessage(''); }}>{t('common.cancel')}</button>
          </fieldset>
        </form>
      )}
      {operatingTenant && data?.selected === selected && (
        <section className="card">
          <h2>{labels.operations} · {selected}</h2>
          <dl>
            {[
              ['checked_at', operatingTenant.checked_at
                ? `${labels[operatingTenant.probe_status]} · ${localTime(operatingTenant.checked_at)}` : labels.unchecked],
              ['scheduled_checked_at', localTime(operatingTenant.scheduled_checked_at)],
              ['runtime_version', operatingTenant.runtime_version],
              ['runtime_plan', planSummary(operatingTenant.runtime_plan, operatingTenant.runtime_warehouse_limit)],
              ['expected_plan', planSummary(operatingTenant.plan_code, operatingTenant.active_warehouse_limit)],
              ['plan_in_sync', operatingTenant.plan_in_sync == null ? null
                : labels[operatingTenant.plan_in_sync ? 'synced' : 'mismatch']],
              ['backup_verified_at', localTime(operatingTenant.backup_verified_at)],
              ['backup_reference', operatingTenant.backup_reference],
            ].map(([field, value]) => <div key={field}><dt>{labels[field]}</dt><dd>{value || '—'}</dd></div>)}
          </dl>
        </section>
      )}
      {selected && data?.selected === selected && (
        <section className="card">
          <h2>{labels.history} · {selected}</h2>
          <DataTable rowKey="id" data={data.history} columns={[
            { key: 'changed_at', label: labels.time },
            { key: 'operator', label: labels.operator },
            { key: 'current', label: labels.changes, render: (row) => (
              <ul>{AUDIT_FIELDS.filter((field) => (row.previous?.[field] ?? null) !== row.current[field]).map((field) => (
                <li key={field}>{labels[field]}: {display(field, row.previous?.[field])} → {display(field, row.current[field])}</li>
              ))}</ul>
            ) },
            { key: 'note', label: labels.note },
          ]} />
        </section>
      )}
    </div>
  );
}
