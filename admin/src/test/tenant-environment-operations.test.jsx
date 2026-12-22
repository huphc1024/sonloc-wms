import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { api } from '../api.js';
import { LocaleProvider } from '../i18n/locale.jsx';
import TenantEnvironments from '../pages/TenantEnvironments.jsx';

vi.mock('../api.js', () => ({ api: { get: vi.fn() } }));

it('shows each tenant’s latest runtime and verified backup in the operator console', async () => {
  api.get.mockResolvedValue({
    ok: true,
    json: async () => ({
      environments: [
        {
          tenant: 'alpha', company_name: 'Alpha', revision: 1,
          probe_status: 'reachable', checked_at: '2025-08-02T02:00:00Z',
          runtime_version: '2.0.0', runtime_plan: 'warehouse_transport', runtime_warehouse_limit: 2,
          plan_code: 'warehouse', active_warehouse_limit: 1, plan_in_sync: false,
          backup_verified_at: '2025-08-02T01:00:00Z', backup_reference: 'BKP-01',
          alert_codes: ['plan_mismatch', 'backup_overdue'],
        },
        { tenant: 'beta', company_name: 'Beta', revision: 1, alert_codes: ['backup_due'] },
      ],
      history: [],
      plans: [{ code: 'warehouse', name: 'WMS Kho' }, { code: 'warehouse_transport', name: 'Kho + Vận tải' }],
    }),
  });
  render(<LocaleProvider><TenantEnvironments /></LocaleProvider>);
  expect(await screen.findByText('Plan or warehouse limit mismatch')).toBeInTheDocument();
  expect(screen.getByText('Verified backup is at least 24 hours old')).toBeInTheDocument();
  expect(screen.getByText('Verified backup is at least 18 hours old')).toBeInTheDocument();
  fireEvent.click(await screen.findByRole('button', { name: 'alpha' }));
  const alpha = (await screen.findByRole('heading', { name: 'Operations · alpha' })).closest('section');
  expect(within(alpha).getByText('2.0.0')).toBeInTheDocument();
  expect(within(alpha).getByText('Mismatch')).toBeInTheDocument();
  expect(within(alpha).getByText('BKP-01')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'beta' }));
  const beta = (await screen.findByRole('heading', { name: 'Operations · beta' })).closest('section');
  expect(within(beta).getByText('Not checked yet')).toBeInTheDocument();
  expect(screen.queryByText('BKP-01')).not.toBeInTheDocument();
});
