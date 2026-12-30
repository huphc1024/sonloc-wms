import { useState } from 'react';
import { useLocale } from '../i18n/locale.jsx';
import { attendanceRequest, useAttendanceRead } from './attendanceClient.js';

const fields = [
  'employee_name', 'worked_minutes', 'overtime_minutes', 'unrated_minutes', 'regular_pay_vnd', 'overtime_pay_vnd',
  'allowances_vnd', 'deductions_vnd', 'open_shifts', 'estimated_vnd',
];
const moneyFields = new Set(['regular_pay_vnd', 'overtime_pay_vnd', 'allowances_vnd', 'deductions_vnd', 'estimated_vnd']);

function csvCell(value) {
  let text = String(value ?? '');
  if (/^[\t\r\n]/.test(text) || /^[=+@-]/.test(text.trimStart())) text = "'" + text;
  return '"' + text.replaceAll('"', '""') + '"';
}

export default function AttendancePayroll({ warehouse, range, today, periodStart, periodEnd }) {
  const { t, locale } = useLocale();
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [saved, setSaved] = useState(false);
  const [closeError, setCloseError] = useState('');
  const ratesPath = `/payroll/rates?warehouse_id=${warehouse}`;
  const adjustmentsPath = `/payroll/adjustments?warehouse_id=${warehouse}`;
  const rates = useAttendanceRead(ratesPath, revision);
  const report = useAttendanceRead(range ? '/payroll' + range : null, revision);
  const money = new Intl.NumberFormat(locale, { style: 'currency', currency: 'VND' });
  const labels = fields.map((key) => t(`attendance.payroll.${key}`));

  async function saveRate(event) {
    event.preventDefault();
    const form = Object.fromEntries(new FormData(event.currentTarget));
    setBusy(true);
    setError(false);
    setSaved(false);
    try {
      await attendanceRequest(ratesPath, {
        ...form,
        hourly_vnd: Number(form.hourly_vnd),
        overtime_multiplier: Number(form.overtime_multiplier),
      });
      setSaved(true);
      setRevision((value) => value + 1);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  async function saveAdjustment(event) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = Object.fromEntries(new FormData(formElement));
    setBusy(true);
    setError(false);
    setSaved(false);
    try {
      await attendanceRequest(adjustmentsPath, { ...form, amount_vnd: Number(form.amount_vnd) });
      formElement.reset();
      setSaved(true);
      setRevision((value) => value + 1);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  function download() {
    const rows = report.data.employees.map((employee) => fields.map((key) => employee[key]));
    const csv = [labels, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob(['\uFEFF', csv], { type: 'text/csv;charset=UTF-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = report.data.closure ? 'payroll-final.csv' : 'payroll-estimate.csv';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 0);
  }

  async function closePayroll() {
    setBusy(true);
    setCloseError('');
    try {
      await attendanceRequest(`/payroll/close?warehouse_id=${warehouse}`, {
        period_start: periodStart,
        period_end: periodEnd,
      });
      setRevision((value) => value + 1);
    } catch (err) {
      setCloseError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const closure = report.data?.closure;
  const canClose = report.data?.employees.length > 0 && report.data.employees.every((row) => (
    row.open_shifts === 0 && row.unrated_minutes === 0 && row.estimated_vnd != null && row.estimated_vnd >= 0
  ));

  return (
    <section className="card attendance-card attendance-payroll">
      <div className="attendance-payroll-heading">
        <div>
          <h2 className="card-title">{t('attendance.payroll.title')}</h2>
          <p>{t('attendance.payroll.basis')}</p>
        </div>
        {report.data && <div className="attendance-payroll-actions">
          {closure && <span className="attendance-payroll-closed-badge">{t('attendance.payroll.closed')}</span>}
          <button type="button" className="btn" disabled={!report.data.employees.length} onClick={download}>
            {t(closure ? 'attendance.payroll.export_final' : 'attendance.payroll.export')}
          </button>
          {!closure && <button type="button" className="btn btn-primary" disabled={!canClose || busy}
            onClick={() => {
              if (window.confirm(`${t('attendance.payroll.close_confirm')}\n${periodStart} – ${periodEnd}`)) closePayroll();
            }}>
            {t('attendance.payroll.close')}
          </button>}
        </div>}
      </div>
      {(error || rates.error || report.error) && <p role="alert">{t('attendance.payroll.error')}</p>}
      {closeError && <p role="alert">{t(`attendance.payroll.close_error.${closeError}`, t('attendance.payroll.close_failed'))}</p>}
      {saved && <p role="status">{t('attendance.payroll.saved')}</p>}
      {closure && <div className="attendance-payroll-closure" role="status">
        <strong>{t('attendance.payroll.closed')}</strong>
        <span>{closure.period_start} – {closure.period_end}</span>
        <span>{t('attendance.payroll.closed_by')}: {closure.closed_by_name}</span>
        <span>{t('attendance.payroll.closed_at')}: {new Date(closure.closed_at).toLocaleString(locale)}</span>
        <span>{t('attendance.payroll.closed_total')}: {money.format(closure.total_payroll_vnd)}</span>
      </div>}
      {!closure && report.data && !canClose && <p className="attendance-payroll-close-hint">
        {t('attendance.payroll.close_requirements')}
      </p>}
      {report.data && <div className="attendance-table"><table>
        <thead><tr>{labels.map((label) => <th key={label} scope="col">{label}</th>)}</tr></thead>
        <tbody>{report.data.employees.map((row) => (
          <tr key={row.employee_id} className="attendance-payroll-total-row">
            {fields.map((key) => <td key={key}>{moneyFields.has(key) && row[key] != null ? money.format(row[key]) : row[key] ?? '—'}</td>)}
          </tr>
        ))}</tbody>
      </table></div>}
      <div className="attendance-payroll-tools">
        <details>
          <summary>{t('attendance.payroll.rate_setup')}</summary>
          <form onSubmit={saveRate} className="attendance-fields">
            <label>{t('attendance.employee')}<select name="employee_id" required className="form-input" defaultValue="">
              <option value="">{t('attendance.chooseEmployee')}</option>
              {rates.data?.employees.map((row) => <option key={row.employee_id} value={row.employee_id}>{row.employee_name}</option>)}
            </select></label>
            <label>{t('attendance.payroll.effective')}<input name="effective_on" type="date" required className="form-input" defaultValue={today} /></label>
            <label>{t('attendance.payroll.rate')}<input name="hourly_vnd" type="number" min="0" max="999999999" required className="form-input" /></label>
            <label>{t('attendance.payroll.overtime_multiplier')}<input name="overtime_multiplier" type="number" min="1" max="3" step="0.05" required className="form-input" defaultValue="1.5" /></label>
            <button type="submit" className="btn" disabled={busy}>{t('attendance.payroll.save')}</button>
          </form>
          {rates.data?.rates.length > 0 && <div className="attendance-table"><table>
            <thead><tr>
              <th scope="col">{t('attendance.employee')}</th>
              <th scope="col">{t('attendance.payroll.effective')}</th>
              <th scope="col">{t('attendance.payroll.rate')}</th>
              <th scope="col">{t('attendance.payroll.overtime_multiplier')}</th>
            </tr></thead>
            <tbody>{rates.data.rates.map((row) => <tr key={`${row.employee_id}:${row.effective_on}`}>
              <td>{row.employee_name || row.employee_id}</td><td>{row.effective_on}</td>
              <td>{money.format(row.hourly_vnd)}</td><td>{row.overtime_multiplier}×</td>
            </tr>)}</tbody>
          </table></div>}
        </details>
        <details>
          <summary>{t('attendance.payroll.adjustments')}</summary>
          <form onSubmit={saveAdjustment} className="attendance-fields">
            <label>{t('attendance.employee')}<select name="employee_id" required className="form-input" defaultValue="">
              <option value="">{t('attendance.chooseEmployee')}</option>
              {rates.data?.employees.map((row) => <option key={row.employee_id} value={row.employee_id}>{row.employee_name}</option>)}
            </select></label>
            <label>{t('attendance.payroll.adjustment_date')}<input name="effective_on" type="date" required className="form-input" defaultValue={today} /></label>
            <label>{t('attendance.payroll.adjustment_kind')}<select name="kind" className="form-input" defaultValue="allowance">
              <option value="allowance">{t('attendance.payroll.allowance')}</option>
              <option value="deduction">{t('attendance.payroll.deduction')}</option>
            </select></label>
            <label>{t('attendance.payroll.adjustment_label')}<input name="label" required maxLength="120" className="form-input" /></label>
            <label>{t('attendance.payroll.adjustment_amount')}<input name="amount_vnd" type="number" min="1" max="999999999" required className="form-input" /></label>
            <button type="submit" className="btn" disabled={busy}>{t('attendance.payroll.addAdjustment')}</button>
          </form>
          {report.data?.employees.some((row) => row.adjustments?.length) && <div className="attendance-table"><table>
            <thead><tr>
              <th scope="col">{t('attendance.employee')}</th>
              <th scope="col">{t('attendance.payroll.adjustment_date')}</th>
              <th scope="col">{t('attendance.payroll.adjustment_kind')}</th>
              <th scope="col">{t('attendance.payroll.adjustment_label')}</th>
              <th scope="col">{t('attendance.payroll.adjustment_amount')}</th>
            </tr></thead>
            <tbody>{report.data.employees.flatMap((row) => (row.adjustments || []).map((adjustment, index) => (
              <tr key={`${row.employee_id}:${adjustment.effective_on}:${index}`}>
                <td>{row.employee_name}</td><td>{adjustment.effective_on}</td>
                <td>{t(`attendance.payroll.${adjustment.kind}`)}</td><td>{adjustment.label}</td>
                <td>{money.format(adjustment.amount_vnd)}</td>
              </tr>
            )))}</tbody>
          </table></div>}
        </details>
      </div>
    </section>
  );
}
