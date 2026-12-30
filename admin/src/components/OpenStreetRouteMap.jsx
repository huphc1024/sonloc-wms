import { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { useLocale } from '../i18n/locale.jsx';

export default function OpenStreetRouteMap({ positions, road, onPick, label }) {
  const { t } = useLocale();
  const container = useRef(null);
  const state = useRef(null);
  const [tileUnavailable, setTileUnavailable] = useState(false);

  useEffect(() => {
    const map = L.map(container.current, { scrollWheelZoom: false, zoomAnimation: false }).setView([10.7769, 106.7009], 12);
    const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>', // i18n-ignore
      referrerPolicy: 'strict-origin-when-cross-origin',
    });
    let loaded = 0;
    tiles.on('loading', () => { loaded = 0; });
    tiles.on('tileload', () => { loaded += 1; setTileUnavailable(false); });
    tiles.on('load', () => { setTileUnavailable(loaded === 0); });
    tiles.addTo(map);
    state.current = { map, overlay: L.layerGroup().addTo(map) };
    const resize = new ResizeObserver(() => map.invalidateSize({ pan: false }));
    resize.observe(container.current);
    return () => { resize.disconnect(); map.remove(); };
  }, []);

  useEffect(() => {
    const { map, overlay } = state.current;
    overlay.clearLayers();
    if (road) L.polyline(road.line, { color: '#1766b2', weight: 4 }).addTo(overlay);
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

  return <>
    <div ref={container} role="region" aria-label={label} className={`route-planner-map${onPick ? ' route-planner-map--pick' : ''}`} />
    {tileUnavailable && <p role="status">{t('routePlanner.tilesUnavailable')}</p>}
  </>;
}
