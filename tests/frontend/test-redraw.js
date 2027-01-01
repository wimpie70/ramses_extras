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
import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';
import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-card.js';

// After the card: Jest cannot load two files at once that wait for the same one.
await import('../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-dashboard.js');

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
  const Panel = customElements.get('ramses-extras-panel');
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
  delete window.matchMedia;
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

test('the card and the dashboard work with only what every user gets', async () => {
  // DASHBOARD_PARTS in websocket_commands.py. The gateways are for administrators.
  const parts = ['other_devices', 'schedules', 'systems', 'ventilation'];
  const whole = {
    ...makeTree(),
    gateways: [{ id: '18:000001', entities: [], pool: { connected: true } }],
    other_devices: [{ id: '04:000009', type: 'TRV', entities: [] }],
    ventilation: [],
    schedules: null,
  };
  const read = new Set();
  const few = new Proxy(Object.fromEntries(parts.map((part) => [part, whole[part]])), {
    get: (tree, name) => {
      // A promise looks for `then` in what it is given.
      if (typeof name === 'string' && name !== 'then') read.add(name);
      return tree[name];
    },
  });
  const homeOf = (admin) => ({
    ...makeHass({ 'systems/tree': () => (admin ? whole : few) }),
    user: { is_admin: admin },
  });
  const sections = (root) =>
    [...root.querySelectorAll('.system-name')].map((el) => el.textContent.trim());
  const Strategy = customElements.get('ll-strategy-dashboard-ramses-rf-ui');

  const mine = await open(openCard, homeOf(true));
  expect(sections(mine.root)).toEqual(['House', 'Other devices', 'Gateways']);

  // The cards on a page share what they load, and a page has one user.
  mine.card.disconnectedCallback();
  await jest.advanceTimersByTimeAsync(3600000);
  const theirs = await open(openCard, homeOf(false));
  expect(sections(theirs.root)).toEqual(['House', 'Other devices']);
  expect(theirs.root.querySelectorAll('.zone')).toHaveLength(3);
  expect(errors(theirs.root)).toEqual([]);
  expect([...read].sort()).toEqual(['gateways', ...parts]);

  read.clear();
  expect((await Strategy.generate({}, homeOf(false))).views).toHaveLength(1);
  expect([...read]).toEqual(['systems']);
});

describe('the mode and the preset of a controller', () => {
  const states = {
    'climate.ctl': {
      ...controller,
      attributes: {
        ...controller.attributes,
        preset_mode: 'eco',
        preset_modes: ['none', 'eco', 'away'],
      },
    },
  };
  const stats = (root) =>
    [...root.querySelectorAll('.system-head .stat')]
      .slice(0, 2)
      .map((s) => [s.querySelector('small'), s.querySelector('span, option[selected]')])
      .map((pair) => pair.map((el) => el.textContent.trim().toLowerCase()));

  test('are only shown on the page, also to who may edit', async () => {
    const { root } = await open(openPanel, withStates(makeHass(), states));

    expect(root.querySelector('[data-add-zone]')).not.toBeNull();
    expect(stats(root)).toEqual([
      ['mode', 'heat'],
      ['preset', 'eco'],
    ]);
    expect(root.querySelectorAll('.system select')).toHaveLength(0);
  });

  test('follow on the page what the controller does', async () => {
    const hass = withStates(makeHass(), states);
    const { panel, root } = await open(openPanel, hass);
    const ctl = states['climate.ctl'];

    panel.hass = withStates(hass, {
      'climate.ctl': {
        ...ctl,
        state: 'off',
        attributes: { ...ctl.attributes, preset_mode: 'none' },
      },
    });
    await jest.advanceTimersByTimeAsync(1100);
    expect(stats(root)).toEqual([
      ['mode', 'off'],
      ['preset', 'none'],
    ]);

    panel.hass = withStates(hass, { 'climate.ctl': { ...ctl, state: 'unavailable' } });
    await jest.advanceTimersByTimeAsync(1100);
    expect(stats(root)).toEqual([
      ['mode', '--'],
      ['preset', '--'],
    ]);
  });

  test('can be changed on the card', async () => {
    const hass = withStates(makeHass(), states);
    const { root } = await open(openCard, hass);
    expect(stats(root)).toEqual([
      ['mode', 'heat'],
      ['preset', 'eco'],
    ]);

    for (const [kind, value] of [
      ['hvac', 'off'],
      ['preset', 'away'],
    ]) {
      const list = root.querySelector(`select[data-kind="${kind}"]`);
      list.value = value;
      press(list, 'change');
      await jest.advanceTimersByTimeAsync(10);
    }
    expect(hass.callService.mock.calls).toEqual([
      ['climate', 'set_hvac_mode', { entity_id: 'climate.ctl', hvac_mode: 'off' }],
      ['climate', 'set_preset_mode', { entity_id: 'climate.ctl', preset_mode: 'away' }],
    ]);
  });
});

describe.each([
  // The list that is there to open: how often to refresh, or the mode.
  ['panel', openPanel, 'panel', '#refresh-every'],
  ['card', openCard, 'card', 'select[data-climate]'],
])('%s: redraws by itself', (_name, make, key, LIST) => {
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

  test('not under an open list, also not by its own refresh', async () => {
    const { root, hass } = await start();
    hass.callWS.mockImplementation(async (msg) => {
      const tree = makeTree();
      tree.systems[0].zones[1].name = 'Loft';
      return msg.type.endsWith('tree') ? tree : scan();
    });
    // Opened just before the refresh of 30 s (panel) or 60 s (card).
    await jest.advanceTimersByTimeAsync((key === 'panel' ? 30000 : 60000) - 3000);
    root.querySelector(LIST).focus();
    const open = root.querySelector(LIST);
    await jest.advanceTimersByTimeAsync(5000);
    expect(root.querySelector(LIST)).toBe(open);
    expect(root.textContent).not.toContain('Loft');

    await jest.advanceTimersByTimeAsync(20000);
    expect(root.textContent).toContain('Loft');
  });

  test.each(['pointerdown', 'keydown', 'click'])(
    'not under a list opened again (%s) without leaving it',
    async (type) => {
      const { root, hass } = await start();
      hass.callWS.mockImplementation(async (msg) => {
        const tree = makeTree();
        tree.systems[0].zones[1].name = 'Loft';
        return msg.type.endsWith('tree') ? tree : scan();
      });
      // Opened, closed with Escape, and left focused.
      const list = root.querySelector(LIST);
      list.focus();
      await jest.advanceTimersByTimeAsync((key === 'panel' ? 30000 : 60000) - 3000);
      expect(root.activeElement).toBe(list);
      press(list, type);
      await jest.advanceTimersByTimeAsync(5000);
      expect(root.querySelector(LIST)).toBe(list);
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

    state = 'reloading';
    await jest.advanceTimersByTimeAsync(61000);
    expect(root.querySelectorAll('.zone')).toHaveLength(3);
    expect(root.querySelector('.reload-note')).not.toBeNull();
    expect(errors(root)).toEqual([]);

    // Seen soon after it is back, not at the next refresh.
    state = 'done';
    await jest.advanceTimersByTimeAsync(3500);
    expect(root.textContent).toContain('Loft');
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

  // What the websocket library of Home Assistant gives.
  const LOST = { type: 'result', success: false, error: { code: 3, message: 'Connection lost' } };
  const UNKNOWN = { code: 'unknown_command', message: 'Unknown command.' };

  test('keeps the zones while Home Assistant restarts', async () => {
    let down = null;
    const answer = (make) => () => {
      if (down) throw down;
      return make();
    };
    const { root } = await start(
      makeHass({ 'systems/tree': answer(makeTree), 'discovery/devices': answer(scan) })
    );
    // Away for longer than RAMSES RF may take to load, then back
    // without our commands for a while.
    for (const [error, ms] of [
      [LOST, 150000],
      [UNKNOWN, 50000],
    ]) {
      down = error;
      await jest.advanceTimersByTimeAsync(ms);
      expect(root.querySelectorAll('.zone')).toHaveLength(3);
      expect(root.querySelector('.reload-note')).not.toBeNull();
      expect(errors(root)).toEqual([]);
    }

    down = null;
    await jest.advanceTimersByTimeAsync(3500);
    expect(root.querySelectorAll('.zone')).toHaveLength(3);
    expect(root.querySelector('.reload-note')).toBeNull();
  });

  test('says so when our commands stay away', async () => {
    const { root } = await start(
      makeHass({
        'systems/tree': () => {
          throw UNKNOWN;
        },
        'discovery/devices': () => {
          throw UNKNOWN;
        },
      })
    );
    expect(errors(root)).toEqual([]);

    await jest.advanceTimersByTimeAsync(130000);
    expect(errors(root)).toContain('Unknown command.');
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

/** The browser tab is shown, or hidden. */
const show = (visible) => {
  // jsdom has it on the prototype, always false.
  Object.defineProperty(document, 'hidden', { value: !visible, configurable: true });
  document.dispatchEvent(new window.Event('visibilitychange'));
};
const openTab = (tab) => (root) => root.querySelector(`[data-tab="${tab}"]`).click();
/** A phone or a tablet. On a computer the gateways stay in view. */
const openSmallPanel = (...args) => {
  window.matchMedia = (query) => ({
    matches: query.includes('pointer: coarse'),
    addEventListener() {},
    removeEventListener() {},
  });
  return openPanel(...args);
};

// How nobody sees new data, and how it is seen again.
describe.each([
  ['panel in a hidden browser tab', openPanel, 30, () => show(false), () => show(true)],
  ['card in a hidden browser tab', openCard, 60, () => show(false), () => show(true)],
  // The gear opens the settings, and closes them.
  ['small panel with Settings open', openSmallPanel, 30, openTab('settings'), openTab('settings')],
])('%s', (_name, make, every, pause, resume) => {
  let hass;
  let el;
  let root;
  let down;

  const wait = (seconds) => jest.advanceTimersByTimeAsync(seconds * 1000);
  const asked = () => hass.callWS.mock.calls.filter(([m]) => m.type.endsWith('tree')).length;
  const start = async (...args) => {
    down = null;
    const answer = (what) => () => {
      if (down) throw down;
      return what();
    };
    hass = makeHass({ 'systems/tree': answer(makeTree), 'discovery/devices': answer(scan) });
    const made = await open(make, hass, ...args);
    root = made.root;
    el = made.panel ?? made.card;
    hass.callWS.mockClear();
  };

  afterEach(() => {
    delete document.hidden;
  });

  test('asks nothing, and asks at once when it is seen again', async () => {
    await start();
    await wait(every - 10);
    pause(root);
    await wait(3600);
    expect(asked()).toBe(0);

    resume(root);
    expect(asked()).toBe(1);
    // And as often as before, from now on.
    await wait(every - 1);
    expect(asked()).toBe(1);
    await wait(1);
    expect(asked()).toBe(2);
  });

  test('asks nothing when it was left meanwhile', async () => {
    await start();
    pause(root);
    el.disconnectedCallback();
    const timers = jest.getTimerCount();
    const refresh = jest.spyOn(el, '_refresh');
    resume(root);
    expect(jest.getTimerCount()).toBe(timers);
    // Not even asked to: it would never be cleaned up.
    expect(refresh).not.toHaveBeenCalled();
    await wait(every * 2);
    expect(asked()).toBe(0);
  });

  test('does not look for RAMSES RF, and gives it a full minute after', async () => {
    await start();
    down = NOT_LOADED;
    await wait(every + 5);
    // It is looked for every 2 seconds.
    expect(asked()).toBeGreaterThan(2);
    pause(root);
    hass.callWS.mockClear();
    await wait(600);
    expect(asked()).toBe(0);

    // Reloading again, or still: not an error yet.
    resume(root);
    await wait(50);
    expect(asked()).toBeGreaterThan(20);
    expect(root.querySelector('.reload-note')).not.toBeNull();
    expect(errors(root)).toEqual([]);
    await wait(15);
    expect(errors(root)).toContain(NOT_LOADED.message);
  });

  test('gives RAMSES RF a full minute when it was off the page', async () => {
    await start();
    down = NOT_LOADED;
    await wait(every + 5);
    el.disconnectedCallback();
    await wait(600);
    el.connectedCallback();
    await wait(50);
    expect(root.querySelector('.reload-note')).not.toBeNull();
    expect(errors(root)).toEqual([]);
  });
});

describe.each([
  ['panel', openPanel, 30],
  ['card', openCard, 60],
])('%s in a hidden browser tab', (key, make, every) => {
  const wait = (seconds) => jest.advanceTimersByTimeAsync(seconds * 1000);
  const asked = (hass) => hass.callWS.mock.calls.filter(([m]) => m.type.endsWith('tree')).length;

  afterEach(() => {
    delete document.hidden;
  });

  test('is loaded when it opens there, and drawn when it is shown', async () => {
    show(false);
    const hass = makeHass();
    const { root } = await open(make, hass);
    await wait(3600);
    expect(asked(hass)).toBe(1);
    show(true);
    // Before the new answer.
    expect(root.querySelectorAll('.zone')).toHaveLength(3);
    expect(asked(hass)).toBe(2);
  });

  test('is not drawn, and has the new temperature at once when shown', async () => {
    const hass = makeHass();
    const made = await open(make, hass);
    const { root } = made;
    await wait(2);
    const zoneTemp = () => root.querySelector('.zone .big').textContent;
    const zone = root.querySelector('.zone');
    show(false);
    made[key].hass = withStates(hass, { [CLIMATE]: climate(22.5) });
    await wait(every);
    expect(root.querySelector('.zone')).toBe(zone);
    expect(zoneTemp()).toBe('20.0°');
    show(true);
    expect(zoneTemp()).toBe('22.5°');
  });

  test('does not ask for the packets of the gateways', async () => {
    const stop = jest.fn();
    const connection = {
      subscribeMessage: jest.fn(async () => stop),
      addEventListener: jest.fn(),
      removeEventListener: jest.fn(),
    };
    // Only the heartbeats: the change subscription of the entry is not
    // visual, so it stays subscribed while the browser tab is hidden.
    const packetAsks = () =>
      connection.subscribeMessage.mock.calls.filter(
        ([, msg]) => msg.type === 'ramses_extras/ramses_rf_ui/gateways/packets'
      ).length;
    const tree = {
      ...makeTree(),
      gateways: [{ id: '18:000001', entities: ['binary_sensor.hgi'], pool: { connected: true } }],
    };
    const status = {
      entity_id: 'binary_sensor.hgi',
      state: 'off',
      attributes: { device_class: 'problem' },
    };
    const hass = {
      ...withStates(makeHass({ 'systems/tree': () => tree }), { [status.entity_id]: status }),
      connection,
    };
    // The panel shows the gateways on their own tab, the card on Home.
    const made = await open(make, hass, key === 'panel' ? 'gateways' : {});
    const { root } = made;
    // It was made with the shadow root that the suite mocks.
    made[key]._lights._root = root;
    made[key].hass = hass;
    await wait(2);
    expect(packetAsks()).toBe(1);

    show(false);
    await wait(1);
    expect(stop).toHaveBeenCalledTimes(1);
    // Also not when an action that ends there draws the view.
    made[key]._render();
    await wait(every);
    expect(packetAsks()).toBe(1);
    show(true);
    expect(packetAsks()).toBe(2);
  });
});

describe('panel: loads after an edit', () => {
  const edit = async () => {
    globalThis.confirm = window.confirm = () => true;
    const hass = makeHass();
    const { panel, root } = await open(openSmallPanel, hass);
    panel._deleteZone(`${CTL}|02`);
    await jest.advanceTimersByTimeAsync(100);
    hass.callWS.mockClear();
    return { hass, root };
  };
  const asked = (hass) => hass.callWS.mock.calls.filter(([m]) => m.type.endsWith('tree')).length;

  afterEach(() => {
    delete document.hidden;
  });

  test('three times, as RAMSES RF reloads', async () => {
    const { hass } = await edit();
    await jest.advanceTimersByTimeAsync(31000);
    expect(asked(hass)).toBe(3);
  });

  test('not where it is not seen', async () => {
    const { hass, root } = await edit();
    show(false);
    await jest.advanceTimersByTimeAsync(5000);
    show(true);
    expect(asked(hass)).toBe(1);
    openTab('settings')(root);
    await jest.advanceTimersByTimeAsync(60000);
    expect(asked(hass)).toBe(1);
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
    panel._settings._forms = [form];

    panel.hass = makeHass();
    expect(form.hass).toBeUndefined();
    form.isConnected = true;
    panel.hass = makeHass();
    expect(form.hass).toBeDefined();
    panel._settings._forms = [];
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
    panel._setTab('home');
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

describe('panel: accepting a device', () => {
  const GATEWAY = '18:123456';
  /** Accepts a new device, and returns what ramses_cc is asked. */
  const accept = async (device, data = {}, action = 'accept') => {
    globalThis.confirm = window.confirm = () => true;
    const devices = [{ device_id: device, status: 'new' }];
    const list = () => ({ ...scan(), devices, accepted: { hgi: true, controller: true }, ...data });
    const hass = makeHass({ 'discovery/devices': list });
    const { root } = await open(openPanel, hass, 'devices');
    root.querySelector(`[data-action="${action}"][data-id="${device}"]`).click();
    await jest.advanceTimersByTimeAsync(1000);
    expect(hass.callService).toHaveBeenCalledTimes(1);
    return hass.callService.mock.calls[0];
  };

  test.each([CTL, A])('gives %s the owner at once, so RAMSES RF does not reload', async (id) => {
    expect(await accept(id, { owner: 'home', root_owner: 'home' })).toEqual([
      'ramses_cc',
      'accept_discovered_device',
      { device_id: id, owner: 'home' },
    ]);
  });

  test('reloads for a gateway, or RAMSES RF cannot send', async () => {
    expect((await accept(GATEWAY))[2]).toEqual({ device_id: GATEWAY });
  });

  test("reloads for another owner's device, to leave it out", async () => {
    const data = { devices: [{ device_id: A, status: 'new', schema_owner: 'other' }] };
    expect((await accept(A, data))[2]).toEqual({ device_id: A });
  });

  test('gives no owner with another action', async () => {
    const [, service, data] = await accept(A, {}, 'discard');
    expect([service, data]).toEqual(['discard_discovered_device', { device_id: A }]);
  });
});

describe('panel: a change that waits for RAMSES RF to reload', () => {
  /** Refuses the first `times` calls, as while it reloads. */
  const busyFor = (times) => {
    let calls = 0;
    return jest.fn(() => {
      calls += 1;
      if (calls <= times) throw NOT_LOADED;
      return {};
    });
  };
  const deleteZone = (panel) => {
    globalThis.confirm = window.confirm = () => true;
    panel._deleteZone(`${CTL}|02`);
  };

  test('is an owner too, and shows the one picked meanwhile', async () => {
    const owner = busyFor(2);
    const { panel, root } = await open(openPanel, makeHass({ 'devices/owner': owner }), 'devices');
    const list = () => root.querySelector(`select[data-set-owner="${A}"]`);
    list().value = 'other';
    press(list(), 'change');
    await jest.advanceTimersByTimeAsync(1000);

    expect(list().disabled).toBe(true);
    expect(list().value).toBe('other');

    await jest.advanceTimersByTimeAsync(3000);
    expect(owner).toHaveBeenCalledTimes(3);
    expect(owner.mock.calls[2][0]).toMatchObject({ device_id: A, owner: 'other' });
    expect(panel._error).toBeNull();
    expect(list().disabled).toBe(false);
  });

  test('is a weak-signal choice too', async () => {
    const weak = busyFor(1);
    const { panel } = await open(openPanel, makeHass({ 'health/weak_signal': weak }), 'devices');
    panel._weakSignal('dismiss', A);
    await jest.advanceTimersByTimeAsync(3000);

    expect(weak).toHaveBeenCalledTimes(2);
    expect(panel._error).toBeNull();
  });

  test('leaves a dialog opened meanwhile, also what has the focus', async () => {
    const { panel, root } = await open(openPanel, makeHass({ 'zones/delete': busyFor(2) }));
    deleteZone(panel);
    await jest.advanceTimersByTimeAsync(500);
    panel._openRenameZone(CTL, '01');
    const name = root.querySelector('#rename-zone-name, .dialog input');
    name.focus();
    name.value = 'Loft';
    press(name, 'input');
    await jest.advanceTimersByTimeAsync(6000);

    expect(panel._renameZone).toMatchObject({ index: '01', name: 'Loft', error: null });
    expect(root.activeElement).toBe(name);
  });

  test('puts its error on the page, not in a dialog opened meanwhile', async () => {
    const refuse = () => {
      throw new Error('No such zone.');
    };
    let wait = true;
    const reply = {
      'zones/delete': () => {
        if (wait) throw NOT_LOADED;
        return refuse();
      },
    };
    const { panel, root } = await open(openPanel, makeHass(reply));
    deleteZone(panel);
    await jest.advanceTimersByTimeAsync(500);
    panel._openRenameZone(CTL, '01');
    wait = false;
    await jest.advanceTimersByTimeAsync(3000);
    expect(panel._renameZone).toMatchObject({ busy: false, error: null });

    panel._closeDialog();
    expect(errors(root)).toEqual(['No such zone.']);
  });

  test('still closes its own dialog', async () => {
    const { panel } = await open(openPanel, makeHass({ 'zones/rename': busyFor(1) }));
    panel._openRenameZone(CTL, '01');
    panel._renameZone.name = 'Loft';
    panel._saveRenameZone();
    await jest.advanceTimersByTimeAsync(500);
    expect(panel._renameZone.busy).toBe(true);

    await jest.advanceTimersByTimeAsync(2000);
    expect(panel._renameZone).toBeNull();
  });
});

describe('panel: Settings', () => {
  afterEach(() => customElements.get.mockRestore());

  const start = async () => {
    // Home Assistant's form is there; the suite setup cannot make one.
    const real = customElements.get.bind(customElements);
    jest
      .spyOn(customElements, 'get')
      .mockImplementation((name) => (name === 'ha-form' ? HTMLElement : real(name)));
    let flows = 0;
    const live = new Set();
    const hass = makeHass();
    const callWS = hass.callWS;
    hass.callWS = jest.fn(async (msg) =>
      msg.type === 'config_entries/get' ? [{ entry_id: msg.domain, state: 'loaded' }] : callWS(msg)
    );
    hass.localize = () => '';
    hass.callApi = jest.fn(async (method, path, body) => {
      const id = path.split('/').pop();
      if (method === 'DELETE') return live.delete(id);
      if (body.handler) {
        flows += 1;
        live.add(`flow${flows}`);
        return {
          type: 'menu',
          flow_id: `flow${flows}`,
          step_id: 'init',
          // Those of Ramses Extras have their own tests.
          menu_options: body.handler === 'ramses_cc' ? ['radio', 'schema'] : [],
        };
      }
      if (!live.has(id)) throw new Error('Invalid flow specified');
      return { type: 'form', flow_id: id, step_id: body.next_step_id ?? 'saved', data_schema: [] };
    });
    const { panel, root } = await open(openPanel, hass, 'settings');
    const settings = panel._settings;
    [...root.querySelectorAll('.nav-item')].find((el) => el.textContent.includes('schema')).click();
    await jest.advanceTimersByTimeAsync(10);
    return { panel, root, settings, hass, live };
  };

  test('can be saved after the page was hidden and the panel put back', async () => {
    const { panel, settings, hass, live } = await start();
    expect(settings._step.step_id).toBe('schema');
    expect(live.size).toBe(1);

    // Home Assistant takes the panel off the page, and puts it back.
    panel.disconnectedCallback();
    await jest.advanceTimersByTimeAsync(600000);
    expect(live.size).toBe(0);
    panel.connectedCallback();
    await jest.advanceTimersByTimeAsync(10);

    expect(settings._step.step_id).toBe('schema');
    expect(settings._message.error).toBe(false);
    expect(settings._message.text).toContain('not saved is gone');
    expect(live.size).toBe(1);

    settings._submit({ a: 1 });
    await jest.advanceTimersByTimeAsync(10);
    expect(hass.callApi.mock.calls.at(-1)[2]).toEqual({ a: 1 });
    expect(settings._message).toBeNull();
  });

  test('stays as it is when only another tab was opened', async () => {
    const { panel, settings, live } = await start();
    const [flow] = live;
    panel._setTab('home');
    panel._setTab('settings');
    await jest.advanceTimersByTimeAsync(10);

    expect([...live]).toEqual([flow]);
    expect(settings._message).toBeNull();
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
