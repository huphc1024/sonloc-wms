import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api.js';
import DataTable from '../components/DataTable.jsx';
import Pagination from '../components/Pagination.jsx';
import usePagedList from '../hooks/usePagedList.js';
import { useLocale } from '../i18n/locale.jsx';
import { formatDateTime } from '../utils/format.js';

function submissionId() {
  if (globalThis.crypto.randomUUID) return globalThis.crypto.randomUUID();
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-');
}

export default function OrderRequests() {
  const { t } = useLocale();
  const [warehouses, setWarehouses] = useState(null);
  const [warehouse, setWarehouse] = useState('');
  const [address, setAddress] = useState('');
  const [memo, setMemo] = useState('');
  const [lines, setLines] = useState([{ id: 0, sku: '', quantity: '1' }]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [sent, setSent] = useState(false);
  const nextLine = useRef(1);
  const attempt = useRef(null);
  const list = usePagedList('/order-requests', 'requests');

  useEffect(() => {
    const controller = new AbortController();
    api.get('/order-requests/warehouses', { signal: controller.signal })
      .then(async (response) => {
        if (!response?.ok) throw new Error();
        const data = await response.json();
        if (!controller.signal.aborted) setWarehouses(data.warehouses);
      }).catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, []);

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(false);
    setSent(false);
    const body = { warehouse_id: Number(warehouse), ship_address: address.trim(), memo: memo.trim(),
      lines: lines.map(({ sku, quantity }) => ({ sku: sku.trim(), quantity: Number(quantity) })) };
    try {
      const fingerprint = JSON.stringify(body);
      if (attempt.current?.fingerprint !== fingerprint) attempt.current = { fingerprint, id: submissionId() };
      const response = await api.post('/order-requests', { ...body, submission_id: attempt.current.id });
      if (!response?.ok) throw new Error();
      attempt.current = null;
      setSent(true);
      setAddress('');
      setMemo('');
      setLines([{ id: nextLine.current++, sku: '', quantity: '1' }]);
      if (list.page === 1) await list.reload();
      else list.setPage(1);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  function editLine(id, field, value) {
    setLines((current) => current.map((line) => line.id === id ? { ...line, [field]: value } : line));
  }

  const columns = [
    { key: 'request_id', label: t('orderRequests.id'), mono: true },
    { key: 'warehouse_code', label: t('inventory.col.warehouse') },
    { key: 'created_at', label: t('orders.list.orderDate'), render: (row) => formatDateTime(row.created_at) },
    { key: 'status', label: t('orders.list.status'), render: (row) => t(`orderRequests.status.${row.status}`) },
    { key: 'review_note', label: t('orderRequests.reviewNote') },
    { key: 'so_number', label: t('orders.list.soNumber'), render: (row) => row.so_number
      ? <Link to={`/orders/${encodeURIComponent(row.so_number)}`}>{row.so_number}</Link> : '—' },
  ];

  return (
    <div className="page">
      <div className="page-head"><h1>{t('orderRequests.title')}</h1></div>
      {error && <p className="alert alert-danger" role="alert">{t('orderRequests.error')}</p>}
      {sent && <p className="alert" role="status">{t('orderRequests.sent')}</p>}
      {warehouses?.length === 0 && <p role="status">{t('orderRequests.noWarehouse')}</p>}
      {warehouses?.length > 0 && <form className="card" onSubmit={submit}>
        <fieldset disabled={busy}>
          <legend>{t('orderRequests.new')}</legend>
          <label>{t('inventory.col.warehouse')}
            <select className="form-input" required value={warehouse} onChange={(event) => setWarehouse(event.target.value)}>
              <option value="">{t('orderRequests.selectWarehouse')}</option>
              {warehouses.map((row) => <option key={row.warehouse_id} value={row.warehouse_id}>{row.warehouse_name}</option>)}
            </select>
          </label>
          <label>{t('orderRequests.address')}
            <input className="form-input" required maxLength={500} value={address} onChange={(event) => setAddress(event.target.value)} />
          </label>
          <label>{t('orderRequests.memo')}
            <textarea className="form-input" maxLength={1000} value={memo} onChange={(event) => setMemo(event.target.value)} />
          </label>
          {lines.map((line) => (
            <div className="page-head" key={line.id}>
              <label>{t('inventory.col.sku')}
                <input className="form-input" required maxLength={100} value={line.sku}
                  onChange={(event) => editLine(line.id, 'sku', event.target.value)} />
              </label>
              <label>{t('orderRequests.quantity')}
                <input className="form-input" type="number" required min="1" max="1000000" value={line.quantity}
                  onChange={(event) => editLine(line.id, 'quantity', event.target.value)} />
              </label>
              <button type="button" className="btn" disabled={lines.length === 1}
                onClick={() => setLines((current) => current.filter((row) => row.id !== line.id))}>{t('orderRequests.remove')}</button>
            </div>
          ))}
          <button type="button" className="btn" disabled={lines.length >= 50} onClick={() => {
            const id = nextLine.current++;
            setLines((current) => [...current, { id, sku: '', quantity: '1' }]);
          }}>{t('orderRequests.add')}</button>{' '}
          <button type="submit" className="btn btn-primary">{t('orderRequests.submit')}</button>
        </fieldset>
      </form>}
      <div className="card">
        {list.error && <div className="alert alert-danger" role="alert">{list.error}</div>}
        <DataTable columns={columns} rows={list.rows} rowKey={(row) => row.request_id} loading={list.loading} />
        <Pagination page={list.page} pageSize={list.pageSize} total={list.total} onChange={list.setPage} />
      </div>
    </div>
  );
}
