import { useRef, useState } from 'react';
import { useOutletContext } from 'react-router-dom';
import { api } from '../api.js';
import DataTable from '../components/DataTable.jsx';
import PageHeader from '../components/PageHeader.jsx';
import { useLocale } from '../i18n/locale.jsx';
import CreateTrip from './deliveryTrips/CreateTrip.jsx';
import RateCards from './deliveryTrips/RateCards.jsx';
import TripDetail, { TRIP_STATUSES, TripStatus } from './deliveryTrips/TripDetail.jsx';
import { tripUrl, useTripRead } from './deliveryTrips/requests.js';

function CsvExport() {
  const { t } = useLocale();
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function download(event) {
    event.preventDefault();
    if (from && to && from > to) {
      setError('deliveryTrips.csvInvalidDates');
      return;
    }
    setError('');
    setBusy(true);
    try {
      const response = await api.get(tripUrl('/settlements.csv', { date_from: from, date_to: to }));
      if (!response?.ok) throw new Error();
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = 'delivery-trip-settlements.csv';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch {
      setError('deliveryTrips.csvFailed');
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={download} className="card" style={{ marginBottom: 16 }}>
      <h2 className="card-title">{t('deliveryTrips.csvTitle')}</h2>
      <div className="filter-bar">
        <label>{t('deliveryTrips.csvFrom')}<input className="form-input" type="date" value={from} onChange={(event) => setFrom(event.target.value)} /></label>
        <label>{t('deliveryTrips.csvTo')}<input className="form-input" type="date" value={to} onChange={(event) => setTo(event.target.value)} /></label>
        <button className="btn" type="submit" disabled={busy}>{t('deliveryTrips.csvDownload')}</button>
      </div>
      {error && <p role="alert" className="form-error">{t(error)}</p>}
    </form>
  );
}

function TripList({ canSettle, canCreate }) {
  const { t } = useLocale();
  const [searchDraft, setSearchDraft] = useState('');
  const [filters, setFilters] = useState({ page: 1, q: '', status: '' });
  const [revision, setRevision] = useState(0);
  const [creating, setCreating] = useState(false);
  const [showRates, setShowRates] = useState(false);
  const [tripId, setTripId] = useState(null);
  const requestIds = useRef(new Map());
  const result = useTripRead(tripUrl('', filters), revision);
  const refreshList = () => setRevision((value) => value + 1);
  const columns = [
    { key: 'trip_number', labelKey: 'deliveryTrips.number', render: (trip) => (
      <button type="button" className="btn btn-sm mono" onClick={() => setTripId(trip.trip_id)}>{trip.trip_number}</button>
    ) },
    { key: 'warehouse_code', labelKey: 'deliveryTrips.source' },
    { key: 'carrier_name', labelKey: 'deliveryTrips.carrier' },
    { key: 'vehicle_plate', labelKey: 'deliveryTrips.plate' },
    { key: 'status', labelKey: 'common.status', render: (trip) => <TripStatus status={trip.status} /> },
    { key: 'delivered_packages', labelKey: 'deliveryTrips.progress', render: (trip) => (
      t('deliveryTrips.packageProgress', { done: trip.delivered_packages, total: trip.planned_packages })
    ) },
  ];
  const page = result?.data;
  return (
    <>
      <PageHeader title={t('nav.deliveryTrips')}>
        {canCreate && <button type="button" className="btn btn-primary" onClick={() => setCreating(true)}>{t('deliveryTrips.create')}</button>}
        {canSettle && <button type="button" className="btn" onClick={() => setShowRates(true)}>{t('deliveryTrips.rateCards')}</button>}
      </PageHeader>
      <form className="filter-bar" onSubmit={(event) => {
        event.preventDefault();
        setFilters((current) => ({ ...current, page: 1, q: searchDraft.trim() }));
      }}>
        <input type="search" className="form-input" aria-label={t('deliveryTrips.findTrips')}
          value={searchDraft} onChange={(event) => setSearchDraft(event.target.value)} />
        <button type="submit" className="btn">{t('deliveryTrips.search')}</button>
        <select className="form-select" aria-label={t('common.status')} value={filters.status}
          onChange={(event) => setFilters({ ...filters, page: 1, status: event.target.value })}>
          <option value="">{t('common.all')}</option>
          {Object.entries(TRIP_STATUSES).map(([key, [label]]) => <option key={key} value={key}>{t(label)}</option>)}
        </select>
      </form>
      {!result && <p role="status">{t('common.loading')}</p>}
      {result?.error && (
        <>
          <p role="alert">{t(result.error === 404 ? 'deliveryTrips.unavailable' : 'deliveryTrips.loadFailed')}</p>
          <button className="btn" type="button" onClick={refreshList}>{t('common.retry')}</button>
        </>
      )}
      {page && (
        <DataTable rowKey="trip_id" columns={columns} data={page.trips} emptyMessageKey="deliveryTrips.empty"
          pagination={{ page: page.page, pages: Math.max(1, Math.ceil(page.total / page.per_page)), per_page: page.per_page, total: page.total }}
          onPageChange={(next) => setFilters({ ...filters, page: next })} />
      )}
      {canSettle && <CsvExport />}
      {showRates && <RateCards onClose={() => setShowRates(false)} requestIds={requestIds} canPublish={canCreate} />}
      {creating && (
        <CreateTrip canSettle={canSettle} onClose={() => setCreating(false)} refreshList={refreshList} requestIds={requestIds}
          onCreated={(data) => {
            setCreating(false);
            refreshList();
            setTripId(data.trip?.trip_id ?? data.trip_id ?? null);
          }} />
      )}
      {tripId != null && <TripDetail key={tripId} tripId={tripId} canSettle={canSettle} requestIds={requestIds}
        onClose={() => setTripId(null)} refreshList={refreshList} />}
    </>
  );
}

export default function DeliveryTrips() {
  const access = useOutletContext();
  const { t } = useLocale();
  if (access?.allowed) return <TripList canSettle={access.can_settle} canCreate={access.can_create !== false} />;
  return (
    <>
      <PageHeader title={t('nav.deliveryTrips')} />
      {!access ? <p role="status">{t('common.loading')}</p> : (
        <p role="alert">{t(access.error ? 'deliveryTrips.loadFailed' : 'deliveryTrips.unavailable')}</p>
      )}
    </>
  );
}
