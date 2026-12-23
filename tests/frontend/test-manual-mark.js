/**
 * Unit tests for the hint on the M mark of the RAMSES RF UI home view:
 * it lists what was changed by hand on the device.
 */

import { describe, expect, test } from '@jest/globals';

import { renderHome } from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-home.js';

const CTL = '01:111111';
const CTL2 = '01:222222';

const hass = {
  devices: {},
  entities: {},
  states: {
    'climate.hall': {
      entity_id: 'climate.hall',
      state: 'heat',
      attributes: { friendly_name: 'Hall' },
    },
  },
};

const system = (id, zones) => ({
  id,
  type: 'CTL',
  main: id === CTL,
  learned: false,
  schema_name: '',
  entities: [],
  dhw: null,
  devices: [],
  zones,
});

/** The hint on the M of one device outside the zones, or null. */
const hintOf = (device) => {
  const zone = (ctl, index, name, entities = []) => ({
    id: `${ctl}_${index}`,
    index,
    name,
    entities,
    devices: [],
    learned: false,
  });
  const tree = {
    systems: [
      system(CTL, [zone(CTL, '00', 'Kitchen'), zone(CTL, '01', null, ['climate.hall'])]),
      system(CTL2, [zone(CTL2, '00', 'Workshop')]),
    ],
    gateways: [],
    device_names: {},
    other_devices: [{ id: '04:000001', type: 'TRV', role: 'other', entities: [], ...device }],
  };
  const box = document.createElement('div');
  box.innerHTML = renderHome(hass, tree, null);
  return box.querySelector('.manual')?.title ?? null;
};

const changed = (...changes) => hintOf({ manual: true, changes });

describe('hint on the M mark', () => {
  test('no mark on a device that was not changed', () => {
    expect(hintOf({ manual: false, changes: [] })).toBeNull();
  });

  test('names both zones, from the schema or Home Assistant', () => {
    expect(changed({ field: 'zone', from: `${CTL}_00`, to: `${CTL}_01` })).toBe(
      'This device was changed by hand in this panel:\n' +
        'Zone: Kitchen (zone 00) → Hall (zone 01)'
    );
  });

  test('a deleted zone has its number, and no zone is said so', () => {
    expect(changed({ field: 'zone', from: `${CTL}_07`, to: null })).toContain(
      'Zone: zone 07 → no zone'
    );
  });

  test('names the controllers for a move to another one', () => {
    expect(changed({ field: 'zone', from: `${CTL}_00`, to: `${CTL2}_00` })).toContain(
      `Kitchen (zone 00 of ${CTL}) → Workshop (zone 00 of ${CTL2})`
    );
  });

  test('one line for each other change, with the text escaped', () => {
    const hint = changed(
      { field: 'type', from: 'TRV', to: 'BDR' },
      { field: 'name', from: null, to: '"><b>x</b>' },
      { field: 'owner', from: 'me', to: 'neighbour' }
    );
    expect(hint.split('\n').slice(1)).toEqual([
      'Type: TRV → BDR',
      'Name: not set → "><b>x</b>',
      'Owner: me → neighbour',
    ]);
  });

  test('a mark without known changes keeps the short hint', () => {
    const short = 'This device was changed by hand in this panel';
    expect(changed()).toBe(short);
    expect(hintOf({ manual: true })).toBe(short);
  });
});
