export const NAV = [
  {
    labelKey: 'nav.floor',
    items: [
      { to: '/', labelKey: 'nav.dashboard', pageKey: 'dashboard' },
      { to: '/inventory', labelKey: 'nav.inventory', pageKey: 'inventory' },
      { to: '/attendance', labelKey: 'nav.attendance', pageKeys: ['attendance', 'attendance-manage'] },
      { to: '/cycle-counts', labelKey: 'nav.counts', pageKey: 'cycle-counts' },
      { to: '/count-approvals', labelKey: 'nav.approvals', pageKey: 'count-approvals' },
      { to: '/ai-assistant', labelKey: 'nav.aiAssistant', pageKey: 'ai-assistant' },
    ],
  },
  {
    labelKey: 'nav.inbound',
    items: [
      { to: '/purchase-orders', labelKey: 'nav.purchaseOrders', pageKey: 'purchase-orders' },
      { to: '/receiving', labelKey: 'nav.receiving', pageKey: 'receiving' },
      { to: '/putaway', labelKey: 'nav.putaway', pageKey: 'putaway' },
    ],
  },
  {
    labelKey: 'nav.outbound',
    items: [
      { to: '/sales-orders', labelKey: 'nav.salesOrders', pageKey: 'sales-orders' },
      { to: '/pos-activity', labelKey: 'nav.posActivity', pageKey: 'pos-activity' },
      { to: '/fraud', labelKey: 'nav.fraud', pageKey: 'fraud' },
      { to: '/backorders', labelKey: 'nav.backorders', pageKey: 'backorders' },
      { to: '/picking-tickets', labelKey: 'nav.pickingTickets', pageKey: 'picking-tickets' },
      { to: '/returns', labelKey: 'nav.returns', pageKey: 'sales-orders' },
      { to: '/picking-batches', labelKey: 'nav.pickingBatches', pageKey: 'picking-batches' },
      { to: '/delivery-trips', labelKey: 'nav.deliveryTrips', pageKey: 'delivery-trips' },
    ],
  },
  {
    labelKey: 'nav.warehouse',
    items: [
      { to: '/warehouse-simulation', labelKey: 'nav.simulation', pageKey: 'warehouse-simulation' },
      { to: '/warehouse-3d', labelKey: 'nav.warehouse3d', pageKey: 'warehouse-simulation' },
      { to: '/items', labelKey: 'nav.items', pageKey: 'items' },
      { to: '/vendors', labelKey: 'nav.vendors', pageKey: 'vendors' },
      { to: '/adjustments', labelKey: 'nav.adjustments', pageKey: 'adjustments' },
      { to: '/inter-warehouse-transfers', labelKey: 'nav.transfers', pageKey: 'inter-warehouse-transfers' },
      { to: '/transfer-orders', labelKey: 'nav.transferOrders', pageKey: 'transfer-orders' },
        { to: '/data', labelKey: 'nav.data', pageKeys: ['warehouses', 'bins', 'zones', 'preferred-bins'] },
        { to: '/pallets', labelKey: 'nav.pallets', pageKey: 'pallets' },
        { to: '/expiry', labelKey: 'nav.expiry', pageKey: 'expiry' },
        { to: '/vehicle-movements', labelKey: 'nav.vehicleMovements', pageKey: 'vehicle-movements' },
    ],
  },
    {
      labelKey: 'nav.billing',
      items: [
        { to: '/customers', labelKey: 'nav.customers', pageKey: 'billing' },
        { to: '/prospects', labelKey: 'nav.prospects', pageKey: 'prospect-survey' },
        { to: '/rate-cards', labelKey: 'nav.rateCards', pageKey: 'billing' },
        { to: '/rentals', labelKey: 'nav.rentals', pageKey: 'billing' },
        { to: '/invoices', labelKey: 'nav.invoices', pageKey: 'billing' },
      ],
    },
  {
    labelKey: 'nav.serviceManagement',
    items: [
      { to: '/service/overview', labelKey: 'nav.serviceOverview', adminOnly: true },
      { to: '/service/environments', labelKey: 'nav.tenantEnvironments', operatorOnly: true },
      { to: '/service/subscriptions', labelKey: 'nav.subscriptions', operatorOnly: true },
    ],
  },
  {
    labelKey: 'nav.system',
    items: [
      { to: '/users', labelKey: 'nav.users', adminOnly: true },
      { to: '/customer-users', labelKey: 'nav.customerUsers', pageKey: 'customer-users' },
      { to: '/api-tokens', labelKey: 'nav.apiTokens', pageKey: 'api-tokens' },
      { to: '/inbound', labelKey: 'nav.inboundActivity', pageKey: 'inbound' },
      { to: '/consumer-groups', labelKey: 'nav.consumerGroups', pageKey: 'consumer-groups' },
      { to: '/webhooks', labelKey: 'nav.webhooks', pageKey: 'webhooks' },
      { to: '/channels', labelKey: 'nav.channels', pageKey: 'channels' },
      { to: '/notifications', labelKey: 'nav.notifications', pageKey: 'notifications' },
      { to: '/audit-log', labelKey: 'nav.auditLog', pageKey: 'audit-log' },
      { to: '/imports', labelKey: 'nav.import', pageKey: 'imports' },
      { to: '/integrations', labelKey: 'nav.integrations', pageKey: 'integrations' },
      { to: '/settings', labelKey: 'nav.settings', adminOnly: true },
    ],
  },
];

export function canSeeNavItem(user, item) {
  if (!user) return false;
  if (item.operatorOnly) return user.role === 'ADMIN';
  if (user.role === 'ADMIN') return true;
  if (item.adminOnly) return false;
  const allowed = user.allowed_pages;
  if (!Array.isArray(allowed)) return false;
  if (item.pageKeys) {
    return item.pageKeys.some((k) => allowed.includes(k));
  }
  if (item.pageKey) {
    return allowed.includes(item.pageKey);
  }
  return true;
}


const ROUTES = NAV.flatMap(({ items }) => items);
const DATA_PAGES = ROUTES.find((item) => item.to === '/data').pageKeys;

export function pageForPath(pathname) {
  const path = pathname.replace(/\/+$/, '') || '/';
  const data = path.startsWith('/data/') ? path.slice(6) : path.slice(1);
  if (DATA_PAGES.includes(data)) return { pageKey: data };
  if (path === '/rma') return { pageKey: 'sales-orders' };
  return ROUTES.find((item) => item.to === '/' ? path === '/' :
    path === item.to || path.startsWith(item.to + '/'));
}

export function employeeHome(user) {
  return ROUTES.find((item) => !item.operatorOnly && canSeeNavItem(user, item))?.to;
}
