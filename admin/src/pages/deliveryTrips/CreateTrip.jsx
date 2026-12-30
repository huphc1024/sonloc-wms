import { lazy, Suspense, useId, useState } from 'react';
import Modal from '../../components/Modal.jsx';
import { moveRoutePoint } from '../../components/routePlannerOrder.js';
import { useLocale } from '../../i18n/locale.jsx';
import LoadGrouping from './LoadGrouping.jsx';
import { integer, tripUrl, useTripRead, useTripWrite } from './requests.js';
import './CreateTrip.css';

const RoutePlanner = lazy(() => import('../../components/RoutePlanner.jsx'));

export function FareFields({ declared, values, onChange }) {
  const { t } = useLocale();
  const fields = declared ? ['declared_receivable_vnd', 'declared_payable_vnd'] : ['final_receivable_vnd', 'final_payable_vnd'];
  return (
    <div className="form-row">
      {fields.map((field) => (
        <label className="form-group" key={field}>
          {t(`deliveryTrips.fare.${field}`)}
          <input className="form-input" type="number" min="0" step="1" value={values[field] ?? ''}
            onChange={(event) => onChange(field, event.target.value)} />
        </label>
      ))}
    </div>
  );
}

export default function CreateTrip({ canSettle, onClose, onCreated, refreshList, requestIds }) {
  const { t } = useLocale();
  const formId = useId();
  const [values, setValues] = useState({});
  const [searchDraft, setSearchDraft] = useState('');
  const [search, setSearch] = useState('');
  const [stops, setStops] = useState([]);
  const [revision, setRevision] = useState(0);
  const [grouping, setGrouping] = useState(false);
  const [groupingBusy, setGroupingBusy] = useState(false);
  const [consolidation, setConsolidation] = useState(null);
  const [showRoute, setShowRoute] = useState(false);
  const [depot, setDepot] = useState({});
  const { busy, error, setError, write } = useTripWrite(requestIds);
  const warehouses = useTripRead(tripUrl('/warehouses'));
  const orders = useTripRead(values.warehouse_id
    ? tripUrl('/eligible-orders', { warehouse_id: values.warehouse_id, q: search }) : null, revision);
  const warehouse = warehouses?.data?.warehouses.find((row) => String(row.warehouse_id) === values.warehouse_id);

  function change(field, value) {
    setValues((previous) => ({ ...previous, [field]: value }));
  }

  function submit(event) {
    event.preventDefault();
    if (groupingBusy) return;
    if (!values.warehouse_id || !values.carrier_name?.trim() || !stops.length
        || stops.some((stop) => !integer(stop.planned_packages, 1) || Number(stop.planned_packages) > 2147483647)) {
      setError('deliveryTrips.createInvalid');
      return;
    }
    const payload = {
      warehouse_id: Number(values.warehouse_id),
      carrier_name: values.carrier_name.trim(),
      ...(values.vehicle_plate?.trim() && { vehicle_plate: values.vehicle_plate.trim() }),
      stops: stops.map(({ so_id, planned_packages }) => ({ so_id, planned_packages: Number(planned_packages) })),
      ...(consolidation && { consolidation }),
    };
    if (canSettle && (values.declared_receivable_vnd || values.declared_payable_vnd)) {
      if (!integer(values.declared_receivable_vnd ?? '') || !integer(values.declared_payable_vnd ?? '')) {
        setError('deliveryTrips.faresInvalid');
        return;
      }
      payload.declared_receivable_vnd = Number(values.declared_receivable_vnd);
      payload.declared_payable_vnd = Number(values.declared_payable_vnd);
    }
    write('', payload, {
      onSuccess: onCreated,
      onConflict: () => {
        setStops([]);
        setConsolidation(null);
        setShowRoute(false);
        setRevision((value) => value + 1);
        refreshList();
      },
    });
  }

  return (
    <Modal title={t('deliveryTrips.create')} size="wide" onClose={() => { if (!busy && !groupingBusy) onClose(); }}
      footer={<div className="trip-create-actions">
        <button type="button" className="btn" disabled={busy || groupingBusy} onClick={onClose}>{t('common.close')}</button>
        <button type="submit" form={formId} className="btn btn-primary" disabled={busy || groupingBusy}>
          {t(busy ? 'common.saving' : 'deliveryTrips.create')}
        </button>
      </div>}>
      {error && <p role="alert" className="form-error">{t(error)}</p>}
      <form id={formId} className="trip-create" onSubmit={submit} noValidate>
        <fieldset disabled={busy || groupingBusy}>
          <div className="trip-create-fields trip-create-fields--vehicle">
            <label className="form-group">{t('deliveryTrips.source')}
              <select className="form-select" value={values.warehouse_id || ''} onChange={(event) => {
                change('warehouse_id', event.target.value);
                setStops([]);
                setConsolidation(null);
                setShowRoute(false);
                setDepot({});
                setSearchDraft('');
                setSearch('');
              }}>
                <option value="">{t('common.selectWarehouse')}</option>
                {(warehouses?.data?.warehouses || []).map((warehouse) => (
                  <option key={warehouse.warehouse_id} value={warehouse.warehouse_id}>
                    {warehouse.warehouse_code} {warehouse.warehouse_name}
                  </option>
                ))}
              </select>
            </label>
            <label className="form-group">{t('deliveryTrips.carrier')}
              <input className="form-input" maxLength={200} value={values.carrier_name ?? ''} onChange={(event) => change('carrier_name', event.target.value)} />
            </label>
            <label className="form-group">{t('deliveryTrips.plate')}
              <input className="form-input" maxLength={32} value={values.vehicle_plate ?? ''} onChange={(event) => change('vehicle_plate', event.target.value)} />
            </label>
          </div>
          {!warehouses && <p role="status">{t('common.loading')}</p>}
          {warehouses?.error && <p role="alert">{t('deliveryTrips.loadFailed')}</p>}
          {warehouses?.data?.warehouses.length === 0 && <p>{t('deliveryTrips.noWarehouses')}</p>}
          {values.warehouse_id && (
            <section className="trip-create-section">
              <div className="trip-create-section-heading">
                <h3>{t('deliveryTrips.eligible')}</h3>
                <button type="button" className="btn trip-create-mode" aria-expanded={grouping} onClick={() => setGrouping(!grouping)}>
                  {t('loadGrouping.title')}
                </button>
              </div>
              <div className="trip-create-search">
                <input className="form-input" type="search" aria-label={t('deliveryTrips.findOrders')}
                  placeholder={t('deliveryTrips.findOrders')} value={searchDraft} onChange={(event) => setSearchDraft(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') {
                      event.preventDefault();
                      setSearch(searchDraft.trim());
                    }
                  }} />
                <button className="btn" type="button" onClick={() => setSearch(searchDraft.trim())}>{t('deliveryTrips.search')}</button>
              </div>
              {!orders && <p role="status">{t('common.loading')}</p>}
              {orders?.error && <p role="alert">{t('deliveryTrips.loadFailed')}</p>}
              {orders?.data?.orders.length === 0 && <p>{t('deliveryTrips.noOrders')}</p>}
              {!grouping && orders?.data?.orders.length > 0 && <ul className="trip-create-list trip-create-orders">
                {(orders?.data?.orders || []).map((order) => (
                  <li key={order.so_id}>
                    <div className="trip-create-order">
                      <strong>{order.so_number}</strong>
                      <span>{order.customer_name}{order.delivery_address ? ` · ${order.delivery_address}` : ''}</span>
                    </div>
                    <button type="button" className="btn btn-sm"
                      disabled={stops.some((stop) => stop.so_id === order.so_id)}
                      aria-label={t('deliveryTrips.addOrder', { order: order.so_number })}
                      onClick={() => {
                        setConsolidation(null);
                        setStops((previous) => [...previous, { ...order, planned_packages: '' }]);
                      }}>
                      {t('loadGrouping.addOrder')}
                    </button>
                  </li>
                ))}
              </ul>}
              {grouping && (
                <LoadGrouping key={values.warehouse_id} orders={orders?.data?.orders || []}
                  warehouseId={values.warehouse_id} selected={stops.length > 0}
                  onDisabled={setGroupingBusy} onPlanChange={() => setRevision((value) => value + 1)}
                  onApply={(grouped, capacity) => {
                    setStops(grouped.map((stop) => ({
                      ...orders?.data?.orders.find((order) => order.so_id === stop.so_id), ...stop,
                    })));
                    setConsolidation({ ...capacity, versions: Object.fromEntries(grouped.map((order) => [order.so_id, order.version])) });
                    setGrouping(false);
                  }} />
              )}
            </section>
          )}
          {stops.length > 0 && (
            <section className="trip-create-section trip-create-selected">
              <div className="trip-create-section-heading">
                <h3>{t('deliveryTrips.selectedOrders')}</h3>
                <button type="button" className="btn" aria-expanded={showRoute} onClick={() => setShowRoute(!showRoute)}>
                  {t('routePlanner.delivery')}
                </button>
              </div>
              {consolidation && <p className="trip-create-notice" role="status">{t('loadGrouping.applied')}</p>}
              {showRoute && <Suspense fallback={<p role="status">{t('common.loading')}</p>}>
                <RoutePlanner fixedStart endpoint={tripUrl(`/warehouses/${values.warehouse_id}/route-preview`)}
                  points={[{ id: 'depot', name: warehouse?.warehouse_name || t('deliveryTrips.source'), ...depot },
                    ...stops.map((stop) => ({ id: stop.so_id, name: stop.so_number, address: stop.delivery_address,
                      latitude: stop.latitude, longitude: stop.longitude }))]}
                  onMove={(index, delta) => setStops((previous) => moveRoutePoint(previous, index - 1, delta))}
                  onOptimize={(ids) => setStops((previous) => ids.slice(1).map((id) => previous.find((stop) => stop.so_id === id)))}
                  onPlace={(id, latitude, longitude) => {
                    if (id === 'depot') setDepot({ latitude, longitude });
                    else setStops((previous) => previous.map((stop) => stop.so_id === id
                      ? { ...stop, latitude, longitude } : stop));
                  }} />
              </Suspense>}
              {stops.map((stop) => (
                <div className="trip-create-stop" key={stop.so_id}>
                  <label>{t('deliveryTrips.packagesFor', { order: stop.so_number })}
                    <input className="form-input" type="number" min="1" max="2147483647" step="1" value={stop.planned_packages}
                      onChange={(event) => {
                        setConsolidation(null);
                        const plannedPackages = event.target.value;
                        setStops((previous) => previous.map((entry) => entry.so_id === stop.so_id
                          ? { ...entry, planned_packages: plannedPackages } : entry));
                      }} />
                  </label>
                  <button type="button" className="btn btn-sm" aria-label={t('deliveryTrips.removeOrder', { order: stop.so_number })}
                    onClick={() => {
                      setConsolidation(null);
                      setStops((previous) => previous.filter((entry) => entry.so_id !== stop.so_id));
                    }}>
                    {t('deliveryTrips.remove')}
                  </button>
                </div>
              ))}
            </section>
          )}
          {canSettle && <FareFields declared values={values} onChange={change} />}
        </fieldset>
      </form>
    </Modal>
  );
}
