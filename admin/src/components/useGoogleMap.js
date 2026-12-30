import { useEffect, useRef, useState } from 'react';
import { api } from '../api.js';

let mapsPromise;
let configPromise;
const authListeners = new Set();

export function loadMapConfig() {
  configPromise ??= api.get('/admin/maps/config').then((response) => {
    if (!response?.ok) throw new Error('Could not load map configuration');
    return response.json();
  }).catch((error) => {
    configPromise = null;
    throw error;
  });
  return configPromise;
}

function loadMaps() {
  if (mapsPromise) return mapsPromise;
  mapsPromise = loadMapConfig().then(({ browser_key: key }) => {
    if (!key) return null;
    return new Promise((resolve, reject) => {
      const script = document.createElement('script');
      const query = new URLSearchParams({ key, v: 'quarterly', loading: 'async', callback: 'tpFlowGoogleMapsReady' });
      function finish(callback, value) {
        clearTimeout(timeout);
        delete window.tpFlowGoogleMapsReady;
        if (callback === reject) script.remove();
        callback(value);
      }
      const fail = () => finish(reject, new Error('Google Maps failed to load'));
      const timeout = setTimeout(fail, 15000);
      window.tpFlowGoogleMapsReady = () => {
        Promise.all(['maps', 'marker', 'core'].map((library) => window.google.maps.importLibrary(library)))
          .then((modules) => finish(resolve, Object.assign({}, ...modules)), fail);
      };
      window.gm_authFailure = () => {
        authListeners.forEach((notify) => notify());
        fail();
      };
      script.onerror = fail;
      script.referrerPolicy = 'strict-origin-when-cross-origin';
      script.src = 'https://maps.googleapis.com/maps/api/js?' + query;
      script.async = true;
      document.head.append(script);
    });
  }).catch((error) => {
    mapsPromise = null;
    throw error;
  });
  return mapsPromise;
}

export function mapPoint([lat, lng]) {
  return { lat, lng };
}

export function fitMap(map, maps, points) {
  if (!points.length) return;
  if (points.every(({ lat, lng }) => lat === points[0].lat && lng === points[0].lng)) {
    map.setCenter(points[0]);
    map.setZoom(15);
    return;
  }
  const bounds = new maps.LatLngBounds();
  points.forEach((point) => bounds.extend(point));
  map.fitBounds(bounds, 28);
}

export default function useGoogleMap() {
  const element = useRef(null);
  const [state, setState] = useState(null);
  useEffect(() => {
    let active = true;
    let map;
    const node = element.current;
    const fail = () => { if (active) setState({ error: 'tilesUnavailable' }); };
    authListeners.add(fail);
    loadMaps().then((maps) => {
      if (!active) return;
      if (!maps) {
        setState({ error: 'mapNotConfigured' });
        return;
      }
      map = new maps.Map(node, {
        center: { lat: 10.7769, lng: 106.7009 }, zoom: 12, maxZoom: 19,
        streetViewControl: false, mapTypeControl: false, clickableIcons: false,
      });
      setState({ map, maps });
    }).catch(fail);
    return () => {
      active = false;
      authListeners.delete(fail);
      map?.unbindAll();
      node.replaceChildren();
    };
  }, []);
  return { element, ...state };
}
