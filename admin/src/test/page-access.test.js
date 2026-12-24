import { describe, expect, it } from 'vitest';
import { canSeeNavItem, employeeHome, pageForPath } from '../pageAccess.js';

describe('Admin page access', () => {
  const employee = { role: 'USER', allowed_pages: ['receiving', 'bins', 'settings', 'users'] };
  const canVisit = (path, user = employee) => canSeeNavItem(user, pageForPath(path));

  it('opens the first granted screen and enforces nested routes', () => {
    expect(employeeHome(employee)).toBe('/receiving');
    expect(canVisit('/')).toBe(false);
    expect(canVisit('/receiving')).toBe(true);
    expect(canVisit('/data/bins')).toBe(true);
    expect(canVisit('/data/warehouses')).toBe(false);
    expect(canVisit('/picking-tickets/3/print')).toBe(false);
  });

  it('reserves system pages even with old grants', () => {
    expect(canVisit('/settings')).toBe(false);
    expect(canVisit('/users')).toBe(false);
    expect(canVisit('/service/environments')).toBe(false);
    expect(canVisit('/settings', { role: 'ADMIN' })).toBe(true);
  });
});
