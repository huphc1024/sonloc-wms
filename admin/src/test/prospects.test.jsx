import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import Prospects from '../pages/Prospects.jsx';
import { LocaleProvider } from '../i18n/locale.jsx';
import { api } from '../api.js';

vi.mock('../api.js', () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn() } }));
vi.mock('leaflet', () => ({
  default: {
    map: () => ({ setView() { return this; }, remove() {}, on() {}, off() {}, panTo() {},
      getBounds: () => ({ contains: () => true }) }),
    tileLayer: () => ({ addTo() {}, on() {} }),
    layerGroup: () => ({ addTo() { return this; }, clearLayers() {} }),
    divIcon: () => ({}),
    marker: () => ({ addTo() { return this; }, on() {}, getElement: () => null }),
    circleMarker: () => ({ addTo() {} }),
  },
}));

const row = { id: 1, version: 1, name: 'Alpha Factory', area: 'Bình Dương', address: '',
  latitude: 10.77, longitude: 106.69, status: 'new', needs: 'warehouse', notes: '', follow_up_on: null };

function response(data, status = 200) {
  return { status, ok: status < 400, json: async () => data };
}

function show() {
  render(<LocaleProvider><Prospects /></LocaleProvider>);
}

function fill(label, value) {
  fireEvent.change(screen.getByLabelText(label, { exact: true }), { target: { value } });
}

describe('Prospect survey', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.setItem('sentry_admin_locale', 'en');
    api.get.mockResolvedValue(response({ prospects: [row], areas: ['Bình Dương'], total: 1 }));
  });

  it('filters the list and map by a submitted search and area', async () => {
    show();
    await screen.findByText(row.name);
    fill('Name, area or address', 'Alpha');
    fireEvent.click(screen.getByRole('button', { name: 'Search' }));
    await waitFor(() => expect(api.get.mock.calls.some(([url]) => url.includes('q=Alpha'))).toBe(true));
    fill('Filter by area', 'Bình Dương');
    await waitFor(() => expect(api.get.mock.calls.some(([url]) =>
      new URL(url, 'http://localhost').searchParams.get('area') === 'Bình Dương')).toBe(true));
  });

  it('creates a point and reuses the request ID on an ambiguous retry', async () => {
    api.post.mockRejectedValueOnce(new Error('transport')).mockResolvedValue(response({ prospect: row }, 201));
    show();
    await screen.findByText(row.name);
    fireEvent.click(screen.getByRole('button', { name: 'Add survey point' }));
    fill('Company or place', 'Alpha Factory');
    fill('Area', 'Bình Dương');
    fill('Latitude', '10.77');
    fill('Longitude', '106.69');
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await screen.findByText(/Could not save/);
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await screen.findByText('Survey point saved.');
    expect(api.post.mock.calls[1][1]).toEqual(api.post.mock.calls[0][1]);
  });

  it('edits using the saved revision and refreshes after conflict', async () => {
    api.put.mockResolvedValue(response({ error: 'prospect_conflict' }, 409));
    show();
    fireEvent.click(await screen.findByRole('button', { name: /Alpha Factory/ }));
    fill('Needs', 'both');
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await screen.findByText(/This record changed/);
    expect(api.put).toHaveBeenCalledWith('/admin/prospects/1', expect.objectContaining({ version: 1, needs: 'both' }));
    await waitFor(() => expect(api.get).toHaveBeenCalledTimes(2));
  });
});
