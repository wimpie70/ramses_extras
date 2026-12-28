/**
 * Tests for the colour of the RSSI in the RAMSES RF UI panel: good, weak
 * or very weak, with the limits of ramses_rf.
 */

import { describe, expect, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';

/** The RSSI cell of a device with this signal. */
const cell = (rssi) => {
  const Panel = customElements.get('ramses-extras-panel');
  const panel = new Panel();
  panel._tab = 'devices';
  panel._hass = { states: {}, devices: {}, entities: {} };
  panel._data = { devices: [{ device_id: '04:000001', status: 'accepted', rssi }] };
  const body = document.createElement('tbody');
  body.innerHTML = panel._renderRow(panel._data.devices[0]);
  return body.querySelector('tr').cells[5];
};

describe('RSSI', () => {
  test.each([
    [-45, 'good', 'Strong signal'],
    [-60, 'good', 'Strong signal'],
    [-61, 'good', 'Normal signal'],
    [-75, 'good', 'Normal signal'],
    [-76, 'weak', 'Weak signal'],
    [-95, 'weak', 'Weak signal'],
    [-96, 'bad', 'Very weak signal: packets may be missed'],
  ])('%d dBm is %s', (rssi, level, text) => {
    const value = cell(rssi).querySelector('.rssi');
    expect(value.textContent).toBe(String(rssi));
    expect([...value.classList]).toEqual(['rssi', level]);
    expect(value.title).toBe(`${text} (${rssi} dBm)`);
  });

  test('has the colour of the number that is shown', () => {
    const value = cell(-75.4).querySelector('.rssi');
    expect(value.textContent).toBe('-75');
    expect(value.classList.contains('good')).toBe(true);
  });

  test.each([null, undefined])('is a plain – when it is %s', (rssi) => {
    expect(cell(rssi).textContent).toBe('–');
    expect(cell(rssi).querySelector('.rssi')).toBeNull();
  });
});
