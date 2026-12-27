/**
 * Tests for the badge on the Device management tab of the RAMSES RF UI
 * panel: how many new devices wait to be accepted.
 */

import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';

const device = (device_id, status, extra = {}) => ({
  device_id,
  status,
  in_schema: status !== 'new',
  schema_owner: status !== 'new' ? 'me' : null,
  ...extra,
});

let devices;
let panel;
let root;

/** A panel on a tab, with the scan answering what is in `devices`. */
const open = async (tab) => {
  const Panel = customElements.get('ramses-extras-panel');
  panel = new Panel();
  // The suite setup mocks the shadow root: use a real element.
  root = document.createElement('div');
  document.body.append(root);
  root.getElementById = (id) => root.querySelector(`#${id}`);
  panel.shadowRoot = root;
  panel.isConnected = true;
  window.history.replaceState(null, '', `/#${tab}`);
  panel.connectedCallback();
  panel.hass = {
    states: {},
    devices: {},
    entities: {},
    user: { is_admin: true },
    callWS: async ({ type }) =>
      type.endsWith('discovery/devices')
        ? {
            scan_enabled: true,
            accepted: { hgi: false, controller: false },
            owner: 'me',
            root_owner: 'me',
            owners: ['me'],
            devices,
          }
        : { systems: [], gateways: [], other_devices: [], device_names: {} },
  };
  await jest.advanceTimersByTimeAsync(10);
};

const badge = () => root.querySelector('[data-tab="devices"] .to-accept');

/** The background and text colour the panel's styles give an element. */
const colours = (el) => {
  const css = root.querySelector('style').textContent.replace(/\/\*.*?\*\//gs, '');
  const found = {};
  for (const [, selector, rules] of css.matchAll(/([^{};]+)\{([^{}]*)\}/g)) {
    // Not for an element here: @media, a step of an animation, :host, ::backdrop.
    if (/@|%|:host|::backdrop/.test(selector) || !el.matches(selector.trim())) continue;
    for (const [, name, value] of rules.matchAll(/(?:^|[\s;])(background|color):\s*([^;]+)/g))
      found[name] = value.trim();
  }
  return found;
};

beforeEach(() => {
  jest.useFakeTimers();
  window.localStorage?.clear?.();
});

afterEach(() => {
  panel.disconnectedCallback();
  root.remove();
  jest.useRealTimers();
});

describe('Badge on Devices', () => {
  test.each(['home', 'devices'])('counts the new devices, also on %s', async (tab) => {
    // The controller cannot be accepted before the gateway: it waits too. The
    // gateway does that in the bar: it is not on this page.
    devices = [
      device('18:000001', 'new'),
      device('01:145038', 'new'),
      device('30:000001', 'new'),
      device('04:000001', 'accepted'),
      device('04:000002', 'lost'),
      device('04:000003', 'discarded'),
      device('04:000004', 'removed'),
    ];
    await open(tab);

    expect(badge().textContent.trim()).toBe('2');
    expect(badge().title).toBe('2 new devices to accept');
    expect(badge().getAttribute('aria-label')).toBe(badge().title);
    expect(badge().querySelector('svg')).not.toBeNull();
    // The number of all devices stays next to it, also without the gateway.
    const all = root.querySelector('[data-filter="all"] span');
    expect(all?.textContent).toBe(tab === 'home' ? undefined : '6');
  });

  test('has the colours of the new status in the list', async () => {
    devices = [device('01:145038', 'new'), device('04:000001', 'accepted')];
    await open('devices');

    const status = root.querySelector('tbody .chip.new');
    expect(colours(badge())).toEqual(colours(status));
    expect(Object.keys(colours(status)).sort()).toEqual(['background', 'color']);
  });

  test('is not there when nothing waits', async () => {
    devices = [device('04:000001', 'accepted'), device('04:000003', 'discarded')];
    await open('devices');

    expect(root.querySelector('[data-filter="all"] span').textContent).toBe('2');
    expect(badge()).toBeNull();
  });

  test('comes and goes by itself while Home is open', async () => {
    devices = [];
    await open('home');
    expect(badge()).toBeNull();

    devices = [device('04:000001', 'new')];
    await jest.advanceTimersByTimeAsync(31000);
    expect(badge().title).toBe('1 new device to accept');

    devices = [device('04:000001', 'accepted')];
    await jest.advanceTimersByTimeAsync(31000);
    expect(badge()).toBeNull();
  });

  test('leaves out a device whose owner was corrected here', async () => {
    const corrected = { in_schema: true, schema_owner: 'me' };
    devices = [device('04:000001', 'new', corrected), device('04:000002', 'new', corrected)];
    await open('devices');
    expect(badge().textContent.trim()).toBe('2');

    panel._ownerFixed.add('04:000001');
    panel._render();
    expect(badge().textContent.trim()).toBe('1');
  });
});
