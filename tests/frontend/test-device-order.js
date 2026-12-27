/**
 * Tests for ordering the devices of a zone in the RAMSES RF UI: the
 * arrows between two devices of the same type, and saving the order.
 */

import { beforeEach, describe, expect, jest, test } from '@jest/globals';

import { renderHome } from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-home.js';
import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';

const CTL = '01:145038';
const THM = '34:092243';
const [A, B, C] = ['04:000001', '04:000002', '04:000003'];
const RELAY = '13:000004';

const node = (id, type, role = 'actuator', more = {}) => ({
  id,
  type,
  role,
  entities: [],
  learned: false,
  schema_name: null,
  ...more,
});

const treeWith = (devices) => ({
  systems: [
    {
      id: CTL,
      type: 'CTL',
      main: true,
      learned: false,
      entities: [],
      dhw: null,
      devices: [],
      zones: [{ id: `${CTL}_00`, index: '00', name: 'Hall', entities: [], devices }],
    },
  ],
  gateways: [],
  other_devices: [],
  device_names: {},
});

const hass = { states: {}, devices: {}, entities: {} };

/** The pairs that have arrows between them. */
const swaps = (devices, opts = { editable: true }) => {
  const box = document.createElement('div');
  box.innerHTML = renderHome(hass, treeWith(devices), null, null, opts);
  return [...box.querySelectorAll('[data-swap]')].map((b) => b.dataset.swap);
};

const valves = () => [node(THM, 'THM', 'sensor'), node(A, 'TRV'), node(B, 'TRV'), node(C, 'TRV')];

describe('Arrows between the devices of a zone', () => {
  test('between valves, not under the sensor or the last one', () => {
    expect(swaps(valves())).toEqual([`${A}|${B}`, `${B}|${C}`]);
  });

  test('only between devices of the same type', () => {
    const devices = [node(A, 'TRV'), node(B, 'TRV'), node(RELAY, 'BDR')];
    expect(swaps(devices)).toEqual([`${A}|${B}`]);
  });

  test('not next to a learned device, or of an unknown type', () => {
    const learned = node(B, 'TRV', 'actuator', { learned: true });
    expect(swaps([node(A, 'TRV'), learned])).toEqual([]);
    expect(swaps([node(A, null), node(B, null)])).toEqual([]);
  });

  test('only while editing, and not while arranging zones', () => {
    expect(swaps(valves(), {})).toEqual([]);
    expect(swaps(valves(), { editable: true, arrange: CTL })).toEqual([]);
  });
});

describe('Saving the order', () => {
  let panel;
  const shown = () => panel._tree.systems[0].zones[0].devices.map((d) => d.id);

  beforeEach(() => {
    const Panel = customElements.get('ramses-extras-panel');
    panel = new Panel();
    panel._hass = { ...hass, callWS: jest.fn().mockResolvedValue({}) };
    panel._tree = treeWith(valves());
    panel._render = jest.fn();
    panel._load = jest.fn().mockResolvedValue();
  });

  test('shows the swap at once and saves it, without the sensor', async () => {
    const saved = panel._swapDevices(A, B);
    expect(shown()).toEqual([THM, B, A, C]);
    await saved;
    expect(panel._hass.callWS).toHaveBeenCalledWith({
      type: 'ramses_extras/ramses_rf_ui/zones/device_order',
      zone_id: `${CTL}_00`,
      order: [B, A, C],
    });
    expect(panel._treeNote).toBeNull();
  });

  test('loads the old order and says so when it cannot be saved', async () => {
    panel._hass.callWS.mockRejectedValueOnce({ message: 'Try again.' });
    await panel._swapDevices(A, B);
    expect(panel._load).toHaveBeenCalled();
    expect(panel._treeNote).toContain('Try again.');
  });
});

describe('Dragging a device to another zone', () => {
  test('leaves the arrows out of the picture, then fades the row', () => {
    jest.useFakeTimers();
    const Panel = customElements.get('ramses-extras-panel');
    const panel = new Panel();
    const root = document.createElement('div');
    root.getElementById = (id) => root.querySelector(`#${id}`);
    root.innerHTML = renderHome(hass, treeWith(valves()), null, null, {
      editable: true,
    });
    panel._hass = hass;
    panel._tree = treeWith(valves());
    panel._bindAssign(root);
    const row = root.querySelector(`[data-drag-device="${A}"]`);
    const start = new Event('dragstart');
    start.dataTransfer = { setData: jest.fn() };

    row.dispatchEvent(start);
    expect(row.classList.contains('dragged')).toBe(true);
    // Not faded yet: the browser copies the row now.
    expect(row.classList.contains('lifted')).toBe(false);
    jest.runAllTimers();
    expect(row.classList.contains('lifted')).toBe(true);

    row.dispatchEvent(new Event('dragend'));
    expect(row.classList.contains('dragged')).toBe(false);
    expect(row.classList.contains('lifted')).toBe(false);
    jest.useRealTimers();
  });
});
