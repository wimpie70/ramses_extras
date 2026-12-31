/**
 * Tests for the faked (virtual) room and hot water sensors in the RAMSES
 * RF UI: adding and binding one, picking its temperature, and its mark.
 */

import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import { renderHome } from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-home.js';
import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';
import * as heatingOverviewModule from '../../custom_components/ramses_extras/features/heating_control/www/heating_control/overview.js';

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
  heating_overview: { feature_id: 'heating_control', module: 'overview.js' },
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
let found;
let answers;
let sent;
let hass;
let panel;
let root;

const openPanel = async () => {
  const Panel = customElements.get('ramses-extras-panel');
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
/** The Home Assistant sensors to pick from, and the one that is picked. */
const sources = () => [...root.querySelectorAll('#faked-sources [data-source]')];
const source = () => sources().find((s) => s.matches('[aria-selected="true"]')).dataset.source;
const pickSource = (id) => {
  root.querySelector('#faked-source').focus();
  sources()
    .find((s) => s.dataset.source === id)
    .click();
};
const note = () => dialog().querySelector('.ok-note')?.textContent ?? null;
const error = () => dialog().querySelector('.error')?.textContent ?? null;
const warning = () => dialog().querySelector('.warn-note')?.textContent ?? null;

beforeEach(() => {
  jest.useFakeTimers();
  window.localStorage?.clear?.();
  window.ramsesExtras = {
    featureModules: { 'heating_control/overview.js': heatingOverviewModule },
  };
  tree = makeTree();
  found = [];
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
        return { scan_enabled: true, accepted: {}, owners: ['me'], devices: found };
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
    expect(sources().map((s) => [s.dataset.source, s.dataset.label])).toEqual([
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
    pickSource('sensor.hall');
    choose('#faked-name', ' Bath ');
    await click('[data-faked-add]');

    expect(sent).toEqual([
      { type: `${WS}/faked/add`, device_type: 'THM', name: 'Bath', source: 'sensor.hall' },
    ]);
    expect(note()).toBe(`Added as ${ROOM}. Now bind it to the controller.`);
    expect(root.querySelector('#faked-zone').value).toBe(`${CTL}_02`);
    expect(source()).toBe('sensor.hall');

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
    pickSource('');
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
  const wasFaked = (sensor, role, extra = {}) =>
    device(sensor.id, sensor.type, role, { was_faked: sensor.zone, ...extra });
  const openRestore = async (sensor, inTree = { others: [wasFaked(sensor, 'other')] }) => {
    tree = { ...makeTree(inTree), faked_restorable: [sensor] };
    await openPanel();
    await click(`[data-restore-faked="${sensor.id}"]`);
  };
  const value = (selector) => root.querySelector(selector).value;
  const title = () => dialog().querySelector('h2').textContent;

  test('is restored with the zone and Home Assistant sensor it had', async () => {
    await openRestore(bath);
    expect(root.querySelector('[data-restore-faked]').textContent).toBe('Restore faked');
    expect(title()).toBe(`Restore faked sensor ${ROOM}`);
    expect(value('#faked-zone')).toBe(`${CTL}_02`);
    expect(source()).toBe('sensor.hall');
    expect(dialog().textContent).toContain('Name: Bath · Device type: Thermostat, THM');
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

  test('can go in another place, without a Home Assistant sensor', async () => {
    await openRestore(bath);
    choose('#faked-zone', `${CTL}_01`);
    pickSource('');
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
    await openRestore({ ...bath, zone: zoneId });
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
    await openRestore(bath, {
      extra: [wasFaked(bath, 'sensor', { entities: ['sensor.own'] })],
    });
    expect(value('#faked-zone')).toBe(`${CTL}_02`);
    expect(sources().map((s) => s.dataset.source)).not.toContain('sensor.own');
  });

  // An icon in the small box of a zone, the word where there is room.
  test.each([
    ['its zone', bath, { extra: [wasFaked(bath, 'sensor')] }, true],
    ['the hot water', water, { water: [wasFaked(water, 'sensor')] }, true],
    ['Other devices', bath, { others: [wasFaked(bath, 'other')] }, false],
    [
      'its zone, not in the schema',
      bath,
      { extra: [wasFaked(bath, 'sensor', { learned: true })] },
      true,
    ],
  ])('is restored from its own row, in %s', async (_where, sensor, inTree, icon) => {
    // The other one is first in the list: the row picks the right one.
    tree = {
      ...makeTree(inTree),
      faked_restorable: sensor === bath ? [water, bath] : [bath, water],
    };
    await openPanel();
    const buttons = root.querySelectorAll('.devs [data-restore-faked]');
    expect([...buttons].map((b) => [b.getAttribute('aria-label'), b.textContent.trim()])).toEqual([
      ['Restore faked', icon ? '' : 'Restore faked'],
    ]);
    expect(Boolean(buttons[0].querySelector('svg path'))).toBe(icon);
    // At the right end of the row, and the mark says why.
    expect(buttons[0].parentElement.className).toBe('dev-tail');
    expect(buttons[0].closest('li').querySelector('.chip.faked.idle').title).toContain(
      'nothing is sent'
    );
    // It goes back as a faked one, not in a zone as a real one.
    expect(root.querySelector(`[data-assign="${sensor.id}"]`)).toBeNull();

    await click('.devs [data-restore-faked]');
    expect(title()).toContain(sensor.id);
    expect(value('#faked-zone')).toBe(sensor.zone);
    expect(source()).toBe(sensor.source ?? '');
    await click('[data-faked-restore]');
    expect(sent.map((msg) => [msg.device_id, msg.zone_id])).toEqual([[sensor.id, sensor.zone]]);
  });

  test('is not offered before it is in a list, nor on the controller', async () => {
    tree = { ...makeTree(), faked_restorable: [bath, water] };
    await openPanel();
    expect(root.querySelector('[data-add-faked]')).not.toBeNull();
    expect(root.querySelector('[data-restore-faked]')).toBeNull();
    expect(root.textContent).not.toContain('Restore faked');

    // The controller reports one of them.
    tree = { ...makeTree({ extra: [wasFaked(bath, 'sensor')] }), faked_restorable: [bath, water] };
    await panel._load();
    const buttons = [...root.querySelectorAll('[data-restore-faked]')];
    expect(buttons.map((b) => [b.dataset.restoreFaked, b.closest('.arrange-row')])).toEqual([
      [ROOM, null],
    ]);
  });

  test('has its row in a zone of another controller than it was in', async () => {
    const annex = { ...bath, zone: '01:200000_00' };
    tree = {
      ...makeTree({ extra: [wasFaked(annex, 'sensor')] }),
      faked_restorable: [water, annex],
    };
    await openPanel();
    await click('.devs [data-restore-faked]');
    // Its own controller is not there any more: a place is picked by hand.
    expect(title()).toContain(ROOM);
    expect(value('#faked-zone')).toBe('');
    expect(warning()).toContain('zone 00 of 01:200000');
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
    await openRestore(bath);
    await click('[data-faked-restore]');
    expect(error()).toBe('The new schema is not valid');
    expect(root.querySelector('[data-faked-restore]').disabled).toBe(false);
  });

  test('can be forgotten, after a confirmation', async () => {
    await openRestore(bath);
    const confirmed = jest.spyOn(globalThis, 'confirm').mockReturnValue(false);
    await click('[data-faked-forget]');
    expect(sent).toEqual([]);
    // With what it means, and for how long it is kept.
    expect(confirmed.mock.calls[0][0]).toContain('kept for one month');
    confirmed.mockReturnValue(true);
    await click('[data-faked-forget]');
    expect(sent).toEqual([{ type: `${WS}/faked/forget`, device_id: ROOM }]);
    expect(dialog()).toBeNull();
    confirmed.mockRestore();
  });
});

describe('Device management', () => {
  const actions = (row) => {
    const cells = document.createElement('table');
    const Panel = customElements.get('ramses-extras-panel');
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
  ])('has the same mark as Heating for a faked sensor that %s', async (_what, extra, idle) => {
    tree = makeTree({ extra: [device(ROOM, 'THM', 'sensor', extra)] });
    await openPanel();
    const onHome = root.querySelector('.system .chip.faked');
    expect(onHome.classList.contains('idle')).toBe(idle);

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

  const was = {
    id: ROOM,
    kind: 'room',
    type: 'THM',
    name: 'Bath',
    zone: `${CTL}_02`,
    source: 'sensor.hall',
  };
  const seen = (device_id, extra = {}) => ({
    device_id,
    status: 'accepted',
    enabled: true,
    in_schema: true,
    recorded: true,
    faked: false,
    ...extra,
  });
  const openTab = async (tab, filter = 'all') => {
    await openPanel();
    await click(`[data-tab="${tab}"]`);
    if (filter !== 'all') await click(`[data-filter="${filter}"]`);
  };
  const restoreIn = () => [...root.querySelectorAll('tbody [data-restore-faked]')];

  /** As Home Assistant gives it: `restorable` once it was reported. */
  const wasSeen = (status, extra = {}) =>
    seen(ROOM, { status, was_faked: was.zone, restorable: true, ...extra });

  test.each([
    ['all', 'new', ['Restore faked', 'Accept', 'Discard']],
    ['all', 'accepted', ['Restore faked']],
    ['all', 'removed', ['Restore faked']],
    // Accept would add it as a real sensor: only once it sends as one.
    ['all', 'discarded', ['Restore faked']],
    ['all', 'discarded', ['Restore faked', 'Accept'], 1],
    ['problems', 'accepted', ['Restore faked']],
  ])('restores one that was faked, in the list of %s, when %s: %j', async (...row) => {
    const [filter, status, buttons, source_count = 0] = row;
    tree = { ...makeTree(), faked_restorable: [{ ...was, id: WATER }, was] };
    const orphaned = filter === 'problems' ? 'no controller' : null;
    found = [seen('34:000001', { status, orphaned }), wasSeen(status, { orphaned, source_count })];
    await openTab('devices', filter);
    // Next to its status, with the mark, and not for the other device.
    expect(restoreIn()).toHaveLength(1);
    const cell = restoreIn()[0].closest('td');
    expect(cell.closest('tr').textContent).toContain(ROOM);
    expect(cell.querySelector('.chip.faked').classList.contains('idle')).toBe(true);
    expect([...cell.querySelectorAll('button')].map((b) => b.textContent)).toEqual(buttons);
    expect(cell.textContent).not.toContain('It never sent anything');
    expect(root.querySelectorAll('.chip.faked')).toHaveLength(1);

    // The dialog opens there, for this sensor.
    await click('tbody [data-restore-faked]');
    expect(root.querySelector(`[data-filter="${filter}"]`).className).toContain('on');
    expect(dialog().querySelector('h2').textContent).toBe(`Restore faked sensor ${ROOM}`);
    expect(root.querySelector('#faked-zone').value).toBe(`${CTL}_02`);
    await click('[data-faked-restore]');
    expect(sent).toEqual([
      {
        type: `${WS}/faked/restore`,
        device_id: ROOM,
        zone_id: `${CTL}_02`,
        source: 'sensor.hall',
      },
    ]);
    expect(note()).toContain('Restored.');
    await click('button[data-faked-cancel]');
    expect(dialog()).toBeNull();
  });

  test('has only the mark before the controller reports it', async () => {
    tree = { ...makeTree(), faked_restorable: [was] };
    found = [wasSeen('accepted', { restorable: false })];
    await openTab('devices');
    expect(restoreIn()).toEqual([]);
    const mark = root.querySelector('tbody .chip.faked.idle');
    expect(mark.title).toContain('It can be restored when the controller reports it.');
  });

  test.each([
    ['nothing is known', {}, 'last seen in: 01:145038 · zone 02'],
    ['only the controller is known', { bound_to: CTL }, 'last seen in: 01:145038 · zone 02'],
    ['it was the hot water', { was_faked: `${CTL}_HW` }, 'last seen in: 01:145038 · hot water'],
    [
      'it is seen somewhere',
      { status: 'new', bound_to: CTL, zone_index: '04' },
      `${CTL} · zone 04`,
    ],
    ['it is in the schema', { schema_bound_to: CTL, schema_zone_index: '05' }, `${CTL} · zone 05`],
    ['it was never faked', { was_faked: undefined, restorable: undefined }, '–'],
  ])('says where it was, when %s', async (_what, extra, text) => {
    found = [wasSeen('accepted', extra)];
    await openTab('devices');
    expect(root.querySelector('tbody td:nth-child(4)').textContent.trim()).toBe(text);
  });

  describe('a faked sensor that is lost', () => {
    const lost = { ...was, seen: false, lost: true, since: '2026-01-01T12:00:00+00:00' };
    const row = {
      device_id: ROOM,
      name: 'Bath',
      status: 'lost',
      enabled: true,
      recorded: false,
      was_faked: was.zone,
      restorable: false,
    };
    const alert = () => root.querySelector('[role="alert"]');

    beforeEach(() => {
      tree = {
        ...makeTree(),
        faked_restorable: [lost, { ...was, id: WATER, zone: `${CTL}_HW`, lost: false }],
      };
      found = [row, seen('34:000001')];
    });

    test('has an alert on every tab with devices, that can be dismissed', async () => {
      await openPanel();
      for (const [tab, forget] of [
        ['devices', 'Else use Forget.'],
        ['home', 'Else use Forget in the Devices tab.'],
      ]) {
        await click(`[data-tab="${tab}"]`);
        const text = alert().textContent.replace(/\s+/g, ' ');
        expect(text).toContain(`${forget} Dismiss`);
        expect(alert().querySelectorAll('li')).toHaveLength(1);
        expect(alert().querySelector('li').textContent).toBe(
          `Bath ${ROOM}, last seen in zone 02 of ${CTL}`
        );
      }
      await click('[data-dismiss-lost-note]');
      expect(alert()).toBeNull();
      // Not forgotten, and still dismissed after a reload of the page.
      expect(sent).toEqual([]);
      panel.disconnectedCallback();
      await openPanel();
      expect(alert()).toBeNull();

      // It is back, and then lost again.
      tree.faked_restorable[0] = { ...lost, lost: false };
      await panel._load();
      tree.faked_restorable[0] = lost;
      await panel._load();
      expect(alert()).not.toBeNull();
    });

    test('alerts for another one after one was dismissed', async () => {
      await openPanel();
      await click('[data-dismiss-lost-note]');
      tree.faked_restorable[1] = { ...tree.faked_restorable[1], name: '', lost: true };
      await panel._load();
      expect([...alert().querySelectorAll('li')].map((li) => li.textContent)).toEqual([
        `${WATER}, last seen in the hot water of ${CTL}`,
      ]);
    });

    test('is found by the name it had', async () => {
      await openTab('devices');
      const search = root.querySelector('#search');
      search.value = 'bath';
      search.dispatchEvent(new Event('input'));
      const rows = [...root.querySelectorAll('tbody tr')];
      expect(rows).toHaveLength(1);
      expect(rows[0].cells[0].textContent).toContain(ROOM);
    });

    test('is in the list as lost, and can only be forgotten, after a warning', async () => {
      await openTab('devices', 'problems');
      const cells = root.querySelector('tbody tr').cells;
      expect(root.querySelectorAll('tbody tr')).toHaveLength(1);
      expect(cells[0].textContent).toContain('Bath');
      expect(cells[2].querySelector('.chip.lost')).not.toBeNull();
      expect([...root.querySelectorAll('tbody button')].map((b) => b.textContent)).toEqual([
        'Forget',
      ]);
      const confirmed = jest.spyOn(globalThis, 'confirm').mockReturnValue(false);
      await click('[data-action="forget"]');
      expect(sent).toEqual([]);
      expect(confirmed.mock.calls[0][0]).toContain(`Forget the faked sensor ${ROOM}?`);
      expect(confirmed.mock.calls[0][0]).toContain('kept for one month');
      confirmed.mockReturnValue(true);
      await click('[data-action="forget"]');
      expect(sent).toEqual([{ type: `${WS}/faked/forget`, device_id: ROOM }]);
      // Not a device of ramses_cc: none of its actions.
      expect(hass.callService).not.toHaveBeenCalled();
      confirmed.mockRestore();
    });
  });

  describe('a zone that is back without its faked sensor', () => {
    const OTHER = '01:200000';
    const missing = { ...was, seen: false, lost: false, missing: true };
    const alerts = (at = root) => [...at.querySelectorAll('[role="alert"]')];
    const text = (el) => el.textContent.replace(/\s+/g, ' ').trim();
    const red = () => [...root.querySelectorAll('.missing-sensor')].map((z) => z.dataset.dropZone);
    const section = (id) =>
      [...root.querySelectorAll('section.system')].find((s) => s.textContent.includes(id));
    const PRESSED = { type: `${WS}/faked/power_cycled`, controller_id: CTL };

    beforeEach(() => {
      tree = { ...makeTree(), faked_restorable: [missing] };
      const [system] = tree.systems;
      tree.systems.push({
        ...system,
        id: OTHER,
        main: false,
        zones: [{ ...system.zones[2], id: `${OTHER}_02` }],
      });
      found = [seen(CTL), seen(OTHER), seen('34:000001')];
    });

    test('asks on Home, above that controller, with a red zone', async () => {
      await openPanel();
      expect(alerts()).toHaveLength(1);
      expect(section(CTL).firstElementChild).toBe(alerts()[0]);
      expect(text(alerts()[0])).toContain(
        'Please power cycle this controller, to have its faked sensor detected again:'
      );
      expect(text(alerts()[0].querySelector('li'))).toBe(`Bath ${ROOM}, in zone 02 Forget`);
      expect(red()).toEqual([`${CTL}_02`]);
      // Nothing to just hide it.
      expect([...alerts()[0].querySelectorAll('button')].map(text)).toEqual([
        'Forget',
        'I have power cycled my controller',
      ]);
    });

    test('asks on Devices, on the line of that controller', async () => {
      await openTab('devices');
      const rows = [...root.querySelectorAll('tbody tr')];
      const asks = rows.findIndex((r) => alerts(r).length);
      expect(alerts()).toHaveLength(1);
      expect(rows).toHaveLength(4);
      expect(rows[asks - 1].cells[0].textContent).toContain(CTL);
      // Wherever that line is, and not without it.
      await click('[data-filter="problems"]');
      expect(alerts()).toEqual([]);
      found[0] = seen(CTL, { status: 'lost' });
      await panel._load();
      expect(root.querySelector('tbody').textContent).toContain(CTL);
      expect(alerts()).toHaveLength(1);
    });

    test('asks once for the room and hot water sensors of a controller', async () => {
      const water = { ...missing, id: WATER, name: '', zone: `${CTL}_HW` };
      const other = { ...missing, id: '03:000009', zone: `${OTHER}_02` };
      tree.faked_restorable = [missing, water, other];
      await openPanel();
      expect(alerts()).toHaveLength(2);
      const [mine, others] = [alerts(section(CTL)), alerts(section(OTHER))];
      expect(text(mine[0])).toContain('to have its faked sensors detected again');
      expect([...mine[0].querySelectorAll('li')].map(text)).toEqual([
        `Bath ${ROOM}, in zone 02 Forget`,
        `${WATER}, in the hot water Forget`,
      ]);
      expect(text(others[0].querySelector('li'))).toContain('03:000009');
      expect(section(CTL).querySelector('.zone.dhw').className).toContain('missing-sensor');
      expect(section(OTHER).querySelector('.zone.dhw').className).not.toContain('missing-sensor');
    });

    test('has no heads-up or red zone for one that is not missing', async () => {
      tree.faked_restorable = [{ ...missing, missing: false }];
      await openPanel();
      expect(alerts()).toEqual([]);
      expect(red()).toEqual([]);
      await click('[data-tab="devices"]');
      expect(alerts()).toEqual([]);
    });

    test.each(['home', 'devices'])('is gone once the power cycle is confirmed: %s', async (tab) => {
      answers['faked/power_cycled'] = async () => {
        tree = { ...tree, faked_restorable: [{ ...missing, missing: false }] };
      };
      await openTab(tab);
      await click('[data-power-cycled]');
      expect(sent).toEqual([PRESSED]);
      expect(alerts()).toEqual([]);
      expect(red()).toEqual([]);
    });

    test('stays, and says why, when that was not saved', async () => {
      let refuse;
      answers['faked/power_cycled'] = () =>
        new Promise((_, reject) => {
          refuse = () => reject({ message: 'Not running' });
        });
      await openPanel();
      await click('[data-power-cycled]');
      // Not twice.
      expect(root.querySelector('[data-power-cycled]').disabled).toBe(true);
      refuse();
      await jest.advanceTimersByTimeAsync(10);
      expect(root.querySelector('.error').textContent).toBe(`Controller ${CTL}: Not running`);
      expect(root.querySelector('[data-power-cycled]').disabled).toBe(false);
      expect(alerts()).toHaveLength(1);
    });

    test.each(['home', 'devices'])('can be forgotten there, after a warning: %s', async (tab) => {
      const confirmed = jest.spyOn(globalThis, 'confirm').mockReturnValue(true);
      await openTab(tab);
      await click('[role="alert"] [data-action="forget"]');
      expect(confirmed.mock.calls[0][0]).toContain(`Forget the faked sensor ${ROOM}?`);
      expect(sent).toEqual([{ type: `${WS}/faked/forget`, device_id: ROOM }]);
      confirmed.mockRestore();
    });

    describe('is counted in the corner', () => {
      const water = { ...missing, id: WATER, name: '', zone: `${CTL}_HW` };
      const other = { ...missing, id: '03:000009', zone: `${OTHER}_02` };
      const count = (sel) => root.querySelector(`${sel} .missing-count`)?.textContent ?? null;
      /** On the tabs, and on the buttons of the controllers. */
      const onTabs = () =>
        ['overview', 'home', 'devices'].map((t) => count(`.parts [data-tab="${t}"]`));
      const onButtons = () => ['all', CTL, OTHER].map((id) => count(`[data-system="${id}"]`));

      beforeEach(() => {
        tree.faked_restorable = [missing, water, other, { ...was, id: '03:000008', seen: true }];
      });

      test('of the heating and the devices, and of each controller', async () => {
        await openPanel();
        expect(onTabs()).toEqual([null, '3', '3']);
        expect(onButtons()).toEqual([null, '2', '1']);
        const says = (sel) =>
          root.querySelector(`${sel} .missing-count`).getAttribute('aria-label');
        for (const tab of ['.parts [data-tab="home"]', '.parts [data-tab="devices"]'])
          expect(says(tab)).toBe('3 faked sensors not detected: power cycle the controller');
        expect(says(`[data-system="${OTHER}"]`)).toBe(
          '1 faked sensor not detected: power cycle the controller'
        );

        // Also of the controllers that are not looked at now.
        await click(`[data-system="${OTHER}"]`);
        expect(onButtons()).toEqual([null, '2', '1']);
        await click('[data-tab="devices"]');
        expect(onTabs()).toEqual([null, '3', '3']);
      });

      test('until that controller was power cycled', async () => {
        answers['faked/power_cycled'] = async () => {
          const rest = tree.faked_restorable.map((s) =>
            s.zone.startsWith(CTL) ? { ...s, missing: false } : s
          );
          tree = { ...tree, faked_restorable: rest };
        };
        await openPanel();
        await click('[data-power-cycled]');
        expect(sent).toEqual([PRESSED]);
        expect(onTabs()).toEqual([null, '1', '1']);
        expect(onButtons()).toEqual([null, null, '1']);
      });

      test('not when there is nothing to power cycle for', async () => {
        tree.faked_restorable = [
          { ...missing, missing: false },
          { ...was, lost: true },
        ];
        await openPanel();
        expect(root.querySelectorAll('[data-system]')).toHaveLength(3);
        expect(root.querySelector('.missing-count')).toBeNull();
      });

      test('in the colour of the heads-up', async () => {
        await openPanel();
        const css = [...root.querySelectorAll('style')].map((el) => el.textContent).join('');
        const rule = (sel) => css.split(sel)[1].split('}')[0];
        const colour = /var\(--error-color, #\w+\)/;
        const wanted = rule('.note.missing-faked {').match(colour)[0];
        expect(rule('.tab .missing-count, .filter .missing-count {')).toContain(
          `background: ${wanted}`
        );
      });

      test('not on the dashboard', () => {
        const card = document.createElement('div');
        card.innerHTML = renderHome(hass, tree, null);
        expect(card.querySelectorAll('[data-system]')).toHaveLength(3);
        expect(card.querySelector('.missing-count')).toBeNull();
      });
    });

    test('is not on the dashboard, which has no buttons for it', () => {
      const card = document.createElement('div');
      card.innerHTML = renderHome(hass, tree, null);
      expect(alerts(card)).toEqual([]);
      expect(card.querySelector('.missing-sensor')).toBeNull();
    });
  });

  test('says that it was not restored, also on the tab opened meanwhile', async () => {
    tree = { ...makeTree(), faked_restorable: [was] };
    found = [wasSeen('accepted')];
    let refuse;
    answers['faked/restore'] = () =>
      new Promise((_, reject) => {
        refuse = () => reject({ message: 'The new schema is not valid' });
      });
    await openTab('devices');
    await click('tbody [data-restore-faked]');
    await click('[data-faked-restore]');
    await click('[data-tab="home"]');
    expect(root.querySelector('main .error')).toBeNull();
    refuse();
    await jest.advanceTimersByTimeAsync(10);
    expect(dialog()).toBeNull();
    expect(root.querySelector('main .error').textContent).toBe('The new schema is not valid');
  });

  test('has no Restore for a faked sensor, or once it is restored', async () => {
    tree = {
      ...makeTree({ extra: [device(ROOM, 'THM', 'sensor', { faked: true, feed: feed('room') })] }),
      faked_restorable: [],
    };
    found = [seen(ROOM, { faked: true })];
    await openTab('devices');
    expect(root.querySelectorAll('tbody .chip.faked')).toHaveLength(1);
    expect(restoreIn()).toEqual([]);
  });

  test('has the mark of a faked device that sends no temperature, and no other', () => {
    const Panel = customElements.get('ramses-extras-panel');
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

  test('has the dialog of a faked sensor, also with the heating off', async () => {
    const sends = { faked: true, feed: feed('room', { zone: `${CTL}_02`, source: 'sensor.hall' }) };
    tree = {
      ...makeTree({ extra: [device(ROOM, 'THM', 'sensor', sends)] }),
      heating_enabled: false,
    };
    found = [seen(ROOM, { faked: true })];
    answers['faked/source'] = () => ({ feed: feed('room', { zone: `${CTL}_02`, source: null }) });
    await openPanel();
    await click('[data-tab="devices"]');
    expect(root.querySelector('[data-tab="home"]')).toBeNull();
    await click('tbody button.chip.faked');
    expect(dialog().textContent).toContain(ROOM);

    pickSource('');
    await jest.advanceTimersByTimeAsync(10);
    expect(sent).toEqual([{ type: `${WS}/faked/source`, device_id: ROOM, source: null }]);
    expect(dialog().querySelector('[data-faked-bind]')).not.toBeNull();
    expect(dialog().querySelector('[data-faked-remove]')).not.toBeNull();
    await click('button[data-faked-cancel]');
    expect(dialog()).toBeNull();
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

describe('Searching the Home Assistant sensor', () => {
  const NONE = 'None: nothing is sent';
  const field = () => root.querySelector('#faked-source');
  const list = () => root.querySelector('#faked-sources');
  const shown = () =>
    sources()
      .filter((s) => !s.hidden)
      .map((s) => s.dataset.source);
  const active = () => list().querySelector('.active')?.dataset.source ?? null;
  const type = (text, data = null) => {
    field().value = text;
    field().dispatchEvent(new window.InputEvent('input', { bubbles: true, data }));
  };
  const press = (key) => {
    const e = new window.KeyboardEvent('keydown', { key, bubbles: true, cancelable: true });
    field().dispatchEvent(e);
    return e.defaultPrevented;
  };

  beforeEach(async () => {
    // Of a faked sensor that is not there in these tests.
    delete hass.states['sensor.03_123456_temperature'];
    Object.assign(hass.states, {
      'sensor.bad_boven': sensor('sensor.bad_boven', '22.1', 'Băiță sus'),
      'sensor.th_17_temp': sensor('sensor.th_17_temp', '19.4', 'Office window'),
      'sensor.th_18_temp': sensor('sensor.th_18_temp', '18.9', 'Office desk'),
    });
    await openPanel();
    await click('[data-add-faked]');
    choose('#faked-zone', `${CTL}_02`);
  });

  test('shows what is picked, and all sensors once the field is used', () => {
    expect([field().value, list().hidden]).toEqual([NONE, true]);
    expect(field().getAttribute('aria-expanded')).toBe('false');
    field().focus();
    expect([field().value, list().hidden]).toEqual(['', false]);
    expect(field().getAttribute('aria-expanded')).toBe('true');
    expect(field().placeholder).toBe('Search a name or entity id');
    expect(shown()).toEqual([
      '',
      'sensor.attic',
      'sensor.bad_boven',
      'sensor.hall',
      'sensor.th_18_temp',
      'sensor.th_17_temp',
    ]);
    // Name, entity id and reading.
    expect([...sources()[3].querySelectorAll('span, small')].map((e) => e.textContent)).toEqual([
      'Hall sensorsensor.hall',
      'sensor.hall',
      '20.5 °C',
    ]);
  });

  test.each([
    ['part of a name', 'offi', ['sensor.th_18_temp', 'sensor.th_17_temp']],
    ['words in any order, and capitals', ' WINDOW office ', ['sensor.th_17_temp']],
    ['the entity id', 'th_18', ['sensor.th_18_temp']],
    ['no accents', 'baita', ['sensor.bad_boven']],
    ['nothing that matches', 'cellar', []],
  ])('finds by %s', (_how, text, found) => {
    field().focus();
    type(text);
    expect(shown()).toEqual(found);
    expect(list().querySelector('.no-match').hidden).toBe(found.length > 0);
    // And all of them again.
    type('');
    expect(shown()).toHaveLength(6);
    expect(list().querySelector('.no-match').hidden).toBe(true);
  });

  test.each([
    ['past the edge of the dialog', 500, 500, 700, true],
    ['in a dialog that scrolls already', 900, 500, 700, false],
    ['in the dialog when it would leave the screen', 500, 500, 801, false],
  ])('opens %s', (_where, content, height, bottom, out) => {
    Object.defineProperty(window, 'innerHeight', { value: 800, configurable: true });
    Object.defineProperty(dialog(), 'scrollHeight', { value: content });
    Object.defineProperty(dialog(), 'clientHeight', { value: height });
    list().getBoundingClientRect = () => ({ bottom });
    field().focus();
    expect(dialog().classList.contains('list-out')).toBe(out);
    field().blur();
    expect(dialog().classList.contains('list-out')).toBe(false);
  });

  test('picks one with a click, and adds the faked sensor with it', async () => {
    answers['faked/add'] = () => ({ device_id: ROOM, schema: {} });
    field().focus();
    type('desk');
    const item = sources().find((s) => !s.hidden);
    // The field keeps the focus, or the list is gone before the click.
    const down = new window.MouseEvent('mousedown', { bubbles: true, cancelable: true });
    item.dispatchEvent(down);
    expect(down.defaultPrevented).toBe(true);
    item.querySelector('small').click();

    expect([field().value, list().hidden]).toEqual(['Office desk · 18.9 °C', true]);
    expect(source()).toBe('sensor.th_18_temp');
    // Puts the keyboard of a phone away.
    expect(document.activeElement).not.toBe(field());
    await click('[data-faked-add]');
    expect(sent[0].source).toBe('sensor.th_18_temp');
    expect(field().value).toBe('Office desk · 18.9 °C');
  });

  test('picks one with the keyboard', () => {
    field().focus();
    expect(active()).toBe('');
    expect(press('ArrowDown')).toBe(true);
    expect(active()).toBe('sensor.attic');
    press('ArrowUp');
    press('ArrowUp');
    expect(active()).toBe('sensor.th_17_temp');
    type('office');
    expect(active()).toBe('sensor.th_18_temp');
    press('ArrowDown');
    expect(active()).toBe('sensor.th_17_temp');
    expect(
      root.querySelector(`#${field().getAttribute('aria-activedescendant')}`).dataset.source
    ).toBe('sensor.th_17_temp');
    press('ArrowDown');
    expect(active()).toBe('sensor.th_18_temp');
    expect(press('Enter')).toBe(true);
    expect([source(), field().value, list().hidden]).toEqual([
      'sensor.th_18_temp',
      'Office desk · 18.9 °C',
      true,
    ]);

    // Opens again with the arrow, on the one that is picked.
    press('ArrowDown');
    expect([list().hidden, active()]).toEqual([false, 'sensor.th_18_temp']);
    // Nothing found: nothing to pick.
    type('cellar');
    press('ArrowDown');
    press('Enter');
    expect([source(), list().hidden]).toEqual(['sensor.th_18_temp', false]);
  });

  test('goes back to what was picked without a choice', () => {
    pickSource('sensor.hall');
    for (const leave of [() => press('Escape'), () => field().blur()]) {
      field().focus();
      field().click();
      type('office');
      leave();
      expect([field().value, list().hidden, source()]).toEqual([
        'Hall sensor · 20.5 °C',
        true,
        'sensor.hall',
      ]);
      // Escape left the dialog open.
      expect(dialog()).not.toBeNull();
    }
    press('Escape');
    expect(dialog()).toBeNull();
  });

  test('starts a new search when typing in the closed field', () => {
    pickSource('sensor.hall');
    field().focus();
    press('Escape');
    type('Hall sensor · 20.5 °Co', 'o');
    expect([field().value, list().hidden]).toEqual(['o', false]);
    expect(shown()).toContain('sensor.th_18_temp');
  });

  test('keeps a sensor that is gone, until another one is picked', async () => {
    await click('.dialog [data-faked-cancel]');
    const now = feed('room', { zone: `${CTL}_02`, source: 'sensor.gone' });
    tree = makeTree({ extra: [device(ROOM, 'THM', 'sensor', { faked: true, feed: now })] });
    answers['faked/source'] = () => ({ feed: { ...now, source: 'sensor.attic' } });
    await panel._load();
    await click('button.chip.faked');
    expect([field().value, source()]).toEqual(['sensor.gone · not found', 'sensor.gone']);

    pickSource('sensor.attic');
    // Saved at once, and not to be changed meanwhile.
    expect(sent).toEqual([{ type: `${WS}/faked/source`, device_id: ROOM, source: 'sensor.attic' }]);
    expect(field().disabled).toBe(true);
    await jest.advanceTimersByTimeAsync(10);
    expect([field().value, field().disabled]).toEqual(['Attic sensor · --', false]);
    expect(sources().map((s) => s.dataset.source)).not.toContain('sensor.gone');
  });
});
