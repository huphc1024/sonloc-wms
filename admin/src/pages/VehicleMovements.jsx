import { useEffect, useState } from 'react';
import { api } from '../api.js';
import PageHeader from '../components/PageHeader.jsx';
import DataTable from '../components/DataTable.jsx';
import Modal from '../components/Modal.jsx';
import { useWarehouse } from '../warehouse.jsx';
import { useLocale } from '../i18n/locale.jsx';
import './vehicle-movements.css';

const EMPTY = {
  movement_type: 'INBOUND',
  vehicle_plate: '',
  driver_name: '',
  reference_type: 'PO',
  reference_id: '',
  related_pallet_id: '',
  notes: '',
};

function formatTimestamp(value) {
  return value ? value.replace('T', ' ').slice(0, 19) : '—';
}

function formatReference(row) {
  return row.reference_type ? `${row.reference_type} ${row.reference_number || `#${row.reference_id}`}` : '—';
}

function VehicleStatus({ status }) {
  const { t } = useLocale();
  return (
    <span className={`vehicle-status vehicle-status--${String(status).toLowerCase()}`}>
      {status ? t(`status.${status}`, status) : '—'}
    </span>
  );
}

function canComplete(row) {
  return row?.status === 'CHECKED_IN' || row?.status === 'IN_PROGRESS';
}

export default function VehicleMovements() {
  const { t } = useLocale();
  const { warehouseId } = useWarehouse();
  const [list, setList] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [revision, setRevision] = useState(0);
  const [form, setForm] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [completingId, setCompletingId] = useState(null);
  const [completion, setCompletion] = useState(null);
  const [statusFilter, setStatusFilter] = useState('');

  const queryKey = warehouseId ? `${warehouseId}:${statusFilter}` : '';
  const currentList = list?.key === queryKey ? list : null;
  const movements = currentList?.rows ?? [];
  const selected = movements.find((row) => row.movement_id === selectedId) ?? movements[0];

  useEffect(() => {
    if (!queryKey) return undefined;
    const controller = new AbortController();
    const qs = new URLSearchParams({
      warehouse_id: String(warehouseId),
      per_page: '200',
    });
    if (statusFilter) qs.set('status', statusFilter);
    async function load() {
      try {
        const res = await api.get(`/admin/vehicle-movements?${qs}`, { signal: controller.signal });
        if (!res?.ok) throw new Error('Could not load gate sessions'); // i18n-ignore
        const { movements: rows } = await res.json();
        if (!controller.signal.aborted) setList({ key: queryKey, rows: rows || [] });
      } catch {
        if (!controller.signal.aborted) setList({ key: queryKey, failed: true });
      }
    }
    load();
    return () => controller.abort();
  }, [queryKey, revision, warehouseId, statusFilter]);

  function refresh() {
    setRevision((value) => value + 1);
  }

  async function createMovement() {
    if (!warehouseId) {
      setError(t('vehicleMovements.pickWarehouseFirst'));
      return;
    }
    if (!form?.movement_type || !form?.vehicle_plate) {
      setError(t('vehicleMovements.typeAndPlateRequired'));
      return;
    }
    setBusy(true);
    setError('');
    const res = await api.post('/admin/vehicle-movements', {
      warehouse_id: warehouseId,
      movement_type: form.movement_type,
      vehicle_plate: form.vehicle_plate,
      driver_name: form.driver_name || null,
      reference_type: form.reference_id ? form.reference_type : null,
      reference_id: form.reference_id ? Number(form.reference_id) : null,
      related_pallet_id: form.related_pallet_id ? Number(form.related_pallet_id) : null,
      notes: form.notes || null,
    });
    setBusy(false);
    if (!res?.ok) {
      const data = await res?.json().catch(() => ({}));
      setError(data?.error || 'Không ghi nhận được xe');
      return;
    }
    setForm(null);
    refresh();
  }

  async function completeMovement(row) {
    if (busy || completingId !== null || !canComplete(row)) return;
    setCompletingId(row.movement_id);
    setCompletion(null);
    setError('');
    try {
      const res = await api.post(`/admin/vehicle-movements/${row.movement_id}/complete`, {});
      if (!res?.ok) {
        const data = await res?.json().catch(() => ({}));
        setError(data?.error || t('vehicleMovements.completeFailed'));
        return;
      }
      setList((current) => {
        if (!current?.rows || !current.key.startsWith(`${warehouseId}:`)) return current;
        const filter = current.key.slice(String(warehouseId).length + 1);
        const rows = filter && filter !== 'COMPLETED'
          ? current.rows.filter((entry) => entry.movement_id !== row.movement_id)
          : current.rows.map((entry) => entry.movement_id === row.movement_id
            ? { ...entry, status: 'COMPLETED' }
            : entry);
        return { ...current, rows };
      });
      setCompletion({ warehouseId, plate: row.vehicle_plate });
      refresh();
    } catch {
      setError(t('vehicleMovements.completeFailed'));
    } finally {
      setCompletingId(null);
    }
  }

  const columns = [
    { key: 'recorded_at', labelKey: 'vehicleMovements.time', render: (row) => formatTimestamp(row.recorded_at) },
    { key: 'movement_type', labelKey: 'common.type' },
    {
      key: 'vehicle_plate',
      labelKey: 'vehicleMovements.plate',
      render: (row) => (
        <button
          type="button"
          className="vehicle-session-link mono"
          aria-label={t('vehicleMovements.viewSession', { plate: row.vehicle_plate })}
          aria-current={selected?.movement_id === row.movement_id ? 'true' : undefined}
          onClick={() => setSelectedId(row.movement_id)}
        >
          {row.vehicle_plate}
        </button>
      ),
    },
    { key: 'driver_name', labelKey: 'vehicleMovements.driver', render: (row) => row.driver_name || '—' },
    {
      key: 'reference_number',
      label: 'PO / SO',
      render: formatReference,
    },
    { key: 'pallet_code', labelKey: 'warehouseSimulation.palletCode', render: (row) => row.pallet_code || '—' },
    {
      key: 'status',
      labelKey: 'common.status',
      render: (row) => <VehicleStatus status={row.status} />,
    },
    {
      key: 'actions',
      label: '',
      render: (row) => (
        canComplete(row)
          ? (
            <button
              type="button"
              className="btn btn-sm"
              disabled={busy || completingId !== null}
              onClick={() => completeMovement(row)}
            >
              {completingId === row.movement_id ? t('common.saving') : t('vehicleMovements.complete')}
            </button>
          )
          : null
      ),
    },
  ];

  return (
    <div className="vehicle-movements-page">
      <PageHeader title={t('nav.vehicleMovements')}>
        <select
          className="form-input"
          style={{ width: 'auto' }}
          aria-label={t('common.status')}
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
        >
          <option value="">{t('dashboard.allStatuses')}</option>
          {['CHECKED_IN', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED'].map((st) => (
            <option key={st} value={st}>{t(`status.${st}`)}</option>
          ))}
        </select>
        <button
          type="button"
          className="btn btn-primary"
          disabled={completingId !== null}
          onClick={() => {
            setError('');
            setCompletion(null);
            setForm({
              ...EMPTY,
              reference_type: 'PO',
            });
          }}
        >
          {t('vehicleMovements.checkIn')}
        </button>
      </PageHeader>

      {!warehouseId && (
        <div className="alert alert-info">{t('vehicleMovements.pickWarehouse')}</div>
      )}
      {error && <div className="alert alert-error" role="alert" style={{ marginBottom: 12 }}>{error}</div>}
      <div role="status">
        {completion && completion.warehouseId === warehouseId && (
          <p className="vehicle-completion-message">
            {t('vehicleMovements.completeSuccess', { plate: completion.plate })}
          </p>
        )}
      </div>

      {warehouseId && (
        <div className={selected ? 'vehicle-workspace vehicle-workspace--with-details' : 'vehicle-workspace'}>
          <div className="vehicle-session-list" aria-busy={!currentList}>
            {!currentList && <p role="status">{t('common.loading')}</p>}
            {currentList?.failed && (
              <div className="alert alert-error" role="alert">
                {t('vehicleMovements.loadFailed')}{' '}
                <button type="button" className="btn btn-sm" onClick={refresh}>{t('common.retry')}</button>
              </div>
            )}
            {currentList && !currentList.failed && <DataTable columns={columns} data={movements} rowKey="movement_id" />}
          </div>
          {selected && (
            <aside className="vehicle-session card" aria-labelledby="vehicle-session-title">
              <header>
                <h2 id="vehicle-session-title">{t('vehicleMovements.sessionDetails')}</h2>
                <strong className="mono">{selected.vehicle_plate}</strong>
              </header>
              <dl>
                <dt>{t('common.status')}</dt>
                <dd><VehicleStatus status={selected.status} /></dd>
                <dt>{t('vehicleMovements.driver')}</dt><dd>{selected.driver_name || '—'}</dd>
                <dt>PO / SO</dt><dd>{formatReference(selected)}</dd>
                <dt>{t('vehicleMovements.time')}</dt><dd>{formatTimestamp(selected.recorded_at)}</dd>
                <dt>{t('vehicleMovements.completedAt')}</dt><dd>{formatTimestamp(selected.completed_at)}</dd>
                <dt>{t('warehouseSimulation.palletCode')}</dt><dd>{selected.pallet_code || '—'}</dd>
                <dt>{t('common.notes')}</dt><dd>{selected.notes || '—'}</dd>
              </dl>
              {canComplete(selected) && (
                <footer className="vehicle-session-actions">
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={busy || completingId !== null}
                    onClick={() => completeMovement(selected)}
                  >
                    {completingId === selected.movement_id
                      ? t('common.saving')
                      : t('vehicleMovements.completeSession')}
                  </button>
                </footer>
              )}
            </aside>
          )}
        </div>
      )}

      {form && (
        <Modal
          title={t('vehicleMovements.checkInTitle')}
          onClose={() => setForm(null)}
          footer={(
            <>
              <button type="button" className="btn" onClick={() => setForm(null)}>{t('common.cancel')}</button>
              <button type="button" className="btn btn-primary" disabled={busy} onClick={createMovement}>
                {t('vehicleMovements.saveSession')}
              </button>
            </>
          )}
        >
          {error && <div className="alert alert-error">{error}</div>}
          <div className="form-row">
            <div className="form-group">
              <label htmlFor="vm-type">{t('vehicleMovements.typeRequired')}</label>
              <select
                id="vm-type"
                className="form-input"
                value={form.movement_type}
                onChange={(e) => setForm({
                  ...form,
                  movement_type: e.target.value,
                  reference_type: e.target.value === 'INBOUND' ? 'PO' : 'SO',
                  reference_id: '',
                })}
              >
                <option value="INBOUND">{t('vehicleMovements.inbound')}</option>
                <option value="OUTBOUND">{t('vehicleMovements.outbound')}</option>
              </select>
            </div>
            <div className="form-group">
              <label htmlFor="vm-plate">{t('vehicleMovements.plateRequired')}</label>
              <input
                id="vm-plate"
                className="form-input"
                value={form.vehicle_plate}
                onChange={(e) => setForm({ ...form, vehicle_plate: e.target.value.toUpperCase() })}
              />
            </div>
          </div>
          <div className="form-row">
            <div className="form-group">
              <label htmlFor="vm-driver">{t('vehicleMovements.driver')}</label>
              <input
                id="vm-driver"
                className="form-input"
                value={form.driver_name}
                onChange={(e) => setForm({ ...form, driver_name: e.target.value })}
              />
            </div>
            <div className="form-group">
              <label htmlFor="vm-ref-id">
                {t(form.movement_type === 'INBOUND'
                  ? 'vehicleMovements.poId'
                  : 'vehicleMovements.soId')}
              </label>
              <input
                id="vm-ref-id"
                className="form-input"
                value={form.reference_id}
                onChange={(e) => setForm({ ...form, reference_id: e.target.value })}
                placeholder={t('vehicleMovements.idPlaceholder')}
              />
            </div>
          </div>
          <div className="form-group">
            <label htmlFor="vm-pallet">{t('vehicleMovements.palletId')}</label>
            <input
              id="vm-pallet"
              className="form-input"
              value={form.related_pallet_id}
              onChange={(e) => setForm({ ...form, related_pallet_id: e.target.value })}
            />
          </div>
          <div className="form-group">
            <label htmlFor="vm-notes">{t('common.notes')}</label>
            <textarea
              id="vm-notes"
              className="form-input"
              rows="3"
              value={form.notes}
              onChange={(e) => setForm({ ...form, notes: e.target.value })}
            />
          </div>
          <div className="alert alert-info">
            INBOUND gắn PO → mở phiên nhận hàng. OUTBOUND gắn SO → mở phiên xuất/ship.
            Khi PO nhận đủ hoặc SO ship, phiên tự hoàn tất và phát webhook đối tác.
          </div>
        </Modal>
      )}
    </div>
  );
}
