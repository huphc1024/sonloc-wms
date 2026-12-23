import { useEffect, useState } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../auth.jsx';
import { useLocale } from '../i18n/locale.jsx';
import Login from './Login.jsx';
import { attendanceRequest, attendanceTime } from './attendanceClient.js';
import './attendance.css';

function Scan({ token }) {
  const { t, locale } = useLocale();
  const valid = /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(token);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!valid) return;
    const controller = new AbortController();
    attendanceRequest('/preview', { token }, { signal: controller.signal })
      .then((result) => { if (!controller.signal.aborted) setData(result); })
      .catch((err) => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [token, valid]);

  async function punch(action) {
    setBusy(true);
    setError('');
    try {
      setData(await attendanceRequest('/punch', { token, action }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const warning = valid ? error : 'attendance_code_expired';
  return (
    <main className="attendance-scan">
      <section className="card" aria-labelledby="scan-title">
        <h1 id="scan-title">{t('nav.attendance')}</h1>
        {warning && <p role="alert" className="form-error">{t('attendance.error.' + warning, t('attendance.failed'))}</p>}
        {!warning && !data && <p role="status">{t('attendance.loading')}</p>}
        {data && <>
          <h2>{data.shift.name}</h2>
          <p>{data.shift.warehouse_code} · {data.shift.warehouse_name}</p>
          <dl>
            <dt>{t('attendance.checkedIn')}</dt>
            <dd>{attendanceTime(data.entry?.checked_in, locale)}</dd>
            <dt>{t('attendance.checkedOut')}</dt>
            <dd>{attendanceTime(data.entry?.checked_out, locale)}</dd>
          </dl>
          <div className="attendance-actions">
            {warning !== 'attendance_code_expired' && data.can_check_in &&
              <button type="button" className="btn btn-primary" disabled={busy} onClick={() => punch('in')}>{t('attendance.punchIn')}</button>}
            {warning !== 'attendance_code_expired' && data.can_check_out &&
              <button type="button" className="btn btn-primary" disabled={busy} onClick={() => punch('out')}>{t('attendance.punchOut')}</button>}
          </div>
        </>}
        <Link to="/attendance">{t('attendance.myTime')}</Link>
      </section>
    </main>
  );
}

export default function AttendanceScan() {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return null;
  if (!user) return <Login stayOnPage />;
  if (user.must_change_password) return <Navigate to="/change-password" replace />;
  return <Scan key={location.hash} token={location.hash.slice(1)} />;
}
