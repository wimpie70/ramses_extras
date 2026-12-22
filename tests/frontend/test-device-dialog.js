/**
 * Tests for the device dialog of the RAMSES RF UI panel: Save name
 * saves only the name and leaves the dialog open, also while RAMSES RF
 * reloads after it.
 */

import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-panel.js';
import {
  assignDialog,
  OTHER_DEVICES,
} from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-home.js';

const CTL = '01:145038';
const TRV = '04:056053';
const FREE = '04:301122';

const makeTree = () => {
  const dev = (id) => ({ id, type: 'TRV', schema_name: '', entities: [] });
  const zone = (index, devices) => ({ index, devices, entities: [] });
  return {
    systems: [
      {
        id: CTL,
        devices: [],
        entities: [],
        zones: [zone('00', [dev(TRV)]), zone('01', [])],
      },
    ],
    gateways: [],
    other_devices: [dev(FREE)],
    zone_device_types: [{ type: 'TRV', role: 'actuator', name: 'Radiator valve' }],
  };
};

const open = (device, callWS) => {
  const Panel = customElements.get('ramses-rf-ui-panel');
  const panel = new Panel();
  panel._render = jest.fn();
  panel._hass = { callWS, devices: {}, states: {}, entities: {} };
  panel._tree = makeTree();
  panel._openAssign(device);
  return panel;
};

describe('device dialog: Save name', () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  test.each([
    ['in a zone', TRV],
    ['in Other devices', FREE],
  ])('saves only the name and stays open, for a device %s', async (_, id) => {
    const callWS = jest.fn().mockResolvedValue({});
    const panel = open(id, callWS);
    panel._assign.name = ' Radiator ';
    panel._assign.zone = `${CTL}|01`;

    await panel._saveName();

    expect(callWS.mock.calls).toEqual([
      [
        {
          type: 'ramses_extras/ramses_rf_ui/devices/name',
          device_id: id,
          name: 'Radiator',
        },
      ],
    ]);
    expect(panel._assign).toMatchObject({
      device: id,
      name: 'Radiator',
      zone: `${CTL}|01`,
      busy: false,
      error: null,
      note: 'Name saved.',
    });
    // The name counts as saved: the zone can be saved next.
    expect(panel._nameFirst()).toBe(false);
  });

  test('an unchanged name sends nothing and stays open', () => {
    const callWS = jest.fn();
    const panel = open(TRV, callWS);

    panel._saveName();

    expect(callWS).not.toHaveBeenCalled();
    expect(panel._assign).not.toBeNull();
  });

  test('a refused name stays open with the error', async () => {
    const panel = open(TRV, jest.fn().mockRejectedValue(new Error('No')));
    panel._assign.name = 'Radiator';

    await panel._saveName();

    expect(panel._assign).toMatchObject({ busy: false, error: 'No' });
    expect(panel._nameDirty()).toBe(true);
  });

  test('saving the zone waits for a reload, then closes', async () => {
    const callWS = jest
      .fn()
      .mockRejectedValueOnce({ code: 'not_loaded', message: 'not loaded' })
      .mockResolvedValue({});
    const panel = open(TRV, callWS);

    panel._saveAssign();
    await jest.advanceTimersByTimeAsync(2000);

    expect(callWS.mock.calls[1][0].type).toBe('ramses_extras/ramses_rf_ui/zones/assign');
    expect(panel._assign).toBeNull();
  });

  test('a load that fails during the reload leaves the dialog alone', async () => {
    const panel = open(TRV, jest.fn().mockRejectedValue(new Error('not loaded')));
    panel._render.mockClear();

    await panel._load();

    expect(panel._treeError).toBeNull();
    expect(panel._render).not.toHaveBeenCalled();
    expect(panel._assign).not.toBeNull();
  });
});

describe('device dialog: Other devices as the zone', () => {
  const html = (panel) => {
    const box = document.createElement('div');
    box.innerHTML = assignDialog(panel._hass, panel._tree, panel._assign);
    return box;
  };

  test('is offered for a device in a zone only', () => {
    const option = `#assign-zone option[value="${OTHER_DEVICES}"]`;

    expect(html(open(TRV, jest.fn())).querySelector(option)).not.toBeNull();
    expect(html(open(FREE, jest.fn())).querySelector(option)).toBeNull();
  });

  test('picked, it is selected and the type cannot be changed', () => {
    const panel = open(TRV, jest.fn());
    expect(html(panel).querySelector('#assign-type').disabled).toBe(false);

    panel._assign.zone = OTHER_DEVICES;

    expect(html(panel).querySelector('#assign-zone').value).toBe(OTHER_DEVICES);
    expect(html(panel).querySelector('#assign-type').disabled).toBe(true);
  });

  test('Save takes the device out of its zone', async () => {
    const callWS = jest.fn().mockResolvedValue({});
    const panel = open(TRV, callWS);
    panel._assign.zone = OTHER_DEVICES;

    panel._saveAssign();
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(callWS.mock.calls).toEqual([
      [{ type: 'ramses_extras/ramses_rf_ui/zones/remove', device_id: TRV }],
    ]);
    expect(panel._assign).toBeNull();
  });

  test('an unsaved name is still asked for first', () => {
    const callWS = jest.fn();
    const panel = open(TRV, callWS);
    panel._assign.zone = OTHER_DEVICES;
    panel._assign.name = 'Radiator';

    panel._saveAssign();

    expect(callWS).not.toHaveBeenCalled();
    expect(panel._assign.error).toMatch('Save the name first');
  });
});
