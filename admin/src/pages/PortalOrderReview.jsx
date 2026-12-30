import { useEffect, useState } from 'react';
import { api } from '../api.js';
import Modal from '../components/Modal.jsx';
import { useLocale } from '../i18n/locale.jsx';

const path = '/admin/sales-orders/portal-requests';

export default function PortalOrderReview({ onClose, onApproved }) {
  const { t } = useLocale();
  const [rows, setRows] = useState(null);
  const [notes, setNotes] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function load(signal) {
    try {
      const response = await api.get(path, { signal });
      if (!response?.ok) throw new Error();
      const data = await response.json();
      if (!signal?.aborted) setRows(data.requests);
    } catch {
      if (!signal?.aborted) setError('portalOrderReview.loadError');
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, []);

  async function review(row, action) {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const response = await api.post(`${path}/${row.request_id}/review`, { action, note: notes[row.request_id]?.trim() || '' });
      if (!response?.ok) {
        if (response?.status === 409) await load();
        throw new Error();
      }
      await load();
      if (action === 'approve') onApproved();
    } catch {
      setError('portalOrderReview.saveError');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={t('portalOrderReview.title')} size="wide" onClose={() => { if (!busy) onClose(); }}>
      {error && <p className="form-error" role="alert">{t(error)}</p>}
      {!rows && !error && <p role="status">{t('common.loading')}</p>}
      {rows?.length === 0 && <p>{t('portalOrderReview.empty')}</p>}
      {rows?.map((row) => (
        <section className="section" key={row.request_id}>
          <h3>{row.customer_name} · {row.warehouse_code} · #{row.request_id}</h3>
          <p>{row.ship_address}</p>
          {row.memo && <p>{row.memo}</p>}
          <ul>{row.lines.map((line) => <li key={line.item_id}>{line.sku} × {line.quantity}</li>)}</ul>
          <label className="form-group">{t('portalOrderReview.note')}
            <input className="form-input" maxLength={500} disabled={busy} value={notes[row.request_id] || ''}
              onChange={(event) => setNotes((previous) => ({ ...previous, [row.request_id]: event.target.value }))} />
          </label>
          <button type="button" className="btn btn-primary" disabled={busy}
            onClick={() => review(row, 'approve')}>{t('portalOrderReview.approve')}</button>{' '}
          <button type="button" className="btn" disabled={busy || !notes[row.request_id]?.trim()}
            onClick={() => review(row, 'reject')}>{t('portalOrderReview.reject')}</button>
        </section>
      ))}
    </Modal>
  );
}
