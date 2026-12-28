/**
 * Tests for the names in the Device management table of the RAMSES RF UI
 * panel: the schema name, else any name Home Assistant has, as on Home.
 */

import { describe, expect, jest, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';

const ID = '04:000001';
const node = { id: ID, type: 'TRV', entities: ['sensor.trv'] };

const panelWith = (hass, tree = {}) => {
  const Panel = customElements.get('ramses-extras-panel');
  const panel = new Panel();
  panel._render = jest.fn();
  panel._load = jest.fn();
  panel._tab = 'devices';
  panel._hass = { states: {}, devices: {}, entities: {}, ...hass };
  panel._tree = { systems: [], gateways: [], other_devices: [node], ...tree };
  panel._data = { devices: [{ device_id: ID, status: 'accepted' }] };
  return panel;
};

const device = (domain, extra) => ({
  d1: { name: 'Living TRV', identifiers: [[domain, ID]], ...extra },
});

describe('Device management names', () => {
  test.each(['ramses_cc', 'mqtt'])('a %s device by its id', (domain) => {
    const panel = panelWith({ devices: device(domain) });

    expect(panel._renderRow(panel._data.devices[0])).toContain('Living TRV');
  });

  test('a device not in the tree', () => {
    const panel = panelWith({ devices: device('ramses_cc') }, { other_devices: [] });

    expect(panel._nameOf(ID)).toBe('Living TRV');
  });

  test.each(['new', 'discarded', 'removed', 'lost'])(
    'a %s device, not accepted and not in the tree',
    (status) => {
      const panel = panelWith({ devices: device('ramses_cc') }, { other_devices: [] });
      const row = { device_id: ID, status, in_schema: false };
      panel._data = { devices: [row], accepted: { hgi: false, ctl: false } };

      expect(panel._renderRow(row)).toContain('<div class="dev-name">Living TRV</div>');
      panel._search = 'living';
      expect(panel._devices()).toEqual([row]);
    }
  );

  test('the name given in Home Assistant wins over the default one', () => {
    const panel = panelWith({ devices: device('ramses_cc', { name_by_user: 'My TRV' }) });

    expect(panel._nameOf(ID)).toBe('My TRV');
  });

  test('through the device its entities belong to, also in the search', () => {
    const panel = panelWith({
      devices: { d1: { name: 'Living TRV', identifiers: [['other', 'x']] } },
      entities: { 'sensor.trv': { device_id: 'd1' } },
    });

    expect(panel._nameOf(ID)).toBe('Living TRV');
    panel._search = 'living';
    expect(panel._devices()).toHaveLength(1);
  });

  test('a controller by its climate entity', () => {
    const ctl = {
      id: '01:000001',
      entities: ['climate.main'],
      zones: [],
      devices: [],
    };
    const panel = panelWith(
      {
        states: {
          'climate.main': {
            entity_id: 'climate.main',
            attributes: { friendly_name: 'Main heating' },
          },
        },
      },
      { systems: [ctl] }
    );

    expect(panel._nameOf(ctl.id)).toBe('Main heating');
  });

  test('the schema name wins, and no name shows only the id', () => {
    const named = panelWith({ devices: device('ramses_cc') }, { device_names: { [ID]: 'Schema' } });
    expect(named._nameOf(ID)).toBe('Schema');

    const bare = panelWith({});
    expect(bare._renderRow(bare._data.devices[0])).not.toContain('dev-name');
  });

  test('a rename in Home Assistant redraws the table', () => {
    const panel = panelWith({ devices: device('ramses_cc') });
    const { devices } = panel._hass;

    panel.hass = { ...panel._hass, devices };
    expect(panel._render).not.toHaveBeenCalled();
    panel.hass = { ...panel._hass, devices: device('ramses_cc', { name_by_user: 'New' }) };
    expect(panel._render).toHaveBeenCalledTimes(1);
  });
});
