import { Fragment, useState, useEffect, useMemo, useRef } from 'react';
import { api } from '../api.js';
import DataTable from '../components/DataTable.jsx';
import PageHeader from '../components/PageHeader.jsx';
import Modal from '../components/Modal.jsx';
import StatusTag from '../components/StatusTag.jsx';
import { useLocale } from '../i18n/locale.jsx';

// v1.8.0 (#294) admin UI for transfer orders. Mirrors SalesOrders.jsx
// single-file pattern (DataTable list + click-to-detail modal +
// inline action modals) so the codebase stays uniform.

const STATUS_OPTIONS = [
  'All', 'OPEN', 'PARTIALLY_PICKED', 'AWAITING_APPROVAL',
  'APPROVED', 'CLOSED', 'CANCELLED',
];

const APPROVAL_STATUS_OPTIONS = ['PENDING', 'APPROVED', 'REJECTED'];

const RECEIPT_MODAL_SIZE = 'wide';
const RECEIPT_FIELDS = ['good_qty', 'damaged_qty', 'excess_qty'];
const EXCEPTION_RESOLUTIONS = {
  short: ['write_off', 'keep_waiting'],
  over: ['accept_extra', 'reject_extra'],
  damaged: ['keep_quarantined'],
};

function newReceiptKey() {
  if (globalThis.crypto.randomUUID) return globalThis.crypto.randomUUID();
  // getRandomValues is also available when Admin is served over LAN HTTP.
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-');
}

function parseCsv(text) {
  // Lightweight client-side CSV parse mirroring Imports.jsx behaviour.
  // First non-empty row is the header; subsequent rows map values into
  // an object keyed by header column. Trims whitespace; permits quoted
  // values for fields containing commas.
  const rows = [];
  const lines = text.replace(/\r\n/g, '\n').replace(/\r/g, '\n').split('\n');
  let header = null;
  for (const raw of lines) {
    const line = raw.trim();
    if (!line) continue;
    const cells = [];
    let cur = '';
    let inQuotes = false;
    for (let i = 0; i < line.length; i++) {
      const c = line[i];
      if (c === '"') {
        inQuotes = !inQuotes;
      } else if (c === ',' && !inQuotes) {
        cells.push(cur.trim());
        cur = '';
      } else {
        cur += c;
      }
    }
    cells.push(cur.trim());
    if (!header) {
      header = cells;
    } else {
      const row = {};
      header.forEach((h, idx) => { row[h] = cells[idx] ?? ''; });
      rows.push(row);
    }
  }
  return { header, rows };
}

function downloadShortageCsv(shortages) {
  const headers = ['sku', 'requested_qty', 'available_qty', 'committed_qty', 'shortfall'];
  const lines = [headers.join(',')];
  for (const s of shortages) {
    lines.push(headers.map((h) => String(s[h] ?? '')).join(','));
  }
  const blob = new Blob([lines.join('\n')], { type: 'text/csv' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `to-shortages-${new Date().toISOString().slice(0, 19).replace(/[:T-]/g, '')}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

export default function TransferOrders() {
  const { t } = useLocale();
  const [orders, setOrders] = useState([]);
  const [pagination, setPagination] = useState(null);
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState('All');
  const [warehouses, setWarehouses] = useState([]);
  const [sourceFilter, setSourceFilter] = useState('');
  const [destFilter, setDestFilter] = useState('');

  const [selected, setSelected] = useState(null);  // detail modal TO
  const [detailLines, setDetailLines] = useState([]);
  const [detailApprovals, setDetailApprovals] = useState([]);
  const [receiptExceptions, setReceiptExceptions] = useState([]);
  const [actionError, setActionError] = useState('');
  const [receiving, setReceiving] = useState(false);
  const [receiptDraft, setReceiptDraft] = useState({});
  const [closeShort, setCloseShort] = useState(false);
  const [exceptionDraft, setExceptionDraft] = useState(null);
  const [receiptBusy, setReceiptBusy] = useState(false);
  const [receiptNeedsRefresh, setReceiptNeedsRefresh] = useState(false);
  const receiptKeys = useRef(new Map());

  const [importing, setImporting] = useState(false);
  const [importForm, setImportForm] = useState({
    source_warehouse_code: '', destination_warehouse_code: '', notes: '',
  });
  const [importRows, setImportRows] = useState([]);
  const [importErrors, setImportErrors] = useState([]);
  const [importMessage, setImportMessage] = useState('');

  const [shortageState, setShortageState] = useState(null);
  // shortageState shape: { to_id, to_number, shortages: [...] }

  const [rejectingApprovalId, setRejectingApprovalId] = useState(null);
  const [rejectionReason, setRejectionReason] = useState('');

  useEffect(() => { loadOrders(); }, [page, statusFilter, sourceFilter, destFilter]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { loadWarehouses(); }, []);

  async function loadWarehouses() {
    const res = await api.get('/admin/warehouses', { silentPermissionDenied: true });
    if (res?.ok) {
      const data = await res.json();
      setWarehouses(data.warehouses || data || []);
    }
  }

  async function loadOrders() {
    const qp = new URLSearchParams({ page: String(page), per_page: '50' });
    if (statusFilter !== 'All') qp.set('status', statusFilter);
    if (sourceFilter) qp.set('source_warehouse_id', sourceFilter);
    if (destFilter) qp.set('destination_warehouse_id', destFilter);
    const res = await api.get(`/admin/transfer-orders?${qp}`);
    if (res?.ok) {
      const data = await res.json();
      setOrders(data.transfer_orders || []);
      setPagination({ page: data.page, pages: data.pages, total: data.total });
    }
  }

  async function loadDetail(toId) {
    const res = await api.get(`/admin/transfer-orders/${toId}`);
    if (!res?.ok) return false;
    const data = await res.json();
    setSelected(data.transfer_order);
    setDetailLines(data.lines || []);
    setDetailApprovals(data.approvals || []);
    setReceiptExceptions(data.receipt_exceptions || []);
    return true;
  }

  function resetReceiptDrafts() {
    setReceiptDraft({});
    setCloseShort(false);
    setExceptionDraft(null);
  }

  async function viewTO(to) {
    if (!await loadDetail(to.to_id)) return;
    resetReceiptDrafts();
    setReceiptNeedsRefresh(false);
    setActionError('');
  }

  async function refreshDetail() {
    if (!selected) return false;
    const refreshed = await loadDetail(selected.to_id);
    loadOrders();
    return refreshed;
  }

  async function refreshReceiptDetail(conflict = false) {
    try {
      if (await refreshDetail()) {
        resetReceiptDrafts();
        setReceiptNeedsRefresh(false);
        setActionError(conflict ? t('transferOrders.receiptConflict') : '');
        return;
      }
    } catch {
      // Keep receipt actions disabled until the displayed quantities are current.
    }
    setActionError(t('transferOrders.receiptRefreshFailed'));
  }

  async function runReceiptAction(path, body, errorKey, fingerprint) {
    if (receiptBusy || receiptNeedsRefresh) return;
    setActionError('');
    setReceiptBusy(true);
    try {
      const response = await api.post(`/admin/transfer-orders/${selected.to_id}/${path}`, body);
      const conflict = response?.status === 409;
      if (response?.ok || conflict) {
        if (fingerprint) receiptKeys.current.delete(fingerprint);
        setReceiptNeedsRefresh(true);
        await refreshReceiptDetail(conflict);
      } else {
        setActionError(t(errorKey));
      }
    } catch {
      setActionError(t(errorKey));
    } finally {
      setReceiptBusy(false);
    }
  }

  function submitReceipt(event) {
    event.preventDefault();
    if (receiptBusy || receiptNeedsRefresh || !selected.can_receive) return;
    const invalidInput = Array.from(event.currentTarget.elements).find((input) => input.validity?.badInput);
    if (invalidInput) {
      invalidInput.reportValidity();
      return;
    }
    const lines = [];
    for (const line of detailLines) {
      const quantities = Object.fromEntries(RECEIPT_FIELDS.map((field) => [
        field, Number(receiptDraft[line.to_line_id]?.[field] || 0),
      ]));
      if (Object.values(quantities).some((qty) => !Number.isSafeInteger(qty) || qty < 0)
          || quantities.good_qty + quantities.damaged_qty > line.remaining_qty) {
        setActionError(t('transferOrders.receiptQtyInvalid', { sku: line.sku }));
        return;
      }
      if (Object.values(quantities).some((qty) => qty > 0)) {
        lines.push({ to_line_id: line.to_line_id, ...quantities });
      }
    }
    if (!closeShort && lines.length === 0) {
      setActionError(t('transferOrders.receiptEmpty'));
      return;
    }
    const payload = { close_short: closeShort, lines };
    const fingerprint = JSON.stringify([selected.to_id, payload]);
    if (!receiptKeys.current.has(fingerprint)) receiptKeys.current.set(fingerprint, newReceiptKey());
    return runReceiptAction(
      'receive', { receipt_key: receiptKeys.current.get(fingerprint), ...payload },
      'transferOrders.partialReceiveFailed', fingerprint,
    );
  }

  async function receiveTO() {
    setActionError('');
    setReceiving(true);
    try {
      const response = await api.post(`/admin/transfer-orders/${selected.to_id}/receive`, {});
      if (!response?.ok) {
        setActionError(t('transferOrders.receiveFailed'));
        return;
      }
      await refreshDetail();
    } catch {
      setActionError(t('transferOrders.receiveFailed'));
    } finally {
      setReceiving(false);
    }
  }

  async function cancelTO() {
    if (!selected) return;
    setActionError('');
    const res = await api.post(`/admin/transfer-orders/${selected.to_id}/cancel`, {});
    if (res?.ok) {
      await refreshDetail();
    } else {
      const data = await res?.json();
      setActionError(data?.error || 'Cancel failed');
    }
  }

  async function deleteTO() {
    if (!selected) return;
    setActionError('');
    const res = await api.delete(`/admin/transfer-orders/${selected.to_id}`);
    if (res?.ok) {
      setSelected(null);
      loadOrders();
    } else {
      const data = await res?.json();
      setActionError(data?.error || 'Delete failed');
    }
  }

  async function startPicking() {
    if (!selected) return;
    setActionError('');
    const res = await api.post(`/admin/transfer-orders/${selected.to_id}/start-picking`, {});
    if (res?.ok) {
      const data = await res.json();
      setActionError(`Pick batch ${data.batch_number} created with ${data.tasks_created} task(s)`);
      await refreshDetail();
    } else {
      const data = await res?.json();
      setActionError(data?.error || 'Start picking failed');
    }
  }

  async function shortCloseLine(lineId) {
    if (!selected) return;
    setActionError('');
    const res = await api.post(
      `/admin/transfer-orders/${selected.to_id}/lines/${lineId}/short-close`,
      {},
    );
    if (res?.ok) {
      await refreshDetail();
    } else {
      const data = await res?.json();
      setActionError(data?.error || 'Short-close failed');
    }
  }

  async function approveApproval(approvalId) {
    if (!selected) return;
    setActionError('');
    const res = await api.post(
      `/admin/transfer-orders/${selected.to_id}/approvals/${approvalId}/approve`,
      {},
    );
    if (res?.ok) {
      await refreshDetail();
    } else {
      const data = await res?.json();
      setActionError(data?.error || 'Approve failed');
    }
  }

  async function submitReject() {
    if (!selected || rejectingApprovalId == null) return;
    setActionError('');
    const res = await api.post(
      `/admin/transfer-orders/${selected.to_id}/approvals/${rejectingApprovalId}/reject`,
      { rejection_reason: rejectionReason || null },
    );
    if (res?.ok) {
      setRejectingApprovalId(null);
      setRejectionReason('');
      await refreshDetail();
    } else {
      const data = await res?.json();
      setActionError(data?.error || 'Reject failed');
    }
  }

  function openImport() {
    setImporting(true);
    setImportForm({ source_warehouse_code: '', destination_warehouse_code: '', notes: '' });
    setImportRows([]);
    setImportErrors([]);
    setImportMessage('');
  }

  function onImportFile(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setImportMessage('');
    const reader = new FileReader();
    reader.onload = (ev) => {
      const { rows } = parseCsv(String(ev.target.result || ''));
      // Filter rows missing sku/quantity to prevent server-side noise.
      const cleaned = rows
        .filter((r) => (r.sku || '').trim() !== '')
        .map((r) => ({
          sku: (r.sku || '').trim(),
          quantity: Number(r.quantity || 0),
        }));
      setImportRows(cleaned);
    };
    reader.readAsText(file);
  }

  async function submitImport() {
    setImportErrors([]);
    setImportMessage('');
    if (!importForm.source_warehouse_code || !importForm.destination_warehouse_code) {
      setImportMessage('Source and destination warehouses are required.');
      return;
    }
    if (importRows.length === 0) {
      setImportMessage('Add at least one row before submitting.');
      return;
    }
    const res = await api.post('/admin/transfer-orders/import', {
      source_warehouse_code: importForm.source_warehouse_code,
      destination_warehouse_code: importForm.destination_warehouse_code,
      notes: importForm.notes || null,
      records: importRows,
    });
    if (res?.ok) {
      const data = await res.json();
      setImporting(false);
      if ((data.shortages || []).length > 0) {
        setShortageState({
          to_id: data.to_id,
          to_number: data.to_number,
          shortages: data.shortages,
        });
      }
      loadOrders();
    } else {
      const data = await res?.json();
      if (data?.rows) {
        setImportErrors(data.rows);
      } else {
        setImportMessage(data?.error || data?.detail || 'Import failed');
      }
    }
  }

  async function shortageCreateWithAvailable() {
    setShortageState(null);
  }

  async function shortageCancelTO() {
    if (!shortageState) return;
    await api.delete(`/admin/transfer-orders/${shortageState.to_id}`);
    setShortageState(null);
    loadOrders();
  }

  const warehouseOptions = useMemo(() => {
    return [{ warehouse_id: '', warehouse_code: 'Any', warehouse_name: '' }, ...warehouses];
  }, [warehouses]);

  function warehouseCode(id, code) {
    return code || warehouses.find((warehouse) => warehouse.warehouse_id === id)?.warehouse_code || id;
  }

  function renderTransferStatus(transfer) {
    if (transfer.receipt_mode === 'partial' && transfer.receipt_phase) {
      return t(`transferOrders.phase.${transfer.receipt_phase}`);
    }
    return transfer.status === 'APPROVED' && transfer.receipt_mode !== 'partial'
      ? t('transferOrders.awaitingReceipt')
      : <StatusTag status={transfer.status} />;
  }

  const columns = [
    { key: 'to_number', labelKey: 'transferOrders.number', mono: true },
    {
      key: 'source_warehouse_id',
      labelKey: 'transferOrders.source',
      render: (r) => warehouseCode(r.source_warehouse_id, r.source_warehouse_code),
    },
    {
      key: 'destination_warehouse_id',
      labelKey: 'transferOrders.dest',
      render: (r) => warehouseCode(r.destination_warehouse_id, r.destination_warehouse_code),
    },
    { key: 'status', labelKey: 'common.status', render: renderTransferStatus },
    { key: 'created_by', labelKey: 'transferOrders.createdBy' },
    {
      key: 'created_at',
      labelKey: 'salesOrders.created',
      render: (r) => r.created_at ? new Date(r.created_at).toLocaleDateString() : '-',
    },
  ];

  const thStyle = { textAlign: 'left', padding: '6px 8px', fontSize: 11, color: 'var(--text-secondary)', fontWeight: 600 };
  const tdStyle = { padding: '6px 8px' };

  const canCancel = selected && ['OPEN', 'PARTIALLY_PICKED'].includes(selected.status);
  const canDelete = selected && selected.status === 'OPEN'
    && detailLines.every((l) => (l.picked_qty || 0) === 0)
    && detailApprovals.length === 0;
  const canStartPicking = selected && ['OPEN', 'PARTIALLY_PICKED'].includes(selected.status)
    && detailLines.some((l) => l.committed_qty > l.picked_qty && l.status !== 'SHORT_CLOSED');
  const isPartial = selected?.receipt_mode === 'partial';
  const showReceiptProgress = isPartial && selected.receipt_phase != null;
  const showReceiptForm = isPartial && selected.can_receive;
  const receiptDisabled = receiptBusy || receiptNeedsRefresh;

  return (
    <div>
      <PageHeader title={t('nav.transferOrders')} />

      <div style={{ marginBottom: 16, display: 'flex', alignItems: 'center', gap: 8 }}>
        <label style={{ fontSize: 13, color: 'var(--text-secondary)' }}>{t('common.status')}:</label>
        <select className="form-select" value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }} style={{ width: 200 }}>
          {/* Translated like the status column beside it. */}
          {STATUS_OPTIONS.map((st) => (
            <option key={st} value={st}>
              {st === 'All' ? t('common.all') : t(st === 'APPROVED' ? 'transferOrders.awaitingReceipt' : `status.${st}`)}
            </option>
          ))}
        </select>
        <label style={{ fontSize: 13, color: 'var(--text-secondary)' }}>{t('transferOrders.source')}:</label>
        <select className="form-select" value={sourceFilter} onChange={(e) => { setSourceFilter(e.target.value); setPage(1); }} style={{ width: 140 }}>
          {warehouseOptions.map((w) => (
            <option key={w.warehouse_id || 'any'} value={w.warehouse_id}>{w.warehouse_code}</option>
          ))}
        </select>
        <label style={{ fontSize: 13, color: 'var(--text-secondary)' }}>{t('transferOrders.dest')}:</label>
        <select className="form-select" value={destFilter} onChange={(e) => { setDestFilter(e.target.value); setPage(1); }} style={{ width: 140 }}>
          {warehouseOptions.map((w) => (
            <option key={w.warehouse_id || 'any'} value={w.warehouse_id}>{w.warehouse_code}</option>
          ))}
        </select>
        <button className="btn btn-primary" onClick={openImport} style={{ marginLeft: 'auto' }}>
          {t('transferOrders.importCsv')}
        </button>
      </div>

      <DataTable
        rowKey="to_id"
        columns={columns}
        data={orders}
        pagination={pagination}
        onPageChange={setPage}
        onRowClick={viewTO}
        emptyMessageKey="transferOrders.empty"
      />

      {selected && (
        <Modal
          title={`TO ${selected.to_number}`}
          size={isPartial ? RECEIPT_MODAL_SIZE : undefined}
          onClose={() => { if (!receiptBusy) setSelected(null); }}
          footer={
            <>
              <button className="btn btn-danger" onClick={deleteTO} disabled={!canDelete}>{t('common.delete')}</button>
              <button className="btn" onClick={cancelTO} disabled={!canCancel}>{t('transferOrders.cancelTo')}</button>
              <button className="btn btn-primary" onClick={startPicking} disabled={!canStartPicking}>{t('transferOrders.startPicking')}</button>
              {isPartial && selected.can_dispatch && (
                <button type="button" className="btn btn-primary" disabled={receiptDisabled}
                  onClick={() => runReceiptAction('dispatch', {}, 'transferOrders.dispatchFailed')}>
                  {t('transferOrders.confirmDispatch')}
                </button>
              )}
              {!isPartial && selected.can_receive && (
                <button type="button" className="btn btn-primary" onClick={receiveTO} disabled={receiving}>
                  {t(receiving ? 'common.saving' : 'transferOrders.confirmReceipt')}
                </button>
              )}
              <button className="btn" disabled={receiptBusy} onClick={() => setSelected(null)}>{t('common.close')}</button>
            </>
          }
        >
          {actionError && (
            <div className="form-error" role="alert" style={{ marginBottom: 12 }}>{actionError}</div>
          )}
          {receiptNeedsRefresh && !receiptBusy && (
            <button type="button" className="btn" style={{ marginBottom: 12 }} onClick={async () => {
              setReceiptBusy(true);
              try { await refreshReceiptDetail(); } finally { setReceiptBusy(false); }
            }}>
              {t('transferOrders.reloadTransfer')}
            </button>
          )}
          <div className="detail-grid" style={{ marginBottom: 16 }}>
            <span className="detail-label">{t('transferOrders.sourceWh')}</span>
            <span>{warehouseCode(selected.source_warehouse_id, selected.source_warehouse_code)}</span>
            <span className="detail-label">{t('transferOrders.destWh')}</span>
            <span>{warehouseCode(selected.destination_warehouse_id, selected.destination_warehouse_code)}</span>
            <span className="detail-label">{t('common.status')}</span>
            <span>{renderTransferStatus(selected)}</span>
            <span className="detail-label">{t('transferOrders.createdBy')}</span>
            <span>{selected.created_by}</span>
            <span className="detail-label">{t('common.notes')}</span>
            <span>{selected.notes || '-'}</span>
          </div>

          <strong style={{ fontSize: 13 }}>{t('salesOrders.lines')}</strong>
          <div style={isPartial ? { overflowX: 'auto' } : undefined}>
          <table style={{ width: '100%', fontSize: 13, borderCollapse: 'collapse', marginBottom: 16 }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)' }}>
                <th style={thStyle}>{t('common.sku')}</th>
                <th style={thStyle}>{t('common.item')}</th>
                <th style={{ ...thStyle, textAlign: 'right' }}>{t('transferOrders.requested')}</th>
                <th style={{ ...thStyle, textAlign: 'right' }}>{t('transferOrders.committed')}</th>
                <th style={{ ...thStyle, textAlign: 'right' }}>{t('salesOrders.picked')}</th>
                <th style={{ ...thStyle, textAlign: 'right' }}>{t('transferOrders.approved')}</th>
                {showReceiptProgress && (
                  <>
                    <th style={thStyle}>{t('transferOrders.receivedGood')}</th>
                    <th style={thStyle}>{t('transferOrders.receivedDamaged')}</th>
                    <th style={thStyle}>{t('transferOrders.remaining')}</th>
                  </>
                )}
                {showReceiptForm && RECEIPT_FIELDS.map((field) => (
                  <th key={field} style={thStyle}>{t(`transferOrders.receipt.${field}`)}</th>
                ))}
                <th style={thStyle}>{t('common.status')}</th>
                <th style={thStyle}></th>
              </tr>
            </thead>
            <tbody>
              {detailLines.map((l) => (
                <tr key={l.to_line_id} style={{ borderBottom: '1px solid var(--border)' }}>
                  <td className="mono" style={tdStyle}>{l.sku}</td>
                  <td style={{ ...tdStyle, color: 'var(--text-secondary)' }}>{l.item_name}</td>
                  <td className="mono" style={{ ...tdStyle, textAlign: 'right' }}>{l.requested_qty}</td>
                  <td className="mono" style={{ ...tdStyle, textAlign: 'right' }}>{l.committed_qty}</td>
                  <td className="mono" style={{ ...tdStyle, textAlign: 'right' }}>{l.picked_qty}</td>
                  <td className="mono" style={{ ...tdStyle, textAlign: 'right' }}>{l.approved_qty}</td>
                  {showReceiptProgress && (
                    <>
                      <td className="mono" style={tdStyle}>{l.received_good_qty ?? 0}</td>
                      <td className="mono" style={tdStyle}>{l.received_damaged_qty ?? 0}</td>
                      <td className="mono" style={tdStyle}>{l.remaining_qty ?? 0}</td>
                    </>
                  )}
                  {showReceiptForm && RECEIPT_FIELDS.map((field) => (
                    <td key={field} style={tdStyle}>
                      <input
                        aria-label={t('transferOrders.receiptInput', {
                          sku: l.sku, kind: t(`transferOrders.receipt.${field}`),
                        })}
                        className="form-input"
                        form="transfer-order-receipt"
                        type="number"
                        min="0"
                        step="1"
                        style={{ width: 80 }}
                        value={receiptDraft[l.to_line_id]?.[field] ?? ''}
                        disabled={receiptDisabled}
                        onChange={(event) => {
                          const value = event.target.value;
                          setReceiptDraft((draft) => ({
                            ...draft, [l.to_line_id]: { ...draft[l.to_line_id], [field]: value },
                          }));
                        }}
                      />
                    </td>
                  ))}
                  <td style={tdStyle}><StatusTag status={l.status} /></td>
                  <td style={tdStyle}>
                    {l.status !== 'SHORT_CLOSED' && l.status !== 'APPROVED' && l.committed_qty > l.approved_qty && (
                      <button type="button" className="btn btn-sm" onClick={() => shortCloseLine(l.to_line_id)}>Short-Close</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
          {showReceiptForm && (
            <form id="transfer-order-receipt" onSubmit={submitReceipt} noValidate
              style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 12, marginBottom: 16 }}>
              <label>
                <input type="checkbox" checked={closeShort} disabled={receiptDisabled}
                  onChange={(event) => setCloseShort(event.target.checked)} />
                {' '}{t('transferOrders.closeShortReceipt')}
              </label>
              <button type="submit" className="btn btn-primary" disabled={receiptDisabled}>
                {t('transferOrders.recordReceipt')}
              </button>
            </form>
          )}

          {isPartial && receiptExceptions.length > 0 && (
            <>
              <strong style={{ fontSize: 13 }}>{t('transferOrders.receiptExceptions')}</strong>
              <table style={{ width: '100%', fontSize: 13, borderCollapse: 'collapse', marginBottom: 16 }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border)' }}>
                    <th style={thStyle}>{t('common.sku')}</th>
                    <th style={thStyle}>{t('transferOrders.exceptionKind')}</th>
                    <th style={thStyle}>{t('transferOrders.exceptionQuantity')}</th>
                    <th style={thStyle}>{t('common.status')}</th>
                    <th style={thStyle}></th>
                  </tr>
                </thead>
                <tbody>
                  {receiptExceptions.map((record) => {
                    const line = detailLines.find((entry) => entry.to_line_id === record.to_line_id);
                    const resolutions = EXCEPTION_RESOLUTIONS[record.kind];
                    const canResolve = record.status === 'pending' && record.can_resolve
                      && selected.can_resolve_exceptions && resolutions;
                    return (
                      <Fragment key={record.exception_id}>
                        <tr style={{ borderBottom: '1px solid var(--border)' }}>
                          <td className="mono" style={tdStyle}>{line?.sku ?? record.to_line_id}</td>
                          <td style={tdStyle}>{t(`transferOrders.exception.${record.kind}`)}</td>
                          <td className="mono" style={tdStyle}>{record.quantity}</td>
                          <td style={tdStyle}>{t(`transferOrders.exception.${record.status}`)}</td>
                          <td style={tdStyle}>
                            {canResolve && (
                              <button type="button" className="btn btn-sm" disabled={receiptDisabled}
                                onClick={() => setExceptionDraft({ id: record.exception_id, resolution: '', reason: '' })}>
                                {t('transferOrders.reviewException')}
                              </button>
                            )}
                          </td>
                        </tr>
                        {canResolve && exceptionDraft?.id === record.exception_id && (
                          <tr>
                            <td colSpan={5} style={tdStyle}>
                              <form onSubmit={(event) => {
                                event.preventDefault();
                                if (!resolutions.includes(exceptionDraft.resolution) || !exceptionDraft.reason.trim()) return;
                                runReceiptAction(
                                  `receipt-exceptions/${record.exception_id}/resolve`,
                                  { resolution: exceptionDraft.resolution, reason: exceptionDraft.reason.trim() },
                                  'transferOrders.resolveExceptionFailed',
                                );
                              }}>
                                <label className="form-group">
                                  {t('transferOrders.exceptionDecision')}
                                  <select className="form-select" value={exceptionDraft.resolution} required disabled={receiptDisabled}
                                    onChange={(event) => setExceptionDraft({ ...exceptionDraft, resolution: event.target.value })}>
                                    <option value="">{t('transferOrders.selectExceptionDecision')}</option>
                                    {resolutions.map((resolution) => (
                                      <option key={resolution} value={resolution}>{t(`transferOrders.resolution.${resolution}`)}</option>
                                    ))}
                                  </select>
                                </label>
                                <label className="form-group">
                                  {t(exceptionDraft.resolution === 'accept_extra' ? 'transferOrders.originEvidence' : 'backorders.reason')}
                                  <textarea className="form-input" rows={2} value={exceptionDraft.reason} required disabled={receiptDisabled}
                                    onChange={(event) => setExceptionDraft({ ...exceptionDraft, reason: event.target.value })} />
                                </label>
                                <button type="submit" className="btn btn-primary" disabled={receiptDisabled || !exceptionDraft.resolution || !exceptionDraft.reason.trim()}>
                                  {t('transferOrders.approve')}
                                </button>
                                {' '}
                                <button type="button" className="btn" disabled={receiptBusy} onClick={() => setExceptionDraft(null)}>
                                  {t('common.cancel')}
                                </button>
                              </form>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </>
          )}

          {detailApprovals.length > 0 && (
            <>
              <strong style={{ fontSize: 13 }}>{t('transferOrders.approvals')}</strong>
              <table style={{ width: '100%', fontSize: 13, borderCollapse: 'collapse', marginTop: 8 }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border)' }}>
                    <th style={thStyle}>{t('transferOrders.submittedBy')}</th>
                    <th style={thStyle}>{t('transferOrders.submittedAt')}</th>
                    <th style={thStyle}>{t('common.status')}</th>
                    <th style={thStyle}>{t('transferOrders.approver')}</th>
                    <th style={thStyle}>{t('backorders.reason')}</th>
                    <th style={thStyle}></th>
                  </tr>
                </thead>
                <tbody>
                  {detailApprovals.map((a) => (
                    <tr key={a.to_approval_id} style={{ borderBottom: '1px solid var(--border)' }}>
                      <td style={tdStyle}>{a.submitted_by}</td>
                      <td className="mono" style={tdStyle}>{a.submitted_at ? new Date(a.submitted_at).toLocaleString() : '-'}</td>
                      <td style={tdStyle}><StatusTag status={a.status} /></td>
                      <td style={tdStyle}>{a.approved_by || '-'}</td>
                      <td style={{ ...tdStyle, color: 'var(--text-secondary)' }}>{a.rejection_reason || '-'}</td>
                      <td style={tdStyle}>
                        {a.status === 'PENDING' && (
                          <>
                            <button className="btn btn-sm btn-primary" onClick={() => approveApproval(a.to_approval_id)} style={{ marginRight: 6 }}>{t('transferOrders.approve')}</button>
                            <button className="btn btn-sm btn-danger" onClick={() => { setRejectingApprovalId(a.to_approval_id); setRejectionReason(''); }}>{t('transferOrders.reject')}</button>
                          </>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </Modal>
      )}

      {rejectingApprovalId != null && (
        <Modal
          title={t('transferOrders.rejectTitle')}
          onClose={() => setRejectingApprovalId(null)}
          footer={
            <>
              <button className="btn" onClick={() => setRejectingApprovalId(null)}>{t('common.cancel')}</button>
              <button className="btn btn-danger" onClick={submitReject}>{t('transferOrders.reject')}</button>
            </>
          }
        >
          <p style={{ fontSize: 13, color: 'var(--text-secondary)' }}>
            {t('transferOrders.rejectHint')}
          </p>
          <textarea
            className="form-input"
            rows={3}
            value={rejectionReason}
            onChange={(e) => setRejectionReason(e.target.value)}
            placeholder={t('transferOrders.rejectPlaceholder')}
          />
        </Modal>
      )}

      {importing && (
        <Modal
          title={t('transferOrders.importTitle')}
          onClose={() => setImporting(false)}
          footer={
            <>
              <button className="btn" onClick={() => setImporting(false)}>{t('common.cancel')}</button>
              <button className="btn btn-primary" onClick={submitImport}>{t('transferOrders.submit')}</button>
            </>
          }
        >
          {importMessage && (
            <div className="form-error" style={{ marginBottom: 12 }}>{importMessage}</div>
          )}
          {importErrors.length > 0 && (
            <div className="form-error" style={{ marginBottom: 12 }}>
              <strong>{t('transferOrders.rowErrors')}</strong>
              <ul style={{ marginTop: 4, marginBottom: 0 }}>
                {importErrors.map((e, idx) => (
                  <li key={idx}>
                    {t('transferOrders.rowError', { row: e.row_index, kind: e.error_kind })}
                    {e.sku ? ` (${e.sku})` : ''}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div className="form-row">
            <div className="form-group">
              <label>{t('transferOrders.sourceWarehouse')}</label>
              <select
                className="form-select"
                value={importForm.source_warehouse_code}
                onChange={(e) => setImportForm({ ...importForm, source_warehouse_code: e.target.value })}
              >
                <option value="">{t('transferOrders.selectSource')}</option>
                {warehouses.map((w) => (
                  <option key={w.warehouse_id} value={w.warehouse_code}>{w.warehouse_code}</option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label>{t('transferOrders.destWarehouse')}</label>
              <select
                className="form-select"
                value={importForm.destination_warehouse_code}
                onChange={(e) => setImportForm({ ...importForm, destination_warehouse_code: e.target.value })}
              >
                <option value="">{t('transferOrders.selectDest')}</option>
                {warehouses.map((w) => (
                  <option key={w.warehouse_id} value={w.warehouse_code}>{w.warehouse_code}</option>
                ))}
              </select>
            </div>
          </div>
          <div className="form-group">
            <label>{t('common.notes')}</label>
            <input
              className="form-input"
              value={importForm.notes}
              onChange={(e) => setImportForm({ ...importForm, notes: e.target.value })}
            />
          </div>
          <div className="form-group">
            <label>{t('transferOrders.csvFile')}</label>
            <input type="file" accept=".csv,text/csv" onChange={onImportFile} />
          </div>
          {importRows.length > 0 && (
            <div style={{ marginTop: 12, fontSize: 13 }}>
              <strong>{importRows.length} row(s) ready</strong>
              <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: 6 }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border)' }}>
                    <th style={thStyle}>{t('common.sku')}</th>
                    <th style={{ ...thStyle, textAlign: 'right' }}>{t('salesOrders.quantity')}</th>
                  </tr>
                </thead>
                <tbody>
                  {importRows.slice(0, 50).map((r, idx) => (
                    <tr key={idx}>
                      <td className="mono" style={tdStyle}>{r.sku}</td>
                      <td className="mono" style={{ ...tdStyle, textAlign: 'right' }}>{r.quantity}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {importRows.length > 50 && (
                <p style={{ color: 'var(--text-secondary)' }}>
                  {t('transferOrders.andMore', { n: importRows.length - 50 })}
                </p>
              )}
            </div>
          )}
        </Modal>
      )}

      {shortageState && (
        <Modal
          title={t('transferOrders.shortageTitle', { to: shortageState.to_number })}
          onClose={() => setShortageState(null)}
          footer={
            <>
              <button className="btn" onClick={() => downloadShortageCsv(shortageState.shortages)}>
                {t('transferOrders.downloadShortageCsv')}
              </button>
              <button className="btn btn-danger" onClick={shortageCancelTO}>{t('transferOrders.cancelTo')}</button>
              <button className="btn btn-primary" onClick={shortageCreateWithAvailable}>{t('transferOrders.createWithAvailable')}</button>
            </>
          }
        >
          <p style={{ fontSize: 13, color: 'var(--text-secondary)' }}>
            The TO was created with committed quantities reduced to
            available stock at the source warehouse. Lines below show
            the shortfall.
          </p>
          <table style={{ width: '100%', fontSize: 13, borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)' }}>
                <th style={thStyle}>{t('common.sku')}</th>
                <th style={{ ...thStyle, textAlign: 'right' }}>{t('transferOrders.requested')}</th>
                <th style={{ ...thStyle, textAlign: 'right' }}>{t('common.available')}</th>
                <th style={{ ...thStyle, textAlign: 'right' }}>{t('transferOrders.committed')}</th>
                <th style={{ ...thStyle, textAlign: 'right' }}>{t('transferOrders.shortfall')}</th>
              </tr>
            </thead>
            <tbody>
              {shortageState.shortages.map((s, idx) => (
                <tr key={idx} style={{ borderBottom: '1px solid var(--border)' }}>
                  <td className="mono" style={tdStyle}>{s.sku}</td>
                  <td className="mono" style={{ ...tdStyle, textAlign: 'right' }}>{s.requested_qty}</td>
                  <td className="mono" style={{ ...tdStyle, textAlign: 'right' }}>{s.available_qty}</td>
                  <td className="mono" style={{ ...tdStyle, textAlign: 'right' }}>{s.committed_qty}</td>
                  <td className="mono" style={{ ...tdStyle, textAlign: 'right', color: 'var(--accent)' }}>{s.shortfall}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Modal>
      )}
    </div>
  );
}
