import { useEffect, useRef, useState } from 'react';
import { api } from '../api.js';
import { useLocale } from '../i18n/locale.jsx';
import { newRequestId } from '../utils/requestId.js';
import './rmaDiscrepancies.css';

const labels = {
  short: 'rmaDiscrepancies.short',
  over: 'rmaDiscrepancies.over',
  damaged: 'rmaDiscrepancies.damaged',
  pending: 'rmaDiscrepancies.pending',
  close_short: 'rmaDiscrepancies.close_short',
  return_extra: 'rmaDiscrepancies.return_extra',
  keep_quarantined: 'rmaDiscrepancies.keep_quarantined',
  dismiss: 'rmaDiscrepancies.dismiss',
};

export default function RmaDiscrepancies({ soId, lines, onChanged }) {
  const { t } = useLocale();
  const [rows, setRows] = useState(null);
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notes, setNotes] = useState({});
  const attempt = useRef(null);
  const base = `/admin/sales-orders/${soId}/rma-discrepancies`;

  async function load(signal) {
    const response = await api.get(base, { signal });
    if (!response?.ok) throw new Error('rmaDiscrepancies.error');
    const data = await response.json();
    if (!signal?.aborted) setRows(data.discrepancies);
  }

  useEffect(() => {
    if (!show) return;
    const controller = new AbortController();
    load(controller.signal).catch(() => {
      if (!controller.signal.aborted) setError('rmaDiscrepancies.error');
    });
    return () => controller.abort();
  }, [show, base]); // eslint-disable-line react-hooks/exhaustive-deps

  async function write(path, body) {
    setBusy(true);
    setError('');
    try {
      const response = await api.post(base + path, body);
      if (!response?.ok) {
        const data = await response?.json().catch(() => null);
        setError(data?.error === 'rma_discrepancy_quantity' ? 'rmaDiscrepancies.quantityError' : 'rmaDiscrepancies.error');
        return false;
      }
      await Promise.all([load(), onChanged()]);
      return true;
    } catch {
      setError('rmaDiscrepancies.error');
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function report(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    const body = { ...values, so_line_id: Number(values.so_line_id), quantity: Number(values.quantity) };
    const key = JSON.stringify(body);
    if (attempt.current?.key !== key) attempt.current = { key, id: newRequestId() };
    if (await write('', { ...body, request_id: attempt.current.id })) {
      attempt.current = null;
      form.reset();
    }
  }

  return (
    <section className="section rma-discrepancies">
      <button className="btn" type="button" aria-expanded={show} disabled={busy} onClick={() => setShow(!show)}>
        {t('rmaDiscrepancies.title')}
      </button>
      {show && <div className="rma-discrepancies-body">
        {error && <p className="form-error" role="alert">{t(error)}</p>}
        <form className="rma-discrepancies-card" onSubmit={report}>
          <fieldset disabled={busy}>
            <div className="rma-discrepancies-fields">
              <label className="form-group">{t('common.sku')}
                <select className="form-input" required name="so_line_id">
                  {lines.map((line) => <option value={line.so_line_id} key={line.so_line_id}>{line.sku}</option>)}
                </select>
              </label>
              <label className="form-group">{t('rmaDiscrepancies.kind')}
                <select className="form-input" name="kind">
                  <option value="short">{t('rmaDiscrepancies.short')}</option>
                  <option value="over">{t('rmaDiscrepancies.over')}</option>
                  <option value="damaged">{t('rmaDiscrepancies.damaged')}</option>
                </select>
              </label>
              <label className="form-group">{t('rmaDiscrepancies.quantity')}
                <input className="form-input" name="quantity" type="number" required min="1" max="1000000" />
              </label>
              <label className="form-group">{t('rmaDiscrepancies.note')}
                <input className="form-input" name="note" required maxLength={500} />
              </label>
            </div>
            <button type="submit" className="btn btn-primary">{t('rmaDiscrepancies.report')}</button>
          </fieldset>
        </form>
        {rows?.map((row) => (
          <section key={row.discrepancy_id} className="rma-discrepancies-card">
            <div className="rma-discrepancies-heading">
              <strong>{row.sku} · {t(labels[row.kind])} × {row.quantity}</strong>
              <span className={`tag ${row.decision ? 'tag-success' : 'tag-warning'}`}>{t(labels[row.decision] || labels.pending)}</span>
            </div>
            <p>{row.reported_name} · {row.note}</p>
            {row.decision_note && <p>{row.reviewed_name} · {row.decision_note}</p>}
            {row.can_review && <>
              <label className="form-group">{t('rmaDiscrepancies.reviewNote')}
                <input className="form-input" maxLength={500} value={notes[row.discrepancy_id] || ''} disabled={busy}
                  onChange={(event) => setNotes((current) => ({ ...current, [row.discrepancy_id]: event.target.value }))} />
              </label>
              <div className="rma-discrepancies-actions">{[row.approve_as, 'dismiss'].map((decision) => (
                <button type="button" className={decision === row.approve_as ? 'btn btn-primary' : 'btn'} key={decision} disabled={busy || !notes[row.discrepancy_id]?.trim()}
                  onClick={() => write(`/${row.discrepancy_id}/review`, { decision, note: notes[row.discrepancy_id].trim() })}>
                  {t(labels[decision])}
                </button>
              ))}</div>
            </>}
          </section>
        ))}
      </div>}
    </section>
  );
}
