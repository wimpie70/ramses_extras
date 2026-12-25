/**
 * Tests for the choice of how often the RAMSES RF UI panel refreshes by
 * itself, and that a refresh is not in the way.
 */

import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-panel.js';

const KEY = 'ramses_cc.refresh';
const SECOND = 1000;

let devices;
let loads;
let panel;
let root;

const open = async (tab = 'devices') => {
  const Panel = customElements.get('ramses-rf-ui-panel');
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
});

afterEach(() => {
  close();
  jest.useRealTimers();
});

describe('the automatic refresh', () => {
  test('is every 30 seconds until something else is chosen', async () => {
    await open();
    expect([...list().options].map((o) => o.textContent)).toEqual([
      'Auto: 5 s',
      'Auto: 10 s',
      'Auto: 15 s',
      'Auto: 20 s',
      'Auto: 25 s',
      'Auto: 30 s',
      'Auto: 1 min',
      'Auto: 10 min',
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

    // The list of another tab starts at its first column.
    root.querySelector('[data-tab="health"]').click();
    await wait(0);
    expect(at()).toEqual([0, 90]);
  });
});
