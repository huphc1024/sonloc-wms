import { useState, useEffect, useRef } from 'react';
import { api } from '../api.js';
import DataTable from '../components/DataTable.jsx';
import PageHeader from '../components/PageHeader.jsx';
import StatusTag from '../components/StatusTag.jsx';
import Modal from '../components/Modal.jsx';
import RmaDiscrepancies from './RmaDiscrepancies.jsx';
import { useLocale } from '../i18n/locale.jsx';
import { useAuth } from '../auth.jsx';

// CANCELLED is intentionally absent: there is no RMA-cancel action yet, and the
// generic sales-order cancel unwinds allocation/picking, which is wrong for a
// goods-in return. Re-add this filter once a proper RMA cancel exists, so the
// dropdown never offers a state nothing can reach.
const RMA_STATUS_OPTIONS = ['All', 'OPEN', 'PARTIALLY_RECEIVED', 'RECEIVED', 'CLOSED'];

function newReceiptKey() {
  if (globalThis.crypto.randomUUID) return globalThis.crypto.randomUUID();
  // getRandomValues is available when Admin runs on LAN HTTP.
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-');
}

function eligibleBinId(bins, selectedId) {
  if (bins.length === 1) return bins[0].bin_id;
  return bins.find((bin) => String(bin.bin_id) === selectedId)?.bin_id;
}

function ReceiptBin({ label, bins, selectedId, onChange, empty }) {
  if (bins.length === 0) return <p>{empty}</p>;
  return (
    <label>
      {label}
      <select className="form-select" value={eligibleBinId(bins, selectedId) ?? ''}
        disabled={bins.length === 1} onChange={(event) => onChange(event.target.value)}>
        {bins.length > 1 && <option value="">{empty}</option>}
        {bins.map((bin) => <option key={bin.bin_id} value={bin.bin_id}>{bin.bin_code}</option>)}
      </select>
    </label>
  );
}

export default function RMA() {
  const { t } = useLocale();
  const { user } = useAuth();
  const isAdmin = user?.role === 'ADMIN';
  const [rmas, setRmas] = useState([]);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('All');
  const [selected, setSelected] = useState(null);
  const [detail, setDetail] = useState(null);
  const [lines, setLines] = useState([]);
  const [receiving, setReceiving] = useState(null);
  const [receipts, setReceipts] = useState([]);
  const [lineDrafts, setLineDrafts] = useState({});
  const [savingLineId, setSavingLineId] = useState(null);
  const [reloadingReceipt, setReloadingReceipt] = useState(false);
  const [receiptNeedsRefresh, setReceiptNeedsRefresh] = useState(false);
  const [receiptNotice, setReceiptNotice] = useState('');
  const receiptKeys = useRef(new Map());
  // Free-form operator note on the RMA (sales_orders.memo), editable anytime.
  const [memoDraft, setMemoDraft] = useState('');
  const [memoSaving, setMemoSaving] = useState(false);
  const [memoMsg, setMemoMsg] = useState('');
  // ADMIN-only soft-delete (void) of a mistakenly created RMA.
  const [confirmVoid, setConfirmVoid] = useState(false);
  const [voiding, setVoiding] = useState(false);
  const [voidError, setVoidError] = useState('');

  useEffect(() => {
    loadRmas();
  }, [statusFilter, search]);

  async function loadRmas() {
    const qp = new URLSearchParams({ order_type: 'return', per_page: '50' });
    if (statusFilter !== 'All') qp.set('status', statusFilter);
    if (search) qp.set('q', search);
    const res = await api.get(`/admin/sales-orders?${qp}`);
    if (res?.ok) {
      const data = await res.json();
      setRmas(data.sales_orders || []);
    }
  }

  async function openRma(rma) {
    const data = await loadDetail(rma.so_id);
    if (!data) return;
    setSelected(rma);
    setLineDrafts({});
    setReceiptNeedsRefresh(false);
    setReceiptNotice('');
    setMemoDraft(data.sales_order?.memo || '');
    setMemoMsg('');
  }

  function closeDetail() {
    if (savingLineId != null || reloadingReceipt) return;
    setSelected(null);
    setDetail(null);
    setLines([]);
    setReceiving(null);
    setReceipts([]);
    setLineDrafts({});
    setMemoDraft('');
    setMemoMsg('');
    setConfirmVoid(false);
    setVoiding(false);
    setVoidError('');
  }

  async function voidReturn() {
    if (!detail) return;
    setVoiding(true);
    setVoidError('');
    const res = await api.post(`/admin/sales-orders/${detail.so_id}/void-return`, {});
    setVoiding(false);
    if (res?.ok) {
      setConfirmVoid(false);
      closeDetail();
      loadRmas();
    } else {
      const data = await res?.json().catch(() => ({}));
      setVoidError(data?.error || t('rma.voidFailed'));
    }
  }

  async function loadDetail(soId) {
    const res = await api.get(`/admin/sales-orders/${soId}`);
    if (!res?.ok) return null;
    const data = await res.json();
    setDetail(data.sales_order);
    setLines(data.lines || []);
    setReceiving(data.rma_receiving || null);
    setReceipts(data.rma_receipts || []);
    return data;
  }

  async function saveMemo() {
    if (!detail) return;
    setMemoSaving(true);
    setMemoMsg('');
    const res = await api.patch(
      `/admin/sales-orders/${detail.so_id}/memo`,
      { memo: memoDraft.trim() },  // empty string clears to NULL server-side
    );
    setMemoSaving(false);
    if (res?.ok) {
      setMemoMsg('Saved');
      setDetail((d) => (d ? { ...d, memo: memoDraft.trim() || null } : d));
    } else {
      const data = await res?.json().catch(() => ({}));
      setMemoMsg(data?.error || 'Save failed');
    }
  }

  function updateDraft(lineId, patch) {
    setLineDrafts((drafts) => ({ ...drafts, [lineId]: { ...drafts[lineId], error: '', ...patch } }));
  }

  async function reloadReceiptDetail(conflict = false) {
    setReloadingReceipt(true);
    try {
      if (await loadDetail(detail.so_id)) {
        setReceiptNeedsRefresh(false);
        setReceiptNotice(conflict ? t('rma.receiptConflict') : '');
        loadRmas();
        return;
      }
    } catch {
      // Keep the receipt form disabled until remaining quantities are current.
    } finally {
      setReloadingReceipt(false);
    }
    setReceiptNotice(t('rma.receiptReloadFailed'));
  }

  async function receiveLine(event, line, remaining) {
    event.preventDefault();
    if (!canReceive || receiptDisabled || remaining <= 0) return;
    const lineId = line.so_line_id;
    const draft = lineDrafts[lineId] || {};
    const receivedQty = Number(draft.qty);
    const goodQty = Number(draft.goodQty ?? 0);
    if (!Number.isSafeInteger(receivedQty) || receivedQty <= 0 || receivedQty > remaining
        || !Number.isSafeInteger(goodQty) || goodQty < 0 || goodQty > receivedQty) {
      updateDraft(lineId, { error: t('rma.receiptQuantityError') });
      return;
    }
    const quarantineQty = receivedQty - goodQty;
    const goodBinId = eligibleBinId(goodBins, draft.goodBin);
    const quarantineBinId = eligibleBinId(quarantineBins, draft.quarantineBin);
    const reason = draft.reason?.trim();
    if ((goodQty > 0 && !goodBinId) || (quarantineQty > 0 && (!quarantineBinId || !reason))) {
      updateDraft(lineId, { error: t('rma.receiptDispositionError') });
      return;
    }
    const payload = {
      so_line_id: lineId, received_qty: receivedQty, good_qty: goodQty,
      ...(goodQty > 0 && { good_bin_id: goodBinId }),
      ...(quarantineQty > 0 && { quarantine_bin_id: quarantineBinId, quarantine_reason: reason }),
    };
    const fingerprint = JSON.stringify([detail.so_id, payload]);
    if (!receiptKeys.current.has(fingerprint)) receiptKeys.current.set(fingerprint, newReceiptKey());
    setSavingLineId(lineId);
    setReceiptNotice('');
    updateDraft(lineId, {});
    try {
      const res = await api.post(`/admin/sales-orders/${detail.so_id}/receive-return`, {
        ...payload, receipt_key: receiptKeys.current.get(fingerprint),
      });
      if (res?.ok || res?.status === 409) {
        receiptKeys.current.delete(fingerprint);
        setLineDrafts((drafts) => {
          const next = { ...drafts };
          delete next[lineId];
          return next;
        });
        setReceiptNeedsRefresh(true);
        await reloadReceiptDetail(res.status === 409);
      } else {
        updateDraft(lineId, { error: t('rma.receiptFailed') });
      }
    } catch {
      updateDraft(lineId, { error: t('rma.receiptFailed') });
    } finally {
      setSavingLineId(null);
    }
  }

  const columns = [
    { key: 'so_number', labelKey: 'rma.number', mono: true },
    { key: 'customer_name', labelKey: 'common.customer', render: (r) => r.customer_name || '-' },
    { key: 'status', labelKey: 'common.status', render: (r) => <StatusTag status={r.status} /> },
    {
      key: 'created_at', labelKey: 'salesOrders.created', mono: true,
      render: (r) => (r.created_at ? r.created_at.slice(0, 10) : '-'),
    },
  ];

  const receiptClosed = ['RECEIVED', 'CLOSED', 'CANCELLED'].includes(detail?.status);
  const canReceive = !receiptClosed && receiving?.can_receive === true;
  const goodBins = receiving?.good_bins || [];
  const quarantineBins = receiving?.quarantine_bins || [];
  const noEligibleBins = receiving && goodBins.length === 0 && quarantineBins.length === 0;
  const receiptDisabled = savingLineId != null || reloadingReceipt || receiptNeedsRefresh;

  return (
    <div>
      <PageHeader title={t('nav.returns')} />
      <div className="filter-bar">
        <select
          className="form-select"
          style={{ width: 180 }}
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
        >
          {RMA_STATUS_OPTIONS.map((s) => (
            <option key={s} value={s}>
              {s === 'All' ? t('dashboard.allStatuses') : t(`status.${s}`)}
            </option>
          ))}
        </select>
        <input
          className="form-input"
          style={{ width: 260 }}
          placeholder={t('rma.searchPlaceholder')}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>
      <DataTable
        rowKey="so_id"
        columns={columns}
        data={rmas}
        onRowClick={openRma}
        clickColumn="so_number"
        emptyMessageKey="rma.empty"
      />

      {selected && detail && (
        <Modal
          title={t('rma.title', { number: detail.so_number })}
          onClose={closeDetail}
          footer={
            <div style={{ display: 'flex', justifyContent: 'space-between', width: '100%' }}>
              {isAdmin ? (
                <button
                  className="btn btn-danger"
                  onClick={() => { setVoidError(''); setConfirmVoid(true); }}
                  disabled={savingLineId != null || reloadingReceipt}
                  data-testid="rma-void"
                >
                  {t('rma.deleteRma')}
                </button>
              ) : <span />}
              <button className="btn" onClick={closeDetail} disabled={savingLineId != null || reloadingReceipt}>
                {t('common.close')}
              </button>
            </div>
          }
          size="wide"
        >
          <section className="section">
            <div className="section-title">{t('rma.summary')}</div>
            <div className="detail-grid detail-grid-2col" style={{ marginBottom: 0 }}>
              <span className="detail-label">{t('common.status')}</span>
              <span><StatusTag status={detail.status} /></span>
              <span className="detail-label">{t('common.customer')}</span>
              <span>{detail.customer_name || '-'}</span>
              <span className="detail-label">{t('common.warehouse')}</span>
              <span className="mono">{receiving?.warehouse_id ?? detail.warehouse_id ?? '-'}</span>
            </div>
          </section>

          <section className="section">
            <div className="section-title">{t('common.notes')}</div>
            <textarea
              className="form-input"
              rows={2}
              placeholder={t('rma.notePlaceholder')}
              value={memoDraft}
              data-testid="rma-memo"
              onChange={(e) => { setMemoDraft(e.target.value); setMemoMsg(''); }}
            />
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 6 }}>
              <button
                className="btn btn-sm btn-primary"
                onClick={saveMemo}
                disabled={memoSaving || memoDraft.trim() === (detail.memo || '').trim()}
                data-testid="rma-memo-save"
              >
                {t(memoSaving ? 'common.saving' : 'rma.saveNote')}
              </button>
              {memoMsg && (
                <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{memoMsg}</span>
              )}
            </div>
          </section>

          {canReceive && (
            <section className="section">
              <div className="section-title">{t('rma.receiptChecklist')}</div>
              <ul style={{ marginTop: 4, paddingLeft: 20 }}>
                <li>{t('rma.checkedSku')}</li>
                <li>{t('rma.checkedCondition')}</li>
                <li>{t('rma.checkedExpiry')}</li>
              </ul>
              <p>{t('rma.checklistQuarantine')}</p>
            </section>
          )}

          <section className="section" style={{ marginBottom: 0 }}>
            <div className="section-title">{t('rma.returnLines')}</div>
            {receiptNotice && <p role="alert" className="form-error">{receiptNotice}</p>}
            {receiptNeedsRefresh && !reloadingReceipt && (
              <button type="button" className="btn btn-sm" onClick={() => reloadReceiptDetail()}>
                {t('rma.reloadReceipt')}
              </button>
            )}
            {!canReceive && (
              <p style={{
                fontSize: 12, color: 'var(--text-secondary)',
                marginBottom: 8, fontStyle: 'italic',
              }}>
                {receiptClosed
                  ? t('rma.receivingClosed', { status: detail.status })
                  : t(noEligibleBins ? 'rma.noReceiptBins' : 'rma.receivingUnavailable')}
              </p>
            )}
            {lines.length > 0 ? (
              <table className="lines-table">
                <thead>
                  <tr>
                    <th>{t('common.sku')}</th>
                    <th>{t('common.item')}</th>
                    <th style={{ textAlign: 'right' }}>{t('rma.toReturn')}</th>
                    <th style={{ textAlign: 'right' }}>{t('purchaseOrders.received')}</th>
                    <th style={{ textAlign: 'right' }}>{t('purchaseOrders.remaining')}</th>
                    {canReceive && <th>{t('rma.receiptDetails')}</th>}
                  </tr>
                </thead>
                <tbody>
                  {lines.map((l) => {
                    const remaining =
                      (l.quantity_ordered || 0) - (l.quantity_received || 0) - (l.rma_short_closed_qty || 0);
                    const lineId = l.so_line_id;
                    const draft = lineDrafts[lineId] || {};
                    const lineReceivable = canReceive && remaining > 0;
                    const qty = Number(draft.qty) || 0;
                    const goodQty = Number(draft.goodQty) || 0;
                    const quarantineQty = Math.max(0, qty - goodQty);
                    const missingBins = (goodQty > 0 && goodBins.length === 0)
                      || (quarantineQty > 0 && quarantineBins.length === 0);
                    return (
                      <tr key={l.so_line_id}>
                        <td className="mono">{l.sku}</td>
                        <td style={{ color: 'var(--text-secondary)' }}>{l.item_name}</td>
                        <td className="mono" style={{ textAlign: 'right' }}>{l.quantity_ordered}</td>
                        <td className="mono" style={{ textAlign: 'right' }}>{l.quantity_received}</td>
                        <td className="mono" style={{
                          textAlign: 'right',
                          color: remaining > 0 ? 'var(--copper)' : 'var(--text-secondary)',
                          fontWeight: remaining > 0 ? 600 : 400,
                        }}>{remaining}</td>
                        {canReceive && (
                          <td>
                            {lineReceivable && (
                              <form onSubmit={(event) => receiveLine(event, l, remaining)}>
                                <fieldset disabled={receiptDisabled} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
                                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'end' }}>
                                    <label style={{ width: 100 }}>
                                      {t('rma.receiptQuantity')}
                                      <input type="number" min={1} max={remaining} step={1} required
                                        className="form-input mono" value={draft.qty ?? ''}
                                        onChange={(e) => updateDraft(lineId, { qty: e.target.value })} />
                                    </label>
                                    <label style={{ width: 90 }}>
                                      {t('rma.goodQuantity')}
                                      <input type="number" min={0} max={qty} step={1} required
                                        className="form-input mono" value={draft.goodQty ?? '0'}
                                        onChange={(e) => updateDraft(lineId, { goodQty: e.target.value })} />
                                    </label>
                                    <span style={{ paddingBottom: 6 }}>
                                      {t('rma.quarantineQuantity', { qty: quarantineQty })}
                                    </span>
                                    <button type="submit" className="btn btn-sm btn-primary" disabled={missingBins}>
                                      {t(savingLineId === lineId ? 'receiving.receiving' : 'receiving.receive')}
                                    </button>
                                  </div>
                                  {(goodQty > 0 || quarantineQty > 0) && (
                                    <div className="form-row" style={{ marginTop: 8 }}>
                                      {goodQty > 0 && (
                                        <ReceiptBin label={t('rma.goodBin')} bins={goodBins} selectedId={draft.goodBin}
                                          onChange={(id) => updateDraft(lineId, { goodBin: id })}
                                          empty={t(goodBins.length === 0 ? 'rma.noGoodBins' : 'rma.selectReceiptBin')} />
                                      )}
                                      {quarantineQty > 0 && (
                                        <>
                                          <ReceiptBin label={t('rma.quarantineBin')} bins={quarantineBins} selectedId={draft.quarantineBin}
                                            onChange={(id) => updateDraft(lineId, { quarantineBin: id })}
                                            empty={t(quarantineBins.length === 0 ? 'rma.noQuarantineBins' : 'rma.selectReceiptBin')} />
                                          <label>
                                            {t('rma.quarantineReason')}
                                            <input className="form-input" value={draft.reason ?? ''} required
                                              onChange={(e) => updateDraft(lineId, { reason: e.target.value })} />
                                          </label>
                                        </>
                                      )}
                                    </div>
                                  )}
                                </fieldset>
                                {draft.error && <div className="form-error" role="alert">{draft.error}</div>}
                              </form>
                            )}
                          </td>
                        )}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            ) : (
              <p style={{ fontSize: 13, color: 'var(--text-secondary)' }}>{t('rma.noReturnLines')}</p>
            )}
          </section>
          {lines.length > 0 && <RmaDiscrepancies key={detail.so_id} soId={detail.so_id} lines={lines}
            onChanged={async () => { await Promise.all([loadDetail(detail.so_id), loadRmas()]); }} />}
          {receipts.length > 0 && (
            <section className="section">
              <div className="section-title">{t('rma.receiptHistory')}</div>
              <table className="lines-table">
                <thead>
                  <tr>
                    <th>{t('common.sku')}</th>
                    <th>{t('common.qty')}</th>
                    <th>{t('rma.disposition')}</th>
                    <th>{t('common.bin')}</th>
                    <th>{t('backorders.reason')}</th>
                    <th>{t('rma.receivedBy')}</th>
                    <th>{t('rma.receivedAt')}</th>
                  </tr>
                </thead>
                <tbody>
                  {receipts.map((receipt) => {
                    const line = lines.find((entry) => entry.so_line_id === receipt.so_line_id);
                    const receivedAt = receipt.received_at && new Date(receipt.received_at);
                    const disposition = ['good', 'quarantine'].includes(receipt.disposition)
                      ? receipt.disposition : 'unknown';
                    return (
                      <tr key={receipt.receipt_id}>
                        <td className="mono">{line?.sku ?? receipt.so_line_id ?? '-'}</td>
                        <td>{receipt.quantity ?? '-'}</td>
                        <td>{t(`rma.disposition.${disposition}`)}</td>
                        <td className="mono">{receipt.bin_code ?? '-'}</td>
                        <td>{receipt.reason || '-'}</td>
                        <td>{receipt.received_by ?? '-'}</td>
                        <td>{receivedAt && Number.isFinite(receivedAt.getTime()) ? receivedAt.toLocaleString() : '-'}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </section>
          )}
        </Modal>
      )}

      {confirmVoid && detail && (
        <Modal
          title={t('rma.deleteTitle')}
          onClose={() => { if (!voiding) setConfirmVoid(false); }}
          footer={
            <>
              <button className="btn" onClick={() => setConfirmVoid(false)} disabled={voiding}>
                {t('common.cancel')}
              </button>
              <button
                className="btn btn-danger"
                onClick={voidReturn}
                disabled={voiding}
                data-testid="rma-void-confirm"
              >
                {t(voiding ? 'rma.deleting' : 'rma.deleteRma')}
              </button>
            </>
          }
        >
          <p style={{ marginTop: 0 }}>
            {t('rma.deleteBefore')} <span className="mono">{detail.so_number}</span> {t('rma.deleteAfter')}
          </p>
          {voidError && (
            <div className="form-error" data-testid="rma-void-error" style={{ marginTop: 8 }}>
              {voidError}
            </div>
          )}
        </Modal>
      )}
    </div>
  );
}
