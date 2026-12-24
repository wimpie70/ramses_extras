/**
 * Unit tests for the RAMSES RF UI home view layout options.
 *
 * Covers the zones per row setting on a phone-width view (the panel's
 * switch and the card's `phone_columns`), and device names the row
 * cuts short at the end (a name ending in a digit stays intact in the
 * markup).
 *
 * Runs under Jest's ESM support (node --experimental-vm-modules), so it
 * imports the real module instead of maintaining a mock copy.
 */

import { describe, expect, jest, test } from '@jest/globals';

import {
  HOME_STYLE,
  findZoneDevice,
  renderHome,
  zoneDeviceIds,
} from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-home.js';

globalThis.console = {
  log: jest.fn(),
  warn: jest.fn(),
  error: jest.fn(),
  debug: jest.fn(),
};

/** A one-system tree with one zone holding the given devices. */
const treeWith = (devices = []) => ({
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
      zones: [
        {
          id: '01:111111_00',
          index: '00',
          name: 'Bedroom',
          learned: false,
          entities: [],
          devices,
        },
      ],
    },
  ],
  gateways: [],
  other_devices: [],
  device_names: {},
});

const hass = { states: {}, devices: {}, entities: {}, user: { is_admin: true } };

const trv = (schemaName) => ({
  id: '04:157419',
  type: 'TRV',
  role: 'actuator',
  learned: false,
  entities: [],
  schema_name: schemaName,
});

describe('zones per row on a phone', () => {
  test('two per row by default: no one-column class', () => {
    const html = renderHome(hass, treeWith(), null);
    expect(html).toContain('class="zones "');
    expect(html).not.toContain('phone-one');
  });

  test('phoneColumns 1 marks the zones as one per row', () => {
    const html = renderHome(hass, treeWith(), null, 'all', { phoneColumns: 1 });
    expect(html).toContain('class="zones phone-one"');
  });

  test('the switch is drawn only where the caller asks for it', () => {
    expect(renderHome(hass, treeWith(), null)).not.toContain('data-phone-cols');
    const html = renderHome(hass, treeWith(), null, 'all', {
      phoneColumns: 1,
      phoneColumnsToggle: true,
    });
    expect(html).toContain('class="phone-cols"');
    expect(html).toMatch(/class="filter on" data-phone-cols="1"\s+aria-pressed="true"/);
    expect(html).toMatch(/class="filter " data-phone-cols="2"\s+aria-pressed="false"/);
  });

  test('the switch shows 2 as chosen when not set to 1', () => {
    const html = renderHome(hass, treeWith(), null, 'all', {
      phoneColumnsToggle: true,
    });
    expect(html).toMatch(/class="filter on" data-phone-cols="2"/);
  });
});

describe('Edit device on a zone', () => {
  const learned = { ...trv(null), learned: true };
  const shown = (devices) =>
    renderHome(hass, treeWith(devices), null, 'all', { editable: true }).includes(
      'data-edit-devices'
    );

  test('only when a device of it is in the schema', () => {
    expect(shown([trv(null)])).toBe(true);
    expect(shown([learned])).toBe(false);
  });

  test('offers only the devices of the schema', () => {
    const tree = treeWith([{ ...learned, id: '04:000009' }, trv(null)]);
    expect(zoneDeviceIds(tree, '01:111111|00')).toEqual(['04:157419']);
  });

  test('finds a device where the schema has it, not where it was learned', () => {
    const tree = treeWith([learned]);
    tree.systems[0].zones.push({ ...tree.systems[0].zones[0], index: '01', devices: [trv(null)] });
    expect(findZoneDevice(tree, '04:157419').from).toBe('01:111111|01');
  });
});

describe('device names cut short at the end', () => {
  test('a name ending in a digit is isolated whole, digit last', () => {
    const html = renderHome(hass, treeWith([trv('Bedroom 2')]), null);
    expect(html).toContain('<bdi>Bedroom 2</bdi>');
    expect(html).toContain('title="Bedroom 2 (04:157419)"');
  });

  test('a name with digits inside keeps its order', () => {
    const html = renderHome(hass, treeWith([trv('TRV 04 slaapkamer')]), null);
    expect(html).toContain('<bdi>TRV 04 slaapkamer</bdi>');
  });

  test('the device id is shown beside the name', () => {
    const html = renderHome(hass, treeWith([trv('Bedroom 2')]), null);
    expect(html).toContain('<span class="mono dev-id">04:157419</span>');
  });
});

describe('device row stylesheet', () => {
  test('a long name is cut at the end, not the front', () => {
    expect(HOME_STYLE).not.toMatch(/direction:\s*rtl/);
    expect(HOME_STYLE).toMatch(/\.devs \.dname \{[^}]*text-overflow: ellipsis/);
  });

  test('on a phone, a device in no zone has its reading and button on a second line', () => {
    const phone = HOME_STYLE.split('@container home (max-width: 560px)')[1].split('@container')[0];
    expect(phone).toMatch(/li:has\(\.assign-btn\) \{[^}]*flex-wrap: wrap/);
    expect(phone).toMatch(/li:has\(\.assign-btn\) > \.dev-tail \{[^}]*flex: 1 1 100%/);
  });

  test('the device type badge is never hidden', () => {
    expect(HOME_STYLE).not.toMatch(/\.dtype[^{]*\{[^}]*display:\s*none/);
  });
});
