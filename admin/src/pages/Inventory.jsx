import { useState, useEffect, useMemo } from 'react';
import { api } from '../api.js';
import { useWarehouse } from '../warehouse.jsx';
import Modal from '../components/Modal.jsx';
import DataTable from '../components/DataTable.jsx';
import PageHeader from '../components/PageHeader.jsx';
import AiSuggestions from '../components/AiSuggestions.jsx';
import { useLocale } from '../i18n/locale.jsx';

// Page-level warehouse + bin filters were added on 2026-05-10 because the
// global topbar warehouse-picker was unreliable for some users (couldn't
// click into the dropdown), making cross-warehouse inventory inspection
// impossible. The page-level filters seed from the topbar context (so
// existing behavior is unchanged for users who were using the topbar) but
// can be independently changed without affecting global state.

export default function Inventory() {
  const { t } = useLocale();
  const { warehouseId: topbarWarehouseId } = useWarehouse();
  const [warehouses, setWarehouses] = useState([]);
  const [bins, setBins] = useState([]);
  const [warehouseFilter, setWarehouseFilter] = useState(topbarWarehouseId || null);
  const [binFilter, setBinFilter] = useState(null);
  const [data, setData] = useState([]);
  const [pagination, setPagination] = useState(null);
  const [page, setPage] = useState(1);
  const [searchInput, setSearchInput] = useState('');
  const [search, setSearch] = useState('');
  const [sortKey, setSortKey] = useState(null);
  const [sortDir, setSortDir] = useState('asc');
  const [loadedQuery, setLoadedQuery] = useState(null);
  const [revision, setRevision] = useState(0);
  const [release, setRelease] = useState(null);
  const [destinations, setDestinations] = useState(null);
  const [releasing, setReleasing] = useState(false);
  const [releaseError, setReleaseError] = useState('');
  const [releasedTransfer, setReleasedTransfer] = useState(null);

  // Load all warehouses once for the filter dropdown. Independent of topbar
  // context so the page-level filter works even if topbar picker doesn't.
  useEffect(() => {
    api.get('/admin/warehouses').then(async (res) => {
      if (!res?.ok) return;
      const json = await res.json();
      const list = json.warehouses || [];
      setWarehouses(list);
      setWarehouseFilter((current) => {
        const ids = list.map((warehouse) => warehouse.warehouse_id || warehouse.id);
        return ids.includes(current) ? current : (ids[0] ?? null);
      });
    });
  }, []);

  // Load bins for the selected warehouse so the bin-filter dropdown is
  // scoped (avoids showing bins from other warehouses that don't apply).
  useEffect(() => {
    if (!warehouseFilter) return;
    const controller = new AbortController();
    const params = new URLSearchParams({ warehouse_id: warehouseFilter, per_page: 200 });
    api.get(`/admin/bins?${params}`, { signal: controller.signal, silentPermissionDenied: true }).then(async (res) => {
      if (!res?.ok) return;
      const json = await res.json();
      if (!controller.signal.aborted) setBins(json.bins || []);
    }).catch(() => {});
    return () => controller.abort();
  }, [warehouseFilter]);

  const params = new URLSearchParams({ warehouse_id: warehouseFilter, page, per_page: 50 });
  if (binFilter) params.set('bin_id', binFilter);
  if (search) params.set('q', search);
  const inventoryQuery = warehouseFilter ? params.toString() : null;
  const queryKey = `${inventoryQuery}:${revision}`;
  const loading = inventoryQuery !== null && loadedQuery !== queryKey;
  useEffect(() => {
    if (!inventoryQuery) return;
    const controller = new AbortController();
    api.get(`/admin/inventory?${inventoryQuery}`, { signal: controller.signal }).then(async (res) => {
      const json = res?.ok ? await res.json() : null;
      if (controller.signal.aborted) return;
      setData(json?.inventory || []);
      setPagination(json ? { page: json.page, pages: json.pages, total: json.total, per_page: json.per_page } : null);
    }).catch(() => {
      if (!controller.signal.aborted) setData([]);
    }).finally(() => {
      if (!controller.signal.aborted) setLoadedQuery(queryKey);
    });
    return () => controller.abort();
  }, [inventoryQuery, queryKey]);

  async function openRelease(row) {
    setRelease({
      row,
      id: crypto.randomUUID(),
      binId: '',
      quantity: Math.min(row.quarantine_release_quantity, 100000),
      reason: '',
    });
    setDestinations(null);
    setReleaseError('');
    setReleasedTransfer(null);
    try {
      const res = await api.get(`/transfers/quarantine-destinations?warehouse_id=${row.warehouse_id}`);
      if (!res?.ok) throw new Error();
      const { bins: options } = await res.json();
      setDestinations(options);
    } catch {
      setReleaseError(t('inventory.releaseDestinationsError'));
    }
  }

  async function submitRelease(event) {
    event.preventDefault();
    if (releasing || !release.reason.trim()) return;
    setReleasing(true);
    setReleaseError('');
    const { row, id, quantity, binId, reason } = release;
    try {
      const res = await api.post('/transfers/move', {
        item_id: row.item_id,
        from_bin_id: row.bin_id,
        to_bin_id: Number(binId),
        quantity: Number(quantity),
        lot_number: row.lot_number,
        reason: reason.trim(),
        release_id: id,
      });
      if (!res?.ok) throw new Error();
      const result = await res.json();
      setRelease(null);
      setReleasedTransfer(result.transfer_id);
      setRevision((value) => value + 1);
    } catch {
      setReleaseError(t('inventory.releaseFailed'));
    } finally {
      setReleasing(false);
    }
  }

  function commitSearch() {
    setSearch(searchInput);
    setPage(1);
  }

  function handleSort(key) {
    if (sortKey === key) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortKey(key);
      setSortDir('asc');
    }
  }

  const sorted = useMemo(() => {
    if (!sortKey) return data;
    return [...data].sort((a, b) => {
      let av = a[sortKey], bv = b[sortKey];
      if (av == null) av = '';
      if (bv == null) bv = '';
      if (typeof av === 'number' && typeof bv === 'number') {
        return sortDir === 'asc' ? av - bv : bv - av;
      }
      const cmp = String(av).localeCompare(String(bv), undefined, { numeric: true });
      return sortDir === 'asc' ? cmp : -cmp;
    });
  }, [data, sortKey, sortDir]);

  const columns = [
    { key: 'sku', labelKey: 'common.sku', mono: true, sortable: true },
    { key: 'item_name', labelKey: 'common.itemName', sortable: true },
    { key: 'bin_code', labelKey: 'common.binCode', mono: true, sortable: true, render: (row) => row.bin_type === 'Quarantine'
      ? `${row.bin_code} · ${t('warehouseSimulation.binTypeQuarantine')}` : row.bin_code },
    { key: 'zone_name', labelKey: 'common.zone', sortable: true },
    { key: 'quantity_on_hand', labelKey: 'common.onHand', sortable: true },
    { key: 'available', labelKey: 'common.available', sortable: true, render: (r) => r.bin_type === 'Quarantine' ? 0 : (r.quantity_on_hand || 0) - (r.committed_to_orders || 0) },
    { key: 'last_counted_at', labelKey: 'inventory.lastCounted', mono: true, sortable: true, render: (r) => r.last_counted_at ? new Date(r.last_counted_at).toLocaleDateString() : '-' },
  ];
  if (data.some((row) => row.quarantine_release_quantity > 0)) {
    columns.push({
      key: 'release',
      labelKey: 'common.actions',
      render: (row) => row.quarantine_release_quantity > 0 && (
        <button type="button" className="btn btn-primary btn-sm" onClick={() => openRelease(row)}>
          {t('inventory.releaseQuarantine')}
        </button>
      ),
    });
  }

  return (
    <div>
      <PageHeader title={t('nav.inventory')} />
      {releasedTransfer && <p role="status">{t('inventory.releaseSuccess', { id: releasedTransfer })}</p>}
      {release && (
        <Modal title={t('inventory.releaseQuarantine')} onClose={() => !releasing && setRelease(null)}>
          <p>{release.row.sku} · {release.row.bin_code}{release.row.lot_number && ` · ${release.row.lot_number}`}</p>
          <form onSubmit={submitRelease}>
            <div className="form-group">
              <label htmlFor="quarantine-destination">{t('inventory.releaseDestination')}</label>
              <select id="quarantine-destination" className="form-input" required
                disabled={releasing || !destinations?.length} value={release.binId}
                onChange={(e) => setRelease({ ...release, binId: e.target.value })}>
                <option value="">{t(destinations?.length === 0 ? 'inventory.releaseNoDestinations' : 'inventory.releaseSelectDestination')}</option>
                {destinations?.map((bin) => <option key={bin.bin_id} value={bin.bin_id}>{bin.bin_code}</option>)}
              </select>
            </div>
            <div className="form-group">
              <label htmlFor="quarantine-quantity">{t('inventory.releaseQuantity')}</label>
              <input id="quarantine-quantity" className="form-input" type="number" required min="1"
                max={Math.min(release.row.quarantine_release_quantity, 100000)} value={release.quantity} disabled={releasing}
                onChange={(e) => setRelease({ ...release, quantity: e.target.value })} />
            </div>
            <div className="form-group">
              <label htmlFor="quarantine-reason">{t('inventory.releaseReason')}</label>
              <textarea id="quarantine-reason" className="form-input" required maxLength={200}
                value={release.reason} disabled={releasing}
                onChange={(e) => setRelease({ ...release, reason: e.target.value })} />
            </div>
            {releaseError && <p role="alert">{releaseError}</p>}
            <button type="submit" className="btn btn-primary" disabled={releasing || !release.binId || !release.reason.trim()}>
              {t(releasing ? 'common.loading' : 'inventory.releaseConfirm')}
            </button>
          </form>
        </Modal>
      )}
      {warehouseFilter && (
        <AiSuggestions
          kind="replenish"
          warehouseId={warehouseFilter}
          request={() => ({ path: '/admin/ai/replenishment', body: { warehouse_id: warehouseFilter } })}
        />
      )}
      <div className="filter-bar" style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center' }}>
        <select
          className="form-input"
          value={warehouseFilter || ''}
          onChange={(e) => {
            setWarehouseFilter(Number(e.target.value) || null);
            setBins([]);
            setBinFilter(null);
            setPage(1);
          }}
          style={{ minWidth: 180 }}
        >
          <option value="">{t('common.selectWarehouse')}</option>
          {warehouses.map((w) => {
            const wId = w.warehouse_id || w.id;
            return (
              <option key={wId} value={wId}>
                {(w.warehouse_code || w.code)} - {(w.warehouse_name || w.name)}
              </option>
            );
          })}
        </select>
        <select
          className="form-input"
          value={binFilter || ''}
          onChange={(e) => { setBinFilter(Number(e.target.value) || null); setPage(1); }}
          style={{ minWidth: 200 }}
          disabled={!warehouseFilter || bins.length === 0}
        >
          <option value="">{t('inventory.allBins')}</option>
          {bins.map((b) => {
            const bId = b.bin_id || b.id;
            return (
              <option key={bId} value={bId}>
                {b.bin_code}{b.zone_name ? ` (${b.zone_name})` : ''}
              </option>
            );
          })}
        </select>
        <input
          className="form-input"
          placeholder={t('inventory.searchPlaceholder')}
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter') commitSearch(); }}
          onBlur={commitSearch}
          style={{ minWidth: 280, flex: 1 }}
        />
        {loading && <span style={{ color: 'var(--text-secondary)', fontSize: 12 }}>{t('common.loading')}</span>}
      </div>
      {!warehouseFilter && (
        <div style={{ padding: 24, color: 'var(--text-secondary)', fontSize: 13 }}>
          {t('inventory.selectWarehouse')}
        </div>
      )}
      {warehouseFilter && (
        <DataTable
          rowKey="inventory_id"
          columns={columns}
          data={loading ? [] : sorted}
          pagination={pagination}
          onPageChange={setPage}
          sortKey={sortKey}
          sortDir={sortDir}
          onSort={handleSort}
        />
      )}
    </div>
  );
}
