import { NavLink, useLocation } from 'react-router-dom';
import { useState, useEffect } from 'react';
import { api } from '../api.js';
import { useAuth } from '../auth.jsx';
import { useWarehouse } from '../warehouse.jsx';
import { useLocale } from '../i18n/locale.jsx';

import { NAV, canSeeNavItem } from '../pageAccess.js';

export default function Sidebar({ deliveryTripAccess } = {}) {
  const location = useLocation();
  const { user } = useAuth();
  const { warehouseId } = useWarehouse();
  const { t } = useLocale();
  const [counts, setCounts] = useState({});
  const [attendanceUser, setAttendanceUser] = useState(null);

  useEffect(() => {
    if (!user || (user.role !== 'ADMIN' && !user.allowed_pages?.some(
      (key) => key === 'attendance' || key === 'attendance-manage',
    ))) return;
    let active = true;
    api.get('/admin/attendance/access').then(async (response) => {
      if (!response?.ok) return;
      const access = await response.json();
      if (active && (access.punch || access.manage)) setAttendanceUser(user);
    }).catch(() => {});
    return () => { active = false; };
  }, [user]);

  const [subscriptionOperator, setSubscriptionOperator] = useState(null);

  useEffect(() => {
    if (user?.role !== 'ADMIN') return;
    let cancelled = false;
    api.get('/admin/subscriptions/access').then(async (response) => {
      if (response?.ok && (await response.json()).allowed && !cancelled) {
        setSubscriptionOperator(user);
      }
    }).catch(() => {});
    return () => { cancelled = true; };
  }, [user]);
  const [posActivityEnabled, setPosActivityEnabled] = useState(false);

  useEffect(() => {
    if (!canSeeNavItem(user, { pageKey: 'pos-activity' })) return;
    let cancelled = false;
    api.get(
      '/admin/pos-activity/access',
      { silentPermissionDenied: true },
    ).then(async (res) => {
      if (!res?.ok || cancelled) return;
      const data = await res.json();
      if (!cancelled) setPosActivityEnabled(data?.enabled === true);
    }).catch(() => {});
    return () => { cancelled = true; };
  }, [user]);

  useEffect(() => {
    if (!warehouseId || !canSeeNavItem(user, { pageKey: 'dashboard' })) return;
    api.get(
      `/admin/dashboard?warehouse_id=${warehouseId}`,
      { silentPermissionDenied: true },
    ).then(async (res) => {
      if (!res || !res.ok) return;
      const data = await res.json();
      setCounts({
        '/receiving': data.open_pos || 0,
        '/putaway': data.pending_putaway || 0,
        '/count-approvals': data.pending_adjustments || 0,
        // /picking, /packing, /shipping badges were removed alongside
        // their retired nav entries; the throughput counts still live
        // on the Dashboard page itself.
        // v1.8.0 (#296): pending TO approvals scoped to the active
        // warehouse (source OR destination match). Falls back to 0
        // when the dashboard endpoint is the older shape.
        '/transfer-orders': data.pending_to_approvals || 0,
      });
    });
  }, [location.pathname, warehouseId, user]);

  const navGroups = (posActivityEnabled
    ? NAV
    : NAV.map((group) => ({
        ...group,
        items: group.items.filter((item) => item.to !== '/pos-activity'),
      }))
  ).map((group) => ({
    ...group,
    items: group.items.filter((item) => {
      if (item.to === '/attendance' && attendanceUser !== user) return false;
      if (item.pageKey === 'delivery-trips' && !deliveryTripAccess?.allowed) return false;
      return item.operatorOnly ? user && subscriptionOperator === user : canSeeNavItem(user, item);
    }),
  })).filter((group) => group.items.length > 0);

  // Per-section collapse, persisted so a hidden section stays hidden across
  // reloads. The header carries a caret; clicking it toggles its items.
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem('sidebar.collapsed') || '{}');
    } catch {
      return {};
    }
  });
  function toggleGroup(label) {
    setCollapsed((c) => {
      const next = { ...c, [label]: !c[label] };
      try {
        localStorage.setItem('sidebar.collapsed', JSON.stringify(next));
      } catch {
        /* ignore quota / private-mode write failures */
      }
      return next;
    });
  }

  return (
    <nav className="sidebar">
      {navGroups.map((group) => {
        const isCollapsed = !!collapsed[group.labelKey];
        return (
          <div key={group.labelKey} className="sidebar-card">
            <div
              className="sidebar-group-label"
              role="button"
              tabIndex={0}
              aria-expanded={!isCollapsed}
              onClick={() => toggleGroup(group.labelKey)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  toggleGroup(group.labelKey);
                }
              }}
            >
              <span>{t(group.labelKey)}</span>
              <span className="sidebar-group-caret" aria-hidden>▾</span>
            </div>
            {!isCollapsed && group.items.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === '/'}
                className={({ isActive }) =>
                  `sidebar-link${isActive ? ' active' : ''}` // i18n-ignore
                }
              >
                <span>{t(item.labelKey)}</span>
                {counts[item.to] > 0 && (
                  <span className="sidebar-badge">{counts[item.to]}</span>
                )}
              </NavLink>
            ))}
          </div>
        );
      })}
    </nav>
  );
}
