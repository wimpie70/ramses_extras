/**
 * Unit tests for name resolution in the RAMSES RF UI home view.
 *
 * Covers the rule the panel follows everywhere: the schema `_name`
 * wins over the Home Assistant name, a source hint is shown only when
 * the two differ, and the rename dialog offers the HA name as a greyed
 * placeholder (so clearing the box removes the schema name).
 *
 * Runs under Jest's ESM support (node --experimental-vm-modules), so it
 * imports the real module instead of maintaining a mock copy.
 */

import { describe, expect, jest, test } from '@jest/globals';

import {
  renderHome,
  renameZoneDialog,
  zoneHaName,
  deviceHaName,
} from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-home.js';

globalThis.console = {
  log: jest.fn(),
  warn: jest.fn(),
  error: jest.fn(),
  debug: jest.fn(),
};

/** A climate state object as `hass.states` holds it. */
const climate = (entityId, friendlyName) => ({
  entity_id: entityId,
  attributes: { friendly_name: friendlyName },
});

/** A one-system tree with a single zone (and optional zone devices). */
const treeWith = (zone, devices = []) => ({
  systems: [
    {
      id: '01:111111',
      type: 'CTL',
      main: true,
      learned: false,
      schema_name: '',
      entities: [],
      dhw: null,
      devices: [],
      zones: [{ learned: false, devices, ...zone }],
    },
  ],
  gateways: [],
  other_devices: [],
  device_names: {},
});

describe('zone name resolution', () => {
  test('shows the schema _name over a different HA name, and flags the source', () => {
    const tree = treeWith({
      id: '01:111111_00',
      index: '00',
      name: 'Kitchen',
      entities: ['climate.old_kitchen'],
    });
    const hass = {
      states: { 'climate.old_kitchen': climate('climate.old_kitchen', 'Old Kitchen') },
      devices: {},
      entities: {},
      user: { is_admin: true },
    };

    const html = renderHome(hass, tree, null);

    expect(html).toContain('class="zone-name">Kitchen');
    expect(html).toContain('name-mark');
    // The HA name is surfaced in the hint, not as the shown name.
    expect(html).toContain('Old Kitchen');
  });

  test('falls back to the HA name when the schema has none, with no source hint', () => {
    const tree = treeWith({
      id: '01:111111_00',
      index: '00',
      name: null,
      entities: ['climate.bedroom'],
    });
    const hass = {
      states: { 'climate.bedroom': climate('climate.bedroom', 'Bedroom') },
      devices: {},
      entities: {},
      user: { is_admin: true },
    };

    const html = renderHome(hass, tree, null);

    expect(html).toContain('class="zone-name">Bedroom');
    expect(html).not.toContain('name-mark');
  });
});

describe('_name mark', () => {
  const hass = (haName) => ({
    states: {},
    devices: {
      dev1: {
        name: haName,
        name_by_user: null,
        identifiers: [['ramses_cc', '04:157419']],
      },
    },
    entities: {},
    user: { is_admin: true },
  });
  const trv = { id: '04:157419', type: 'TRV', role: 'actuator', learned: false, entities: [] };
  const zone = { id: '01:111111_00', index: '00', name: 'Kitchen', entities: [] };

  /** The html with one name in the schema and one in Home Assistant. */
  const named = {
    zone: (name, haName) =>
      renderHome(
        { ...hass(null), states: { 'climate.k': climate('climate.k', haName) } },
        treeWith({ ...zone, name, entities: ['climate.k'] }),
        null
      ),
    controller: (name, haName) => {
      const tree = treeWith({ ...zone, name: null });
      Object.assign(tree.systems[0], { schema_name: name, entities: ['climate.c'] });
      const states = { 'climate.c': climate('climate.c', haName) };
      return renderHome({ ...hass(null), states }, tree, null);
    },
    device: (name, haName) =>
      renderHome(
        hass(haName),
        treeWith({ ...zone, name: null }, [{ ...trv, schema_name: name }]),
        null
      ),
    gateway: (name, haName) => {
      const tree = treeWith({ ...zone, name: null });
      tree.gateways = [{ id: '04:157419', type: 'HGI', entities: [], schema_name: name }];
      return renderHome(hass(haName), tree, null);
    },
  };

  test.each(Object.keys(named))('marks a %s only when HA has another name', (kind) => {
    const same = named[kind]('Upstairs', 'Upstairs');
    expect(same).toContain('Upstairs');
    expect(same).not.toContain('name-mark');

    const other = named[kind]('Upstairs', 'Old name');
    expect(other).toContain(
      'Name modified: set with _name in the schema. Home Assistant: “Old name”'
    );
    // Home Assistant has no name for it.
    expect(named[kind]('Upstairs', null)).toContain(
      'title="Name modified: set with _name in the schema."'
    );
  });

  test('does not mark a device that has no _name', () => {
    const tree = treeWith({ ...zone, name: null }, [{ ...trv, schema_name: null }]);

    const html = renderHome(hass('Kitchen TRV'), tree, null);

    expect(html).not.toContain('name-mark');
  });
});

describe('device name resolution', () => {
  test('tags a device whose schema name differs from its HA name', () => {
    const tree = treeWith({ id: '01:111111_00', index: '00', name: 'Kitchen', entities: [] }, [
      {
        id: '04:157419',
        type: 'TRV',
        role: 'actuator',
        learned: false,
        entities: [],
        schema_name: 'Kitchen TRV',
      },
    ]);
    const hass = {
      states: {},
      devices: {
        dev1: {
          name: 'Living Room TRV',
          name_by_user: null,
          identifiers: [['ramses_cc', '04:157419']],
        },
      },
      entities: {},
      user: { is_admin: true },
    };

    const html = renderHome(hass, tree, null);

    expect(html).toContain('class="dname" title="Kitchen TRV (04:157419)"><bdi>Kitchen TRV</bdi>');
    expect(html).toContain('name-mark');
    expect(html).toContain('Living Room TRV');
  });
});

describe('rename dialog placeholder', () => {
  const tree = { systems: [{ id: '01:111111', zones: [] }] };

  test('edits the schema name, offers the HA name as a placeholder', () => {
    const html = renameZoneDialog(tree, {
      controller: '01:111111',
      index: '00',
      name: 'Kitchen',
      nameNow: 'Kitchen',
      haName: 'Old Kitchen',
      schemaName: 'Kitchen',
    });

    expect(html).toContain('value="Kitchen"');
    expect(html).toContain('placeholder="Old Kitchen"');
  });

  test('a cleared box keeps the HA placeholder and an empty value', () => {
    const html = renameZoneDialog(tree, {
      controller: '01:111111',
      index: '00',
      name: '',
      nameNow: 'Kitchen',
      haName: 'Old Kitchen',
      schemaName: 'Kitchen',
    });

    expect(html).toContain('value=""');
    expect(html).toContain('placeholder="Old Kitchen"');
  });
});

describe('HA-name helpers', () => {
  test('zoneHaName reads the climate friendly_name', () => {
    const hass = {
      states: { 'climate.x': climate('climate.x', 'Living Room') },
    };
    expect(zoneHaName(hass, { entities: ['climate.x'] })).toBe('Living Room');
    expect(zoneHaName(hass, { entities: [] })).toBe('');
  });

  test('deviceHaName reads the device-registry name', () => {
    const hass = {
      states: {},
      devices: {
        d: { name: 'Hall TRV', identifiers: [['ramses_cc', '04:000001']] },
      },
      entities: {},
    };
    expect(deviceHaName(hass, { id: '04:000001', entities: [] })).toBe('Hall TRV');
    expect(deviceHaName(hass, { id: '04:999999', entities: [] })).toBe('');
  });
});
