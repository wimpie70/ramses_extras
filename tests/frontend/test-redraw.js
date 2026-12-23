/**
 * Tests for when the RAMSES RF UI panel and card redraw by themselves:
 * only when something looks different and never in the user's way, what
 * they show while RAMSES RF reloads, and the errors of an action.
 */

import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import {
  Drawer,
  assignDialog,
} from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-home.js';
import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-panel.js';
import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-cards.js';

const CTL = '01:145038';
const [A, B] = ['04:000001', '04:000002'];
const CLIMATE = 'climate.hall';
const NOT_LOADED = { code: 'not_loaded', message: 'RAMSES RF is not loaded' };

const makeTree = () => {
  const valve = (id) => ({ id, type: 'TRV', role: 'actuator', learned: false, entities: [] });
  return {
    systems: [
      {
        id: CTL,
        type: 'CTL',
        main: true,
        entities: ['climate.ctl'],
        dhw: null,
        devices: [],
        zones: [
          {
            id: `${CTL}_00`,
            index: '00',
            name: null,
            entities: [CLIMATE],
            devices: [valve(A), valve(B)],
          },
          { id: `${CTL}_01`, index: '01', name: 'Attic', entities: [], devices: [] },
          { id: `${CTL}_02`, index: '02', name: null, entities: [], devices: [] },
        ],
      },
    ],
    gateways: [],
    other_devices: [],
    device_names: {},
    zone_device_types: [{ type: 'TRV', role: 'actuator', name: 'Radiator valve' }],
  };
};

const scan = () => ({
  scan_enabled: true,
  accepted: { hgi: true, controller: true },
  owner: 'me',
  root_owner: 'me',
  owners: ['me', 'other'],
  devices: [{ device_id: A, status: 'accepted', in_schema: true, schema_owner: 'me' }],
});

const climate = (temperature, name = 'Hall') => ({
  entity_id: CLIMATE,
  state: 'heat',
  attributes: { current_temperature: temperature, friendly_name: name },
});
const controller = {
  entity_id: 'climate.ctl',
  state: 'heat',
  attributes: { friendly_name: 'House', hvac_modes: ['heat', 'off'] },
};

/** A Home Assistant whose websocket answers come from `reply`. */
const makeHass = (reply = {}) => ({
  states: { [CLIMATE]: climate(20), 'climate.ctl': controller },
  devices: {},
  entities: {},
  user: { is_admin: true },
  callService: jest.fn().mockResolvedValue(undefined),
  callWS: jest.fn(async (msg) => {
    const kind = msg.type.split('/').slice(-2).join('/');
    const answer = reply[kind] ?? { 'systems/tree': makeTree, 'discovery/devices': scan }[kind];
    return answer ? answer(msg) : {};
  }),
});

/** The suite setup mocks the shadow root: use a real element. */
const withRoot = (el) => {
  const root = document.createElement('div');
  document.body.append(root);
  root.getElementById = (id) => root.querySelector(`#${id}`);
  Object.defineProperty(root, 'activeElement', {
    get: () => (root.contains(document.activeElement) ? document.activeElement : null),
  });
  el.shadowRoot = root;
  el.isConnected = true;
  return root;
};

const openPanel = async (hass, tab = 'home') => {
  const Panel = customElements.get('ramses-rf-ui-panel');
  const panel = new Panel();
  const root = withRoot(panel);
  window.history.replaceState(null, '', `/#${tab}`);
  panel.connectedCallback();
  panel.hass = hass;
  await jest.advanceTimersByTimeAsync(10);
  return { panel, root };
};

const openCard = async (hass, config = {}) => {
  const Card = customElements.get('ramses-rf-ui-home-card');
  const card = new Card();
  const root = withRoot(card);
  card.setConfig(config);
  card.connectedCallback();
  card.hass = hass;
  await jest.advanceTimersByTimeAsync(10);
  return { card, root };
};

const withStates = (hass, states) => ({ ...hass, states: { ...hass.states, ...states } });
const press = (el, type) => el.dispatchEvent(new window.Event(type, { bubbles: true }));
const errors = (root) => [...root.querySelectorAll('.error')].map((e) => e.textContent.trim());

// Every test starts a day after the one before: the cards share what they
// loaded last, and that must be old by then.
let day = 0;
let opened = [];
const open = async (make, ...args) => {
  const made = await make(...args);
  opened.push(made.panel ?? made.card);
  return made;
};

beforeEach(() => {
  jest.useFakeTimers();
  day += 1;
  jest.setSystemTime(Date.UTC(2026, 0, day));
  window.localStorage?.clear?.();
});

afterEach(() => {
  for (const el of opened) el.disconnectedCallback();
  opened = [];
  document.body.replaceChildren();
  jest.useRealTimers();
});

describe('Drawer', () => {
  test('leaves out a draw that would look the same', () => {
    const root = document.createElement('div');
    const drawer = new Drawer('b {}');
    expect(drawer.draw(root, '<b>1</b>', true)).toBe(true);
    const first = root.querySelector('b');

    expect(drawer.draw(root, '<b>1</b>', true)).toBe(false);
    expect(root.querySelector('b')).toBe(first);
    expect(drawer.draw(root, '<b>2</b>', true)).toBe(true);
    expect(root.querySelector('b').textContent).toBe('2');
    // Something the user did is always drawn.
    expect(drawer.draw(root, '<b>2</b>')).toBe(true);
  });

  test('draws again over what the user picked', () => {
    const root = document.createElement('div');
    const drawer = new Drawer('');
    const html = '<p><select><option>a</option><option>b</option></select></p>';
    drawer.draw(root, html);
    root.querySelector('select').value = 'b';
    press(root.querySelector('select'), 'change');

    expect(drawer.draw(root, html, true)).toBe(true);
    expect(root.querySelector('select').value).toBe('a');
  });

  test('shares its styles where the browser can, else draws them along', () => {
    const real = globalThis.CSSStyleSheet;
    const replaceSync = jest.fn();
    globalThis.CSSStyleSheet = class {
      replaceSync = replaceSync;
    };
    const shared = document.createElement('div');
    const drawer = new Drawer('b { color: red }');
    drawer.draw(shared, '<b></b>');
    drawer.draw(shared, '<b></b>');
    expect(replaceSync).toHaveBeenCalledTimes(1);
    expect(shared.adoptedStyleSheets).toHaveLength(1);
    expect(shared.querySelector('style')).toBeNull();

    globalThis.CSSStyleSheet = undefined;
    const old = document.createElement('div');
    new Drawer('b { color: red }').draw(old, '<b></b>');
    expect(old.querySelector('style').textContent).toBe('b { color: red }');
    globalThis.CSSStyleSheet = real;
  });
});

describe.each([
  ['panel', openPanel, 'panel'],
  ['card', openCard, 'card'],
])('%s: redraws by itself', (_name, make, key) => {
  const start = async (hass = makeHass()) => {
    const made = await open(make, hass);
    await jest.advanceTimersByTimeAsync(1100);
    return { el: made[key], root: made.root, hass };
  };

  test('not when something else in the house changes', async () => {
    const { el, root, hass } = await start();
    const zone = root.querySelector('.zone');

    el.hass = withStates(hass, { 'sensor.washer': { entity_id: 'sensor.washer', state: '1' } });
    await jest.advanceTimersByTimeAsync(1100);

    expect(root.querySelector('.zone')).toBe(zone);
  });

  test('when a temperature changes', async () => {
    const { el, root, hass } = await start();

    el.hass = withStates(hass, { [CLIMATE]: climate(21.5) });
    await jest.advanceTimersByTimeAsync(1100);

    expect(root.querySelector('.zone .big').textContent).toBe('21.5°');
  });

  test('not between the press and the release of a click', async () => {
    const { el, root, hass } = await start();
    const zone = root.querySelector('.zone');
    el.hass = withStates(hass, { [CLIMATE]: climate(21.5) });
    await jest.advanceTimersByTimeAsync(900);

    press(zone, 'pointerdown');
    await jest.advanceTimersByTimeAsync(200);
    expect(root.querySelector('.zone')).toBe(zone);

    // Later it is drawn, also when the release never came.
    await jest.advanceTimersByTimeAsync(1500);
    expect(root.querySelector('.zone .big').textContent).toBe('21.5°');
  });

  test('not under an open mode list, also not by its own refresh', async () => {
    const { root, hass } = await start();
    hass.callWS.mockImplementation(async (msg) => {
      const tree = makeTree();
      tree.systems[0].zones[1].name = 'Loft';
      return msg.type.endsWith('tree') ? tree : scan();
    });
    // Opened just before the refresh of 30 s (panel) or 60 s (card).
    await jest.advanceTimersByTimeAsync((key === 'panel' ? 30000 : 60000) - 3000);
    root.querySelector('select[data-climate]').focus();
    const open = root.querySelector('select[data-climate]');
    await jest.advanceTimersByTimeAsync(5000);
    expect(root.querySelector('select[data-climate]')).toBe(open);
    expect(root.textContent).not.toContain('Loft');

    await jest.advanceTimersByTimeAsync(20000);
    expect(root.textContent).toContain('Loft');
  });

  test.each(['pointerdown', 'keydown', 'click'])(
    'not under a mode list opened again (%s) without leaving it',
    async (type) => {
      const { root, hass } = await start();
      hass.callWS.mockImplementation(async (msg) => {
        const tree = makeTree();
        tree.systems[0].zones[1].name = 'Loft';
        return msg.type.endsWith('tree') ? tree : scan();
      });
      // Opened, closed with Escape, and left focused.
      const list = root.querySelector('select[data-climate]');
      list.focus();
      await jest.advanceTimersByTimeAsync((key === 'panel' ? 30000 : 60000) - 3000);
      expect(root.activeElement).toBe(list);
      press(list, type);
      await jest.advanceTimersByTimeAsync(5000);
      expect(root.querySelector('select[data-climate]')).toBe(list);
      expect(root.textContent).not.toContain('Loft');

      await jest.advanceTimersByTimeAsync(20000);
      expect(root.textContent).toContain('Loft');
    }
  );

  test('keeps the zones while RAMSES RF reloads, then shows the new ones', async () => {
    let state = 'loaded';
    const reply = {
      'systems/tree': () => {
        if (state === 'reloading') throw NOT_LOADED;
        const tree = makeTree();
        tree.gateways = [{ id: '18:000001', entities: [], pool: { connected: true } }];
        if (state === 'done') tree.systems[0].zones[1].name = 'Loft';
        return tree;
      },
      'discovery/devices': () => {
        if (state === 'reloading') throw NOT_LOADED;
        return scan();
      },
    };
    const { root } = await start(makeHass(reply));
    expect(root.querySelector('.chip.good').textContent).toBe('connected');

    state = 'reloading';
    await jest.advanceTimersByTimeAsync(61000);
    expect(root.querySelectorAll('.zone')).toHaveLength(3);
    expect(root.querySelector('.reload-note')).not.toBeNull();
    expect(root.querySelector('.chip.good')).toBeNull();
    expect(root.querySelector('.chip.warn').textContent).toBe('connecting');
    expect(errors(root)).toEqual([]);

    // Seen soon after it is back, not at the next refresh.
    state = 'done';
    await jest.advanceTimersByTimeAsync(3500);
    expect(root.textContent).toContain('Loft');
    expect(root.querySelector('.chip.good').textContent).toBe('connected');
    expect(root.querySelector('.reload-note')).toBeNull();
  });

  test('says so when RAMSES RF does not come back', async () => {
    const down = () => {
      throw NOT_LOADED;
    };
    const { root } = await start(makeHass({ 'systems/tree': down, 'discovery/devices': down }));
    expect(root.textContent).toContain('Loading…');
    expect(errors(root)).toEqual([]);

    await jest.advanceTimersByTimeAsync(130000);
    expect(errors(root)).toContain(NOT_LOADED.message);
    expect(root.querySelector('.reload-note')).toBeNull();
  });

  test('any other error shows at once', async () => {
    const { root } = await start(
      makeHass({
        'systems/tree': () => {
          throw new Error('Unknown command.');
        },
      })
    );
    expect(errors(root)).toEqual(['Unknown command.']);
  });
});

describe('panel: not in the way of the user', () => {
  test('its refresh leaves a device that is being dragged', async () => {
    const { panel, root } = await open(openPanel, makeHass());
    const row = root.querySelector('[data-drag-device]');
    panel._dragging = 'device';
    panel._tree.systems[0].zones[1].name = 'Old';

    await jest.advanceTimersByTimeAsync(31000);
    expect(root.querySelector('[data-drag-device]')).toBe(row);

    panel._dragging = false;
    await jest.advanceTimersByTimeAsync(1100);
    expect(root.textContent).toContain('Attic');
  });

  test('a picked owner that is refused is put back, with the error', async () => {
    const reply = {
      'devices/owner': () => {
        throw new Error('Not allowed.');
      },
    };
    const { root } = await open(openPanel, makeHass(reply), 'devices');
    const list = root.querySelector('[data-set-owner]');
    list.focus();
    list.value = 'other';
    press(list, 'change');
    await jest.advanceTimersByTimeAsync(1100);

    expect(root.querySelector('[data-set-owner]').value).toBe('me');
    expect(errors(root)).toEqual([`Owner of ${A}: Not allowed.`]);
  });

  test('stops loading and drawing once it is removed', async () => {
    const hass = makeHass();
    const { panel } = await open(openPanel, hass);
    panel._openAssign(A);
    panel.hass = withStates(hass, { [CLIMATE]: climate(22) });
    panel.disconnectedCallback();
    hass.callWS.mockClear();

    await jest.advanceTimersByTimeAsync(120000);
    expect(hass.callWS).not.toHaveBeenCalled();
    expect(jest.getTimerCount()).toBe(0);
  });

  test('only the tab that shows the device list makes it', async () => {
    const { panel } = await open(openPanel, makeHass());
    panel._renderRow = jest.fn(() => '');

    panel._render();
    expect(panel._renderRow).not.toHaveBeenCalled();
    panel._setTab('devices');
    expect(panel._renderRow).toHaveBeenCalled();
  });

  test('a settings form of another tab is not kept up to date', async () => {
    const { panel } = await open(openPanel, makeHass());
    const form = { isConnected: false };
    panel._settings._form = form;

    panel.hass = makeHass();
    expect(form.hass).toBeUndefined();
    form.isConnected = true;
    panel.hass = makeHass();
    expect(form.hass).toBeDefined();
    panel._settings._form = null;
  });
});

describe('panel: errors of an action stay', () => {
  const refuse = () => {
    throw new Error('Disk full.');
  };

  test.each([
    ['zone', 'zones/order', (p) => p._moveZone(`${CTL}_00`, { step: 1 })],
    ['device', 'zones/device_order', (p) => p._swapDevices(A, B)],
  ])('an order of a %s that is not saved', async (what, command, act) => {
    const { panel, root } = await open(openPanel, makeHass({ [command]: refuse }));

    await act(panel);
    await jest.advanceTimersByTimeAsync(31000);

    expect(errors(root)).toEqual([`Could not save the ${what} order: Disk full.`]);
    // And the order is as it was.
    const zones = [...root.querySelectorAll('[data-drop-zone]')];
    expect(zones.map((z) => z.dataset.dropZone.slice(-2))).toEqual(['00', '01', '02']);
    const rows = [...root.querySelectorAll('[data-drag-device]')];
    expect(rows.map((r) => r.dataset.dragDevice)).toEqual([A, B]);
  });

  test('a device action that failed, until another tab or a refresh', async () => {
    const hass = makeHass();
    hass.callService.mockRejectedValue(new Error('No radio.'));
    const { panel, root } = await open(openPanel, hass, 'devices');

    await panel._act('enable', A);
    await jest.advanceTimersByTimeAsync(31000);
    expect(errors(root)).toEqual([`Enable ${A}: No radio.`]);

    root.querySelector('#refresh').click();
    expect(errors(root)).toEqual([]);

    await panel._act('enable', A);
    panel._setTab('health');
    expect(errors(root)).toEqual([]);
  });
});

describe('panel: dialogs', () => {
  const escape = () => window.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape' }));

  test.each([
    ['edit device', (p) => p._openAssign(A)],
    ['add zone', (p) => p._openAddZone(CTL)],
    ['rename zone', (p) => p._openRenameZone(CTL, '01')],
  ])('Escape closes %s, but not while it saves', async (_name, show) => {
    const { panel, root } = await open(openPanel, makeHass());
    show(panel);
    expect(root.querySelector('.dialog')).not.toBeNull();

    panel._openDialog().busy = true;
    escape();
    expect(root.querySelector('.dialog')).not.toBeNull();

    panel._openDialog().busy = false;
    escape();
    expect(root.querySelector('.dialog')).toBeNull();
  });

  test('Cancel and a click beside the dialog close it, a click inside does not', async () => {
    const { panel, root } = await open(openPanel, makeHass());
    panel._openAssign(A);
    root.querySelector('.dialog h2').click();
    expect(root.querySelector('.dialog')).not.toBeNull();
    root.querySelector('.overlay').click();
    expect(root.querySelector('.dialog')).toBeNull();

    panel._openRenameZone(CTL, '01');
    root.querySelector('button[data-renamezone-cancel]').click();
    expect(root.querySelector('.dialog')).toBeNull();
  });

  test('Back closes a dialog of the tab before', async () => {
    const { panel } = await open(openPanel, makeHass());
    panel._openAssign(A);

    panel._popTab({ state: { ramsesRfUiTab: 'devices' } });

    expect(panel._openDialog()).toBeNull();
  });

  test('a typed name is not lost when another device is picked', async () => {
    const { panel, root } = await open(openPanel, makeHass());
    panel._openAssign(A, null, [A, B]);
    const pick = (id) => {
      const list = root.querySelector('#assign-device');
      list.value = id;
      press(list, 'change');
    };
    root.querySelector('#assign-name').value = 'By the window';
    press(root.querySelector('#assign-name'), 'input');

    pick(B);
    expect(panel._assign).toMatchObject({ device: A, name: 'By the window' });
    expect(root.querySelector('#assign-device').value).toBe(A);
    expect(errors(root)).toEqual(['Save the name first, or put it back.']);

    panel._assign.name = '';
    pick(B);
    expect(panel._assign.device).toBe(B);
  });

  test('lists the zones by the name they are shown with', () => {
    const tree = makeTree();
    const hass = makeHass();
    const box = document.createElement('div');
    box.innerHTML = assignDialog(hass, tree, { device: A, controller: CTL, zone: `${CTL}|00` });

    const names = [...box.querySelectorAll('#assign-zone option')].map((o) => o.textContent);
    expect(names).toEqual(['Hall (zone 00)', 'Attic (zone 01)', 'Zone 02']);

    tree.systems[0].zones[0].name = 'Entrance';
    box.innerHTML = assignDialog(hass, tree, { device: A, controller: CTL, zone: `${CTL}|00` });
    expect(box.querySelector('#assign-zone option').textContent).toBe('Entrance (zone 00)');
  });
});

describe('card: its data', () => {
  const loads = (hass) => hass.callWS.mock.calls.length;

  test('is loaded every minute', async () => {
    const hass = makeHass();
    // Slow enough for the tree to be a little younger than the timer.
    hass.callWS.mockImplementation(
      () => new Promise((resolve) => setTimeout(() => resolve(makeTree()), 300))
    );
    await open(openCard, hass);
    const first = loads(hass);

    for (const minute of [1, 2, 3]) {
      await jest.advanceTimersByTimeAsync(60000);
      expect(loads(hass)).toBe(first + minute);
    }
    // Let the last one finish: the next card would wait for it.
    await jest.advanceTimersByTimeAsync(500);
  });

  test('is shared by the cards of a page', async () => {
    const hass = makeHass();
    await open(openCard, hass);
    const first = loads(hass);
    await open(openCard, hass);

    expect(loads(hass)).toBe(first);
  });

  test('is loaded again when the card comes back on the page', async () => {
    const hass = makeHass();
    const { card } = await open(openCard, hass);
    card.disconnectedCallback();
    await jest.advanceTimersByTimeAsync(40000);
    const before = loads(hass);

    card.connectedCallback();
    expect(loads(hass)).toBe(before + 1);
  });

  test('names the dashboard views as the panel does', async () => {
    const tree = makeTree();
    tree.systems[0].schema_name = 'Main house';
    tree.systems.push({ ...makeTree().systems[0], id: '01:223344' });
    const Strategy = customElements.get('ll-strategy-dashboard-ramses-rf-ui');

    const { views } = await Strategy.generate({}, makeHass({ 'systems/tree': () => tree }));

    expect(views.map((v) => v.title)).toEqual(['Home', 'Main house', 'House']);
  });
});
