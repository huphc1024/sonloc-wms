import { useState } from 'react';
import {
  ArrowRightOutlined, CarOutlined, CheckCircleOutlined, CheckOutlined,
  DownloadOutlined, FileDoneOutlined, FilterOutlined, SwapOutlined,
  SearchOutlined, CalendarOutlined, RightOutlined,
} from '@ant-design/icons';
import { BRAND_NAME, BRAND_TAGLINE } from '../brand.js';
import './settlement.css';

const sampleTrips = [
  { id: 'TP-0128', origin: 'Bình Dương', destination: 'Đồng Nai', carrier: 'An Phát Logistics', date: '12 thg 12', base: 3200000, extra: 550000, expected: 720000, status: 'review' },
  { id: 'TP-0127', origin: 'TP. Hồ Chí Minh', destination: 'Long An', carrier: 'Vận tải Minh Tâm', date: '12 thg 12', base: 2100000, extra: 350000, expected: 350000, status: 'ready' },
  { id: 'TP-0126', origin: 'Bình Dương', destination: 'Tây Ninh', carrier: 'Tân Cảng Express', date: '11 thg 12', base: 2680000, extra: 400000, expected: 400000, status: 'ready' },
  { id: 'TP-0125', origin: 'Đồng Nai', destination: 'Bà Rịa', carrier: 'An Phát Logistics', date: '11 thg 12', base: 1920000, extra: 360000, expected: 480000, status: 'review' },
  { id: 'TP-0124', origin: 'Long An', destination: 'Tiền Giang', carrier: 'Mekong Transit', date: '10 thg 12', base: 1500000, extra: 360000, expected: 360000, status: 'closed' },
  { id: 'TP-0123', origin: 'TP. Hồ Chí Minh', destination: 'Bình Dương', carrier: 'Vận tải Minh Tâm', date: '10 thg 12', base: 1350000, extra: 200000, expected: 200000, status: 'closed' },
  { id: 'TP-0122', origin: 'Cần Thơ', destination: 'Vĩnh Long', carrier: 'Mekong Transit', date: '09 thg 12', base: 1250000, extra: 220000, expected: 220000, status: 'ready' },
  { id: 'TP-0121', origin: 'Đồng Nai', destination: 'Bình Dương', carrier: 'Tân Cảng Express', date: '08 thg 12', base: 2340000, extra: 280000, expected: 280000, status: 'closed' },
];

const statuses = { all: 'Tất cả', review: 'Cần đối soát', ready: 'Sẵn sàng chốt', closed: 'Đã chốt' };
const views = [
  { status: 'all', label: 'Danh sách chuyến', icon: CarOutlined },
  { status: 'review', label: 'Đối soát cước', icon: SwapOutlined },
  { status: 'closed', label: 'Cước đã chốt', icon: FileDoneOutlined },
];
const formatter = new Intl.NumberFormat('vi-VN');
const amount = (value) => formatter.format(value);
const money = (value) => `${amount(value)} ₫`;
const normalize = (text) => text.toLocaleLowerCase('vi-VN').normalize('NFD').replace(/\p{Diacritic}/gu, '').replaceAll('đ', 'd');

function Status({ value }) {
  return <span className={`tp-status tp-status--${value}`}>{statuses[value]}</span>;
}

function TripDetail({ trip, onMatch, onClose }) {
  const [confirm, setConfirm] = useState(false);
  if (!trip) return <aside className="tp-detail tp-detail-empty">Chọn chuyến để xem chi tiết cước.</aside>;
  const difference = trip.expected - trip.extra;

  return (
    <aside className="tp-detail" aria-label="Chi tiết chuyến">
      <div className="tp-detail-header">
        <div className="tp-detail-meta"><span>Chi tiết chuyến</span><span>{trip.date}</span></div>
        <div className="tp-detail-title"><h2>{trip.id}</h2><Status value={trip.status} /></div>
        <div className="tp-route-map">
          <div><small>Điểm đi</small><strong>{trip.origin}</strong></div>
          <div><small>Điểm đến</small><strong>{trip.destination}</strong></div>
        </div>
      </div>
      <div className="tp-detail-body">
        <div className="tp-carrier"><CarOutlined aria-hidden="true" /><span>Nhà vận tải<strong>{trip.carrier}</strong></span></div>
        <h3>Đối chiếu cước</h3>
        <table className="tp-fees">
          <thead><tr><th>Khoản cước</th><th>Khai báo</th><th>Bảng giá</th></tr></thead>
          <tbody>
            <tr><th scope="row">Cước chuyến</th><td>{amount(trip.base)}</td><td>{amount(trip.base)}</td></tr>
            <tr><th scope="row">Phụ phí bốc xếp</th><td>{amount(trip.extra)}</td><td>{amount(trip.expected)}</td></tr>
          </tbody>
        </table>
        {difference !== 0 && (
          <div className="tp-discrepancy">
            <div><strong>Lệch {money(Math.abs(difference))}</strong><span>Phụ phí khai báo khác bảng giá.</span></div>
            <button type="button" onClick={onMatch}>Áp dụng bảng giá</button>
          </div>
        )}
        <div className="tp-total"><span>{trip.status === 'closed' ? 'Cước đã chốt' : 'Cước theo bảng giá'}</span><strong>{money(trip.base + trip.expected)}</strong></div>
        {trip.status === 'review' && <button type="button" className="tp-primary" disabled>Chốt cước</button>}
        {trip.status === 'ready' && (confirm ? (
          <div className="tp-confirm">
            <p>Chốt {money(trip.base + trip.expected)} cho chuyến {trip.id}?</p>
            <div><button type="button" onClick={() => setConfirm(false)}>Quay lại</button><button type="button" className="tp-primary" onClick={onClose}>Xác nhận chốt</button></div>
          </div>
        ) : <button type="button" className="tp-primary" onClick={() => setConfirm(true)}>Chốt cước <ArrowRightOutlined aria-hidden="true" /></button>)}
        {trip.status === 'closed' && <p className="tp-closed"><CheckCircleOutlined aria-hidden="true" /> Đã xác nhận cước chuyến</p>}
      </div>
    </aside>
  );
}

export default function SettlementDemo() {
  const [trips, setTrips] = useState(sampleTrips);
  const [filter, setFilter] = useState('all');
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState(sampleTrips[0].id);
  const [notice, setNotice] = useState('');
  const counts = { all: trips.length, review: 0, ready: 0, closed: 0 };
  trips.forEach((trip) => { counts[trip.status] += 1; });
  const search = normalize(query.trim());
  const filtered = trips.filter((trip) => (filter === 'all' || filter === trip.status)
    && normalize(`${trip.id} ${trip.origin} ${trip.destination} ${trip.carrier}`).includes(search));
  const activeTrip = filtered.find((trip) => trip.id === selected) ?? filtered[0];

  function updateTrip(changes, message) {
    setTrips((current) => current.map((trip) => trip.id === activeTrip.id ? { ...trip, ...changes } : trip));
    setNotice(message);
  }

  function exportTrips() {
    const rows = filtered.map((trip) => [trip.id, trip.origin, trip.destination, trip.carrier, statuses[trip.status], trip.base + trip.expected]);
    const csv = [['Mã chuyến', 'Điểm đi', 'Điểm đến', 'Nhà vận tải', 'Trạng thái', 'Cước theo bảng giá (VND)'], ...rows];
    const content = csv.map((row) => row.map((cell) => `"${String(cell).replaceAll('"', '""')}"`).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob(['\uFEFF', content], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'tp-flow-doi-soat-demo.csv';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <div className="tp-shell">
      <aside className="tp-rail">
        <div className="tp-brand"><span className="tp-mark" aria-hidden="true"><i /><i /></span><div><strong>{BRAND_NAME}</strong><span>Quản trị vận hành</span></div></div>
        <nav className="tp-nav" aria-label="Nghiệp vụ">
          <span className="tp-nav-label">Vận tải & cước</span>
          {views.map(({ status, label, icon }) => {
            const Icon = icon;
            return (
              <button type="button" key={status} aria-pressed={filter === status} onClick={() => { setFilter(status); setQuery(''); }}>
                <Icon aria-hidden="true" /><span>{label}</span>{status === 'review' && <small>{counts.review}</small>}
              </button>
            );
          })}
        </nav>
        <div className="tp-rail-footer">{BRAND_TAGLINE}</div>
      </aside>
      <div className="tp-workspace">
        <header className="tp-topbar">
          <div className="tp-breadcrumb">Vận tải <RightOutlined aria-hidden="true" /> <strong>Đối soát chuyến</strong></div>
          <span className="tp-demo-label">Dữ liệu mẫu</span>
        </header>
        <main className="tp-main">
          <section className="tp-page-heading">
            <div><h1>Đối soát chuyến</h1><p>Kiểm tra chênh lệch và chốt cước theo từng chuyến.</p></div>
            <div className="tp-heading-actions">
              <span className="tp-period"><CalendarOutlined aria-hidden="true" /> 07–13 thg 12, 2026</span>
              <button type="button" className="tp-export" disabled={!filtered.length} onClick={exportTrips}><DownloadOutlined aria-hidden="true" /> Xuất CSV</button>
            </div>
          </section>
          <nav className="tp-stages" aria-label="Tiến độ đối soát">
            {['review', 'ready', 'closed'].map((status, index) => (
              <button type="button" key={status} className={`tp-stage tp-stage--${status}`} aria-pressed={filter === status} onClick={() => setFilter(status)}>
                <span className="tp-stage-index">0{index + 1}</span>
                <span className="tp-stage-content"><strong>{statuses[status]}</strong><small>{['Kiểm tra khoản lệch', 'Cước khớp bảng giá', 'Cước đã xác nhận'][index]}</small></span>
                <span className="tp-stage-count">{counts[status]}</span>
                {index !== 2 && <ArrowRightOutlined className="tp-stage-arrow" aria-hidden="true" />}
              </button>
            ))}
          </nav>
          <div className="tp-columns">
            <section className="tp-list" aria-labelledby="tp-trip-list-title">
              <div className="tp-list-header"><div><h2 id="tp-trip-list-title">Danh sách chuyến</h2><p>{filtered.length} / {trips.length} chuyến trong kỳ</p></div><label className="tp-search"><SearchOutlined aria-hidden="true" /><input aria-label="Tìm chuyến" placeholder="Mã chuyến, tuyến, nhà vận tải" value={query} onChange={(event) => setQuery(event.target.value)} /></label></div>
              <div className="tp-filters" aria-label="Lọc trạng thái"><FilterOutlined aria-hidden="true" />
                {Object.entries(statuses).map(([value, label]) => <button type="button" key={value} aria-pressed={filter === value} onClick={() => setFilter(value)}>{label}</button>)}
              </div>
              <div className="tp-table-wrap">
                <table className="tp-trips">
                  <thead><tr><th>Mã chuyến</th><th>Tuyến vận chuyển</th><th>Trạng thái</th><th>Cước dự kiến</th></tr></thead>
                  <tbody>
                    {filtered.map((trip) => (
                      <tr key={trip.id} data-current={activeTrip?.id === trip.id} onClick={() => setSelected(trip.id)}>
                        <td><button type="button" className="tp-trip-id" aria-current={activeTrip?.id === trip.id ? 'true' : undefined} onClick={() => setSelected(trip.id)}>{trip.id}</button><small>{trip.date}</small></td>
                        <td><strong>{trip.origin} <span className="tp-route-arrow">→</span> {trip.destination}</strong><small>{trip.carrier}</small></td>
                        <td><Status value={trip.status} /></td>
                        <td className="tp-price">{money(trip.base + trip.expected)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {!filtered.length && <p className="tp-no-results">Chưa có chuyến phù hợp. Thử đổi từ khóa hoặc bộ lọc.</p>}
              </div>
            </section>
            <TripDetail
              key={activeTrip?.id}
              trip={activeTrip}
              onMatch={() => updateTrip({ extra: activeTrip.expected, status: 'ready' }, `${activeTrip.id} đã khớp bảng giá.`)}
              onClose={() => updateTrip({ status: 'closed' }, `Đã chốt cước chuyến ${activeTrip.id}.`)}
            />
          </div>
          <div className="tp-notice" role="status">{notice && <><CheckOutlined aria-hidden="true" /> {notice}</>}</div>
        </main>
      </div>
    </div>
  );
}
