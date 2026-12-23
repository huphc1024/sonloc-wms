import { useEffect, useState } from 'react';
import { api } from '../api.js';

const BASE = '/admin/attendance';

export async function attendanceRequest(path, body, options) {
  const response = body === undefined
    ? await api.get(BASE + path, options)
    : await api.post(BASE + path, body, options);
  if (response?.ok) return path.startsWith('/entries.csv') ? response.blob() : response.json();
  const data = await response?.json().catch(() => null);
  throw new Error(data?.code || data?.error || 'attendance_request_failed');
}

export function useAttendanceRead(path, revision = 0) {
  const [result, setResult] = useState(null);
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    const settle = (value) => {
      if (!controller.signal.aborted) setResult({ path, revision, ...value });
    };
    attendanceRequest(path, undefined, { signal: controller.signal })
      .then((data) => settle({ data }))
      .catch((error) => settle({ error: error.message }));
    return () => controller.abort();
  }, [path, revision]);
  return path && result?.path === path && result.revision === revision ? result : {};
}

export function vietnamLocal(value) {
  return new Date(new Date(value).getTime() + 7 * 3600000).toISOString().slice(0, 19);
}

export function attendanceTime(value, locale) {
  if (!value) return '—';
  return new Intl.DateTimeFormat(locale === 'vi' ? 'vi-VN' : 'en-GB', {
    dateStyle: 'short', timeStyle: 'medium', timeZone: 'Asia/Ho_Chi_Minh',
  }).format(new Date(value));
}
