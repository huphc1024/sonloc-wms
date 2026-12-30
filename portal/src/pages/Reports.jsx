import { useState } from 'react';
import DataTable from '../components/DataTable.jsx';
import Pagination from '../components/Pagination.jsx';
import usePagedList from '../hooks/usePagedList.js';
import { useLocale } from '../i18n/locale.jsx';
import { formatDate, formatDateTime, formatNumber } from '../utils/format.js';

function ReportTable({ kind }) {
  const { t } = useLocale();
  const list = usePagedList(`/reports/${kind}`, 'rows');
  const columns = [
    { key: 'sku', label: t('inventory.col.sku'), mono: true },
    { key: 'item_name', label: t('inventory.col.name') },
    { key: 'warehouse_code', label: t('inventory.col.warehouse'), mono: true },
  ];
  if (kind === 'movements') {
    columns.push(
      { key: 'occurred_at', label: t('reports.time'), render: (row) => formatDateTime(row.occurred_at) },
      { key: 'kind', label: t('reports.kind'), render: (row) => t(`reports.kind.${row.kind}`) },
      { key: 'reference', label: t('reports.reference'), mono: true },
    );
  } else {
    columns.push(
      { key: 'lot_number', label: t('inventory.col.lot'), mono: true },
      { key: 'first_received', label: t('reports.firstReceived'), render: (row) => formatDate(row.first_received) },
      { key: 'age_days', label: t('reports.ageDays'), align: 'right',
        render: (row) => row.age_days === null ? t('reports.unknown') : formatNumber(row.age_days) },
    );
  }
  columns.push({ key: 'quantity', label: t('reports.quantity'), align: 'right', render: (row) => formatNumber(row.quantity) });

  return (
    <>
      <p className="page-note">{t(`reports.note.${kind}`)}</p>
      {list.error && <div className="alert alert-danger" role="alert">{list.error}</div>}
      <div className="card">
        <DataTable columns={columns} rows={list.rows} loading={list.loading} />
        <Pagination page={list.page} pageSize={list.pageSize} total={list.total} onChange={list.setPage} />
      </div>
    </>
  );
}

export default function Reports() {
  const { t } = useLocale();
  const [kind, setKind] = useState('movements');
  return (
    <div className="page">
      <div className="page-head">
        <h1>{t('reports.title')}</h1>
        <select className="form-input" aria-label={t('reports.select')} value={kind}
          onChange={(event) => setKind(event.target.value)}>
          <option value="movements">{t('reports.movements')}</option>
          <option value="aging">{t('reports.aging')}</option>
        </select>
      </div>
      <ReportTable key={kind} kind={kind} />
    </div>
  );
}
