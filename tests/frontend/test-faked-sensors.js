/**
 * Tests for the faked (virtual) room and hot water sensors in the RAMSES
 * RF UI: adding and binding one, picking its temperature, and its mark.
 */

import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import { renderHome } from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-home.js';
import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-panel.js';

const CTL = '01:145038';
const ROOM = '03:123456';
const WATER = '07:123456';
const WS = 'ramses_extras/ramses_rf_ui';

const device = (id, type, role, extra = {}) => ({
  id,
  type,
  role,
  learned: false,
  entities: [],
  faked: false,
  feed: null,
  ...extra,
});

const feed = (kind, extra = {}) => ({
  kind,
  zone: null,
  source: null,
  value: null,
  sent_at: null,
  problem: null,
  ...extra,
});

const zone = (index, name, devices) => ({
  id: `${CTL}_${index}`,
  index,
  name,
  entities: [],
  devices,
});

/** Zone 00 has a real sensor, in zone 01 a valve stands in, 02 is empty. */
const makeTree = ({ others = [], extra = [], water = [] } = {}) => ({
  systems: [
    {
      id: CTL,
      type: 'CTL',
      main: true,
      entities: [],
      dhw: { id: `${CTL}_HW`, entities: [], devices: water },
      devices: [],
      zones: [
        zone('00', 'Hall', [device('34:000001', 'RND', 'sensor')]),
        zone('01', 'Attic', [device('04:000001', 'TRV', 'sensor')]),
        zone('02', 'Bath', extra),
      ],
    },
  ],
  gateways: [],
  other_devices: others,
  device_names: {},
  zone_device_types: [
    { type: 'RND', role: 'sensor', name: 'Round thermostat' },
    { type: 'TRV', role: 'actuator', name: 'Radiator valve' },
  ],
  faked_types: [
    { type: 'THM', kind: 'room', prefix: '03', name: 'Thermostat' },
    { type: 'RND', kind: 'room', prefix: '34', name: 'Round thermostat' },
    { type: 'DHW', kind: 'dhw', prefix: '07', name: 'Hot water sensor' },
  ],
});

const sensor = (entity_id, state, friendly_name, device_class = 'temperature') => ({
  entity_id,
  state,
  attributes: { friendly_name, device_class, unit_of_measurement: '°C' },
});

let tree;
let answers;
let sent;
let hass;
let panel;
let root;

const openPanel = async () => {
  const Panel = customElements.get('ramses-rf-ui-panel');
  panel = new Panel();
  // The suite setup mocks the shadow root: use a real element.
  root = document.createElement('div');
  document.body.append(root);
  root.getElementById = (id) => root.querySelector(`#${id}`);
  panel.shadowRoot = root;
  panel.isConnected = true;
  window.history.replaceState(null, '', '/#home');
  panel.connectedCallback();
  panel.hass = hass;
  await jest.advanceTimersByTimeAsync(10);
};

const click = async (selector) => {
  root.querySelector(selector).click();
  await jest.advanceTimersByTimeAsync(10);
};
const choose = (selector, value) => {
  const el = root.querySelector(selector);
  el.value = value;
  el.dispatchEvent(
    new window.Event(el.tagName === 'INPUT' ? 'input' : 'change', { bubbles: true })
  );
};
const dialog = () => root.querySelector('.dialog');
const options = (selector) =>
  [...root.querySelectorAll(`${selector} option`)].map((o) => ({
    value: o.value,
    off: o.disabled,
    text: o.textContent.trim(),
  }));
const note = () => dialog().querySelector('.ok-note')?.textContent ?? null;
const error = () => dialog().querySelector('.error')?.textContent ?? null;
const warning = () => dialog().querySelector('.warn-note')?.textContent ?? null;

beforeEach(() => {
  jest.useFakeTimers();
  window.localStorage?.clear?.();
  tree = makeTree();
  answers = {};
  sent = [];
  hass = {
    states: Object.fromEntries(
      [
        sensor('sensor.hall', '20.5', 'Hall sensor'),
        sensor('sensor.attic', 'unavailable', 'Attic sensor'),
        sensor('sensor.damp', '55', 'Hall humidity', 'humidity'),
        sensor('sensor.03_123456_temperature', '20.5', 'The faked one'),
        { ...sensor('climate.hall', 'heat', 'Hall climate') },
      ].map((s) => [s.entity_id, s])
    ),
    devices: {},
    entities: {},
    services: { ramses_cc: { remove_device: {} } },
    user: { is_admin: true },
    callService: jest.fn().mockResolvedValue(undefined),
    callWS: jest.fn(async (msg) => {
      if (msg.type === `${WS}/systems/tree`) return structuredCopy(tree);
      if (msg.type === `${WS}/discovery/devices`)
        return { scan_enabled: true, accepted: {}, owners: ['me'], devices: [] };
      sent.push(msg);
      const answer = answers[msg.type.replace(`${WS}/`, '')];
      return answer ? answer(msg) : {};
    }),
  };
});

const structuredCopy = (value) => JSON.parse(JSON.stringify(value));

afterEach(() => {
  panel?.disconnectedCallback();
  panel = null;
  document.body.replaceChildren();
  jest.useRealTimers();
});

describe('adding a faked sensor', () => {
  test('is offered per controller, only where it can be edited', async () => {
    await openPanel();
    expect(root.querySelector(`[data-add-faked="${CTL}"]`).textContent).toBe('Add faked sensor');

    const card = document.createElement('div');
    card.innerHTML = renderHome(hass, tree, null);
    expect(card.querySelector('.system')).not.toBeNull();
    expect(card.querySelector('[data-add-faked]')).toBeNull();
  });

  test('goes where there is no real sensor yet, with a temperature sensor', async () => {
    tree = makeTree({
      others: [
        device(ROOM, 'THM', 'other', {
          faked: true,
          feed: feed('room'),
          entities: ['sensor.03_123456_temperature'],
        }),
      ],
    });
    await openPanel();
    await click('[data-add-faked]');

    expect(options('#faked-zone')).toEqual([
      { value: '', off: true, text: 'Pick one…' },
      { value: `${CTL}_00`, off: true, text: 'Hall (zone 00) · has a sensor, 34:000001' },
      { value: `${CTL}_01`, off: false, text: 'Attic (zone 01)' },
      { value: `${CTL}_02`, off: false, text: 'Bath (zone 02)' },
      { value: `${CTL}_HW`, off: false, text: 'Hot water' },
    ]);
    // Picked by hand: it must be the one the controller is binding.
    const add = () => root.querySelector('[data-faked-add]');
    expect([root.querySelector('#faked-zone').value, add().disabled]).toEqual(['', true]);
    choose('#faked-zone', `${CTL}_01`);
    expect([root.querySelector('#faked-zone').value, add().disabled]).toEqual([`${CTL}_01`, false]);
    // No humidity, no climate, and not what another faked sensor sends.
    expect(options('#faked-source').map((o) => [o.value, o.text])).toEqual([
      ['', 'None: nothing is sent'],
      ['sensor.attic', 'Attic sensor · --'],
      ['sensor.hall', 'Hall sensor · 20.5 °C'],
    ]);
  });

  test('adds it, and then binds it from the same dialog', async () => {
    answers['faked/add'] = () => ({ device_id: ROOM, schema: {} });
    await openPanel();
    await click('[data-add-faked]');
    choose('#faked-zone', `${CTL}_02`);
    choose('#faked-source', 'sensor.hall');
    choose('#faked-name', ' Bath ');
    await click('[data-faked-add]');

    expect(sent).toEqual([
      { type: `${WS}/faked/add`, device_type: 'THM', name: 'Bath', source: 'sensor.hall' },
    ]);
    expect(note()).toBe(`Added as ${ROOM}. Now bind it to the controller.`);
    expect(root.querySelector('#faked-zone').value).toBe(`${CTL}_02`);
    expect(root.querySelector('#faked-source').value).toBe('sensor.hall');

    let answer;
    answers['faked/bind'] = () => new Promise((resolve) => (answer = resolve));
    await click('[data-faked-bind]');
    expect(sent[1]).toEqual({
      type: `${WS}/faked/bind`,
      device_id: ROOM,
      zone_id: `${CTL}_02`,
    });
    const button = () => dialog().querySelector('[data-faked-bind]');
    expect(button().textContent.trim()).toBe('Binding…');
    expect(button().disabled).toBe(true);
    // Not closed while it waits for the controller.
    await click('.dialog [data-faked-cancel]');
    expect(dialog()).not.toBeNull();

    answer({ schema: {}, zone_id: `${CTL}_02` });
    await jest.advanceTimersByTimeAsync(10);
    expect(note()).toMatch(
      `Controller ${CTL} answered, for Bath (zone 02). Check that the controller shows it`
    );
    expect(button().textContent.trim()).toBe('Bind again');
  });

  test('is of the device type picked, from those that fit the place', async () => {
    answers['faked/add'] = () => ({ device_id: '34:123456', schema: {} });
    await openPanel();
    await click('[data-add-faked]');
    const types = () => options('#faked-type').map((o) => o.text);
    const type = () => root.querySelector('#faked-type');
    expect([types(), type().disabled]).toEqual([['Pick a zone or the hot water first'], true]);

    choose('#faked-zone', `${CTL}_01`);
    expect(types()).toEqual(['Thermostat · THM, 03:', 'Round thermostat · RND, 34:']);
    expect([type().value, type().disabled]).toEqual(['THM', false]);

    // Kept for another zone, but not for the hot water.
    choose('#faked-type', 'RND');
    choose('#faked-zone', `${CTL}_02`);
    expect(type().value).toBe('RND');
    choose('#faked-zone', `${CTL}_HW`);
    expect([types(), type().value]).toEqual([['Hot water sensor · DHW, 07:'], 'DHW']);

    choose('#faked-zone', `${CTL}_02`);
    choose('#faked-type', 'RND');
    await click('[data-faked-add]');
    expect(sent).toEqual([{ type: `${WS}/faked/add`, device_type: 'RND', name: '' }]);
    expect(root.querySelector('#faked-type')).toBeNull();
  });

  test('for the hot water is the other kind', async () => {
    answers['faked/add'] = () => ({ device_id: WATER, schema: {} });
    await openPanel();
    await click('[data-add-faked]');
    // A thermostat picked for a zone first: not what is sent.
    choose('#faked-zone', `${CTL}_01`);
    choose('#faked-type', 'RND');
    choose('#faked-zone', `${CTL}_HW`);
    await click('[data-faked-add]');

    expect(sent).toEqual([{ type: `${WS}/faked/add`, device_type: 'DHW', name: '' }]);
    expect(options('#faked-zone').map((o) => o.value)).toEqual([`${CTL}_HW`]);
  });

  test('is not possible where every place has a real sensor', async () => {
    tree = makeTree({ water: [device('07:000001', 'DHW', 'sensor')] });
    tree.systems[0].zones.splice(1, 2);
    await openPanel();
    await click('[data-add-faked]');

    expect(options('#faked-zone').every((o) => o.off)).toBe(true);
    expect(options('#faked-zone')).toHaveLength(3);
    expect(root.querySelector('[data-faked-add]').disabled).toBe(true);
    expect(dialog().querySelector('.warn-note').textContent).toMatch(/sensor everywhere/);
  });
});

describe('a faked sensor', () => {
  const unbound = () => device(ROOM, 'THM', 'other', { faked: true, feed: feed('room') });
  const bound = (extra = {}) =>
    device(ROOM, 'THM', 'sensor', {
      faked: true,
      feed: feed('room', { zone: `${CTL}_02`, source: 'sensor.hall', ...extra }),
    });

  test('that is not bound has Bind, not Add to zone', async () => {
    tree = makeTree({ others: [unbound(), device('34:000002', 'RND', 'other')] });
    await openPanel();

    const [faked, real] = root.querySelectorAll('[data-drop-other] .devs li');
    expect(faked.querySelector('.assign-btn').textContent).toBe('Bind');
    expect(faked.querySelector('[data-assign]')).toBeNull();
    expect(real.querySelector('.assign-btn').textContent).toBe('Add to zone');

    faked.querySelector('.assign-btn').click();
    expect(root.querySelector('#faked-zone').value).toBe('');
    expect(root.querySelector('[data-faked-bind]').disabled).toBe(true);
    expect(root.querySelector('#faked-status').textContent).toBe(
      'No Home Assistant sensor picked: nothing is sent. Not bound yet: nothing is sent'
    );
  });

  test('says so when the controller answers for another zone', async () => {
    tree = makeTree({ others: [unbound()] });
    answers['faked/bind'] = () => ({ schema: {}, zone_id: `${CTL}_02` });
    await openPanel();
    await click('.assign-btn[data-faked]');
    choose('#faked-zone', `${CTL}_01`);
    await click('[data-faked-bind]');

    expect(note()).toMatch(
      'answered, for Bath (zone 02). That is not what you picked: the sensor was put there.'
    );
    expect(root.querySelector('#faked-zone').value).toBe(`${CTL}_02`);

    // Nor one the panel does not show.
    answers['faked/bind'] = () => ({ schema: {}, zone_id: '01:200000_07' });
    await click('[data-faked-bind]');
    expect(note()).toMatch('Controller 01:200000 answered, for zone 07. That is not');
  });

  test('stays unbound when the controller does not answer', async () => {
    tree = makeTree({ others: [unbound()] });
    answers['faked/bind'] = () => Promise.reject({ code: 'bind_failed', message: 'Timed out' });
    await openPanel();
    await click('.assign-btn[data-faked]');
    choose('#faked-zone', `${CTL}_01`);
    await click('[data-faked-bind]');

    expect(error()).toBe('Timed out');
    expect(note()).toBeNull();
    const button = dialog().querySelector('[data-faked-bind]');
    expect([button.textContent.trim(), button.disabled]).toEqual(['Bind', false]);
  });

  test('has a mark: orange while it sends nothing, a button only when editing', async () => {
    tree = makeTree({
      extra: [bound()],
      water: [
        device(WATER, 'DHW', 'sensor', {
          faked: true,
          feed: feed('dhw', { zone: `${CTL}_HW`, source: 'sensor.hall', problem: 'no radio' }),
        }),
      ],
      others: [device('37:000001', 'REM', 'other', { faked: true })],
    });
    await openPanel();
    const marks = (el) =>
      [...el.querySelectorAll('.chip.faked')].map((m) => [m.tagName, m.classList.contains('idle')]);
    expect(marks(root)).toEqual([
      ['BUTTON', false],
      ['BUTTON', true],
      // Another faked device, such as a remote: nothing to set here.
      ['SPAN', false],
    ]);
    expect(root.querySelectorAll('.chip.faked')[1].title).toContain(
      'Nothing is sent now: no radio'
    );

    const card = document.createElement('div');
    card.innerHTML = renderHome(hass, tree, null);
    expect(marks(card)).toEqual([
      ['SPAN', false],
      ['SPAN', true],
      ['SPAN', false],
    ]);
  });

  test('takes another Home Assistant sensor as soon as it is picked', async () => {
    tree = makeTree({ extra: [bound()] });
    const now = feed('room', { zone: `${CTL}_02`, source: null });
    answers['faked/source'] = () => ({ feed: now });
    await openPanel();
    await click('button.chip.faked');
    expect(root.querySelector('#faked-zone').value).toBe(`${CTL}_02`);
    choose('#faked-source', '');
    await jest.advanceTimersByTimeAsync(10);

    expect(sent).toEqual([{ type: `${WS}/faked/source`, device_id: ROOM, source: null }]);
    expect(note()).toBe('Temperature source saved.');
    expect(root.querySelector('#faked-status').textContent).toMatch(/^No Home Assistant sensor/);
  });

  test('shows in the open dialog when a temperature is sent', async () => {
    tree = makeTree({ extra: [bound()] });
    await openPanel();
    await click('button.chip.faked');
    const shown = dialog();
    const status = () => root.querySelector('#faked-status').textContent;
    expect(status()).toBe('Temperature from: Hall sensor');

    tree = makeTree({ extra: [bound({ value: 20.5, sent_at: '2026-01-01T12:00:00+00:00' })] });
    await jest.advanceTimersByTimeAsync(31000);
    expect(status()).toMatch(/Last sent: 20.5 °C at /);
    tree = makeTree({ extra: [bound({ problem: 'sensor.hall is unavailable.' })] });
    await jest.advanceTimersByTimeAsync(31000);
    expect(status()).toBe(
      'Temperature from: Hall sensor. Nothing is sent now: sensor.hall is unavailable'
    );
    // Without drawing the dialog again under the user's hand.
    expect(dialog()).toBe(shown);
  });

  test('is removed by ramses_cc, after a confirmation', async () => {
    tree = makeTree({ extra: [bound()] });
    await openPanel();
    await click('button.chip.faked');
    const confirmed = jest.spyOn(globalThis, 'confirm').mockReturnValue(false);
    await click('[data-faked-remove]');
    expect(sent).toEqual([]);

    confirmed.mockReturnValue(true);
    await click('[data-faked-remove]');
    // Forgotten too, else it could be restored.
    expect(sent).toEqual([{ type: `${WS}/faked/forget`, device_id: ROOM }]);
    expect(hass.callService).toHaveBeenCalledWith('ramses_cc', 'remove_device', {
      device_id: ROOM,
    });
    expect(dialog()).toBeNull();
    confirmed.mockRestore();
  });

  test('cannot be removed with a ramses_cc that has no action for it', async () => {
    tree = makeTree({ extra: [bound()] });
    hass.services = { ramses_cc: {} };
    await openPanel();
    await click('button.chip.faked');
    expect(dialog()).not.toBeNull();
    expect(root.querySelector('[data-faked-remove]')).toBeNull();
  });
});

describe('a faked sensor that is no longer in the schema', () => {
  const bath = {
    id: ROOM,
    kind: 'room',
    type: 'THM',
    name: 'Bath',
    zone: `${CTL}_02`,
    source: 'sensor.hall',
  };
  const water = {
    id: WATER,
    kind: 'dhw',
    type: 'DHW',
    name: '',
    zone: `${CTL}_HW`,
    source: null,
  };
  const openRestore = async (sensors, inTree = {}) => {
    tree = { ...makeTree(inTree), faked_restorable: sensors };
    await openPanel();
    await click(`[data-restore-faked="${CTL}"]`);
  };
  const value = (selector) => root.querySelector(selector).value;

  test('is restored with the zone and Home Assistant sensor it had', async () => {
    await openRestore([bath]);
    expect(root.querySelector('[data-restore-faked]').textContent).toBe('Restore faked');
    expect(value('#faked-device')).toBe(ROOM);
    expect(value('#faked-zone')).toBe(`${CTL}_02`);
    expect(value('#faked-source')).toBe('sensor.hall');
    expect(dialog().textContent).toContain('Device type: Thermostat, THM');
    expect(warning()).toBeNull();
    expect(sent).toEqual([]);

    await click('[data-faked-restore]');
    expect(sent).toEqual([
      {
        type: `${WS}/faked/restore`,
        device_id: ROOM,
        zone_id: `${CTL}_02`,
        source: 'sensor.hall',
      },
    ]);
    // Then it is the dialog of any faked sensor, for the zone it is in.
    expect(note()).toBe(
      'Restored. RAMSES RF reloads, and sends the temperature within a minute or two.'
    );
    expect(value('#faked-zone')).toBe(`${CTL}_02`);
    expect(root.querySelector('[data-faked-bind]').textContent).toBe('Bind again');
    expect(root.querySelector('[data-faked-remove]')).not.toBeNull();
  });

  test('can be another one, in another place, without a Home Assistant sensor', async () => {
    await openRestore([bath, water]);
    expect(options('#faked-device').map((o) => o.text)).toEqual([`Bath · ${ROOM}`, WATER]);
    choose('#faked-device', WATER);
    expect(value('#faked-device')).toBe(WATER);
    expect(value('#faked-zone')).toBe(`${CTL}_HW`);
    expect(value('#faked-source')).toBe('');

    choose('#faked-device', ROOM);
    choose('#faked-zone', `${CTL}_01`);
    choose('#faked-source', '');
    await jest.advanceTimersByTimeAsync(10);
    // Not saved by itself: it is no faked sensor yet.
    expect(sent).toEqual([]);
    await click('[data-faked-restore]');
    expect(sent).toEqual([
      { type: `${WS}/faked/restore`, device_id: ROOM, zone_id: `${CTL}_01`, source: null },
    ]);
    expect(note()).toBe('Restored. RAMSES RF reloads.');
  });

  test.each([
    ['has another sensor', `${CTL}_00`, 'zone 00'],
    ['is not in the schema', `${CTL}_07`, 'zone 07'],
  ])('needs a zone when its own %s', async (_, zoneId, was) => {
    await openRestore([{ ...bath, zone: zoneId }]);
    expect(value('#faked-zone')).toBe('');
    expect(warning().replace(/\s+/g, ' ')).toBe(
      `It was in ${was} of ${CTL}. That is not in the system schema now, or has another sensor.`
    );
    expect(root.querySelector('[data-faked-restore]').disabled).toBe(true);

    choose('#faked-zone', `${CTL}_02`);
    expect(warning()).toBeNull();
    expect(root.querySelector('[data-faked-restore]').disabled).toBe(false);
  });

  test('can be in its zone as a real one, and cannot follow itself', async () => {
    hass.states['sensor.own'] = sensor('sensor.own', '21', 'Its own');
    await openRestore([bath], {
      extra: [device(ROOM, 'THM', 'sensor', { entities: ['sensor.own'] })],
    });
    expect(value('#faked-zone')).toBe(`${CTL}_02`);
    expect(options('#faked-source').map((o) => o.value)).not.toContain('sensor.own');
  });

  const wasFaked = (sensor, role, extra = {}) =>
    device(sensor.id, sensor.type, role, { was_faked: sensor.zone, ...extra });

  test.each([
    ['its zone', bath, { extra: [wasFaked(bath, 'sensor')] }],
    ['the hot water', water, { water: [wasFaked(water, 'sensor')] }],
    ['Other devices', bath, { others: [wasFaked(bath, 'other')] }],
    ['its zone, not in the schema', bath, { extra: [wasFaked(bath, 'sensor', { learned: true })] }],
  ])('is restored from its own row, in %s', async (_where, sensor, inTree) => {
    // The other one is first in the list: the row picks the right one.
    tree = {
      ...makeTree(inTree),
      faked_restorable: sensor === bath ? [water, bath] : [bath, water],
    };
    await openPanel();
    const buttons = root.querySelectorAll('.devs [data-restore-faked]');
    expect([...buttons].map((b) => b.textContent)).toEqual(['Restore faked']);
    // It goes back as a faked one, not in a zone as a real one.
    expect(root.querySelector(`[data-assign="${sensor.id}"]`)).toBeNull();

    await click('.devs [data-restore-faked]');
    expect(value('#faked-device')).toBe(sensor.id);
    expect(value('#faked-zone')).toBe(sensor.zone);
    expect(value('#faked-source')).toBe(sensor.source ?? '');
    await click('[data-faked-restore]');
    expect(sent.map((msg) => [msg.device_id, msg.zone_id])).toEqual([[sensor.id, sensor.zone]]);
  });

  test('has its row in a zone of another controller than it was in', async () => {
    const annex = { ...bath, zone: '01:200000_00' };
    tree = {
      ...makeTree({ extra: [wasFaked(annex, 'sensor')] }),
      faked_restorable: [water, annex],
    };
    await openPanel();
    await click('.devs [data-restore-faked]');
    expect(dialog().querySelector('h2').textContent).toContain('01:200000');
    expect(value('#faked-device')).toBe(ROOM);
  });

  test('is orange where it cannot be edited, without a button', () => {
    const card = document.createElement('div');
    card.innerHTML = renderHome(hass, makeTree({ extra: [wasFaked(bath, 'sensor')] }), null);
    const marks = card.querySelectorAll('.chip.faked');
    expect([...marks].map((m) => [m.tagName, m.classList.contains('idle')])).toEqual([
      ['SPAN', true],
    ]);
    expect(marks[0].title).toContain('nothing is sent');
    expect(card.querySelector('[data-restore-faked]')).toBeNull();
  });

  test('says why it was not restored, and can be tried again', async () => {
    answers['faked/restore'] = () => {
      throw { code: 'invalid_schema', message: 'The new schema is not valid' };
    };
    await openRestore([bath]);
    await click('[data-faked-restore]');
    expect(error()).toBe('The new schema is not valid');
    expect(root.querySelector('[data-faked-restore]').disabled).toBe(false);
  });

  test('can be forgotten, after a confirmation', async () => {
    await openRestore([bath]);
    const confirmed = jest.spyOn(globalThis, 'confirm').mockReturnValue(false);
    await click('[data-faked-forget]');
    expect(sent).toEqual([]);
    confirmed.mockReturnValue(true);
    await click('[data-faked-forget]');
    expect(sent).toEqual([{ type: `${WS}/faked/forget`, device_id: ROOM }]);
    expect(dialog()).toBeNull();
    confirmed.mockRestore();
  });

  test('is only offered on its own controller, where it can be edited', async () => {
    tree = { ...makeTree(), faked_restorable: [bath] };
    const card = document.createElement('div');
    card.innerHTML = renderHome(hass, tree, null);
    expect(card.querySelector('.system')).not.toBeNull();
    expect(card.querySelector('[data-restore-faked]')).toBeNull();

    tree.faked_restorable = [{ ...bath, zone: '01:200000_02' }];
    await openPanel();
    expect(root.querySelector('[data-add-faked]')).not.toBeNull();
    expect(root.querySelector('[data-restore-faked]')).toBeNull();
  });
});

describe('Device management', () => {
  const actions = (row) => {
    const cells = document.createElement('table');
    const Panel = customElements.get('ramses-rf-ui-panel');
    const panel = new Panel();
    panel._tab = 'devices';
    panel._hass = hass;
    panel._data = { accepted: { hgi: true, controller: true }, owners: ['me'], devices: [] };
    cells.innerHTML = panel._renderRow({ device_id: ROOM, enabled: true, in_schema: true, ...row });
    return [...cells.querySelectorAll('[data-action]')].map((b) => b.dataset.action);
  };

  test('has no Disable for a device ramses_cc keeps no record of', () => {
    expect(actions({ status: 'accepted', recorded: false })).toEqual(['remove']);
    expect(actions({ status: 'accepted', recorded: true })).toEqual(['disable', 'remove']);
    expect(actions({ status: 'new', recorded: true })).toEqual(['accept', 'discard']);
  });

  test.each([
    [
      'sends',
      { faked: true, feed: feed('room', { zone: `${CTL}_02`, source: 'sensor.hall' }) },
      false,
    ],
    ['has nothing to send', { faked: true, feed: feed('room', { zone: `${CTL}_02` }) }, true],
    [
      'cannot send',
      {
        faked: true,
        feed: feed('room', { zone: `${CTL}_02`, source: 'sensor.hall', problem: 'It failed.' }),
      },
      true,
    ],
    ['was one', { was_faked: `${CTL}_02` }, true],
  ])('has the same mark as Home for a faked sensor that %s', async (_what, extra, idle) => {
    tree = makeTree({ extra: [device(ROOM, 'THM', 'sensor', extra)] });
    const card = document.createElement('div');
    card.innerHTML = renderHome(hass, tree, null);
    const onHome = card.querySelector('.chip.faked');
    expect(onHome.classList.contains('idle')).toBe(idle);

    await openPanel();
    const body = document.createElement('tbody');
    body.innerHTML = panel._renderRow({
      device_id: ROOM,
      status: 'accepted',
      enabled: true,
      in_schema: true,
      faked: Boolean(extra.faked),
    });
    expect(body.querySelector('.chip.faked').outerHTML).toBe(onHome.outerHTML);
  });

  test('has the mark of a faked device that sends no temperature, and no other', () => {
    const Panel = customElements.get('ramses-rf-ui-panel');
    const row = (faked) => {
      const body = document.createElement('tbody');
      const other = new Panel();
      other._hass = hass;
      other._data = { accepted: {}, owners: [], devices: [] };
      body.innerHTML = other._renderRow({ device_id: '37:000001', status: 'accepted', faked });
      return body.querySelector('.chip.faked');
    };
    expect(row(true).classList.contains('idle')).toBe(false);
    expect(row(true).title).toBe('Faked: a virtual device, RAMSES RF sends for it');
    expect(row(false)).toBeNull();
  });

  test('forgets a faked sensor that is removed there', async () => {
    await openPanel();
    const confirmed = jest.spyOn(globalThis, 'confirm').mockReturnValue(true);
    panel._data = {
      devices: [
        { device_id: ROOM, faked: true },
        { device_id: '34:000001', faked: false },
      ],
    };
    await panel._act('remove', '34:000001');
    expect(sent).toEqual([]);
    panel._data = { devices: [{ device_id: ROOM, faked: true }] };
    await panel._act('remove', ROOM);
    expect(sent).toEqual([{ type: `${WS}/faked/forget`, device_id: ROOM }]);
    expect(hass.callService).toHaveBeenCalledTimes(2);
    confirmed.mockRestore();
  });
});
