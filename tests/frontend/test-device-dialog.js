/**
 * Tests for the device dialog of the RAMSES RF UI panel: Save name
 * saves only the name and leaves the dialog open, also while RAMSES RF
 * reloads after it.
 */

import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';
import { assignDialog } from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-home.js';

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
  const Panel = customElements.get('ramses-extras-panel');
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

describe('device dialog: Controller', () => {
  const sys = (id, indexes, extra = {}) => ({
    id,
    devices: [],
    entities: [],
    accepted: true,
    main: false,
    zones: indexes.map((index) => ({ index, devices: [], entities: [] })),
    ...extra,
  });
  const [A, MAIN, EMPTY, NEW] = ['01:000001', '01:000002', '01:000003', '01:000004'];

  /** The panel on a tree of four controllers; TRV is in zone 05 of A. */
  const openMany = (device, zone = null, hint = null) => {
    const panel = open(device, jest.fn().mockResolvedValue({}));
    const systems = [
      sys(A, ['04', '05']),
      sys(MAIN, ['00', '01'], { main: true }),
      sys(EMPTY, []),
      sys(NEW, ['00'], { accepted: false }),
    ];
    systems[0].zones[1].devices = [{ id: TRV, type: 'TRV', entities: [] }];
    panel._tree = { ...panel._tree, systems };
    panel._tree.other_devices[0].suggested_zone = hint;
    panel._assign = null;
    panel._openAssign(device, zone);
    return panel;
  };
  const selects = (panel) => {
    const box = document.createElement('div');
    box.innerHTML = assignDialog(panel._hass, panel._tree, panel._assign);
    const values = (id) => [...box.querySelectorAll(`#${id} option`)].map((o) => o.value);
    return {
      box,
      controllers: values('assign-controller'),
      zones: values('assign-zone'),
    };
  };

  test('lists the accepted controllers only, and the zones of the one picked', () => {
    const { controllers, zones } = selects(openMany(FREE));

    expect(controllers).toEqual([A, MAIN, EMPTY]);
    expect(zones).toEqual([`${MAIN}|00`, `${MAIN}|01`]);
  });

  test('starts on the main controller for a device in no zone', () => {
    expect(openMany(FREE)._assign).toMatchObject({ controller: MAIN, zone: `${MAIN}|00` });
  });

  test('starts on the controller and zone a device is in', () => {
    expect(openMany(TRV)._assign).toMatchObject({ controller: A, zone: `${A}|05` });
  });

  test('starts where the scan saw it, or on the zone dropped on', () => {
    const hint = { controller: A, index: '05' };

    expect(openMany(FREE, null, hint)._assign.zone).toBe(`${A}|05`);
    expect(openMany(FREE, `${MAIN}|01`, hint)._assign.zone).toBe(`${MAIN}|01`);
  });

  test('a controller that is not accepted falls back to the main one', () => {
    const hint = { controller: NEW, index: '00' };

    expect(openMany(FREE, null, hint)._assign.zone).toBe(`${MAIN}|00`);
    expect(openMany(FREE, `${NEW}|00`)._assign.zone).toBe(`${MAIN}|00`);
  });

  test('a controller with no zones cannot be saved to', () => {
    const panel = openMany(FREE);
    panel._assign.controller = EMPTY;
    panel._assign.zone = '';

    expect(selects(panel).box.querySelector('[data-assign-save]').disabled).toBe(true);
    panel._saveAssign();
    expect(panel._hass.callWS).not.toHaveBeenCalled();
  });
});
