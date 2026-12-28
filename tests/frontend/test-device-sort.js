/**
 * Tests for the order of the devices on the Device management and Health
 * tabs of the RAMSES RF UI panel: new ones first, the others by type and
 * name.
 */

import { describe, expect, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';

// As the backend gives them: by id. [id, type, name in Home Assistant, status]
const DEVICES = [
  ['01:145038', 'CTL', 'House', 'accepted'],
  ['04:000001', 'TRV', 'Room 10', 'accepted'],
  ['04:000002', 'TRV', 'room 2', 'lost'],
  ['04:000003', 'TRV', null, 'accepted'],
  ['04:000004', 'TRV', 'Attic', 'new'],
  ['04:000005', 'TRV', 'Bath', 'accepted'],
  ['13:000001', 'BDR', 'Pump', 'accepted'],
  ['18:000001', 'HGI', 'Gateway', 'new'],
  ['30:000001', null, 'Fan', 'discarded'],
];

/** The ids of the rows of a tab, from top to bottom. */
const rows = ({ change = {}, filter = 'all' } = {}) => {
  const Panel = customElements.get('ramses-extras-panel');
  const panel = new Panel();
  panel._tab = 'devices';
  panel._filter = filter;
  const devices = {};
  for (const [id, , name] of DEVICES)
    if (name) devices[id] = { name, identifiers: [['ramses_cc', id]] };
  panel._hass = { states: {}, devices, entities: {} };
  panel._data = {
    scan_enabled: true,
    devices: DEVICES.map(([device_id, likely_type, , status]) => ({
      device_id,
      likely_type,
      status: change[device_id] ?? status,
      orphaned: 'yes',
    })),
  };
  const box = document.createElement('div');
  box.innerHTML = panel._renderList();
  return [...box.querySelectorAll('tbody tr')].map(
    (row) => row.cells[0].textContent.match(/\d\d:\d{6}/)[0]
  );
};

// Not the new gateway: that is in the bar.
const IN_ORDER = [
  '04:000004', // new TRV
  '13:000001', // BDR
  '01:145038', // CTL
  '04:000005', // TRV Bath
  '04:000002', // TRV room 2
  '04:000001', // TRV Room 10
  '04:000003', // TRV without a name
  '30:000001', // no type
];

describe('Order of the devices', () => {
  test.each(['all', 'problems'])('new ones first, then by type and name: %s', (filter) => {
    expect(rows({ filter })).toEqual(IN_ORDER);
  });

  test('an accepted device goes to its place', () => {
    const ids = rows({ change: { '04:000004': 'accepted' } });
    expect(ids.slice(0, 4)).toEqual([
      '13:000001',
      '01:145038',
      '04:000004', // TRV Attic
      '04:000005',
    ]);
  });

  test.each(['new', 'accepted', 'lost', 'discarded', 'removed'])(
    'the filter %s is by type and name too',
    (filter) => {
      const change = Object.fromEntries(DEVICES.map(([id]) => [id, filter]));
      expect(rows({ filter, change })).toEqual([
        '13:000001', // BDR
        '01:145038', // CTL
        '04:000004', // TRV Attic
        '04:000005', // TRV Bath
        '04:000002', // TRV room 2
        '04:000001', // TRV Room 10
        '04:000003', // TRV without a name
        '30:000001', // no type
      ]);
    }
  );
});
