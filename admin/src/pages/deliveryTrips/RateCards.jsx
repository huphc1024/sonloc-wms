import { useState } from 'react';
import Modal from '../../components/Modal.jsx';
import DataTable from '../../components/DataTable.jsx';
import { useLocale } from '../../i18n/locale.jsx';
import { integer, tripUrl, useTripRead, useTripWrite } from './requests.js';

const identity = { rate_card_code: 80, customer_code: 50, carrier_name: 200, route_code: 80 };
const rates = ['package_receivable_vnd', 'package_payable_vnd', 'redelivery_receivable_vnd', 'redelivery_payable_vnd'];
const days = ['effective_from', 'effective_to'];
const label = (field) => field === 'carrier_name' ? 'deliveryTrips.carrier' : `deliveryTrips.rate.${field}`;

export default function RateCards({ onClose, requestIds, canPublish }) {
  const { t, locale } = useLocale();
  const [warehouseId, setWarehouseId] = useState('');
  const [revision, setRevision] = useState(0);
  const [form, setForm] = useState(null);
  const warehouses = useTripRead(tripUrl('/warehouses'));
  const result = useTripRead(warehouseId ? tripUrl('/rate-cards', { warehouse_id: warehouseId }) : null, revision);
  const { busy, error, setError, write } = useTripWrite(requestIds);
  const refresh = () => setRevision((value) => value + 1);
  const columns = [...Object.keys(identity), ...days, ...rates].map((field) => ({
    key: field, labelKey: label(field),
    render: (row) => typeof row[field] === 'number' ? row[field].toLocaleString(locale) : row[field] || '—',
  }));

  function publish(event) {
    event.preventDefault();
    const amounts = rates.map((field, index) => form[field] || (index > 1 ? '0' : ''));
    if (amounts.some((amount) => !integer(amount)) || Object.keys(identity).some((field) => !form[field]?.trim())
        || !form.effective_from || (form.effective_to && form.effective_to < form.effective_from)) {
      setError('deliveryTrips.rateInvalid');
      return;
    }
    const payload = {
      ...Object.fromEntries(Object.keys(identity).map((field) => [field, form[field].trim()])),
      ...Object.fromEntries(rates.map((field, index) => [field, Number(amounts[index])])),
      effective_from: form.effective_from, effective_to: form.effective_to || null, warehouse_id: Number(warehouseId),
    };
    write('/rate-cards', payload, {
      requestId: false, onConflict: refresh,
      onSuccess: () => { setForm(null); refresh(); },
    });
  }

  return (
    <Modal title={t('deliveryTrips.rateCards')} size="wide" onClose={() => { if (!busy) onClose(); }}
      footer={<button type="button" className="btn" disabled={busy} onClick={onClose}>{t('common.close')}</button>}>
      <label className="form-group">{t('deliveryTrips.source')}
        <select className="form-select" value={warehouseId} disabled={busy} onChange={(event) => {
          setWarehouseId(event.target.value);
          setForm(null);
          setError('');
        }}>
          <option value="">{t('common.selectWarehouse')}</option>
          {(warehouses?.data?.warehouses || []).map((row) => (
            <option key={row.warehouse_id} value={row.warehouse_id}>{row.warehouse_code} · {row.warehouse_name}</option>
          ))}
        </select>
      </label>
      {(!warehouses || (warehouseId && !result)) && <p role="status">{t('common.loading')}</p>}
      {(warehouses?.error || result?.error) && <p role="alert">{t('deliveryTrips.loadFailed')}</p>}
      {error && <p role="alert">{t(error)}</p>}
      {canPublish && warehouseId && !form && (
        <button className="btn btn-primary" type="button" onClick={() => { setError(''); setForm({}); }}>
          {t('deliveryTrips.newRate')}
        </button>
      )}
      {form && <form onSubmit={publish} noValidate>
        <fieldset disabled={busy} style={{ border: 0 }}>
          <div className="form-row">
            {[...Object.keys(identity), ...days, ...rates].map((field) => (
              <label key={field} className="form-group">{t(label(field))}
                <input className="form-input" value={form[field] ?? ''} maxLength={identity[field]}
                  type={days.includes(field) ? 'date' : rates.includes(field) ? 'number' : 'text'}
                  {...(rates.includes(field) ? { min: 0, step: 1 } : {})}
                  onChange={(event) => setForm({ ...form, [field]: event.target.value })} />
              </label>
            ))}
          </div>
          <button className="btn btn-primary" type="submit">{t('deliveryTrips.publishRate')}</button>{' '}
          <button className="btn" type="button" onClick={() => setForm(null)}>{t('common.cancel')}</button>
        </fieldset>
      </form>}
      {result?.data && <DataTable data={result.data.rate_cards} columns={columns} rowKey="rate_card_id"
        emptyMessageKey="deliveryTrips.noRates" />}
    </Modal>
  );
}
