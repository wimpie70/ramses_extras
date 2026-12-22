/**
 * Tests for the Bound to column of the RAMSES RF UI panel: a controller
 * has no parent, so the device the scan has there is not shown.
 */

import { describe, expect, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-panel.js';

const TRV = '04:120170';

const panelWith = (row) => {
  const Panel = customElements.get('ramses-rf-ui-panel');
  const panel = new Panel();
  panel._tab = 'devices';
  panel._hass = { states: {}, devices: {}, entities: {} };
  panel._data = { devices: [{ status: 'accepted', zone_index: '00', ...row }] };
  return panel;
};

const boundCell = (panel) => {
  const body = document.createElement('tbody');
  body.innerHTML = panel._renderRow(panel._data.devices[0]);
  return body.querySelector('tr').cells[3].textContent.trim();
};

describe('Bound to', () => {
  test.each([
    ['01:', { device_id: '01:087800' }],
    ['23:', { device_id: '23:087800' }],
    ['CTL type', { device_id: '12:087800', likely_type: 'CTL' }],
  ])('a controller (%s) shows no device and no zone', (_, row) => {
    const panel = panelWith({ ...row, bound_to: TRV });

    expect(boundCell(panel)).toBe('–');
    panel._search = TRV;
    expect(panel._devices()).toEqual([]);
  });

  test('another device shows its controller and zone, also in the search', () => {
    const panel = panelWith({ device_id: TRV, likely_type: 'TRV', bound_to: '01:087800' });

    expect(boundCell(panel)).toBe('01:087800 · zone 00');
    panel._search = '01:087800';
    expect(panel._devices()).toHaveLength(1);
  });
});
