import { useEffect, useMemo, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { api } from '../api.js';
import { useLocale } from '../i18n/locale.jsx';
import { ROUTE_POINT_LIMIT } from './routePlannerOrder.js';
import './RoutePlanner.css';

function coordinates(point) {
  if (point.latitude == null || point.longitude == null || point.latitude === '' || point.longitude === '') return null;
  const lat = Number(point.latitude);
  const lng = Number(point.longitude);
  return Math.abs(lat) <= 85 && Math.abs(lng) <= 180 ? [lat, lng] : null;
}

function RouteMap({ positions, road, onPick, label }) {
  const container = useRef(null);
  const state = useRef(null);

  useEffect(() => {
    const map = L.map(container.current, { scrollWheelZoom: false, zoomAnimation: false }).setView([10.7769, 106.7009], 12);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>', // i18n-ignore
      referrerPolicy: 'strict-origin-when-cross-origin',
    }).addTo(map);
    state.current = { map, overlay: L.layerGroup().addTo(map) };
    const resize = new ResizeObserver(() => map.invalidateSize({ pan: false }));
    resize.observe(container.current);
    return () => { resize.disconnect(); map.remove(); };
  }, []);

  useEffect(() => {
    const { map, overlay } = state.current;
    overlay.clearLayers();
    const style = { color: '#1766b2', weight: 4 };
    if (road) L.polyline(road.line, style).addTo(overlay);
    positions.forEach((point, index) => {
      if (!point) return;
      L.marker(point, { keyboard: false, interactive: false, icon: L.divIcon({
        className: 'route-planner-pin', html: String(index + 1), iconSize: [28, 28], iconAnchor: [14, 14],
      }) }).addTo(overlay);
    });
    const visible = [...positions.filter(Boolean), ...(road?.line || [])];
    if (visible.length) map.fitBounds(visible, { padding: [24, 24], maxZoom: 15, animate: false });
  }, [positions, road]);

  useEffect(() => {
    if (!onPick) return;
    const { map } = state.current;
    const pick = ({ latlng }) => onPick(latlng.lat.toFixed(6), latlng.wrap().lng.toFixed(6));
    map.on('click', pick);
    return () => map.off('click', pick);
  }, [onPick]);

  return <div ref={container} role="region" aria-label={label} className={`route-planner-map${onPick ? ' route-planner-map--pick' : ''}`} />;
}

function RouteView({ points, endpoint, pick }) {
  const { t, locale } = useLocale();
  const [road, setRoad] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const active = useRef(null);
  const positions = useMemo(() => points.map(coordinates), [points]);
  const canCalculate = positions.length >= 2 && positions.length <= ROUTE_POINT_LIMIT && positions.every(Boolean);
  useEffect(() => () => active.current?.abort(), []);

  async function calculate() {
    const controller = new AbortController();
    active.current = controller;
    setError('');
    setBusy(true);
    try {
      const res = await api.post(endpoint, { points: positions }, { signal: controller.signal });
      const body = await res?.json();
      if (controller.signal.aborted) return;
      setRoad(res?.ok ? body : null);
      if (!res?.ok) setError(body?.error === 'route_not_configured' ? 'notConfigured' : 'unavailable'); // i18n-ignore
    } catch {
      if (!controller.signal.aborted) { setRoad(null); setError('unavailable'); } // i18n-ignore
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  const format = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 });
  return (
    <div className="route-planner-view">
      <RouteMap positions={positions} road={road} onPick={pick} label={t('routePlanner.map')} />
      <div className="route-planner-toolbar">
        <button type="button" className="btn btn-primary" disabled={!canCalculate || busy} onClick={calculate}>
          {t(busy ? 'routePlanner.calculating' : 'routePlanner.driving')}
        </button>
        {road && <>
          <span role="status">{t('routePlanner.metrics', { distance: format.format(road.distance_m / 1000), minutes: format.format(road.duration_s / 60) })}</span>
          <a href="https://project-osrm.org/" target="_blank" rel="noreferrer">OSRM</a>
        </>}
        {!road && !error && !busy && positions.length <= ROUTE_POINT_LIMIT && <span role="status">
          {t(canCalculate ? 'routePlanner.ready' : 'routePlanner.needPoints')}
        </span>}
      </div>
      {error && <p role="status">{t('routePlanner.' + error)}</p>}{/* i18n-ignore */}
      {pick && <p role="status">{t('routePlanner.pickHint')}</p>}
      {points.length > ROUTE_POINT_LIMIT && <p role="status">{t('routePlanner.limit', { count: ROUTE_POINT_LIMIT })}</p>}
    </div>
  );
}

export default function RoutePlanner({ points, endpoint, onMove, onRemove, onPlace, fixedStart = false }) {
  const { t } = useLocale();
  const [editing, setEditing] = useState(null);
  const current = points.find((point) => point.id === editing);
  const first = fixedStart ? 1 : 0;
  const signature = JSON.stringify(points.map((point) => [point.id, coordinates(point)]));
  return (
    <section className="route-planner" aria-label={t('routePlanner.stops')}>
      <div className="route-planner-list">
        <h3>{t('routePlanner.stops')}</h3>
        {!points.length && <p>{t('routePlanner.empty')}</p>}
        <ol>
          {points.map((point, index) => (
            <li key={point.id}>
              <span className="route-planner-order">{index + 1}</span>
              <div className="route-planner-stop">
                <strong>{point.name}</strong>
                {point.address && <span>{point.address}</span>}
                {!coordinates(point) && <span>{t('routePlanner.missing')}</span>}
              </div>
              <div className="route-planner-controls">
                {onPlace && <button type="button" className="btn btn-sm" aria-pressed={current?.id === point.id}
                  onClick={() => setEditing(current?.id === point.id ? null : point.id)}>{t('routePlanner.place')}</button>}
                {index >= first && <>
                  <button type="button" className="btn btn-sm" disabled={index === first}
                    aria-label={t('routePlanner.up', { name: point.name })} onClick={() => onMove(index, -1)}>↑</button>
                  <button type="button" className="btn btn-sm" disabled={index === points.length - 1}
                    aria-label={t('routePlanner.down', { name: point.name })} onClick={() => onMove(index, 1)}>↓</button>
                </>}
                {onRemove && <button type="button" className="btn btn-sm"
                  aria-label={t('routePlanner.remove', { name: point.name })} onClick={() => onRemove(point.id)}>×</button>}
              </div>
            </li>
          ))}
        </ol>
        {current && onPlace && <div className="route-planner-coordinates">
          <strong>{current.name}</strong>
          <label>{t('routePlanner.latitude')}
            <input type="number" step="any" min="-85" max="85" className="form-input" value={current.latitude ?? ''}
              onKeyDown={(event) => { if (event.key === 'Enter') event.preventDefault(); }}
              onChange={(event) => onPlace(current.id, event.target.value, current.longitude ?? '')} />
          </label>
          <label>{t('routePlanner.longitude')}
            <input type="number" step="any" min="-180" max="180" className="form-input" value={current.longitude ?? ''}
              onKeyDown={(event) => { if (event.key === 'Enter') event.preventDefault(); }}
              onChange={(event) => onPlace(current.id, current.latitude ?? '', event.target.value)} />
          </label>
        </div>}
      </div>
      <RouteView key={signature} points={points} endpoint={endpoint}
        pick={current && onPlace ? (lat, lng) => { onPlace(current.id, lat, lng); setEditing(null); } : null} />
    </section>
  );
}
