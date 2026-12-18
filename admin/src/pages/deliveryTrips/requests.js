import { useEffect, useRef, useState } from 'react';
import { api } from '../../api.js';

export const TRIPS = '/admin/delivery-trips';

export function useDeliveryTripAccess(user) {
  const eligible = !user?.must_change_password
    && (user?.role === 'ADMIN' || user?.allowed_pages?.includes('delivery-trips'));
  const request = useRef(null);
  const [result, setResult] = useState(null);
  useEffect(() => {
    if (!eligible) return;
    let active = true;
    if (request.current?.user !== user) {
      const promise = api.get(`${TRIPS}/access`, { silentPermissionDenied: true }).then(async (response) => {
        if (response?.status === 403 || response?.status === 404) return { allowed: false };
        return response?.ok ? response.json() : { error: true };
      }).catch(() => ({ error: true }));
      request.current = { user, promise };
    }
    request.current.promise.then((data) => { if (active) setResult({ user, data }); });
    return () => { active = false; };
  }, [eligible, user]);
  if (!eligible) return { allowed: false };
  return result?.user === user ? result.data : null;
}

export function tripUrl(path, params = {}) {
  const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value !== ''));
  return `${TRIPS}${path}${query.size ? `?${query}` : ''}`;
}

export function useTripRead(url, revision = 0) {
  const [result, setResult] = useState(null);
  useEffect(() => {
    if (!url) return;
    let active = true;
    api.get(url).then(async (response) => {
      const value = response?.ok ? { data: await response.json() } : { error: response?.status || true };
      if (active) setResult({ url, revision, ...value });
    }).catch(() => {
      if (active) setResult({ url, revision, error: true });
    });
    return () => { active = false; };
  }, [url, revision]);
  return result?.url === url && result.revision === revision ? result : null;
}

// Keep the same ID after network failures for an unchanged operation. New
// actions and confirmed conflicts get a new ID.
export function useTripWrite(ids) {
  const running = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function write(path, payload, { requestId = true, onSuccess, onConflict }) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError('');
    const fingerprint = JSON.stringify([path, payload]);
    let response;
    try {
      if (requestId && !ids.current.has(fingerprint)) ids.current.set(fingerprint, newRequestId());
      response = await api.post(tripUrl(path), requestId
        ? { ...payload, request_id: ids.current.get(fingerprint) } : payload);
      if (response?.ok) {
        ids.current.delete(fingerprint);
        await onSuccess(await response.json().catch(() => ({})));
      } else if (response?.status === 409) {
        ids.current.delete(fingerprint);
        await onConflict();
        setError('deliveryTrips.conflict');
      } else {
        const ambiguous = !response || response.status >= 500 || response.status === 408 || response.status === 429;
        setError(ambiguous ? 'deliveryTrips.ambiguous' : 'deliveryTrips.writeFailed');
      }
    } catch {
      setError(response?.ok || response?.status === 409 ? 'deliveryTrips.refreshFailed' : 'deliveryTrips.ambiguous');
    } finally {
      running.current = false;
      setBusy(false);
    }
  }

  return { busy, error, setError, write };
}

function newRequestId() {
  if (globalThis.crypto.randomUUID) return globalThis.crypto.randomUUID();
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-');
}

export function integer(value, minimum = 0) {
  return value !== '' && Number.isSafeInteger(Number(value)) && Number(value) >= minimum;
}
