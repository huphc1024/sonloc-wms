import { useEffect, useMemo, useRef, useState } from 'react';
import useGoogleMap, { fitMap, loadMapConfig, mapPoint } from './useGoogleMap.js';
import OpenStreetRouteMap from './OpenStreetRouteMap.jsx';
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

function GoogleRouteMap({ positions, road, onPick, label }) {
  const { t } = useLocale();
  const { element, map, maps, error } = useGoogleMap();

  useEffect(() => {
    if (!map) return;
    const markers = positions.flatMap((point, index) => point
      ? [new maps.Marker({ map, position: mapPoint(point), label: String(index + 1), clickable: false })]
      : []);
    const path = (road?.line || []).map(mapPoint);
    const line = road && new maps.Polyline({ map, path, strokeColor: '#1766b2', strokeWeight: 4 });
    fitMap(map, maps, [...positions.filter(Boolean).map(mapPoint), ...path]);
    return () => {
      markers.forEach((marker) => marker.setMap(null));
      line?.setMap(null);
    };
  }, [map, maps, positions, road]);

  useEffect(() => {
    if (!map || !onPick) return;
    const listener = map.addListener('click', ({ latLng }) => {
      if (latLng) onPick(latLng.lat().toFixed(6), latLng.lng().toFixed(6));
    });
    return () => listener.remove();
  }, [map, onPick]);

  return <>
    <div ref={element} role="region" aria-label={label} className="route-planner-map" />
    {error && <p role="status">{t(error === 'mapNotConfigured' ? 'routePlanner.mapNotConfigured' : 'routePlanner.tilesUnavailable')}</p>}
  </>;
}

function RouteView({ points, endpoint, pick, onOptimize, signature }) {
  const { t, locale } = useLocale();
  const [provider, setProvider] = useState('');
  const [result, setResult] = useState(null);
  const current = result?.signature === signature ? result : {};
  const { road, busy, error } = current;
  const active = useRef(null);
  const positions = useMemo(() => JSON.parse(signature).map(([, point]) => point), [signature]);
  const canCalculate = positions.length >= 2 && positions.length <= ROUTE_POINT_LIMIT && positions.every(Boolean);
  useEffect(() => () => active.current?.abort(), [signature]);
  useEffect(() => {
    let active = true;
    loadMapConfig().then((config) => {
      if (active) setProvider(config.provider || 'google');
    }).catch(() => {
      if (active) setProvider('unavailable');
    });
    return () => { active = false; };
  }, []);

  async function calculate(optimize = false) {
    const controller = new AbortController();
    active.current = controller;
    setResult({ signature, busy: true });
    try {
      const res = await api.post(endpoint, { points: positions, ...(optimize && { optimize }) }, { signal: controller.signal });
      const body = await res?.json();
      if (controller.signal.aborted) return;
      if (res?.ok && optimize) {
        onOptimize(body.stop_order.map((index) => points[index].id));
      }
      const error = res?.ok ? '' : body?.error === 'route_not_configured' ? 'notConfigured' : 'unavailable'; // i18n-ignore
      setResult({ signature, road: res?.ok && !optimize ? body : null, error });
    } catch {
      if (!controller.signal.aborted) setResult({ signature, error: 'unavailable' }); // i18n-ignore
    }
  }

  const format = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 });
  return (
    <div className="route-planner-view">
      {provider === 'osrm' && <OpenStreetRouteMap positions={positions} road={road} onPick={pick} label={t('routePlanner.map')} />}
      {provider === 'google' && <GoogleRouteMap positions={positions} road={road} onPick={pick} label={t('routePlanner.map')} />}
      {provider === 'unavailable' && <p role="status">{t('routePlanner.tilesUnavailable')}</p>}
      <div className="route-planner-toolbar">
        <button type="button" className="btn btn-primary" disabled={!canCalculate || busy} onClick={() => calculate()}>
          {t(busy ? 'routePlanner.calculating' : 'routePlanner.driving')}
        </button>
        {onOptimize && <button type="button" className="btn" disabled={!canCalculate || points.length < 3 || busy}
          onClick={() => calculate(true)}>{t('routePlanner.optimize')}</button>}
        {road && <>
          <span role="status">{t('routePlanner.metrics', { distance: format.format(road.distance_m / 1000), minutes: format.format(road.duration_s / 60) })}</span>
          {provider === 'osrm' && <a href="https://project-osrm.org/" target="_blank" rel="noreferrer">OSRM</a>}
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

export default function RoutePlanner({ points, endpoint, onMove, onRemove, onPlace, onOptimize, fixedStart = false }) {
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
      <RouteView signature={signature} points={points} endpoint={endpoint} onOptimize={onOptimize}
        pick={current && onPlace ? (lat, lng) => { onPlace(current.id, lat, lng); setEditing(null); } : null} />
    </section>
  );
}
