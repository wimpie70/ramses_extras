/**
 * The dashboard card lost its fans in the panel split: the tree grew a
 * `ventilation` bucket, but the card only passed `systems`, `gateways`
 * and `other_devices` to renderHome.  The card now renders a compact,
 * passive ventilation section — no zoom buttons or control toggles,
 * the card has no bindings for them.
 */

import { describe, expect, jest, test } from '@jest/globals';

import { renderHome } from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-home.js';

globalThis.console = {
  log: jest.fn(),
  warn: jest.fn(),
  error: jest.fn(),
  debug: jest.fn(),
};

const hass = {
  states: {
    'fan.fan_32_153289': { entity_id: 'fan.fan_32_153289', state: 'auto' },
    'sensor.32_153289_fan_mode': {
      entity_id: 'sensor.32_153289_fan_mode',
      state: 'auto',
    },
  },
  devices: {},
  entities: {},
  user: { is_admin: true },
};

const fan = {
  id: '32:153289',
  learned: false,
  accepted: true,
  type: 'FAN',
  scheme: 'itho',
  bound_remote: '37:168270',
  schema_name: 'Woonkamer fan',
  entities: ['fan.fan_32_153289', 'sensor.32_153289_fan_mode'],
  remotes: [
    {
      id: '37:168270',
      type: 'RMT',
      role: 'remote',
      learned: false,
      schema_name: '',
      entities: [],
      bound_command: true,
    },
  ],
  sensors: [
    {
      id: '37:126776',
      type: 'CO2',
      role: 'sensor',
      learned: false,
      schema_name: '',
      entities: [],
    },
  ],
  areas: [],
  control: null,
};

const tree = {
  systems: [],
  ventilation: [fan],
  gateways: [],
  other_devices: [],
  device_names: {},
};

describe('ventilation section on the dashboard card', () => {
  test('the fan renders with its name, speed and scheme', () => {
    const html = renderHome(hass, tree, null, 'all', {});
    expect(html).toContain('Ventilation');
    expect(html).toContain('Woonkamer fan');
    expect(html).toContain('auto');
    expect(html).toContain('itho');
  });

  test('remotes and sensors render as device rows', () => {
    const html = renderHome(hass, tree, null, 'all', {});
    expect(html).toContain('37:168270');
    expect(html).toContain('37:126776');
    expect(html).toContain('command channel');
  });

  test('no interactive panel controls leak into the card', () => {
    const html = renderHome(hass, tree, null, 'all', {});
    expect(html).not.toContain('data-zoom-fan');
    expect(html).not.toContain('data-area-toggle');
    expect(html).not.toContain('data-ctl-toggle');
  });

  test('opts.ventilation === false suppresses the section (the panel)', () => {
    const html = renderHome(hass, tree, null, 'all', { ventilation: false });
    expect(html).not.toContain('Ventilation');
    expect(html).not.toContain('Woonkamer fan');
  });

  test('hidden when one of several controllers is picked', () => {
    // The section only renders in the all-systems view; zooming into
    // one controller hides it, like the gateway section.
    const ctl = (id) => ({
      id,
      type: 'CTL',
      main: id === '01:111111',
      learned: false,
      schema_name: '',
      entities: [],
      dhw: null,
      devices: [],
      zones: [],
    });
    const multi = { ...tree, systems: [ctl('01:111111'), ctl('01:222222')] };
    const zoomed = renderHome(hass, multi, null, '01:111111', {});
    expect(zoomed).not.toContain('Woonkamer fan');
    const all = renderHome(hass, multi, null, 'all', {});
    expect(all).toContain('Woonkamer fan');
  });
});
