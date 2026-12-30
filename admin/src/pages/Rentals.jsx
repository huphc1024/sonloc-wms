import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api.js';
import DataTable from '../components/DataTable.jsx';
import Modal from '../components/Modal.jsx';
import PageHeader from '../components/PageHeader.jsx';
import { useLocale } from '../i18n/locale.jsx';
import { newRequestId } from '../utils/requestId.js';

const BASE = '/admin/billing/rentals';

function dateInVietnam(offset = 0) {
  return new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Ho_Chi_Minh' })
    .format(new Date(Date.now() + offset * 86400000));
}

function Field({ label, children }) {
  return <label className="form-group">{label}{children}</label>;
}

function RentalForm({ options, warehouseId, busy, save }) {
  const { t } = useLocale();
  const [kind, setKind] = useState('space');
  const [unit, setUnit] = useState('FIXED_DAY');
  const [pricing, setPricing] = useState('daily');
  const [tierCount, setTierCount] = useState(1);

  function submit(event) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const contractId = Number(values.get('contract'));
    const price = Number(values.get('price'));
    const zone = values.get('zone');
    const end = values.get('end');
    save({
      kind, warehouse_id: Number(warehouseId), contract_id: contractId,
      unit: kind === 'pallet' ? 'PALLET_DAY' : unit, unit_price_vnd: price,
      starts_on: values.get('start'),
      ...(pricing !== 'daily' && { pricing_mode: pricing }), // i18n-ignore
      ...(pricing === 'tiered' && { price_tiers: Array.from({ length: tierCount }, (_, index) => ({ // i18n-ignore
        from_day: Number(values.get(`day-${index}`)), unit_price_vnd: Number(values.get(`rate-${index}`)),
      })).sort((a, b) => a.from_day - b.from_day) }),
      ...(values.get('deposit') && { deposit_due_vnd: Number(values.get('deposit')) }), // i18n-ignore
      ...(end && { ends_on: end }),
      ...(kind === 'space' && zone && { zone_id: Number(zone) }),
      ...(kind === 'space' && unit === 'M2_DAY' && { area_m2: values.get('area') }), // i18n-ignore
      ...(kind === 'space' && { includes_storage: values.get('storage') === 'on' }), // i18n-ignore
      ...(kind === 'pallet' && { pallet_id: Number(values.get('pallet')) }), // i18n-ignore
    });
  }

  return (
    <form id="rental-form" onSubmit={submit}>
      <fieldset disabled={busy} style={{ border: 0, padding: 0 }}>
        <div className="form-row">
          <Field label={t('rentals.kind')}>
            <select className="form-input" value={kind} onChange={(event) => setKind(event.target.value)}>
              <option value="space">{t('rentals.space')}</option>
              <option value="pallet">{t('rentals.pallet')}</option>
            </select>
          </Field>
          <Field label={t('rentals.contract')}>
            <select className="form-input" name="contract" required defaultValue="">
              <option value="">{t('rentals.choose')}</option>
              {options.contracts.map((item) => <option key={item.contract_id} value={item.contract_id}>
                {item.contract_number} · {item.contract_name}
              </option>)}
            </select>
          </Field>
        </div>
        <div className="form-row">
          {kind === 'space' ? <Field label={t('rentals.zone')}>
            <select className="form-input" name="zone">
              <option value="">{t('rentals.wholeWarehouse')}</option>
              {options.zones.map((item) => <option key={item.zone_id} value={item.zone_id}>{item.zone_code} · {item.zone_name}</option>)}
            </select>
          </Field> : <Field label={t('rentals.pallet')}>
            <select className="form-input" name="pallet" required defaultValue="">
              <option value="">{t('rentals.choose')}</option>
              {options.pallets.map((item) => <option key={item.pallet_id} value={item.pallet_id}>{item.pallet_code}</option>)}
            </select>
          </Field>}
          {kind === 'space' && <Field label={t('rentals.unit')}>
            <select className="form-input" value={unit} onChange={(event) => setUnit(event.target.value)}>
              <option value="FIXED_DAY">{t('rentals.unit.FIXED_DAY')}</option>
              {pricing !== 'monthly' && <option value="M2_DAY">{t('rentals.unit.M2_DAY')}</option>}{/* i18n-ignore */}
            </select>
          </Field>}
          {kind === 'space' && unit === 'M2_DAY' && <Field label={t('rentals.area')}>
            <input className="form-input" name="area" type="number" min="0.01" step="0.01" required />
          </Field>}
          <Field label={t('rentals.pricing')}>
            <select className="form-input" value={pricing} onChange={(event) => {
              setPricing(event.target.value);
              if (event.target.value === 'monthly') setUnit('FIXED_DAY'); // i18n-ignore
            }}>
              <option value="daily">{t('rentals.pricing.daily')}</option>
              <option value="monthly">{t('rentals.pricing.monthly')}</option>
              <option value="tiered">{t('rentals.pricing.tiered')}</option>
            </select>
          </Field>
          <Field label={t(pricing === 'monthly' ? 'rentals.monthlyPrice' : 'rentals.price')}>
            <input className="form-input" name="price" type="number" min="1" step="1" max="999999999999" required />
          </Field>
          <Field label={t('rentals.depositDue')}>
            <input className="form-input" name="deposit" type="number" min="0" step="1" max="999999999999" />
          </Field>
        </div>
        {pricing === 'tiered' && <section className="section">
          {Array.from({ length: tierCount }, (_, index) => (
            <div className="form-row" key={index}>
              <Field label={t('rentals.tierDay')}>
                <input className="form-input" name={`day-${index}`} type="number" min="2" max="3660" required />
              </Field>
              <Field label={t('rentals.price')}>
                <input className="form-input" name={`rate-${index}`} type="number" min="1" max="999999999999" required />
              </Field>
            </div>
          ))}
          <button type="button" className="btn btn-sm" disabled={tierCount >= 20} onClick={() => setTierCount(tierCount + 1)}>
            {t('rentals.addTier')}
          </button>{' '}
          <button type="button" className="btn btn-sm" disabled={tierCount < 2} onClick={() => setTierCount(tierCount - 1)}>
            {t('rentals.removeTier')}
          </button>
        </section>}
        <div className="form-row">
          <Field label={t('rentals.starts')}>
            <input className="form-input" name="start" type="date" required defaultValue={dateInVietnam()} />
          </Field>
          <Field label={t('rentals.ends')}>
            <input className="form-input" name="end" type="date" />
          </Field>
        </div>
        {kind === 'space' && <label><input type="checkbox" name="storage" /> {t('rentals.includesStorage')}</label>}
        <p>{t(kind === 'space' ? 'rentals.spaceHelp' : 'rentals.palletHelp')}</p>
      </fieldset>
    </form>
  );
}

function RentalTransactions({ row, busy, save, money }) {
  const { t, locale } = useLocale();
  const [history, setHistory] = useState(null);
  const [failed, setFailed] = useState(false);
  const attempt = useRef(null);
  useEffect(() => {
    const controller = new AbortController();
    api.get(`${BASE}/${row.rental_id}/transactions`, { signal: controller.signal }).then(async (response) => {
      if (!response?.ok) throw new Error();
      const data = await response.json();
      if (!controller.signal.aborted) setHistory(data.transactions);
    }).catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [row.rental_id]);
  return (
    <form id="rental-form" onSubmit={(event) => {
      event.preventDefault();
      const fields = new FormData(event.currentTarget);
      const body = { kind: fields.get('kind'), amount_vnd: Number(fields.get('amount')), note: fields.get('note').trim() }; // i18n-ignore
      const key = JSON.stringify(body);
      const requestId = attempt.current?.key === key ? attempt.current.requestId : newRequestId();
      attempt.current = { key, requestId };
      save({ ...body, request_id: requestId });
    }}>
      <p>{t('rentals.depositDue')} {money.format(row.deposit_due_vnd || 0)} · {t('rentals.depositBalance')} {money.format(row.deposit_balance_vnd || 0)}</p>
      <fieldset disabled={busy}>
        <Field label={t('rentals.operation')}>
          <select className="form-input" name="kind">
            <option value="collect">{t('rentals.operation.collect')}</option>
            <option value="refund">{t('rentals.operation.refund')}</option>
            <option value="damage">{t('rentals.operation.damage')}</option>
          </select>
        </Field>
        <Field label={t('rentals.amount')}>
          <input className="form-input" name="amount" type="number" min="1" max="999999999999" required />
        </Field>
        <Field label={t('rentals.transactionNote')}>
          <input className="form-input" name="note" maxLength={500} required />
        </Field>
      </fieldset>
      {failed && <p role="alert">{t('rentals.loadError')}</p>}
      {history?.length > 0 && <ul>{history.map((entry, index) => (
        <li key={index}>
          {t(`rentals.operation.${entry.kind}`)} · {money.format(entry.amount_vnd)} · {entry.note} · {entry.created_by}
          {' · '}{new Date(entry.created_at).toLocaleDateString(locale)}
        </li>
      ))}</ul>}
    </form>
  );
}

export default function Rentals() {
  const { t, locale } = useLocale();
  const [warehouseId, setWarehouseId] = useState('');
  const [data, setData] = useState(null);
  const [reload, setReload] = useState(0);
  const [dialog, setDialog] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState(null);
  const query = warehouseId ? '?' + new URLSearchParams({ warehouse_id: warehouseId }) : '';
  const options = data?.options;
  const money = new Intl.NumberFormat(locale === 'vi' ? 'vi-VN' : 'en-US', { style: 'currency', currency: 'VND' });

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const responses = await Promise.all([api.get(BASE + '/options' + query), api.get(BASE + query)]);
        if (!active) return;
        if (responses.some((response) => !response?.ok)) {
          setError(responses.some((response) => response?.status === 403) ? 'forbidden' : 'loadError'); // i18n-ignore
          return;
        }
        const [resultOptions, { rentals }] = await Promise.all(responses.map((response) => response.json()));
        if (active) setData((previous) => ({
          query, rentals,
          options: query && previous
            ? { ...resultOptions, warehouses: previous.options.warehouses } : resultOptions,
        }));
      } catch {
        if (active) setError('loadError'); // i18n-ignore
      }
    }
    load();
    return () => { active = false; };
  }, [query, reload]);

  function changeWarehouse(event) {
    setWarehouseId(event.target.value);
    setError('');
    setNotice(null);
  }

  async function mutate(path, body) {
    setBusy(true);
    setError('');
    try {
      const response = await api.post(BASE + path, body);
      if (!response?.ok) {
        const failure = await response?.json().catch(() => null);
        const code = typeof failure?.error === 'string' ? 'error.' + failure.error : '';
        const fallback = response?.status === 403 ? 'forbidden' : response?.status === 409 ? 'conflict' : 'saveError'; // i18n-ignore
        setError(code && t('rentals.' + code) !== 'rentals.' + code ? code : fallback);
        return;
      }
      const result = await response.json();
      setNotice(path.endsWith('/bill')
        ? { message: 'billed', count: result.created_days, amount: money.format(result.amount_vnd) } // i18n-ignore
        : { message: path.endsWith('/return')
          ? (result.rental?.status === 'CANCELLED' ? 'cancelled' : 'returned')
          : path.endsWith('/transactions') ? 'transactionSaved' : 'created' });
      setDialog(null);
      setReload((revision) => revision + 1);
    } catch {
      setError('saveError'); // i18n-ignore
    } finally {
      setBusy(false);
    }
  }

  function openDialog(action, row) {
    setError('');
    setNotice(null);
    setDialog({ action, row });
  }

  const columns = [
    { key: 'resource', labelKey: 'rentals.asset', render: (row) => (
      <><strong>{row.pallet_code || row.zone_code || t('rentals.wholeWarehouse')}</strong><br />{row.warehouse_code}</>
    ) },
    { key: 'customer', labelKey: 'rentals.contract', render: (row) => (
      <>{row.contract_number}<br />{row.customer_name}</>
    ) },
    { key: 'dates', labelKey: 'rentals.period', render: (row) =>
      [row.starts_on, row.returned_on || row.ends_on || t('rentals.openEnded')].join(' – ') },
    { key: 'rate', labelKey: 'rentals.price', render: (row) => (
      <>{money.format(row.unit_price_vnd)} · {t(row.pricing_mode === 'monthly' ? 'rentals.pricing.monthly' : 'rentals.unit.' + row.unit)}
        {row.price_tiers?.map((tier) => <div key={tier.from_day}>
          {t('rentals.tierFrom', { day: tier.from_day })} · {money.format(tier.unit_price_vnd)}
        </div>)}
        {row.area_m2 != null && <><br />{row.area_m2} m²</>}
        {row.includes_storage && <><br />{t('rentals.storageIncluded')}</>}
      </>
    ) },
    { key: 'status', labelKey: 'rentals.status', render: (row) => t('rentals.status.' + row.status.toLowerCase()) },
    { key: 'actions', labelKey: 'rentals.actions', render: (row) => {
      const status = row.status.toLowerCase();
      return <div className="page-header-actions">
        {status === 'scheduled' &&
          <button type="button" className="btn btn-sm" onClick={() => openDialog('cancelBooking', row)}>{t('rentals.cancelBooking')}</button>}
        {status === 'active' &&
          <button type="button" className="btn btn-sm" onClick={() => openDialog('return', row)}>{t('rentals.return')}</button>}
        {!['scheduled', 'upcoming', 'cancelled', 'reserved'].includes(status) &&
          <button type="button" className="btn btn-sm" onClick={() => openDialog('bill', row)}>{t('rentals.bill')}</button>}
        <button type="button" className="btn btn-sm" onClick={() => openDialog('transactions', row)}>{t('rentals.transactions')}</button>
      </div>;
    } },
  ];
  const alert = error && <p className="alert alert-error" role="alert">{t('rentals.' + error)}</p>; // i18n-ignore
  const current = data?.query === query;
  const { action, row } = dialog ?? {};

  return (
    <div>
      <PageHeader title={t('nav.rentals')}>
        <Link className="btn" to="/invoices">{t('nav.invoices')}</Link>
        <button type="button" className="btn btn-primary" onClick={() => openDialog('add')}
          disabled={!current || !warehouseId}>{t('rentals.add')}</button>
      </PageHeader>
      <div style={{ paddingBottom: 16 }}>
        <Field label={t('rentals.warehouse')}>
          <select className="form-input" value={warehouseId} onChange={changeWarehouse}>
            <option value="">{t('rentals.allWarehouses')}</option>
            {options?.warehouses.map((item) => <option key={item.warehouse_id} value={item.warehouse_id}>
              {item.warehouse_code} · {item.warehouse_name}
            </option>)}
          </select>
        </Field>
      </div>
      {!warehouseId && <p>{t('rentals.chooseWarehouse')}</p>}
      {!dialog && alert}
      {notice && <p role="status">{t('rentals.' + notice.message, notice)}</p>}{/* i18n-ignore */}
      {!current && !error && <p role="status">{t('common.loading')}</p>}
      {current && <DataTable columns={columns} data={data.rentals} rowKey="rental_id" emptyMessage={t('rentals.empty')} />}
      {dialog && (
        <Modal title={t('rentals.' + action)} onClose={() => { if (!busy) { setDialog(null); setError(''); } }} /* i18n-ignore */
          footer={<>
            <button type="button" className="btn" disabled={busy} onClick={() => { setDialog(null); setError(''); }}>{t('common.cancel')}</button>
            <button form="rental-form" type="submit" className="btn btn-primary" disabled={busy}>
              {t(action === 'add' ? 'common.save' : 'rentals.' + action)}{/* i18n-ignore */}
            </button>
          </>}>
          {alert}
          {action === 'add' ? <RentalForm options={options} warehouseId={warehouseId} busy={busy}
            save={(body) => mutate('', body)} /> : action === 'transactions'
            ? <RentalTransactions row={row} busy={busy} money={money}
              save={(body) => mutate('/' + row.rental_id + '/transactions', body)} /> : (
            <form id="rental-form" onSubmit={(event) => {
              event.preventDefault();
              if (action === 'cancelBooking') {
                mutate('/' + row.rental_id + '/return', { returned_on: row.starts_on });
                return;
              }
              const value = new FormData(event.currentTarget).get('date');
              mutate('/' + row.rental_id + '/' + action, { [action === 'bill' ? 'through' : 'returned_on']: value }); // i18n-ignore
            }}>
              <p>{row.warehouse_code} · {row.pallet_code || row.zone_code || t('rentals.wholeWarehouse')} · {row.contract_number}</p>
              {action !== 'cancelBooking' && <Field label={t(action === 'bill' ? 'rentals.through' : 'rentals.returnedOn')}>
                <input className="form-input" type="date" name="date" min={row.starts_on}
                  max={dateInVietnam(action === 'bill' ? -1 : 0)}
                  defaultValue={dateInVietnam(action === 'bill' ? -1 : 0)} required />
              </Field>}
              <p>{t('rentals.' + action + 'Help')}</p>{/* i18n-ignore */}
            </form>
          )}
        </Modal>
      )}
    </div>
  );
}
