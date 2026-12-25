import { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { api } from '../api.js';
import PageHeader from '../components/PageHeader.jsx';
import RoutePlanner from '../components/RoutePlanner.jsx';
import { moveRoutePoint, ROUTE_POINT_LIMIT } from '../components/routePlannerOrder.js';
import { useLocale } from '../i18n/locale.jsx';
import { newRequestId } from '../utils/requestId.js';
import './Prospects.css';

const BASE = '/admin/prospects';
const STATUSES = ['new', 'visited', 'follow_up', 'qualified', 'archived'];
const NEEDS = ['unknown', 'warehouse', 'transport', 'both'];
const PER_PAGE = 100;
const COLORS = { new: '#1766b2', visited: '#6651aa', follow_up: '#a64a09', qualified: '#077060', archived: '#54657a' }; // i18n-ignore
const EMPTY = {
  name: '', area: '', address: '', latitude: '', longitude: '',
  status: 'new', needs: 'unknown', notes: '', follow_up_on: '',
};

function fitPoints(map, rows) {
  if (rows.length === 1) map.setView([rows[0].latitude, rows[0].longitude], 15);
  else if (rows.length > 1) map.fitBounds(rows.map((row) => [row.latitude, row.longitude]), {
    padding: [30, 30], maxZoom: 15,
  });
}

export function ProspectMap({ rows, selected, draft, pickPoint, onPick, onSelect }) {
  const { t } = useLocale();
  const element = useRef(null);
  const state = useRef(null);
  const initialized = useRef(false);
  const [tilesFailed, setTilesFailed] = useState(false);

  useEffect(() => {
    const map = L.map(element.current).setView([10.7769, 106.7009], 12);
    const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>', // i18n-ignore
      referrerPolicy: 'strict-origin-when-cross-origin',
    });
    tiles.on('tileerror', () => setTilesFailed(true));
    tiles.on('tileload', () => setTilesFailed(false));
    tiles.addTo(map);
    state.current = { map, pins: L.layerGroup().addTo(map), cursor: L.layerGroup().addTo(map) };
    return () => {
      initialized.current = false;
      state.current = null;
      map.remove();
    };
  }, []);

  useEffect(() => {
    const { map, pins } = state.current;
    pins.clearLayers();
    for (const row of rows) {
      const marker = L.marker([row.latitude, row.longitude], {
        icon: L.divIcon({
          className: 'prospect-pin' + (selected === row.id ? ' is-selected' : ''),
          html: '<span></span>', iconSize: [22, 22], iconAnchor: [11, 11],
        }),
        title: row.name,
        alt: row.name,
      }).addTo(pins);
      marker.getElement()?.style.setProperty('--pin-color', COLORS[row.status] || COLORS.new);
      marker.getElement()?.setAttribute('aria-label', row.name);
      marker.on('click', () => onSelect(row));
    }
    if (!initialized.current && rows.length) {
      initialized.current = true;
      fitPoints(map, rows);
    }
  }, [rows, selected, onSelect]);

  useEffect(() => {
    const { map, cursor } = state.current;
    cursor.clearLayers();
    if (!draft) return;
    L.circleMarker(draft, { radius: 9, color: '#102641', fillColor: '#55d4d8', fillOpacity: 1 })
      .addTo(cursor);
    if (!map.getBounds().contains(draft)) map.panTo(draft, { animate: false });
  }, [draft]);

  useEffect(() => {
    const { map } = state.current;
    if (!pickPoint) return;
    const setPoint = ({ latlng }) => onPick(latlng.lat, latlng.wrap().lng);
    map.on('click', setPoint);
    return () => map.off('click', setPoint);
  }, [pickPoint, onPick]);

  return (
    <section className="prospect-map-section">
      <div className="prospect-map-toolbar">
        <button type="button" className="btn btn-sm" disabled={!rows.length}
          onClick={() => fitPoints(state.current.map, rows)}>{t('prospects.fit')}</button>
        {pickPoint && <span role="status">{t('prospects.pickHint')}</span>}
        {tilesFailed && <span role="status">{t('prospects.tilesUnavailable')}</span>}
      </div>
      <div ref={element} className={'prospect-map' + (pickPoint ? ' prospect-map--picking' : '')}
        aria-label={t('prospects.map')} />
    </section>
  );
}

function Choice({ label, field, values, value, onChange }) {
  const { t } = useLocale();
  return (
    <label className="prospect-field">
      {label}
      <select className="form-input" value={value} onChange={onChange}>
        {values.map((item) => <option key={item} value={item}>{t('prospects.' + field + '.' + item)}</option>)}{/* i18n-ignore */}
      </select>
    </label>
  );
}

function normalizeDraft(draft) {
  return {
    name: draft.name.trim(), area: draft.area.trim(), address: draft.address.trim(),
    latitude: Number(draft.latitude), longitude: Number(draft.longitude),
    status: draft.status, needs: draft.needs, notes: draft.notes.trim(),
    follow_up_on: draft.follow_up_on || null,
  };
}

export default function Prospects() {
  const { t } = useLocale();
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  const [area, setArea] = useState('');
  const [status, setStatus] = useState('');
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [editor, setEditor] = useState(null);
  const [picking, setPicking] = useState(false);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const [locating, setLocating] = useState(false);
  const [planningRoute, setPlanningRoute] = useState(false);
  const [routePoints, setRoutePoints] = useState([]);
  const attempt = useRef(null);
  const params = new URLSearchParams({ page, per_page: PER_PAGE, ...(query && { q: query }),
    ...(area && { area }), ...(status && { status }) }).toString();

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    async function load() {
      try {
        const response = await api.get(BASE + '?' + params, { signal: controller.signal, silentPermissionDenied: true });
        if (!active) return;
        if (!response?.ok) {
          setLoadError({ params, revision, code: response?.status === 403 ? 'forbidden' : 'loadFailed' }); // i18n-ignore
          return;
        }
        const data = await response.json();
        if (active) setResult({ params, revision, data });
      } catch {
        if (active) setLoadError({ params, revision, code: 'loadFailed' }); // i18n-ignore
      }
    }
    load();
    return () => { active = false; controller.abort(); };
  }, [params, revision]);

  const current = result?.params === params && result?.revision === revision ? result.data : null;
  const failure = loadError?.params === params && loadError?.revision === revision ? loadError.code : null;
  const rows = current?.prospects ?? [];
  const pages = Math.max(1, Math.ceil((current?.total || 0) / PER_PAGE));
  const draft = editor?.draft;
  const point = draft && draft.latitude !== '' && draft.longitude !== ''
    && Number.isFinite(Number(draft.latitude)) && Number.isFinite(Number(draft.longitude))
    && Math.abs(Number(draft.latitude)) <= 85 && Math.abs(Number(draft.longitude)) <= 180
    ? [Number(draft.latitude), Number(draft.longitude)] : null;

  function selectRow(row) {
    setPlanningRoute(false);
    attempt.current = null;
    setFeedback(null);
    setPicking(false);
    setEditor({ id: row.id, version: row.version, draft: {
      ...EMPTY, ...row, follow_up_on: row.follow_up_on || '',
    } });
  }

  function add() {
    setPlanningRoute(false);
    attempt.current = null;
    setFeedback(null);
    setEditor({ draft: { ...EMPTY, area } });
    setPicking(true);
  }

  function update(field, value) {
    setEditor((before) => before && { ...before, draft: { ...before.draft, [field]: value } });
  }

  function setPoint(latitude, longitude) {
    setEditor((before) => before && { ...before, draft: {
      ...before.draft, latitude: latitude.toFixed(6), longitude: longitude.toFixed(6),
    } });
    setPicking(false);
  }

  function locate() {
    if (!navigator.geolocation) {
      setFeedback({ code: 'locationFailed' }); // i18n-ignore
      return;
    }
    setLocating(true);
    setFeedback(null);
    navigator.geolocation.getCurrentPosition(({ coords }) => {
      setPoint(coords.latitude, coords.longitude);
      setLocating(false);
    }, () => {
      setFeedback({ code: 'locationFailed' }); // i18n-ignore
      setLocating(false);
    }, { timeout: 10000, maximumAge: 0 });
  }

  async function save(event) {
    event.preventDefault();
    if (saving || !point || !draft.name.trim() || !draft.area.trim()) return;
    const fields = normalizeDraft(draft);
    const signature = JSON.stringify(fields);
    if (!editor.id && attempt.current?.signature !== signature) {
      attempt.current = { signature, id: newRequestId() };
    }
    setSaving(true);
    setFeedback(null);
    try {
      const response = editor.id
        ? await api.put(BASE + '/' + editor.id, { ...fields, version: editor.version })
        : await api.post(BASE, { ...fields, request_id: attempt.current.id });
      if (response?.status === 409) {
        setFeedback({ code: 'conflict' }); // i18n-ignore
        setRevision((value) => value + 1);
        return;
      }
      if (!response?.ok) throw new Error();
      const { prospect } = await response.json();
      selectRow(prospect);
      setRoutePoints((previous) => previous.map((row) => row.id === prospect.id ? prospect : row));
      setFeedback({ code: 'saved', success: true }); // i18n-ignore
      setRevision((value) => value + 1);
    } catch {
      setFeedback({ code: 'saveFailed' }); // i18n-ignore
    } finally {
      setSaving(false);
    }
  }

  function close() {
    setEditor(null);
    setFeedback(null);
    setPicking(false);
  }

  const input = (field, props = {}) => (
    <label className="prospect-field">{t('prospects.' + field)}{/* i18n-ignore */}
      <input className="form-input" value={draft[field]} onChange={(event) => update(field, event.target.value)} {...props} />
    </label>
  );

  return (
    <div>
      <PageHeader title={t('nav.prospects')}>
        <button type="button" className="btn" aria-expanded={planningRoute} onClick={() => setPlanningRoute(!planningRoute)}>
          {t('routePlanner.survey')}
        </button>
        <button type="button" className="btn btn-primary" disabled={!current || saving || locating} onClick={add}>
          {t('prospects.add')}
        </button>
      </PageHeader>
      <form className="prospects-filter" onSubmit={(event) => {
        event.preventDefault(); setQuery(search.trim()); setPage(1);
      }}>
        <label className="prospect-field">{t('prospects.search')}
          <input className="form-input" type="search" value={search} onChange={(event) => setSearch(event.target.value)} />
        </label>
        <button type="submit" className="btn">{t('prospects.searchButton')}</button>
        <label className="prospect-field">{t('prospects.filterArea')}
          <select className="form-input" value={area} onChange={(event) => { setArea(event.target.value); setPage(1); }}>
            <option value="">{t('prospects.allAreas')}</option>
            {[...new Set([...(result?.data.areas ?? []), ...(area ? [area] : [])])].map((item) =>
              <option key={item} value={item}>{item}</option>)}
          </select>
        </label>
        <Choice label={t('prospects.filterStatus')} field="status" values={['', ...STATUSES]} value={status}
          onChange={(event) => { setStatus(event.target.value); setPage(1); }} />
      </form>
      {failure && <p role="alert">{t('prospects.' + failure)}</p>}{/* i18n-ignore */}
      {!current && !failure && <p role="status">{t('common.loading')}</p>}
      {!failure && <div className="prospects-workspace">
        {planningRoute ? <RoutePlanner points={routePoints} endpoint={BASE + '/route-preview'}
          onMove={(index, delta) => setRoutePoints((previous) => moveRoutePoint(previous, index, delta))}
          onRemove={(id) => setRoutePoints((previous) => previous.filter((row) => row.id !== id))} /> : (
          <ProspectMap rows={rows} selected={editor?.id} draft={point} pickPoint={picking && !saving}
            onPick={setPoint} onSelect={(row) => { if (!saving && !locating) selectRow(row); }} />
        )}
        <aside className="prospects-panel">
          {editor && !planningRoute && <form className="card prospects-edit" onSubmit={save}>
            <h2>{editor.id ? t('prospects.edit') : t('prospects.add')}</h2>
            <fieldset disabled={saving || locating}>
              {input('name', { required: true, maxLength: 120 })}
              {input('area', { required: true, maxLength: 120 })}
              {input('address', { maxLength: 250 })}
              <div className="prospect-pair">
                {input('latitude', { type: 'number', step: 'any', min: -85, max: 85, required: true })}
                {input('longitude', { type: 'number', step: 'any', min: -180, max: 180, required: true })}
              </div>
              <div className="prospect-actions">
                <button type="button" className="btn btn-sm" aria-pressed={picking} onClick={() => setPicking(!picking)}>
                  {t('prospects.pick')}
                </button>
                <button type="button" className="btn btn-sm" onClick={locate}>{t('prospects.locate')}</button>
              </div>
              <div className="prospect-pair">
                <Choice label={t('prospects.status')} field="status" values={STATUSES} value={draft.status}
                  onChange={(event) => update('status', event.target.value)} />
                <Choice label={t('prospects.needs')} field="needs" values={NEEDS} value={draft.needs}
                  onChange={(event) => update('needs', event.target.value)} />
              </div>
              {input('follow_up_on', { type: 'date' })}
              <label className="prospect-field">{t('prospects.notes')}
                <textarea className="form-input" maxLength={1000} rows={3} value={draft.notes}
                  onChange={(event) => update('notes', event.target.value)} />
              </label>
              <div className="prospect-actions">
                <button type="submit" className="btn btn-primary">{t('common.save')}</button>
                <button type="button" className="btn" onClick={close}>{t('common.cancel')}</button>
              </div>
            </fieldset>
            {feedback && <p role={feedback.success ? 'status' : 'alert'}>{t('prospects.' + feedback.code)}</p>}{/* i18n-ignore */}
          </form>}
          <h2 className="prospects-list-title">{t('prospects.count', { count: current?.total ?? 0 })}</h2>
          {current && !rows.length && <p>{t('prospects.empty')}</p>}
          <ul className="prospects-list">
            {rows.map((row) => <li key={row.id}>
              <button type="button" className="prospect-item" aria-pressed={editor?.id === row.id}
                disabled={saving || locating} onClick={() => selectRow(row)}>
                <strong>{row.name}</strong><span>{row.area} · {t('prospects.status.' + row.status)}</span>
                {row.follow_up_on && <span>{t('prospects.follow_up_on')} {row.follow_up_on}</span>}
              </button>
              {planningRoute && <button type="button" className="btn btn-sm route-prospect-add"
                disabled={routePoints.length >= ROUTE_POINT_LIMIT || routePoints.some((point) => point.id === row.id)}
                onClick={() => setRoutePoints((previous) => [...previous, row])}>{t('routePlanner.add')}</button>}
            </li>)}
          </ul>
          {current && pages > 1 && <div className="prospect-actions">
            <button type="button" className="btn btn-sm" disabled={page === 1}
              onClick={() => setPage(page - 1)}>{t('prospects.previous')}</button>
            <span>{page} / {pages}</span>
            <button type="button" className="btn btn-sm" disabled={page >= pages}
              onClick={() => setPage(page + 1)}>{t('prospects.next')}</button>
          </div>}
        </aside>
      </div>}
    </div>
  );
}
