/**
 * Tests for the panel of all components: the overview with a box for each
 * component, the tabs of a big screen and the cards of a small one, and
 * the page it opens on.
 */

import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';

const WS = 'ramses_extras/ramses_rf_ui';
const [CTL, CTL2, FAN, FAN2, FAN3] = [
  '01:145038',
  '01:223344',
  '32:155617',
  '32:160021',
  '32:160022',
];

let states;
let hass;
let panel;
let root;
let tree;
let scan;
/** What Home Assistant answers while Ramses Extras or RAMSES RF reloads. */
let down;
let small;
let screenChanged;

const put = (entity_id, state, attributes = {}) => {
  states[entity_id] = { entity_id, state: String(state), attributes };
  return entity_id;
};
const zone = (ctl, index, action) => ({
  id: `${ctl}_${index}`,
  index,
  name: `Zone ${index}`,
  devices: [],
  entities: [
    put(`climate.${ctl.replace(':', '_')}_${index}`, 'auto', {
      hvac_action: action,
      current_temperature: 20,
      temperature: 21,
    }),
  ],
});
const system = (id, actions, water) => ({
  id,
  type: 'CTL',
  entities: [],
  devices: [],
  zones: actions.map((action, n) => zone(id, `0${n}`, action)),
  dhw: water
    ? {
        devices: [],
        entities: [
          put(`water_heater.${id.replace(':', '_')}`, 'auto', { current_temperature: water }),
        ],
      }
    : null,
});
const fan = (id, schema_name, readings) => ({
  id,
  type: 'FAN',
  schema_name,
  remotes: [],
  sensors: [],
  areas: [],
  control: null,
  entities: Object.entries(readings).map(([name, value]) =>
    put(`sensor.${id.replace(':', '_')}_${name}`, value)
  ),
});
const gateway = (id, connected, problem = false) => ({
  id,
  type: 'HGI',
  transport: 'usb',
  active: false,
  pool: connected === null ? null : { connected },
  entities: [
    put(`binary_sensor.${id.replace(':', '_')}_status`, problem ? 'on' : 'off', {
      device_class: 'problem',
    }),
  ],
});
const mainFan = (more = {}) =>
  fan(FAN, 'Main fan', {
    fan_mode: 'medium',
    indoor_temp: 21.4,
    indoor_humidity: 52,
    co2_level: 840,
    ...more,
  });

const wait = (ms = 10) => jest.advanceTimersByTimeAsync(ms);
const $ = (sel) => root.querySelector(sel);
const $$ = (sel) => [...root.querySelectorAll(sel)];
const words = (el) => el.textContent.replace(/\s+/g, ' ').trim();
const click = async (el) => {
  el.click();
  await wait();
};
const box = (name) => $$('.box').find((el) => words(el.querySelector('.box-head')) === name);
const boxes = () => $$('.box-head').map(words);
/** The rows of a box, [[name, value, look]]. */
const rows = (name) =>
  [...box(name).querySelectorAll('.box-row')].map((row) => {
    const value = row.querySelector('b');
    const name = words(row.querySelector('span'));
    if (!value) return [name];
    return value.className ? [name, words(value), value.className] : [name, words(value)];
  });
/** The zones in the box of the heating, [[controller, count, [zone, temperature, look]…]]. */
const zones = () =>
  $$('.sys-line').map((sys) => [
    ...[...sys.children].map(words),
    ...[...sys.nextElementSibling.children].map((line) => [
      ...[...line.querySelectorAll('span, b')].map(words),
      line.className.replace('zone-line', '').trim(),
    ]),
  ]);
const parts = () => $$('.parts .tab').map((el) => el.textContent.replace(/\d+$/, '').trim());
const inner = () => $$('nav:not(.parts) .tab').map((el) => el.dataset.tab);
const innerNames = () =>
  $$('nav:not(.parts) .tab').map((el) => el.textContent.replace(/[\s\d]+$/, ''));
const title = () => words($('h1'));
const arrow = () => $('#to-overview');
const gear = () => $('#open-settings');
/** Which commands Home Assistant was sent. */
const asked = () => hass.callWS.mock.calls.map(([m]) => m.type);

const open = async ({ hash = '', element = 'ramses-extras-panel' } = {}) => {
  panel?.disconnectedCallback();
  document.body.replaceChildren();
  const Panel = customElements.get(element);
  panel = new Panel();
  // The suite setup mocks the shadow root: use a real element.
  root = document.createElement('div');
  document.body.append(root);
  root.getElementById = (id) => root.querySelector(`#${id}`);
  panel.shadowRoot = root;
  panel.style = root.style;
  panel.isConnected = true;
  window.history.pushState(null, '', `/ramses-rf${hash}`);
  hass = {
    states,
    devices: {},
    entities: {},
    services: {},
    user: { is_admin: true },
    localize: () => '',
    callService: jest.fn(),
    callApi: jest.fn(async (_method, _path, body) =>
      body?.handler
        ? { type: 'menu', step_id: 'init', flow_id: 'flow', menu_options: ['config'] }
        : { type: 'form', step_id: 'config', flow_id: 'flow', data_schema: [] }
    ),
    callWS: jest.fn(async ({ type }) => {
      if (type === 'config_entries/get') return [{ entry_id: 'cc', state: 'loaded' }];
      if (down) throw down;
      return JSON.parse(JSON.stringify(type === `${WS}/systems/tree` ? tree : scan));
    }),
  };
  panel.connectedCallback();
  panel.hass = hass;
  await wait();
};
/** The states or the tree changed, and the page was drawn again. */
const later = async () => {
  await click($('#refresh'));
  await wait(1100);
};

beforeEach(() => {
  jest.useFakeTimers();
  window.localStorage.clear();
  states = {};
  tree = {
    systems: [system(CTL, ['heating', 'idle', 'heating'], 54.2)],
    ventilation: [mainFan()],
    gateways: [gateway('18:000001', true), gateway('18:000002', true)],
    other_devices: [],
    device_names: {},
    zone_device_types: [],
    faked_restorable: [],
  };
  scan = {
    scan_enabled: true,
    accepted: { hgi: true, controller: true },
    owners: [],
    devices: [
      { device_id: '04:000001', status: 'new' },
      { device_id: '04:000002', status: 'accepted', in_schema: true },
    ],
    settings: {},
  };
  down = null;
  small = false;
  screenChanged = new Set();
  window.matchMedia = (query) => ({
    get matches() {
      return query.includes('max-width') && small;
    },
    addEventListener: (_type, fn) => screenChanged.add(fn),
    removeEventListener: (_type, fn) => screenChanged.delete(fn),
  });
  const real = customElements.get.bind(customElements);
  jest
    .spyOn(customElements, 'get')
    .mockImplementation((name) => (name === 'ha-form' ? HTMLElement : real(name)));
});

afterEach(() => {
  panel?.disconnectedCallback();
  panel = null;
  customElements.get.mockRestore();
  document.body.replaceChildren();
  delete window.matchMedia;
  jest.useRealTimers();
});

describe('The overview', () => {
  test('has a box for each component that is there', async () => {
    await open();
    expect(title()).toBe('RAMSES RF');
    expect(boxes()).toEqual(['Heating', 'Ventilation']);

    tree.ventilation = [];
    await open();
    expect(boxes()).toEqual(['Heating']);
    expect(parts()).toEqual(['Overview', 'Heating']);

    // A house with only ventilation.
    tree.systems = [];
    tree.ventilation = [mainFan()];
    await open();
    expect(boxes()).toEqual(['Ventilation']);
  });

  test('says so when nothing is found yet', async () => {
    Object.assign(tree, { systems: [], ventilation: [], gateways: [] });
    scan.devices = [];
    await open();
    expect(rows('Heating')).toEqual([['No heating system found yet']]);
    expect(words($('.gateway-bar'))).toContain('No gateway found yet.');
    small = true;
    await open();
    expect(rows('Gateways')).toEqual([['No gateway found yet']]);
    await click(box('Gateways'));
    expect(words($('main'))).toContain('No gateway found yet.');
  });

  test('a box opens its component', async () => {
    for (const [name, tab] of [
      ['Heating', 'home'],
      ['Ventilation', 'ventilation'],
    ]) {
      await open();
      await click(box(name));
      expect(window.location.hash).toBe(`#${tab}`);
      expect($$('.box')).toEqual([]);
      expect(words($('.parts .on'))).toContain(name);
    }
  });

  test('heating: a small screen counts the zones, with the hot water and the new devices', async () => {
    small = true;
    await open();
    expect(rows('Heating')).toEqual([
      ['Zones heating', '2 of 3'],
      ['Hot water', '54.2°'],
      ['New devices', '1', 'new'],
    ]);
    expect(box('Heating').classList.contains('bad')).toBe(false);
  });

  test('heating: two controllers together, without hot water or new devices', async () => {
    small = true;
    tree.systems.push(system(CTL2, ['idle', 'heating'], 49));
    scan.devices = [];
    await open();
    expect(rows('Heating')).toEqual([
      ['Zones heating', '3 of 5'],
      ['Hot water', '54.2° / 49.0°'],
    ]);

    tree.systems = [system(CTL, [], null)];
    await open();
    expect(rows('Heating')).toEqual([['No zones yet']]);
  });

  test('heating: a big screen has every zone, by controller', async () => {
    const [main] = tree.systems;
    main.schema_name = 'Main <i>house</i>';
    // By the name in the schema, else the one in Home Assistant.
    main.zones[1].name = '';
    states[main.zones[1].entities[0]].attributes.friendly_name = 'Hall <b>1</b>';
    main.zones[2].name = '';
    tree.systems.push(system(CTL2, ['idle'], null));
    states[tree.systems[1].zones[0].entities[0]].state = 'unavailable';
    states[tree.systems[1].zones[0].entities[0]].attributes = {};
    await open();
    expect(zones()).toEqual([
      [
        'Main <i>house</i>',
        '2 of 3 heating',
        ['Zone 00', '20.0°', 'on'],
        ['Hall <b>1</b>', '20.0°', ''],
        ['Zone 02', '20.0°', 'on'],
        ['Hot water', '54.2°', 'water'],
      ],
      [CTL2, '0 of 1 heating', ['Zone 00', '--', '']],
    ]);
    // Not said twice.
    expect(rows('Heating')).toEqual([['New devices', '1', 'new']]);
    expect($$('.zone-line i, .zone-line b b, .sys-line i').length).toBe(0);

    tree.systems = [system(CTL, [], null)];
    await open();
    expect(zones()).toEqual([[CTL, 'No zones yet']]);
  });

  test('the zones are only on a big screen, and the boxes are all alike', async () => {
    await open();
    expect($$('.boxes > .box').length).toBe(2);
    expect($$('.zone-line').length).toBe(4);
    expect($('.zone-line > span').title).toBe('Zone 00');

    small = true;
    await open();
    expect($$('.boxes > .box').length).toBe(3);
    expect($$('.zone-line, .sys-line').length).toBe(0);
  });

  test('the zones follow the states', async () => {
    await open();
    const [id] = tree.systems[0].zones[1].entities;
    const attributes = { ...states[id].attributes, current_temperature: 18.6 };
    attributes.hvac_action = 'heating';
    panel.hass = { ...hass, states: { ...states, [id]: { ...states[id], attributes } } };
    await wait(1100);
    expect(zones()[0][1]).toBe('3 of 3 heating');
    expect(zones()[0][3]).toEqual(['Zone 01', '18.6°', 'on']);
  });

  test('heating: red when a faked sensor is not detected', async () => {
    tree.faked_restorable = [
      { id: '03:000001', zone: `${CTL}_00`, name: '', missing: true },
      { id: '03:000002', zone: `${CTL}_01`, name: '', missing: false },
    ];
    await open();
    expect(rows('Heating')).toContainEqual(['Faked sensors not detected', '1', 'bad']);
    expect(box('Heating').classList.contains('bad')).toBe(true);
    // Only there.
    expect($$('.box.bad').length).toBe(1);
    expect($('.parts [data-tab="home"] .missing-count').textContent).toBe('1');
  });

  test('ventilation: one fan has its speed and its air', async () => {
    await open();
    expect(rows('Ventilation')).toEqual([
      ['Fan speed', 'medium'],
      ['Indoor', '21.4°'],
      ['CO₂', '840 ppm'],
      ['Humidity', '52%'],
    ]);

    // What a fan does not report is left out, but not its speed.
    states = {};
    tree.ventilation = [fan(FAN, 'Main fan', { co2_level: 'unavailable', indoor_humidity: 48 })];
    await open();
    expect(rows('Ventilation')).toEqual([
      ['Fan speed', '--'],
      ['Humidity', '48%'],
    ]);
  });

  test('ventilation: the CO₂ of a sensor of the fan counts too', async () => {
    const [node] = tree.ventilation;
    states[`sensor.${FAN.replace(':', '_')}_co2_level`].state = 'unknown';
    node.sensors = [
      { id: '29:000001', type: 'CO2', entities: [put('sensor.29_000001_co2_level', 910)] },
    ];
    await open();
    expect(rows('Ventilation')).toContainEqual(['CO₂', '910 ppm']);
  });

  test('ventilation: several fans, and where the air is the worst', async () => {
    tree.ventilation.push(
      fan(FAN2, 'Attic <i>flat</i>', { co2_level: 1140, indoor_humidity: 61 }),
      fan(FAN3, '', { co2_level: 'unavailable', indoor_humidity: 71 })
    );
    await open();
    expect(rows('Ventilation')).toEqual([
      ['Fans', '3'],
      ['Worst CO₂', '1140 ppm, Attic <i>flat</i>'],
      ['Most humid', `71%, ${FAN3}`],
    ]);
  });

  test('ventilation: a small screen says less', async () => {
    small = true;
    await open();
    expect(rows('Ventilation').map(([name]) => name)).toEqual(['Fan speed', 'CO₂', 'Humidity']);

    tree.ventilation.push(fan(FAN2, 'Attic', { co2_level: 1140, indoor_humidity: 61 }));
    await open();
    expect(rows('Ventilation').map(([name]) => name)).toEqual(['Fans', 'Worst CO₂']);

    // Without CO₂ the humidity is what there is.
    tree.ventilation = [
      fan(FAN, 'Main', { indoor_humidity: 52 }),
      fan(FAN2, 'Attic', { indoor_humidity: 61 }),
    ];
    states[`sensor.${FAN.replace(':', '_')}_co2_level`].state = 'unavailable';
    await open();
    expect(rows('Ventilation')).toEqual([
      ['Fans', '2'],
      ['Most humid', '61%, Attic'],
    ]);
  });

  test.each([
    ['all connected', [true, true], 'all connected', 'good'],
    ['the only one connected', [true], 'connected', 'good'],
    ['one is down', [true, false], '1 not connected', 'bad'],
    ['one of them is not known', [true, null], '1 connected', undefined],
    ['none is known', [null], '--', undefined],
  ])('gateways, together on a small screen: %s', async (_name, connected, text, look) => {
    small = true;
    tree.gateways = connected.map((c, n) => gateway(`18:00000${n}`, c));
    await open();
    expect(rows('Gateways')).toEqual([
      ['Gateways', String(connected.length)],
      ['Status', text, ...(look ? [look] : [])],
    ]);
    expect(box('Gateways').classList.contains('bad')).toBe(look === 'bad');
  });

  test('gateways: connected, but its status sensor has a problem', async () => {
    tree.gateways = [
      gateway('18:000001', true, true),
      // Not counted twice.
      gateway('18:000002', false, true),
    ];
    small = true;
    await open();
    expect(rows('Gateways')[1]).toEqual(['Status', '1 not connected, 1 with a problem', 'bad']);
  });

  test('gateways: they stay, and connect, while RAMSES RF reloads', async () => {
    small = true;
    await open();
    down = Object.assign(new Error('not loaded'), { code: 'not_loaded' });
    await later();
    expect(boxes()).toEqual(['Heating', 'Ventilation', 'Gateways']);
    expect(rows('Gateways')[1]).toEqual(['Status', 'connecting', 'warn']);
    expect($('.reload-note')).not.toBeNull();

    down = null;
    await wait(3000);
    expect(rows('Gateways')[1]).toEqual(['Status', 'all connected', 'good']);
  });

  test('says what went wrong', async () => {
    down = new Error('Broken <b>tree</b>');
    await open();
    expect(words($('.error'))).toContain('Broken <b>tree</b>');
    expect(boxes()).toEqual([]);
  });

  test('follows the states without asking Home Assistant for more', async () => {
    await open({ element: 'ramses-rf-ui-panel' });
    const before = asked();
    await open();
    expect(asked()).toEqual(before);
    expect(before).toEqual([`${WS}/systems/tree`, `${WS}/discovery/devices`]);

    const id = `sensor.${FAN.replace(':', '_')}_co2_level`;
    states[id] = { ...states[id], state: '1300' };
    panel.hass = { ...hass, states: { ...states } };
    await wait(1100);
    expect(rows('Ventilation')).toContainEqual(['CO₂', '1300 ppm']);
    expect(asked()).toEqual(before);
  });
});

describe('On a big screen', () => {
  test('each component is a tab, with the one of the overview first', async () => {
    await open();
    expect(parts()).toEqual(['Overview', 'Heating', 'Ventilation']);
    expect(words($('.parts .on'))).toBe('Overview');
    expect(inner()).toEqual([]);
    expect(arrow()).toBeNull();
    // The settings are the gear, as in the other panel.
    expect(gear().getAttribute('aria-label')).toBe('Settings');
    expect($('header').textContent).not.toContain('Settings');
  });

  test('the heating has the tabs it has now', async () => {
    await open();
    await click(box('Heating'));
    expect(inner()).toEqual(['home', 'devices', 'health']);
    // Its first one is the overview of the heating here.
    expect(innerNames()).toEqual(['Overview', 'Device management', 'Health']);
    expect($('.home .system')).not.toBeNull();

    await click($('nav:not(.parts) [data-tab="devices"]'));
    expect(words($('.parts .on'))).toContain('Heating');
    expect($('#search')).not.toBeNull();
    expect($('.table-wrap')).not.toBeNull();
    expect($('nav:not(.parts) .on').dataset.tab).toBe('devices');

    await click($('.parts [data-tab="ventilation"]'));
    expect(inner()).toEqual([]);
    expect($('.fan-system')).not.toBeNull();
  });

  test('without heating the ventilation has the lists of the devices', async () => {
    tree.systems = [];
    await open();
    expect(rows('Ventilation')).toContainEqual(['New devices', '1', 'new']);
    expect($('.parts [data-tab="ventilation"] .to-accept')).not.toBeNull();
    await click(box('Ventilation'));
    expect(inner()).toEqual(['ventilation', 'devices', 'health']);
  });

  test('the bell of the new devices is on the component that has the list', async () => {
    await open();
    expect($$('.parts .to-accept').length).toBe(1);
    expect($('.parts [data-tab="home"] .to-accept').textContent).toBe('1');
  });

  test('the gear opens the settings, and closes them again', async () => {
    await open();
    await click(box('Ventilation'));
    await click(gear());
    expect($('.settings')).not.toBeNull();
    expect($$('nav .tab.on')).toEqual([]);
    expect(title()).toBe('RAMSES RF');
    await click(gear());
    expect($('.settings')).toBeNull();
    expect(words($('.parts .on'))).toContain('Ventilation');

    // Opened first, there is nothing before them.
    await open({ hash: '#settings' });
    await click(gear());
    expect(words($('.parts .on'))).toBe('Overview');
  });

  test('open settings are not redrawn: only the counts above them', async () => {
    await open();
    await click(gear());
    const slot = $('#settings-slot');
    panel._data.devices.push({ device_id: '04:000003', status: 'new' });
    panel._refresh();
    expect($('.parts [data-tab="home"] .to-accept').textContent).toBe('2');
    expect($('#settings-slot')).toBe(slot);
  });
});

describe('On a small screen', () => {
  beforeEach(() => {
    small = true;
  });

  test('the boxes are the way in, and an arrow the way back', async () => {
    await open();
    panel.narrow = true;
    expect($('nav')).toBeNull();
    expect(arrow()).toBeNull();
    expect($('#menu')).not.toBeNull();

    await click(box('Ventilation'));
    expect(title()).toBe('Ventilation');
    expect($('nav')).toBeNull();
    expect($('#menu')).toBeNull();
    expect(arrow().getAttribute('aria-label')).toBe('Back to the overview');

    await click(arrow());
    expect(title()).toBe('RAMSES RF');
    expect(boxes().length).toBe(3);
  });

  test('the heating has the tabs it has now', async () => {
    await open();
    await click(box('Heating'));
    expect(title()).toBe('Heating');
    expect(inner()).toEqual(['home', 'devices', 'health']);
    expect($('.parts')).toBeNull();
  });

  test('the arrow is a step back in the history, not one more', async () => {
    await open();
    const length = window.history.length;
    for (const name of ['Heating', 'Ventilation', 'Gateways']) {
      await click(box(name));
      await click(arrow());
      expect(boxes().length).toBe(3);
    }
    expect(window.history.length).toBe(length + 1);
    expect(window.location.hash).not.toBe('#gateways');
  });

  test('the arrow finds the overview when it was not opened from there', async () => {
    // From a link.
    await open({ hash: '#ventilation' });
    expect(title()).toBe('Ventilation');
    await click(arrow());
    expect(boxes().length).toBe(3);

    // From another tab of the same component.
    await click(box('Heating'));
    await click($('nav [data-tab="devices"]'));
    await click(arrow());
    expect(boxes().length).toBe(3);
  });

  test('the settings: the list first, and the overview from a section too', async () => {
    await open();
    await click(gear());
    await wait(500);
    expect(title()).toBe('Settings');
    expect($('#open-on')).not.toBeNull();
    // New data is not drawn over them.
    await later();
    expect($('.settings')).not.toBeNull();

    await click($('.nav-item'));
    expect($('.settings').classList.contains('in-section')).toBe(true);
    await click(arrow());
    expect(boxes().length).toBe(3);
  });

  test('turned on its side, or made wider, it changes with the screen', async () => {
    await open();
    expect($('nav')).toBeNull();
    small = false;
    for (const changed of screenChanged) changed();
    expect(parts().length).toBe(3);

    panel.disconnectedCallback();
    expect(screenChanged.size).toBe(0);
  });
});

describe('What is a small screen', () => {
  // What a browser answers for a device: its width, what it is mainly used
  // with, and everything it can be used with.
  const device = (width, main, ...all) => {
    const says = {
      'max-width': (value) => width <= parseInt(value, 10),
      pointer: (value) => main === value,
      'any-pointer': (value) => [main, ...all].includes(value),
    };
    window.matchMedia = (query) => ({
      matches: query.split(',').some((part) => {
        const [, name, value] = part.match(/\(([\w-]+): (\w+)\)/);
        return Boolean(says[name]?.(value));
      }),
      addEventListener: () => {},
      removeEventListener: () => {},
    });
  };

  const ALL = ['Overview', 'Heating', 'Ventilation'];

  test.each([
    ['a computer', [1366, 'fine'], ALL],
    ['a laptop with a touch screen', [1366, 'fine', 'coarse'], ALL],
    ['a tablet', [1180, 'coarse'], []],
    ['a tablet with a mouse', [1180, 'coarse', 'fine'], []],
    ['a phone', [412, 'coarse'], []],
    ['a phone on its side', [915, 'coarse'], []],
    ['a narrow window on a computer', [600, 'fine'], []],
  ])('%s', async (_name, about, tabs) => {
    device(...about);
    await open();
    expect(parts()).toEqual(tabs);
    // The gateways are in a bar next to the tabs, else in a box.
    expect($$('.box').length).toBe(tabs.length ? 2 : 3);
    expect($$('.gateway-bar').length).toBe(tabs.length ? 1 : 0);
  });
});

describe('The debugger', () => {
  // Stand-ins for the cards of the ramses_debugger feature.
  const CARDS = ['ramses-log-explorer', 'ramses-traffic-analyser', 'ramses-packet-log-explorer'];
  const card = () => $('#debug-slot').firstElementChild;
  const tab = (name) => $(`nav:not(.parts) [data-tab="${name}"]`);
  let made;
  let known;
  let create;

  beforeEach(() => {
    tree.debugger = { errors: 0, warnings: 0, messages: 18342 };
    made = [];
    known = new Set(CARDS);
    const get = customElements.get.getMockImplementation();
    customElements.get.mockImplementation((name) =>
      CARDS.includes(name) ? (known.has(name) ? class {} : undefined) : get(name)
    );
    const real = document.createElement.bind(document);
    create = jest.spyOn(document, 'createElement').mockImplementation((name) => {
      if (!CARDS.includes(name)) return real(name);
      const el = real('div');
      el.id = name;
      el.getDefaultConfig = () => ({ name });
      el.setConfig = jest.fn();
      made.push(el);
      return el;
    });
  });

  afterEach(() => {
    create.mockRestore();
    delete window.ramsesExtras;
  });

  test('is nowhere when it is off', async () => {
    tree.debugger = null;
    await open();
    expect(boxes()).toEqual(['Heating', 'Ventilation']);
    expect(parts()).toEqual(['Overview', 'Heating', 'Ventilation']);
    expect(made).toEqual([]);
  });

  test('has a box and a tab when it is on', async () => {
    await open();
    expect(boxes()).toEqual(['Heating', 'Ventilation', 'Debugger']);
    expect(parts().at(-1)).toBe('Debugger');
    expect(rows('Debugger')).toEqual([
      ['Errors', '0'],
      ['Warnings', '0'],
      ['Messages', '18,342'],
    ]);
    expect(box('Debugger').classList.contains('bad')).toBe(false);
    expect($('.parts [data-tab="log"] .missing-count')).toBeNull();
    // Nothing of it is loaded before it is opened.
    expect(made).toEqual([]);
    expect(asked().filter((type) => type.includes('debugger'))).toEqual([]);
  });

  test('is not in the heat and ventilation panel', async () => {
    await open({ element: 'ramses-rf-ui-panel', hash: '#traffic' });
    expect($('nav .on').dataset.tab).toBe('home');
    expect($('[data-tab="log"]')).toBeNull();
  });

  test.each([
    [2, 5, '2', '2 errors and 5 warnings in the log', false],
    [1, 0, '1', '1 error in the log', false],
    [0, 1, '1', '1 warning in the log', true],
  ])('%i errors and %i warnings', async (errors, warnings, count, text, orange) => {
    tree.debugger = { errors, warnings, messages: 7 };
    await open();
    const badge = $('.parts [data-tab="log"] .missing-count');
    expect(badge.textContent).toBe(count);
    expect(badge.getAttribute('aria-label')).toBe(text);
    expect(badge.classList.contains('warnings')).toBe(orange);
    expect(box('Debugger').classList.contains('bad')).toBe(errors > 0);
    expect(rows('Debugger')).toEqual([
      errors ? ['Errors', String(errors), 'bad'] : ['Errors', '0'],
      warnings ? ['Warnings', String(warnings), 'warn'] : ['Warnings', '0'],
      ['Messages', '7'],
    ]);

    // On its own pages it is on the log.
    await click(box('Debugger'));
    expect(tab('log').querySelector('.missing-count').textContent).toBe(count);
    expect(tab('traffic').querySelector('.missing-count')).toBeNull();
  });

  test('says only what is known', async () => {
    tree.debugger = { errors: null, warnings: null, messages: 3 };
    await open();
    expect(rows('Debugger')).toEqual([['Messages', '3']]);

    // Counting failed: it is on, so it is still there.
    tree.debugger = {};
    await open();
    expect(rows('Debugger')).toEqual([]);
    expect($('.parts [data-tab="log"] .missing-count')).toBeNull();
    await click(box('Debugger'));
    expect(card().id).toBe('ramses-log-explorer');
  });

  test('has a page for each card, and only the open one is there', async () => {
    await open();
    await click(box('Debugger'));
    expect(inner()).toEqual(['log', 'traffic', 'packet-log']);
    expect(innerNames()).toEqual(['Log', 'Traffic', 'Packet log']);
    expect(card().id).toBe('ramses-log-explorer');
    expect(card().setConfig).toHaveBeenCalledWith({ name: 'ramses-log-explorer' });
    expect(card().hass).toBe(hass);

    await click(tab('traffic'));
    expect(card().id).toBe('ramses-traffic-analyser');
    expect(root.querySelector('#ramses-log-explorer')).toBeNull();
    await click(tab('packet-log'));
    expect(card().id).toBe('ramses-packet-log-explorer');
    expect(made.length).toBe(3);

    // The same card again: it still has what the user picked.
    await click(tab('log'));
    expect(card()).toBe(made[0]);
    expect(made.length).toBe(3);
  });

  test('only the open card gets the new states', async () => {
    await open();
    await click(box('Debugger'));
    await click(tab('traffic'));
    const next = { ...hass };
    panel.hass = next;
    expect(panel.hass).toBe(next);
    expect(made[1].hass).toBe(next);
    expect(made[0].hass).toBe(hass);
    // Back on the first one: it catches up.
    await click(tab('log'));
    expect(made[0].hass).toBe(next);
  });

  test('a refresh changes the counts, and leaves the card where it is', async () => {
    await open();
    await click(box('Debugger'));
    const slot = $('#debug-slot');
    const shown = card();
    tree.debugger = { errors: 1, warnings: 0, messages: 18350 };
    scan.devices.push({ device_id: '04:000003', status: 'new' });
    await wait(31_000);
    expect($('#debug-slot')).toBe(slot);
    expect(card()).toBe(shown);
    // Both rows of tabs.
    expect($('.parts [data-tab="log"] .missing-count').textContent).toBe('1');
    expect($('.parts [data-tab="home"] .to-accept').textContent).toBe('2');
    expect(tab('log').querySelector('.missing-count').textContent).toBe('1');
    // And they still work.
    await click(tab('traffic'));
    expect(card().id).toBe('ramses-traffic-analyser');
    await click($('.parts [data-tab="ventilation"]'));
    expect($('#debug-slot')).toBeNull();
  });

  test('is left for the overview when it is turned off', async () => {
    await open();
    await click(box('Debugger'));
    tree.debugger = null;
    await wait(31_000);
    expect($('#debug-slot')).toBeNull();
    expect(boxes()).toEqual(['Heating', 'Ventilation']);
  });

  test('a link to a page of it waits until it is known to be on', async () => {
    down = { code: 'not_loaded' };
    await open({ hash: '#traffic' });
    expect(made).toEqual([]);
    down = null;
    await wait(31_000);
    expect(card().id).toBe('ramses-traffic-analyser');
    expect(tab('traffic').classList.contains('on')).toBe(true);
  });

  test('on a small screen it has an arrow back, and its pages', async () => {
    small = true;
    await open();
    await click(box('Debugger'));
    expect(title()).toBe('Debugger');
    expect($('.parts')).toBeNull();
    expect(inner()).toEqual(['log', 'traffic', 'packet-log']);
    await click(arrow());
    expect(boxes()).toContain('Debugger');
  });

  test('says so when a card cannot be loaded, and tries it again', async () => {
    known.clear();
    await open();
    await click(box('Debugger'));
    // A real import of a file that is not there: that takes real time.
    jest.useRealTimers();
    for (let i = 0; i < 100 && panel._debugLoads.log !== null; i += 1)
      await new Promise((r) => {
        setTimeout(r, 10);
      });
    expect(words($('#debug-slot'))).toBe('This page of the debugger could not be loaded.');
    expect(made).toEqual([]);
    // Free for the next try.
    expect(panel._debugLoads.log).toBeNull();

    jest.useFakeTimers();
    known = new Set(CARDS);
    await click(tab('traffic'));
    await click(tab('log'));
    expect(card().id).toBe('ramses-log-explorer');
  });

  test('a card that is loaded after its page was left is not made', async () => {
    known.delete('ramses-log-explorer');
    await open();
    let loaded;
    panel._debugLoads.log = new Promise((resolve) => {
      loaded = resolve;
    });
    await click(box('Debugger'));
    expect(words($('#debug-slot'))).toBe('Loading…');
    await click(tab('traffic'));
    known.add('ramses-log-explorer');
    loaded();
    await wait();
    expect(made.map(({ id }) => id)).toEqual(['ramses-traffic-analyser']);
    expect(card()).toBe(made[0]);
  });

  test('its cards believe that it is on when the browser has an old list', async () => {
    window.ramsesExtras = { features: { ramses_debugger: false, hvac_fan_card: false } };
    await open();
    expect(window.ramsesExtras.features.ramses_debugger).toBe(false);
    await click(box('Debugger'));
    expect(window.ramsesExtras.features).toEqual({ ramses_debugger: true, hvac_fan_card: false });
  });
});

describe('The gateways', () => {
  const NEW = '18:000009';
  const bar = () => $('.gateway-bar');
  /** Where they are: in the bar, or on their page on a small screen. */
  const place = () => bar() ?? $('main .system');
  /** The lines of the bar, without the one below a gateway. */
  const lines = () =>
    [...place().querySelectorAll('li:not(.decide-row)')].map((li) =>
      [...li.querySelectorAll('.dtype, .dname, .mono, .chip, .vals, .badge')]
        .map(words)
        .filter(Boolean)
    );
  const line = (id) =>
    [...place().querySelectorAll('li')].find((li) => li.textContent.includes(id));
  /** What is below the line of a gateway. */
  const below = (id) => {
    const next = line(id).nextElementSibling;
    return next?.matches('.decide-row') ? next : null;
  };
  const button = (el, name) => [...el.querySelectorAll('button')].find((b) => words(b) === name);
  const buttons = (el) => [...el.querySelectorAll('button')].map(words).filter(Boolean);
  const more = () => $('[data-bar]');
  const newGateway = (more = {}) => ({ device_id: NEW, status: 'new', ...more });
  const inSchema = (id, more = {}) => ({
    device_id: id,
    status: 'accepted',
    enabled: true,
    in_schema: true,
    schema_owner: 'home',
    ...more,
  });
  const PAGES = ['overview', 'home', 'ventilation', 'devices', 'health', 'log', 'settings'];
  let made;

  beforeEach(() => {
    tree.debugger = { errors: 0, warnings: 0, messages: 7 };
    Object.assign(scan, { owner: 'home', root_owner: 'home', owners: ['home'] });
    window.confirm = jest.fn(() => true);
    // The cards of the debugger are not loaded here.
    const real = document.createElement.bind(document);
    made = jest.spyOn(document, 'createElement').mockImplementation((name) => {
      const el = real(name);
      if (name === 'ramses-log-explorer') el.setConfig = jest.fn();
      return el;
    });
    const get = customElements.get.getMockImplementation();
    customElements.get.mockImplementation((name) =>
      name === 'ramses-log-explorer' ? HTMLElement : get(name)
    );
  });

  afterEach(() => {
    made.mockRestore();
    delete window.confirm;
    delete window.ResizeObserver;
  });

  test('are in one bar on every page of a big screen, and have no page there', async () => {
    await open();
    for (const page of PAGES) {
      panel._setTab(page);
      await wait(1100);
      expect($$('.gateway-bar').length).toBe(1);
      expect(lines().length).toBe(2);
      // Above all the tabs.
      expect(bar().previousElementSibling.localName).toBe('header');
      expect(bar().nextElementSibling.className).toBe('parts');
    }
    expect($$('[data-tab="gateways"]').length).toBe(0);
  });

  test('all there is to know of them', async () => {
    Object.assign(tree.gateways[0], {
      schema_name: 'Attic <i>1</i>',
      active: true,
      pool: { connected: true, port_name: '/dev/ttyACM0', pkts_received: 48213 },
    });
    await open();
    expect(lines()).toEqual([
      [
        'HGI',
        'Attic <i>1</i>',
        '18:000001',
        'USB',
        'active',
        'connected',
        '/dev/ttyACM0 · 48213 packets',
        'OK',
      ],
      ['HGI', '18:000002', 'USB', 'connected', 'OK'],
    ]);
  });

  test('how each of them does', async () => {
    tree.gateways = [
      gateway('18:000001', true, true),
      gateway('18:000002', false),
      gateway('18:000003', null),
    ];
    await open();
    expect(lines()).toEqual([
      ['HGI', '18:000001', 'USB', 'connected', 'problem'],
      ['HGI', '18:000002', 'USB', 'not connected', 'OK'],
      ['HGI', '18:000003', 'USB', 'OK'],
    ]);

    // RAMSES RF reloads: they stay.
    down = Object.assign(new Error('not loaded'), { code: 'not_loaded' });
    await later();
    expect(boxes().length).toBe(3);
    expect(lines()[1]).toEqual(['HGI', '18:000002', 'USB', 'connecting', 'OK']);
    down = null;
    await wait(3000);
    expect(lines()[1]).toEqual(['HGI', '18:000002', 'USB', 'not connected', 'OK']);

    // What was known is not shown as if it still is.
    down = new Error('Broken');
    await later();
    expect(words(bar())).toContain('The gateways are not known now.');
    expect(words(bar())).not.toContain('18:000001');
  });

  test('beat on every page, for one connection', async () => {
    await open();
    // The heartbeat has the mocked shadow root of the start.
    panel._lights._root = root;
    // The refresh icon turns with it too.
    const animate = jest.fn(() => ({ effect: { updateTiming: () => {} } }));
    window.Element.prototype.animate = animate;
    let packet;
    const unsubscribe = jest.fn();
    const connection = {
      subscribeMessage: jest.fn(async (fn) => {
        packet = fn;
        return unsubscribe;
      }),
    };
    panel.hass = { ...hass, connection };
    await later();
    for (const page of PAGES) {
      panel._setTab(page);
      await wait(2000);
      animate.mockClear();
      packet({ gateways: ['18:000001'] });
      const badge = line('18:000001').querySelector('.badge');
      expect(animate.mock.contexts.filter((el) => el === badge).length).toBe(1);
    }
    // Drawn again meanwhile, without the page: it goes on.
    panel._refresh();
    const badge = line('18:000001').querySelector('.badge');
    expect(animate.mock.contexts.at(-1) === badge).toBe(true);
    delete window.Element.prototype.animate;
    expect(connection.subscribeMessage).toHaveBeenCalledTimes(1);
    expect(unsubscribe).not.toHaveBeenCalled();
  });

  test.each(PAGES)('follow their state on every page: %s', async (page) => {
    await open({ hash: `#${page}` });
    await wait(1100);
    const main = $('main');
    const id = 'binary_sensor.18_000002_status';
    panel.hass = { ...hass, states: { ...states, [id]: { ...states[id], state: 'on' } } };
    await wait(1100);
    expect(words(line('18:000002').querySelector('.badge'))).toBe('problem');
    // The pages with a form or a card are left alone.
    const redrawn = ['overview', 'home', 'ventilation'].includes(page);
    expect($('main') === main).toBe(!redrawn);
  });

  test('are loaded in the settings too, but not while nobody looks', async () => {
    await open();
    await click(gear());
    await wait(1100);
    const slot = $('#settings-slot');
    tree.gateways[1].pool.connected = false;
    await wait(31_000);
    expect(lines()[1]).toContain('not connected');
    expect($('#settings-slot') === slot).toBe(true);

    const hidden = jest.spyOn(document, 'hidden', 'get').mockReturnValue(true);
    const before = asked().length;
    await wait(61_000);
    expect(asked().length).toBe(before);
    hidden.mockRestore();
  });

  test('what acts on all of them is behind Actions', async () => {
    await open();
    panel.hass = {
      ...hass,
      services: { ramses_cc: { force_update: {}, sync_topology: {} } },
    };
    expect(buttons(bar())).toEqual(['✎', '✎', 'Actions']);
    expect(more().getAttribute('aria-expanded')).toBe('false');
    await click(more());
    expect(more().getAttribute('aria-expanded')).toBe('true');
    // Only those ramses_cc has.
    expect(buttons(bar())).toEqual(['✎', '✎', 'Force update', 'Sync topology', 'Actions']);

    await click(button(bar(), 'Sync topology'));
    expect(hass.callService).toHaveBeenCalledWith('ramses_cc', 'sync_topology', {});
    expect(words(bar())).toContain('Synced.');
    await click(more());
    await click(more());
    expect(words(bar())).not.toContain('Synced.');
  });

  test.each(PAGES)('can be named from every page: %s', async (page) => {
    await open({ hash: `#${page}` });
    await wait(1100);
    await click(line('18:000002').querySelector('[data-rename-device]'));
    expect($$('.dialog').length).toBe(1);
    const name = $('#renamezone-name');
    name.value = 'Barn';
    name.dispatchEvent(new window.Event('input'));
    // New data does not close it.
    await wait(31_000);
    expect($$('.dialog').length).toBe(1);
    await click($('[data-renamezone-save]'));
    await wait(1100);
    expect(hass.callWS).toHaveBeenCalledWith({
      type: `${WS}/devices/name`,
      device_id: '18:000002',
      name: 'Barn',
    });
    expect($$('.dialog').length).toBe(0);
    expect(panel._tab).toBe(page);
  });

  test('a new one is accepted there, with its owner, and nowhere else', async () => {
    scan.devices.push(newGateway());
    await open();
    // Without opening the bar.
    expect(lines()[2]).toEqual(['HGI', NEW, 'new']);
    expect(buttons(below(NEW))).toEqual(['Accept', 'Discard']);
    expect(below('18:000001') === null).toBe(true);
    // The one that counts is the valve.
    expect($('.parts [data-tab="home"] .to-accept').textContent).toBe('1');
    expect(rows('Heating')).toContainEqual(['New devices', '1', 'new']);
    panel._setTab('devices');
    await wait();
    expect($('[data-tab="devices"] span').textContent).toBe('2');
    expect(words($('.filters'))).toContain('all 2');
    expect(words($('.table-wrap'))).toContain('04:000001');
    expect(words($('.table-wrap'))).not.toContain(NEW);

    const owner = below(NEW).querySelector('.owner-in');
    owner.value = 'home';
    owner.dispatchEvent(new window.Event('input'));
    await click(button(below(NEW), 'Accept'));
    expect(hass.callService).toHaveBeenCalledWith('ramses_cc', 'accept_discovered_device', {
      device_id: NEW,
    });
    expect(hass.callWS).toHaveBeenCalledWith({
      type: `${WS}/devices/owner`,
      device_id: NEW,
      owner: 'home',
      set_root: false,
    });

    await click(button(below(NEW), 'Discard'));
    expect(hass.callService).toHaveBeenLastCalledWith('ramses_cc', 'discard_discovered_device', {
      device_id: NEW,
    });
  });

  test.each([
    ['in the bar', false, 'in the bar at the top'],
    ['on their page of a small screen', true, 'on the Gateways page'],
  ])('come first in the accept order, %s', async (_name, isSmall, where) => {
    small = isSmall;
    const [CONTROLLER, VALVE] = ['01:000009', '04:000009'];
    scan.devices = [
      newGateway({ likely_type: 'HGI' }),
      { device_id: CONTROLLER, status: 'new', likely_type: 'CTL' },
      { device_id: VALVE, status: 'new', likely_type: 'TRV' },
    ];
    scan.accepted = { hgi: false, controller: false };
    await open();
    // What RAMSES RF does with it.
    hass.callService.mockImplementation(async (_domain, service, { device_id }) => {
      expect(service).toBe('accept_discovered_device');
      const d = scan.devices.find((one) => one.device_id === device_id);
      Object.assign(d, { status: 'accepted', in_schema: true, enabled: true });
      scan.accepted[device_id === NEW ? 'hgi' : 'controller'] = true;
    });
    const row = (id) => $$('.table-wrap tr').find((tr) => tr.textContent.includes(id));
    // Whether each can be accepted, and what it says when not.
    const waits = (id) => {
      const accept = button(row(id), 'Accept');
      return accept ? [accept.disabled, accept.title] : 'accepted';
    };
    const accept = async (id) => {
      await click(button(id === NEW ? below(NEW) : row(id), 'Accept'));
      await wait(1100);
    };
    const manage = async () => {
      panel._setTab('devices');
      await wait(1100);
    };

    await manage();
    const gatewayFirst = `Accept the gateway (HGI) first, ${where}.`;
    expect(waits(CONTROLLER)).toEqual([true, gatewayFirst]);
    expect(words(row(CONTROLLER))).toContain(gatewayFirst);
    expect(waits(VALVE)).toEqual([true, 'Accept a controller first.']);
    // Nothing happens when it is pressed all the same.
    await click(button(row(CONTROLLER), 'Accept'));
    expect(hass.callService).not.toHaveBeenCalled();

    if (small) panel._setTab('gateways');
    await wait(1100);
    expect(button(below(NEW), 'Accept').disabled).toBe(false);
    await accept(NEW);
    await manage();
    expect(waits(CONTROLLER)).toEqual([false, '']);
    expect(waits(VALVE)).toEqual([true, 'Accept a controller first.']);

    await accept(CONTROLLER);
    expect(waits(CONTROLLER)).toBe('accepted');
    expect(waits(VALVE)).toEqual([false, '']);
    await accept(VALVE);
    expect(hass.callService.mock.calls.map(([, , { device_id }]) => device_id)).toEqual([
      NEW,
      CONTROLLER,
      VALVE,
    ]);
  });

  test('one that is being accepted cannot be pressed again', async () => {
    scan.devices.push(newGateway());
    await open();
    let done;
    hass.callService.mockReturnValue(new Promise((resolve) => (done = resolve)));
    await click(button(below(NEW), 'Accept'));
    expect(buttons(below(NEW))).toEqual([]);
    expect(words(below(NEW))).toContain('…');
    done();
    await wait(1100);
    expect(buttons(below(NEW))).toEqual(['Accept', 'Discard']);
  });

  test('a new one that RAMSES RF uses already is there once', async () => {
    tree.gateways = [gateway(NEW, true)];
    scan.devices.push(newGateway());
    await open();
    expect(lines()).toEqual([['HGI', NEW, 'new', 'USB', 'connected', 'OK']]);
    expect(buttons(below(NEW))).toEqual(['Accept', 'Discard']);
    // Its name goes in the schema: it is not there yet.
    expect(line(NEW).querySelectorAll('[data-rename-device]').length).toBe(0);
  });

  test('those in the schema: the owner, off and on, and out of the schema', async () => {
    scan.devices.push(
      inSchema('18:000001'),
      inSchema('18:000002', { enabled: false }),
      inSchema('18:000008', { in_schema: false, status: 'discarded', schema_owner: null })
    );
    await open();
    expect(lines().length).toBe(2);
    expect(below('18:000001') === null).toBe(true);
    await click(more());
    expect(buttons(below('18:000001'))).toEqual(['Disable', 'Remove']);
    expect(buttons(below('18:000002'))).toEqual(['Enable', 'Remove']);
    expect(below('18:000001').querySelector('.owner-in').value).toBe('home');
    // Also what was discarded.
    expect(lines()[2]).toEqual(['HGI', '18:000008', 'discarded']);
    // It has no owner to change. No empty line when there is nothing to press.
    expect(bar().querySelectorAll('.owner-in').length).toBe(2);
    const rest = below('18:000008');
    expect(rest === null || buttons(rest).length > 0).toBe(true);

    await click(button(below('18:000002'), 'Enable'));
    expect(hass.callService).toHaveBeenCalledWith('ramses_cc', 'enable_discovered_device', {
      device_id: '18:000002',
    });
    // A click there does not open the page of the gateway in Home Assistant.
    expect(below('18:000001').dataset.device).toBeUndefined();
    expect(below('18:000001').dataset.moreInfo).toBeUndefined();
  });

  test('an owner that is typed stays while new data comes', async () => {
    scan.devices.push(inSchema('18:000001'));
    await open({ hash: '#settings' });
    await wait(1100);
    await click(more());
    const owner = below('18:000001').querySelector('.owner-in');
    owner.value = 'us';
    // The mocked shadow root has no focus of its own.
    root.activeElement = owner;
    tree.gateways[1].pool.connected = false;
    await wait(31_000);
    expect(below('18:000001').querySelector('.owner-in') === owner).toBe(true);
    root.activeElement = null;
    await wait(1100);
    expect(lines()[1]).toContain('not connected');
  });

  test.each([
    ['of the tabs', () => panel._refresh()],
    ['of only them', () => panel._refreshBar()],
  ])('a click is not lost to a redraw %s', async (_name, redraw) => {
    await open({ hash: '#settings' });
    await wait(1100);
    // Drawn without the page once: it is still known when it is pressed.
    redraw();
    const pressed = more();
    pressed.dispatchEvent(new window.Event('pointerdown', { bubbles: true }));
    panel._refresh();
    expect(more() === pressed).toBe(true);
    await click(pressed);
    expect(more().getAttribute('aria-expanded')).toBe('true');
  });

  test.each([
    ['the settings', 'settings', 1],
    ['the debugger', 'log', 1],
    ['another page, on the page itself', 'home', 0],
  ])('what went wrong is told: %s', async (_name, page, inBar) => {
    scan.devices.push(newGateway());
    await open({ hash: `#${page}` });
    await wait(1100);
    hass.callService.mockRejectedValue(new Error('No <b>radio</b>'));
    await click(button(below(NEW), 'Accept'));
    await wait(1100);
    expect(bar().querySelectorAll('.error').length).toBe(inBar);
    expect($$('.error').length).toBe(1);
    expect(words($('.error'))).toBe(`Accept ${NEW}: No <b>radio</b>`);
  });

  test('who may not change them has nothing to press', async () => {
    scan.devices.push(newGateway(), inSchema('18:000001'));
    await open();
    panel.hass = {
      ...hass,
      user: { is_admin: false },
      services: { ramses_cc: { force_update: {} } },
    };
    await later();
    await click(more());
    expect(buttons(bar())).toEqual(['Actions']);
    expect(bar().querySelectorAll('input').length).toBe(0);
  });

  test('what else stays in view goes below them', async () => {
    let resized;
    const watched = [];
    window.ResizeObserver = class {
      constructor(fn) {
        resized = fn;
      }
      observe(el) {
        watched.push(el);
      }
      disconnect() {
        watched.length = 0;
      }
    };
    await open();
    expect(watched.length).toBe(1);
    expect(watched[0] === bar()).toBe(true);
    // Another one is drawn: that one counts.
    await click(more());
    expect(watched.length).toBe(1);
    expect(watched[0] === bar()).toBe(true);
    resized([{ target: { offsetHeight: 78 } }]);
    expect(panel.style.getPropertyValue('--gateway-bar')).toBe('78px');
    // No bar any more: nothing to leave room for.
    small = true;
    for (const changed of screenChanged) changed();
    expect(watched.length).toBe(0);
    expect(panel.style.getPropertyValue('--gateway-bar')).toBe('');
  });

  describe('on a small screen', () => {
    beforeEach(() => {
      small = true;
    });

    test('have a box, and a page with all that can be done with them', async () => {
      Object.assign(tree.gateways[0], { active: true });
      scan.devices.push(inSchema('18:000001'), newGateway());
      await open();
      panel.hass = { ...hass, services: { ramses_cc: { force_update: {} } } };
      expect($$('.gateway-bar').length).toBe(0);
      expect(boxes()).toEqual(['Heating', 'Ventilation', 'Gateways', 'Debugger']);
      expect(rows('Gateways')).toEqual([
        ['Gateways', '2'],
        ['Status', 'all connected', 'good'],
        ['New gateways', '1', 'new'],
      ]);
      // The list of the devices does not have it.
      expect(rows('Heating')).toContainEqual(['New devices', '1', 'new']);

      await click(box('Gateways'));
      expect(title()).toBe('Gateways');
      expect($$('.gateway-bar').length).toBe(0);
      expect(lines()).toEqual([
        ['HGI', '18:000001', 'USB', 'active', 'connected', 'OK'],
        ['HGI', '18:000002', 'USB', 'connected', 'OK'],
        ['HGI', NEW, 'new'],
      ]);
      expect(buttons(below('18:000001'))).toEqual(['Disable', 'Remove']);
      expect($$('main [data-packets]').length).toBe(2);
      await click(button($('main'), 'Force update'));
      expect(words($('main'))).toContain('Updated.');

      await click(button(below(NEW), 'Accept'));
      expect(hass.callService).toHaveBeenLastCalledWith('ramses_cc', 'accept_discovered_device', {
        device_id: NEW,
      });
      await click(line('18:000001').querySelector('[data-rename-device]'));
      expect($$('.dialog').length).toBe(1);
      await click($('button[data-renamezone-cancel]'));
      await click(arrow());
      expect(boxes().length).toBe(4);
    });

    test('say what went wrong', async () => {
      down = new Error('Broken <b>tree</b>');
      await open({ hash: '#gateways' });
      expect(words($('.error'))).toBe('Broken <b>tree</b>');
    });

    test('are not loaded in the settings: they are not in view there', async () => {
      await open();
      await click(gear());
      await wait(1100);
      const before = asked().length;
      await wait(61_000);
      expect(asked().length).toBe(before);
    });

    test('the bar comes and goes with the width', async () => {
      await open({ hash: '#gateways' });
      small = false;
      for (const changed of screenChanged) changed();
      // They have no page there.
      expect(bar() === null).toBe(false);
      expect(boxes().length).toBe(3);
      bar().scrollTop = 40;
      small = true;
      for (const changed of screenChanged) changed();
      expect($$('.gateway-bar').length).toBe(0);
      // Nothing of it is left to draw.
      panel._refreshBar();
      expect($$('.gateway-bar').length).toBe(0);
    });
  });

  test('without the general UI they have their tab, where one can be named', async () => {
    scan.devices.push(newGateway(), {
      device_id: '01:000009',
      status: 'new',
      likely_type: 'CTL',
    });
    scan.accepted = { hgi: false, controller: false };
    await open({ element: 'ramses-rf-ui-panel', hash: '#gateways' });
    expect($$('.gateway-bar').length).toBe(0);
    expect($('nav .on').dataset.tab).toBe('gateways');
    await click($('[data-rename-device="18:000002"]'));
    expect($$('.dialog').length).toBe(1);
    await click($('button[data-renamezone-cancel]'));
    expect($$('.dialog').length).toBe(0);
    // And a new one is accepted on Device management, where the others wait.
    await click($('[data-tab="devices"]'));
    expect(words($('.table-wrap'))).toContain(NEW);
    expect(words($('.table-wrap'))).toContain('Accept the gateway (HGI) first.');
  });
});

describe('The page it opens on', () => {
  const choices = () => [...$('#open-on').options].map((o) => o.text);
  const chosen = () => $('#open-on').selectedOptions[0].text;
  const pick = async (name) => {
    await click(gear());
    $('#open-on').value = [...$('#open-on').options].find((o) => o.text === name).value;
    $('#open-on').dispatchEvent(new window.Event('change'));
  };
  const LAST = 'The page I used last';

  test('the overview, whatever was used last', async () => {
    await open();
    expect(boxes().length).toBe(2);
    await click(box('Ventilation'));
    await open();
    expect(boxes().length).toBe(2);
  });

  test('one of the parts that are there', async () => {
    tree.debugger = { errors: 0, warnings: 0, messages: 1 };
    await open();
    await click(gear());
    expect(choices()).toEqual(['Overview', 'Heating', 'Ventilation', 'Debugger', LAST]);
    expect(chosen()).toBe('Overview');
    await click(gear());

    for (const [name, tab] of [
      ['Heating', 'home'],
      ['Ventilation', 'ventilation'],
      ['Debugger', 'log'],
    ]) {
      await pick(name);
      // Whatever was used last.
      await click($(`.parts [data-tab="${name === 'Heating' ? 'ventilation' : 'home'}"]`));
      await open();
      expect(words($('.parts .on'))).toContain(name);
      expect(window.history.state.ramsesRfUiTab).toBe(tab);
      // The gear of the debugger is only for the debugger.
      await click($('.parts [data-tab="overview"]'));
      await click(gear());
      expect(chosen()).toBe(name);
      await click(gear());
    }

    await pick('Overview');
    await open();
    expect(boxes().length).toBe(3);
  });

  test('the overview while that part is not there', async () => {
    tree.debugger = { errors: 0, warnings: 0, messages: 1 };
    await open();
    await pick('Debugger');

    delete tree.debugger;
    await open();
    expect(boxes()).toEqual(['Heating', 'Ventilation']);
    await click(gear());
    expect(choices()).not.toContain('Debugger');
    expect(chosen()).toBe('Overview');

    // Turned on in the settings that are open: it can be picked there.
    const select = $('#open-on');
    const [first] = select.options;
    panel._refresh();
    // The same: an open list stays open.
    expect(select.options[0] === first).toBe(true);
    tree.debugger = { errors: 0, warnings: 0, messages: 1 };
    panel._settingsSaved();
    await wait(1100);
    expect($('#open-on') === select).toBe(true);
    expect(choices()).toContain('Debugger');
    // It was the choice, and is not forgotten.
    expect(chosen()).toBe('Debugger');
    await open();
    expect(words($('.parts .on'))).toContain('Debugger');
  });

  test('on a small screen too, with the arrow to the overview', async () => {
    small = true;
    await open();
    await pick('Heating');
    await open();
    expect(title()).toBe('Heating');
    await click(arrow());
    expect(boxes().length).toBe(3);
  });

  test('the page used last, once the user asks for that', async () => {
    await open();
    await pick(LAST);
    await click($('.parts [data-tab="home"]'));
    await click($('nav:not(.parts) [data-tab="health"]'));
    await open();
    expect($('nav:not(.parts) .on').dataset.tab).toBe('health');
    await click(gear());
    expect(chosen()).toBe(LAST);

    // Not the settings: the page before them.
    await open();
    expect($('nav:not(.parts) .on').dataset.tab).toBe('health');

    await pick('Overview');
    await click($('.parts [data-tab="ventilation"]'));
    await open();
    expect(boxes().length).toBe(2);
  });

  test('the overview is a page too', async () => {
    await open();
    await click(box('Ventilation'));
    // The next visit starts, and stays, on the overview.
    await open();
    await pick(LAST);
    await open();
    expect(boxes().length).toBe(2);
  });

  test('Back and Forward count as well', async () => {
    await open();
    await pick(LAST);
    await click($('.parts [data-tab="ventilation"]'));
    await click($('.parts [data-tab="home"]'));
    window.history.back();
    await wait(50);
    expect(words($('.parts .on'))).toContain('Ventilation');
    await open();
    expect(words($('.parts .on'))).toContain('Ventilation');
  });

  test('a link to a page goes before all that', async () => {
    await open();
    await pick(LAST);
    await open({ hash: '#devices' });
    expect($('nav:not(.parts) .on').dataset.tab).toBe('devices');
  });

  test('the gateways, which only have a page on a small screen', async () => {
    small = true;
    await open();
    await pick('Gateways');
    await open();
    expect(title()).toBe('Gateways');

    // The same browser, in a wide window.
    small = false;
    await open();
    expect(boxes().length).toBe(2);
    await click(gear());
    expect(chosen()).toBe('Overview');
    await open({ hash: '#gateways' });
    expect(boxes().length).toBe(2);
  });

  test('the overview when the page used last is gone', async () => {
    await open();
    await pick(LAST);
    await click($('.parts [data-tab="ventilation"]'));
    tree.ventilation = [];
    await open();
    expect(boxes()).toEqual(['Heating']);
  });

  test('works in a browser that keeps nothing', async () => {
    await open();
    const full = jest.spyOn(window.Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('full');
    });
    try {
      await click(box('Ventilation'));
      expect(words($('.parts .on'))).toContain('Ventilation');
      await pick(LAST);
      expect(chosen()).toBe(LAST);
    } finally {
      full.mockRestore();
    }
  });

  test('the same page is left as it is when Home Assistant puts it back', async () => {
    await open();
    await click(box('Ventilation'));
    panel.disconnectedCallback();
    window.history.replaceState(null, '', '/ramses-rf');
    panel.connectedCallback();
    await wait();
    expect(words($('.parts .on'))).toContain('Ventilation');
  });
});

describe('The heat and ventilation panel', () => {
  test('has no overview, and its own title', async () => {
    await open({ element: 'ramses-rf-ui-panel', hash: '#overview' });
    expect(title()).toBe('RAMSES RF');
    expect($$('nav .tab').map((el) => el.dataset.tab)).toEqual([
      'home',
      'ventilation',
      'gateways',
      'devices',
      'health',
    ]);
    expect($('nav .on').dataset.tab).toBe('home');
    expect(words($('nav .on'))).toBe('Home');
    expect($('.box')).toBeNull();
    await click(gear());
    expect($('#open-on')).toBeNull();
  });

  test('a link to the ventilation works at the first visit too', async () => {
    await open({ element: 'ramses-rf-ui-panel', hash: '#ventilation' });
    expect($('nav .on').dataset.tab).toBe('ventilation');
    expect($('.fan-system')).not.toBeNull();
  });
});
