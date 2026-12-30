import { Fragment, useEffect, useState } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { useLocale } from '../i18n/locale.jsx';
import PageHeader from '../components/PageHeader.jsx';
import { useAuth } from '../auth.jsx';
import AttendancePayroll from './AttendancePayroll.jsx';
import { attendanceRequest, attendanceTime, useAttendanceRead, vietnamLocal } from './attendanceClient.js';
import './attendance.css';

function Notice({ error, loading }) {
  const { t } = useLocale();
  if (error) return <p role="alert" className="form-error">{t('attendance.error.' + error, t('attendance.failed'))}</p>;
  return loading ? <p role="status">{t('attendance.loading')}</p> : null;
}

function Entries({ entries, onEdit, onHistory }) {
  const { t, locale } = useLocale();
  if (!entries.length) return <p>{t('attendance.empty')}</p>;
  return (
    <div className="attendance-table">
      <table>
        <thead><tr>
          {['employee', 'shift', 'checkedIn', 'checkedOut', 'breakMinutes', 'worked', 'lateMinutes', 'earlyMinutes'].map(
            (key) => <th key={key} scope="col">{t('attendance.' + key)}</th>, // i18n-ignore
          )}
          {onEdit && <th scope="col">{t('attendance.actions')}</th>}
        </tr></thead>
        <tbody>{entries.map((entry) => (
          <tr key={entry.entry_id}>
            <td>{entry.employee_name}</td>
            <td>{entry.warehouse_code} · {entry.name}</td>
            <td>{attendanceTime(entry.checked_in, locale)}</td>
            <td>{attendanceTime(entry.checked_out, locale)}</td>
            <td>{entry.break_minutes ?? 0}</td><td>{entry.worked_minutes ?? '—'}</td><td>{entry.late_minutes}</td><td>{entry.early_minutes ?? '—'}</td>
            {onEdit && <td><div className="attendance-actions">
              <button className="btn btn-sm" type="button" onClick={() => onEdit(entry)}>{t('attendance.correct')}</button>
              <button className="btn btn-sm" type="button" onClick={() => onHistory(entry)}>{t('attendance.history')}</button>
            </div></td>}
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function MyTime() {
  const { t } = useLocale();
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [breakError, setBreakError] = useState('');
  const { data, error } = useAttendanceRead('/mine', revision);
  const active = data?.entries.find((entry) => !entry.checked_out);

  async function toggleBreak() {
    setBusy(true);
    setBreakError('');
    try {
      await attendanceRequest(`/mine/${active.entry_id}/break`, { action: active.on_break ? 'end' : 'start' }); // i18n-ignore
      setRevision((value) => value + 1);
    } catch (err) {
      setBreakError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card attendance-card">
      <h2 className="card-title">{t('attendance.myTime')}</h2>
      <p>{t('attendance.scanHint')}</p>
      <Notice error={error} loading={!data} />
      <Notice error={breakError} />
      {active && <button className="btn" type="button" disabled={busy} onClick={toggleBreak}>
        {t(active.on_break ? 'attendance.endBreak' : 'attendance.startBreak')}
      </button>}
      {data && <Entries entries={data.entries} />}
    </section>
  );
}

function ShiftForm({ warehouse, onSaved, onClose }) {
  const { t } = useLocale();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(event) {
    event.preventDefault();
    const form = Object.fromEntries(new FormData(event.currentTarget));
    setBusy(true);
    setError('');
    try {
      const shift = await attendanceRequest('/shifts', {
        ...form, warehouse_id: Number(warehouse), late_grace: Number(form.late_grace), early_grace: Number(form.early_grace),
      });
      onSaved(shift);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={submit} className="card attendance-card">
      <h2 className="card-title">{t('attendance.newShift')}</h2>
      <div className="attendance-fields">
        <label>{t('attendance.shift')}<input name="name" className="form-input" required maxLength="100" /></label>
        <label>{t('attendance.start')}<input name="starts_at" className="form-input" type="datetime-local" required /></label>
        <label>{t('attendance.end')}<input name="ends_at" className="form-input" type="datetime-local" required /></label>
        <label>{t('attendance.lateGrace')}<input name="late_grace" className="form-input" type="number" min="0" max="120" defaultValue="0" required /></label>
        <label>{t('attendance.earlyGrace')}<input name="early_grace" className="form-input" type="number" min="0" max="120" defaultValue="0" required /></label>
      </div>
      <div className="attendance-actions">
        <button className="btn btn-primary" disabled={busy}>{t('attendance.saveShift')}</button>
        <button className="btn" type="button" onClick={onClose}>{t('attendance.close')}</button>
      </div>
      <Notice error={error} />
    </form>
  );
}

function Kiosk({ shiftPath }) {
  const { t } = useLocale();
  const [state, setState] = useState({});
  useEffect(() => {
    const controller = new AbortController();
    let timer;
    async function renew() {
      try {
        const data = await attendanceRequest(shiftPath + '/code', {}, { signal: controller.signal });
        if (controller.signal.aborted) return;
        setState({ token: data.token });
        timer = setTimeout(renew, (data.expires_in - 10) * 1000);
      } catch (err) {
        if (!controller.signal.aborted) setState({ error: err.message });
      }
    }
    renew();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [shiftPath]);
  return (
    <div>
      <Notice error={state.error} loading={!state.token} />
      {state.token && <>
        <div className="attendance-qr">
          <QRCodeSVG size={256} marginSize={4} title={t('nav.attendance')}
            value={new URL('/attendance/scan#' + state.token, window.location.origin).href} />
        </div>
        <p>{t('attendance.qrHint')}</p>
      </>}
    </div>
  );
}

function CorrectionForm({ employees, entry, shiftPath, onSaved, onClose }) {
  const { t } = useLocale();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(event) {
    event.preventDefault();
    const form = Object.fromEntries(new FormData(event.currentTarget));
    setBusy(true);
    setError('');
    try {
      await attendanceRequest(shiftPath + '/correction', {
        ...form, employee_id: entry?.employee_id ?? form.employee_id, version: entry?.version ?? 0,
      });
      onSaved();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={submit} className="attendance-card">
      <h3>{entry ? t('attendance.correct') + ' · ' + entry.employee_name : t('attendance.addMissing')}</h3>
      <div className="attendance-fields">
        {!entry && <label>{t('attendance.employee')}<select required name="employee_id" className="form-input" defaultValue="">
          <option value="">{t('attendance.chooseEmployee')}</option>
          {employees.map((employee) => <option key={employee.employee_id} value={employee.employee_id}>{employee.employee_name}</option>)}
        </select></label>}
        <label>{t('attendance.checkedIn')}<input className="form-input" name="checked_in" type="datetime-local" step="1" required
          defaultValue={entry ? vietnamLocal(entry.checked_in) : ''} /></label>
        <label>{t('attendance.checkedOut')}<input className="form-input" name="checked_out" type="datetime-local" step="1" required
          defaultValue={entry?.checked_out ? vietnamLocal(entry.checked_out) : ''} /></label>
        <label>{t('attendance.reason')}<input name="reason" className="form-input" required maxLength="300" /></label>
      </div>
      <div className="attendance-actions">
        <button className="btn btn-primary" disabled={busy}>{t('attendance.saveCorrection')}</button>
        <button className="btn" type="button" onClick={onClose}>{t('attendance.close')}</button>
      </div>
      <Notice error={error} />
    </form>
  );
}

function History({ shiftPath, entry, onClose }) {
  const { t, locale } = useLocale();
  const { data, error } = useAttendanceRead(shiftPath + '/entries/' + entry.entry_id + '/history');
  return (
    <div>
      <div className="attendance-actions">
        <h3>{t('attendance.history')} · {entry.employee_name}</h3>
        <button className="btn btn-sm" type="button" onClick={onClose}>{t('attendance.close')}</button>
      </div>
      <Notice error={error} loading={!data} />
      {data && (data.history.length ? <ul>{data.history.map((change) => <li key={change.correction_id}>
        <strong>{change.actor_name}</strong> · {attendanceTime(change.changed_at, locale)} · {change.reason}
        <div>{t('attendance.before')}: {attendanceTime(change.before_in, locale)} → {attendanceTime(change.before_out, locale)}</div>
        <div>{t('attendance.after')}: {attendanceTime(change.after_in, locale)} → {attendanceTime(change.after_out, locale)}</div>
      </li>)}</ul> : <p>{t('attendance.empty')}</p>)}
    </div>
  );
}

function ShiftDetail({ shift, onCancelled }) {
  const { t, locale } = useLocale();
  const [revision, setRevision] = useState(0);
  const [qr, setQr] = useState(false);
  const [edit, setEdit] = useState(null);
  const [history, setHistory] = useState(null);
  const [cancel, setCancel] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const path = '/shifts/' + shift.shift_id;
  const result = useAttendanceRead(path + '/entries', revision);
  const refresh = () => setRevision((value) => value + 1);
  const entries = result.data?.entries;

  async function cancelShift() {
    setBusy(true);
    setError('');
    try {
      await attendanceRequest(path + '/cancel', {});
      setCancel(false);
      setQr(false);
      onCancelled();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card attendance-card">
      <h2 className="card-title">{shift.name}</h2>
      <p>{attendanceTime(shift.starts_at, locale)} → {attendanceTime(shift.ends_at, locale)}</p>
      <div className="attendance-actions">
        {!shift.cancelled_at && <>
          <button type="button" className="btn btn-primary" disabled={!shift.is_active} onClick={() => setQr(!qr)}>{t(qr ? 'attendance.hideQr' : 'attendance.showQr')}</button>
          <button type="button" className="btn" onClick={() => setEdit({ entry: null })}>{t('attendance.addMissing')}</button>
          {entries?.length === 0 && <button type="button" className="btn" onClick={() => setCancel(!cancel)}>{t('attendance.cancelShift')}</button>}
        </>}
        <button type="button" className="btn" onClick={() => { setEdit(null); refresh(); }}>{t('attendance.refresh')}</button>
      </div>
      {shift.cancelled_at && <p>{t('attendance.cancelled')}</p>}
      {cancel && <p>{t('attendance.confirmCancel')} <button className="btn" type="button" disabled={busy} onClick={cancelShift}>{t('attendance.confirm')}</button></p>}
      <Notice error={error || result.error} loading={!result.data} />
      {qr && !shift.cancelled_at && <Kiosk shiftPath={path} />}
      {edit && entries && <CorrectionForm key={edit.entry?.entry_id ?? 'new'} entry={edit.entry}
        employees={result.data.employees.filter((employee) => !entries.some((entry) => entry.employee_id === employee.employee_id))}
        shiftPath={path} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); setHistory(null); refresh(); }} />}
      {entries && <Entries entries={entries} onEdit={edit ? undefined : (entry) => setEdit({ entry })} onHistory={setHistory} />}
      {history && <History shiftPath={path} entry={history} onClose={() => setHistory(null)} />}
    </section>
  );
}

function Manage({ canPayroll }) {
  const { t, locale } = useLocale();
  const [today] = useState(() => vietnamLocal(new Date()).slice(0, 10));
  const [warehouseId, setWarehouseId] = useState('');
  const [from, setFrom] = useState(today);
  const [to, setTo] = useState(today);
  const [creating, setCreating] = useState(false);
  const [selected, setSelected] = useState(null);
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState('');
  const [exporting, setExporting] = useState(false);
  const [showPayroll, setShowPayroll] = useState(false);
  const warehouses = useAttendanceRead('/warehouses');
  const warehouse = warehouses.data?.warehouses.find((item) => String(item.warehouse_id) === warehouseId)
    ?? warehouses.data?.warehouses[0];
  const query = warehouse && from && to ? '?' + new URLSearchParams({
    warehouse_id: warehouse.warehouse_id, from, to,
  }) : '';
  const shifts = useAttendanceRead(query ? '/shifts' + query : null, revision);
  const shift = shifts.data?.shifts.find((item) => item.shift_id === selected);

  async function download() {
    setExporting(true);
    setError('');
    try {
      const file = await attendanceRequest('/entries.csv' + query);
      const url = URL.createObjectURL(file);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'attendance.csv';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch (err) {
      setError(err.message);
    } finally {
      setExporting(false);
    }
  }

  function saved(newShift) {
    const date = vietnamLocal(newShift.starts_at).slice(0, 10);
    setFrom(date);
    setTo(date);
    setSelected(newShift.shift_id);
    setCreating(false);
    setRevision((value) => value + 1);
  }

  return (
    <Fragment>
      <section className="card attendance-card">
        <h2 className="card-title">{t('nav.attendanceManage')}</h2>
        <p>{t('attendance.timezone')}</p>
        <Notice error={warehouses.error} loading={!warehouses.data} />
        {warehouses.data && !warehouse && <p>{t('attendance.noWarehouse')}</p>}
        {warehouse && <div className="attendance-fields">
          <label>{t('attendance.warehouse')}<select className="form-input" value={warehouse.warehouse_id} onChange={(event) => {
            setWarehouseId(event.target.value); setCreating(false); setSelected(null);
          }}>
            {warehouses.data.warehouses.map((item) => <option value={item.warehouse_id} key={item.warehouse_id}>{item.warehouse_code} · {item.warehouse_name}</option>)}
          </select></label>
          <label>{t('attendance.from')}<input className="form-input" type="date" value={from} max={to || undefined} onChange={(event) => setFrom(event.target.value)} /></label>
          <label>{t('attendance.to')}<input className="form-input" type="date" value={to} min={from || undefined} onChange={(event) => setTo(event.target.value)} /></label>
          <button className="btn btn-primary" type="button" disabled={!warehouse.is_active} onClick={() => setCreating(!creating)}>{t('attendance.newShift')}</button>
          <button className="btn" type="button" disabled={!query || exporting || !!shifts.error} onClick={download}>{t('attendance.export')}</button>
          {canPayroll && <button className="btn" type="button" aria-expanded={showPayroll} onClick={() => setShowPayroll(!showPayroll)}>
            {t('attendance.payroll.title')}
          </button>}
        </div>}
        <Notice error={error || shifts.error} loading={!!query && !shifts.data} />
        {shifts.data && (shifts.data.shifts.length ? <div className="attendance-table"><table>
          <thead><tr>{['shift', 'start', 'end', 'actions'].map((label) => <th key={label} scope="col">{t('attendance.' + label)}</th>)}</tr></thead>{/* i18n-ignore */}
          <tbody>{shifts.data.shifts.map((item) => <tr key={item.shift_id}>
            <td>{item.name}{item.cancelled_at && ' · ' + t('attendance.cancelled')}</td>
            <td>{attendanceTime(item.starts_at, locale)}</td><td>{attendanceTime(item.ends_at, locale)}</td>
            <td><button className="btn btn-sm" type="button" aria-expanded={item.shift_id === selected}
              onClick={() => setSelected(item.shift_id === selected ? null : item.shift_id)}>{t('attendance.details')}</button></td>
          </tr>)}</tbody>
        </table></div> : <p>{t('attendance.empty')}</p>)}
      </section>
      {creating && warehouse && <ShiftForm warehouse={warehouse.warehouse_id} onSaved={saved} onClose={() => setCreating(false)} />}
      {shift && <ShiftDetail key={shift.shift_id} shift={shift} onCancelled={() => setRevision((value) => value + 1)} />}
      {canPayroll && showPayroll && warehouse && <AttendancePayroll key={warehouse.warehouse_id}
        warehouse={warehouse.warehouse_id} range={query} today={today} periodStart={from} periodEnd={to} />}
    </Fragment>
  );
}

export default function Attendance() {
  const { t } = useLocale();
  const { user } = useAuth();
  const { data, error } = useAttendanceRead('/access');
  return (
    <>
      <PageHeader title={t('nav.attendance')} />
      <Notice error={error || (data && !data.punch && !data.manage ? 'attendance_forbidden' : '')} loading={!data} />
      {data?.manage && <Manage canPayroll={user?.role === 'ADMIN'} />}
      {data?.punch && <MyTime />}
    </>
  );
}
