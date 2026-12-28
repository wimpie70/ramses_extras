/**
 * Tests for the choice of how often the RAMSES RF UI panel refreshes by
 * itself, that a refresh is not in the way, and that its icon turns.
 */

import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';

const KEY = 'ramses_cc.refresh';
const SECOND = 1000;

let devices;
let loads;
// How long an answer takes, and whether there is one.
let slow;
let fails;
let panel;
let root;

const open = async (tab = 'devices') => {
  const Panel = customElements.get('ramses-extras-panel');
  panel = new Panel();
  // The suite setup mocks the shadow root: use a real element.
  root = document.createElement('div');
  document.body.append(root);
  root.getElementById = (id) => root.querySelector(`#${id}`);
  Object.defineProperty(root, 'activeElement', { get: () => document.activeElement });
  panel.shadowRoot = root;
  panel.isConnected = true;
  window.history.replaceState(null, '', `/#${tab}`);
  panel.connectedCallback();
  panel.hass = {
    states: {},
    devices: {},
    entities: {},
    user: { is_admin: true },
    callWS: async ({ type }) => {
      if (slow) await new Promise((resolve) => setTimeout(resolve, slow));
      if (fails) throw new Error('No answer');
      if (!type.endsWith('discovery/devices'))
        return { systems: [], gateways: [], other_devices: [], device_names: {} };
      loads += 1;
      return {
        scan_enabled: true,
        accepted: { hgi: false, controller: false },
        owner: 'me',
        root_owner: 'me',
        owners: ['me'],
        devices,
      };
    },
  };
  await jest.advanceTimersByTimeAsync(10);
  loads = 0;
};
const close = () => {
  panel.disconnectedCallback();
  root.remove();
};

const list = () => root.querySelector('#refresh-every');
const pick = async (value) => {
  list().focus();
  list().value = String(value);
  list().dispatchEvent(new window.Event('change', { bubbles: true }));
  await jest.advanceTimersByTimeAsync(0);
};
const wait = (seconds) => jest.advanceTimersByTimeAsync(seconds * SECOND);

beforeEach(() => {
  jest.useFakeTimers();
  localStorage.clear();
  devices = [];
  slow = 0;
  fails = false;
});

afterEach(() => {
  close();
  jest.useRealTimers();
});

describe('the automatic refresh', () => {
  test('is every 30 seconds until something else is chosen', async () => {
    await open();
    expect([...list().options].map((o) => o.textContent)).toEqual([
      '5 s',
      '10 s',
      '15 s',
      '20 s',
      '25 s',
      '30 s',
      '1 min',
      '10 min',
    ]);
    expect(list().value).toBe('30');
    await wait(29);
    expect(loads).toBe(0);
    await wait(1);
    expect(loads).toBe(1);
  });

  test.each([5, 10, 15, 20, 25, 60, 600])('can be every %d seconds, from now on', async (every) => {
    await open();
    await pick(every);
    // At once, and then as often as chosen.
    expect(loads).toBe(1);
    await wait(every - 1);
    expect(loads).toBe(1);
    await wait(1);
    expect(loads).toBe(2);
    await wait(every * 3);
    expect(loads).toBe(5);

    // Also when the page is opened again.
    close();
    await open();
    expect(list().value).toBe(String(every));
    await wait(every);
    expect(loads).toBe(1);
  });

  test.each(['', '0', '7', 'often'])('is every 30 seconds when %j was saved', async (saved) => {
    localStorage.setItem(KEY, saved);
    await open();
    expect(list().value).toBe('30');
    await wait(30);
    expect(loads).toBe(1);
  });

  test('is as long after a click on the icon', async () => {
    await open();
    await wait(29);
    root.querySelector('#refresh').click();
    expect(root.querySelector('#refresh-every').value).toBe('30');
    await wait(29);
    expect(loads).toBe(1);
    await wait(1);
    expect(loads).toBe(2);
  });

  test('stops when the page is left', async () => {
    await open();
    await pick(10);
    panel.disconnectedCallback();
    loads = 0;
    await wait(60);
    expect(loads).toBe(0);
  });

  test('does not close its own open list', async () => {
    await open();
    await wait(29);
    const mine = list();
    mine.focus();
    devices = [{ device_id: '04:000001', status: 'new' }];
    await wait(5);
    expect(loads).toBe(1);
    expect(list()).toBe(mine);

    // Chosen: the new device is there.
    await pick(60);
    await wait(2);
    expect(root.querySelector('tbody').textContent).toContain('04:000001');
    expect(list().value).toBe('60');
  });

  test('leaves the tabs and the list where they are scrolled to', async () => {
    devices = [{ device_id: '04:000001', status: 'lost' }];
    await open();
    const first = root.querySelector('.table-wrap');
    first.scrollLeft = 200;
    root.querySelector('nav').scrollLeft = 90;
    devices = [...devices, { device_id: '04:000002', status: 'new' }];
    await wait(30);
    const at = () => ['.table-wrap', 'nav'].map((sel) => root.querySelector(sel).scrollLeft);
    expect(root.querySelector('.table-wrap')).not.toBe(first);
    expect(at()).toEqual([200, 90]);

    // Opened again, it starts at its first column.
    root.querySelector('[data-tab="overview"]').click();
    await wait(0);
    root.querySelector('[data-tab="devices"]').click();
    await wait(0);
    expect(at()).toEqual([0, 90]);
  });
});

describe('the refresh icon', () => {
  const TURN = 800;
  let runs;

  const icon = () => root.querySelector('#refresh svg');
  /** Of the last one started: how many turns, from where, on which icon. */
  const last = () => {
    const run = runs.at(-1);
    return [run.times, run.currentTime, run.icon === icon() ? 'shown' : 'gone'];
  };
  const start = async (tab) => {
    await open(tab);
    // The first load is over.
    await wait(5);
    runs = [];
  };

  beforeEach(() => {
    runs = [];
    // Not in jsdom.
    Element.prototype.animate = function (frames, { duration, iterations }) {
      const run = { icon: this, frames, duration, times: iterations, currentTime: 0 };
      run.effect = { updateTiming: (t) => (run.times = t.iterations) };
      runs.push(run);
      return run;
    };
  });

  afterEach(() => {
    delete Element.prototype.animate;
    delete window.matchMedia;
  });

  test('turns once at each refresh, by itself or with a click', async () => {
    await start();
    await wait(25);
    expect(loads).toBe(1);
    expect(runs).toHaveLength(1);
    expect(last()).toEqual([1, 0, 'shown']);
    expect(runs[0].duration).toBe(TURN);
    expect(runs[0].frames.transform).toEqual(['rotate(0deg)', 'rotate(360deg)']);

    await wait(5);
    icon().parentElement.click();
    await wait(0);
    expect(loads).toBe(2);
    expect(last()).toEqual([1, 0, 'shown']);
  });

  test('turns until a slow refresh is done, and finishes that turn', async () => {
    await start();
    slow = 2000;
    root.querySelector('#refresh').click();
    await wait(1.9);
    expect(runs.at(-1).times).toBe(Infinity);
    await wait(0.1);
    expect(last()).toEqual([3, 0, 'shown']);
  });

  test('stops when a refresh fails', async () => {
    await start();
    fails = true;
    await wait(25);
    expect(runs.at(-1).times).toBe(1);
  });

  test('goes on where it was when the view is drawn, and not again after', async () => {
    await start();
    slow = 500;
    panel._load();
    await wait(0.3);
    const before = icon();
    panel._render();
    expect(icon() === before).toBe(false);
    expect(last()).toEqual([Infinity, 300, 'shown']);

    await wait(2);
    runs = [];
    panel._render();
    expect(runs).toHaveLength(0);
  });

  test('does not jump when the next refresh starts during the last turn', async () => {
    await start();
    panel._load();
    await wait(0.2);
    slow = 1000;
    runs = [];
    panel._load();
    await wait(0.1);
    // Still the same turning, only longer.
    expect(runs).toHaveLength(0);
    panel._render();
    expect(last()).toEqual([Infinity, 300, 'shown']);
    await wait(1);
    expect(runs.at(-1).times).toBe(2);
  });

  test('turns until the last of two refreshes is done', async () => {
    await start('home');
    slow = 1000;
    panel._load();
    await wait(0.5);
    // Asks for other data at once.
    const learned = root.querySelector('[data-learned]');
    learned.checked = true;
    learned.dispatchEvent(new window.Event('change'));
    await wait(0.6);
    expect(runs.at(-1).times).toBe(Infinity);
    await wait(0.5);
    expect(runs.at(-1).times).toBe(2);
  });

  test('stays still for a user who asked for less movement', async () => {
    window.matchMedia = (query) => ({
      matches: query.includes('prefers-reduced-motion'),
      addEventListener() {},
      removeEventListener() {},
    });
    await start();
    await wait(25);
    expect(loads).toBe(1);
    expect(runs).toHaveLength(0);
  });
});
