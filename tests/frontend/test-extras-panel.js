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
    expect(boxes()).toEqual(['Heating', 'Ventilation', 'Gateways']);

    tree.ventilation = [];
    await open();
    expect(boxes()).toEqual(['Heating', 'Gateways']);
    expect(parts()).toEqual(['Overview', 'Heating', 'Gateways']);

    // A house with only ventilation.
    tree.systems = [];
    tree.ventilation = [mainFan()];
    await open();
    expect(boxes()).toEqual(['Ventilation', 'Gateways']);
  });

  test('says so when nothing is found yet', async () => {
    Object.assign(tree, { systems: [], ventilation: [], gateways: [] });
    scan.devices = [];
    await open();
    expect(rows('Heating')).toEqual([['No heating system found yet']]);
    expect(rows('Gateways')).toEqual([['No gateway found yet']]);
  });

  test('a box opens its component', async () => {
    for (const [name, tab] of [
      ['Heating', 'home'],
      ['Ventilation', 'ventilation'],
      ['Gateways', 'gateways'],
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
    expect($$('.boxes > .box').length).toBe(3);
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
    small = false;
    await open();
    expect(Boolean($('.parts [data-tab="gateways"] .missing-count'))).toBe(look === 'bad');
  });

  test('gateways: each of them on a big screen', async () => {
    tree.gateways = [
      { ...gateway('18:000001', true), schema_name: 'Attic <i>1</i>' },
      gateway('18:000002', null),
    ];
    await open();
    expect(rows('Gateways')).toEqual([
      ['Attic <i>1</i>', 'connected', 'good'],
      ['18:000002', '--'],
    ]);
    expect(box('Gateways').classList.contains('bad')).toBe(false);

    tree.gateways = [
      gateway('18:000001', true, true),
      gateway('18:000002', false, true),
      gateway('18:000003', true),
    ];
    await open();
    expect(rows('Gateways')).toEqual([
      ['18:000001', 'problem', 'bad'],
      ['18:000002', 'not connected', 'bad'],
      ['18:000003', 'connected', 'good'],
    ]);
    expect(box('Gateways').classList.contains('bad')).toBe(true);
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

  test.each([
    [
      'a big screen',
      false,
      ['18:000002', 'connecting', 'warn'],
      ['18:000002', 'connected', 'good'],
    ],
    ['a small one', true, ['Status', 'connecting', 'warn'], ['Status', 'all connected', 'good']],
  ])('stays, and says that it connects, while RAMSES RF reloads: %s', async (_n, is, busy, ok) => {
    small = is;
    await open();
    down = Object.assign(new Error('not loaded'), { code: 'not_loaded' });
    await later();
    expect(boxes()).toEqual(['Heating', 'Ventilation', 'Gateways']);
    expect(rows('Gateways')[1]).toEqual(busy);
    expect($('.reload-note')).not.toBeNull();

    down = null;
    await wait(3000);
    expect(rows('Gateways')[1]).toEqual(ok);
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
    expect(parts()).toEqual(['Overview', 'Heating', 'Ventilation', 'Gateways']);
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
    await click(box('Gateways'));
    await click(gear());
    expect($('.settings')).not.toBeNull();
    expect($$('nav .tab.on')).toEqual([]);
    expect(title()).toBe('RAMSES RF');
    await click(gear());
    expect($('.settings')).toBeNull();
    expect(words($('.parts .on'))).toContain('Gateways');

    // Opened first, there is nothing before them.
    await open({ hash: '#settings' });
    await click(gear());
    expect(words($('.parts .on'))).toBe('Overview');
  });

  test('open settings are not redrawn: only the counts above them', async () => {
    await open();
    await click(gear());
    const slot = $('#settings-slot');
    panel._tree.gateways[0].pool.connected = false;
    panel._refresh();
    expect($('.parts [data-tab="gateways"] .missing-count').textContent).toBe('1');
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
    expect(parts().length).toBe(4);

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

  const ALL = ['Overview', 'Heating', 'Ventilation', 'Gateways'];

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
    expect($$('.box').length).toBe(3);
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
    expect(boxes()).toEqual(['Heating', 'Ventilation', 'Gateways']);
    expect(parts()).toEqual(['Overview', 'Heating', 'Ventilation', 'Gateways']);
    expect(made).toEqual([]);
  });

  test('has a box and a tab when it is on', async () => {
    await open();
    expect(boxes()).toEqual(['Heating', 'Ventilation', 'Gateways', 'Debugger']);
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
    tree.gateways[0].pool.connected = false;
    await wait(31_000);
    expect($('#debug-slot')).toBe(slot);
    expect(card()).toBe(shown);
    // Both rows of tabs.
    expect($('.parts [data-tab="log"] .missing-count').textContent).toBe('1');
    expect($('.parts [data-tab="gateways"] .missing-count').textContent).toBe('1');
    expect(tab('log').querySelector('.missing-count').textContent).toBe('1');
    // And they still work.
    await click(tab('traffic'));
    expect(card().id).toBe('ramses-traffic-analyser');
    await click($('.parts [data-tab="gateways"]'));
    expect($('#debug-slot')).toBeNull();
  });

  test('is left for the overview when it is turned off', async () => {
    await open();
    await click(box('Debugger'));
    tree.debugger = null;
    await wait(31_000);
    expect($('#debug-slot')).toBeNull();
    expect(boxes()).toEqual(['Heating', 'Ventilation', 'Gateways']);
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
    expect(boxes().length).toBe(3);
    await click(box('Gateways'));
    await open();
    expect(boxes().length).toBe(3);
  });

  test('one of the parts that are there', async () => {
    tree.debugger = { errors: 0, warnings: 0, messages: 1 };
    await open();
    await click(gear());
    expect(choices()).toEqual(['Overview', 'Heating', 'Ventilation', 'Gateways', 'Debugger', LAST]);
    expect(chosen()).toBe('Overview');
    await click(gear());

    for (const [name, tab] of [
      ['Heating', 'home'],
      ['Ventilation', 'ventilation'],
      ['Gateways', 'gateways'],
      ['Debugger', 'log'],
    ]) {
      await pick(name);
      // Whatever was used last.
      await click($(`.parts [data-tab="${name === 'Gateways' ? 'home' : 'gateways'}"]`));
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
    expect(boxes().length).toBe(4);
  });

  test('the overview while that part is not there', async () => {
    tree.debugger = { errors: 0, warnings: 0, messages: 1 };
    await open();
    await pick('Debugger');

    delete tree.debugger;
    await open();
    expect(boxes()).toEqual(['Heating', 'Ventilation', 'Gateways']);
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
    await click($('.parts [data-tab="gateways"]'));
    await open();
    expect(boxes().length).toBe(3);
  });

  test('the overview is a page too', async () => {
    await open();
    await click(box('Gateways'));
    // The next visit starts, and stays, on the overview.
    await open();
    await pick(LAST);
    await open();
    expect(boxes().length).toBe(3);
  });

  test('Back and Forward count as well', async () => {
    await open();
    await pick(LAST);
    await click($('.parts [data-tab="gateways"]'));
    await click($('.parts [data-tab="ventilation"]'));
    window.history.back();
    await wait(50);
    expect(words($('.parts .on'))).toContain('Gateways');
    await open();
    expect(words($('.parts .on'))).toContain('Gateways');
  });

  test('a link to a page goes before all that', async () => {
    await open();
    await pick(LAST);
    await open({ hash: '#devices' });
    expect($('nav:not(.parts) .on').dataset.tab).toBe('devices');
  });

  test('the overview when the page used last is gone', async () => {
    await open();
    await pick(LAST);
    await click($('.parts [data-tab="ventilation"]'));
    tree.ventilation = [];
    await open();
    expect(boxes()).toEqual(['Heating', 'Gateways']);
  });

  test('works in a browser that keeps nothing', async () => {
    await open();
    const full = jest.spyOn(window.Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('full');
    });
    try {
      await click(box('Gateways'));
      expect(words($('.parts .on'))).toContain('Gateways');
      await pick(LAST);
      expect(chosen()).toBe(LAST);
    } finally {
      full.mockRestore();
    }
  });

  test('the same page is left as it is when Home Assistant puts it back', async () => {
    await open();
    await click(box('Gateways'));
    panel.disconnectedCallback();
    window.history.replaceState(null, '', '/ramses-rf');
    panel.connectedCallback();
    await wait();
    expect(words($('.parts .on'))).toContain('Gateways');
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
