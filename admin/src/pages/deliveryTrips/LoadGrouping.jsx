import { useRef, useState } from 'react';
import { api } from '../../api.js';
import { useLocale } from '../../i18n/locale.jsx';
import { integer, tripUrl } from './requests.js';

const ORDER_FIELDS = ['area', 'delivery_on', 'window_start', 'window_end', 'packages', 'weight_kg', 'volume_m3'];
const TRUCK_FIELDS = ['delivery_on', 'max_weight_kg', 'max_volume_m3'];
const TYPES = { delivery_on: 'date', window_start: 'time', window_end: 'time', packages: 'number',
  weight_kg: 'number', volume_m3: 'number', max_weight_kg: 'number', max_volume_m3: 'number' };

function Field({ field, values, change }) {
  const { t } = useLocale();
  const type = TYPES[field] || 'text';
  return (
    <label className="form-group">
      {t('loadGrouping.' + field)}
      <input className="form-input" type={type} value={values[field] ?? ''}
        {...(type === 'number' && { min: field === 'packages' ? 1 : 0.001, step: field === 'packages' ? 1 : 0.001 })}
        {...(field === 'area' && { maxLength: 120 })}
        onKeyDown={(event) => { if (event.key === 'Enter') event.preventDefault(); }}
        onChange={(event) => change(field, event.target.value)} />
    </label>
  );
}

const positive = (value) => Number.isFinite(Number(value)) && Number(value) > 0;

export default function LoadGrouping({ orders, warehouseId, selected, onApply, onPlanChange, onDisabled }) {
  const { t } = useLocale();
  const [truck, setTruck] = useState({});
  const [plan, setPlan] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const running = useRef(false);
  const form = plan?.fields;
  const capacity = { delivery_on: truck.delivery_on, max_weight_kg: Number(truck.max_weight_kg),
    max_volume_m3: Number(truck.max_volume_m3) };

  function startPlan(order) {
    setError('');
    setPlan({ order, fields: {
      delivery_on: truck.delivery_on || '', ...order.load_plan,
    } });
  }

  async function run(action, success) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    onDisabled(true);
    setError('');
    try {
      const response = await action();
      if (response?.status === 409) {
        onPlanChange();
        setResult(null);
        setPlan(null);
        setError('loadGrouping.conflict');
      } else if (response?.ok) {
        success(await response.json());
      } else {
        setError('loadGrouping.failed');
      }
    } catch {
      setError('loadGrouping.failed');
    } finally {
      setBusy(false);
      onDisabled(false);
      running.current = false;
    }
  }

  function savePlan() {
    if (!form.area?.trim() || !form.delivery_on || !form.window_start || !form.window_end
        || form.window_start >= form.window_end || !integer(form.packages, 1)
        || !positive(form.weight_kg) || !positive(form.volume_m3)) {
      setError('loadGrouping.invalidPlan');
      return;
    }
    run(() => api.put(tripUrl('/eligible-orders/' + plan.order.so_id + '/load-plan'), {
      warehouse_id: Number(warehouseId), version: form.version ?? 0, area: form.area.trim(),
      delivery_on: form.delivery_on, window_start: form.window_start, window_end: form.window_end,
      packages: Number(form.packages), weight_kg: Number(form.weight_kg), volume_m3: Number(form.volume_m3),
    }), () => { setPlan(null); setResult(null); onPlanChange(); });
  }

  function suggest() {
    if (!capacity.delivery_on || !positive(truck.max_weight_kg) || !positive(truck.max_volume_m3)) {
      setError('loadGrouping.invalidCapacity');
      return;
    }
    setResult(null);
    run(() => api.post(tripUrl('/consolidation-suggestion'), { warehouse_id: Number(warehouseId), ...capacity }),
      (data) => setResult({ suggestion: data.suggestion, capacity }));
  }

  return (
    <section className="card" aria-label={t('loadGrouping.title')} style={{ marginBlock: 16 }}>
      <h3 className="section-title">{t('loadGrouping.title')}</h3>
      {error && <p role="alert">{t(error)}</p>}
      {!plan && (
        <ul style={{ listStyle: 'none', padding: 0 }}>
          {orders.map((order) => (
            <li key={order.so_id} style={{ marginBlock: 4 }}>
              <button type="button" className="btn btn-sm" disabled={busy}
                onClick={() => startPlan(order)}>
                {t('loadGrouping.planOrder', { order: order.so_number })}
              </button>
              {order.load_plan && ` · ${order.load_plan.area} · ${order.load_plan.delivery_on}`}
            </li>
          ))}
        </ul>
      )}
      {plan && (
        <div>
          <h4>{plan.order.so_number}</h4>
          <div className="form-row">
            {ORDER_FIELDS.map((field) => <Field key={field} field={field} values={form}
              change={(name, value) => setPlan({ ...plan, fields: { ...form, [name]: value } })} />)}
          </div>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={savePlan}>{t('loadGrouping.save')}</button>
          {' '}<button type="button" className="btn" disabled={busy}
            onClick={() => { setPlan(null); setError(''); }}>{t('common.cancel')}</button>
        </div>
      )}
      {!plan && <>
        <div className="form-row">
          {TRUCK_FIELDS.map((field) => <Field key={field} field={field} values={truck}
            change={(name, value) => { setTruck({ ...truck, [name]: value }); setResult(null); }} />)}
        </div>
        <button type="button" className="btn" disabled={busy} onClick={suggest}>{t('loadGrouping.suggest')}</button>
        {result?.suggestion === null && <p role="status">{t('loadGrouping.noSuggestion')}</p>}
        {result?.suggestion && (
          <div style={{ marginTop: 12 }}>
            <p>{result.suggestion.area} · {result.suggestion.window_start}–{result.suggestion.window_end}</p>
            <p>{t('loadGrouping.totals', { kg: result.suggestion.total_weight_kg, m3: result.suggestion.total_volume_m3 })}</p>
            <ul>{result.suggestion.stops.map((stop) => <li key={stop.so_id}>{stop.so_number} · {stop.planned_packages}</li>)}</ul>
            <button type="button" className="btn btn-primary" disabled={busy}
              onClick={() => { onApply(result.suggestion.stops, result.capacity); setResult(null); }}>
              {t(selected ? 'loadGrouping.replace' : 'loadGrouping.apply')}
            </button>
          </div>
        )}
      </>}
    </section>
  );
}
