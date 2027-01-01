/**
 * Tests for the panel of all components: the overview with a box for each
 * component, the tabs of a big screen and the cards of a small one, and
 * the page it opens on.
 */

import { readFileSync } from 'fs';
import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';
import * as debuggerPanelModule from '../../custom_components/ramses_extras/features/ramses_debugger/www/ramses_debugger/panel-contribution.js';
import * as simulatorPanelModule from '../../custom_components/ramses_extras/features/device_simulator/www/device_simulator/panel-contribution.js';
import * as heatingExampleModule from '../../custom_components/ramses_extras/features/heating_control/www/heating_control/panel-example.js';
import * as hvacExampleModule from '../../custom_components/ramses_extras/features/hvac_fan_card/www/hvac_fan_card/panel-example.js';
import * as humidityExampleModule from '../../custom_components/ramses_extras/features/humidity_control/www/humidity_control/panel-example.js';
import * as co2ExampleModule from '../../custom_components/ramses_extras/features/co2_control/www/co2_control/panel-example.js';
import * as tempExampleModule from '../../custom_components/ramses_extras/features/temp_control/www/temp_control/panel-example.js';
import * as sensorExampleModule from '../../custom_components/ramses_extras/features/sensor_control/www/sensor_control/panel-example.js';
import * as deviceStatusExampleModule from '../../custom_components/ramses_extras/features/device_status_card/www/device_status_card/panel-example.js';
import * as floorplanExampleModule from '../../custom_components/ramses_extras/features/floorplan_helper/www/floorplan_helper/panel-example.js';
import * as debuggerExampleModule from '../../custom_components/ramses_extras/features/ramses_debugger/www/ramses_debugger/panel-example.js';
import * as simulatorExampleModule from '../../custom_components/ramses_extras/features/device_simulator/www/device_simulator/panel-example.js';
import * as helloExampleModule from '../../custom_components/ramses_extras/features/hello_world/www/hello_world/panel-example.js';

const WS = 'ramses_extras/ramses_rf_ui';
const DESCRIBED = readFileSync(
  new URL('../features/ramses_rf_ui/settings_page.json', import.meta.url),
  'utf8'
);
const DEBUGGER_PANEL = { feature_id: 'ramses_debugger', module: 'panel-contribution.js' };
const SIMULATOR_PANEL = { feature_id: 'device_simulator', module: 'panel-contribution.js' };
const CONTROL = {
  humidity_control: {
    label: 'Dehumidify',
    boost_label: 'Humidity boost',
    switch_template: 'switch.dehumidify_{slug}',
    active_template: 'binary_sensor.dehumidifying_active_{slug}',
    trigger_templates: ['binary_sensor.dehumidifying_active_{slug}'],
    knob_templates: [
      'number.relative_humidity_minimum_{slug}',
      'number.relative_humidity_maximum_{slug}',
    ],
    knob_kind: 'pct-range',
  },
  co2_control: {
    label: 'CO2 control',
    boost_label: 'CO2 boost',
    switch_template: 'switch.co2_control_{slug}',
    active_template: 'binary_sensor.co2_active_{slug}',
    trigger_templates: ['sensor.co2_zone_status_{slug}'],
    knob_templates: ['number.co2_threshold_{slug}'],
    knob_kind: 'ppm',
  },
  temp_control: {
    label: 'Temp control',
    boost_label: 'Temperature boost',
    switch_template: 'switch.temp_control_{slug}',
    active_template: 'binary_sensor.temp_control_active_{slug}',
    trigger_templates: ['sensor.temp_control_status_{slug}'],
    knob_templates: ['select.temp_control_desired_speed_{slug}'],
    knob_kind: 'select',
  },
};
const panelExample = (feature_id, order, extra = {}) => ({
  feature_id,
  module: 'panel-example.js',
  order,
  ...(CONTROL[feature_id] ? { ventilation_control: CONTROL[feature_id] } : {}),
  ...extra,
});
const PANEL_EXAMPLES = [
  panelExample('heating_control', 10),
  panelExample('hvac_fan_card', 20, { requires_fan: true }),
  panelExample('humidity_control', 30, { requires_fan: true }),
  panelExample('co2_control', 40, { requires_fan: true }),
  panelExample('temp_control', 50, { requires_fan: true }),
  panelExample('sensor_control', 60, { requires_fan: true }),
  panelExample('device_status_card', 70, { card_only: true }),
  panelExample('floorplan_helper', 80),
  panelExample('ramses_debugger', 90),
  panelExample('device_simulator', 100, { turn_on_in_settings: true }),
  panelExample('hello_world', 110),
];
const EXAMPLE_MODULES = {
  'heating_control/panel-example.js': heatingExampleModule,
  'hvac_fan_card/panel-example.js': hvacExampleModule,
  'humidity_control/panel-example.js': humidityExampleModule,
  'co2_control/panel-example.js': co2ExampleModule,
  'temp_control/panel-example.js': tempExampleModule,
  'sensor_control/panel-example.js': sensorExampleModule,
  'device_status_card/panel-example.js': deviceStatusExampleModule,
  'floorplan_helper/panel-example.js': floorplanExampleModule,
  'ramses_debugger/panel-example.js': debuggerExampleModule,
  'device_simulator/panel-example.js': simulatorExampleModule,
  'hello_world/panel-example.js': helloExampleModule,
};

const PANEL_SETTINGS = [
  {
    feature_id: 'heating_control',
    icon: 'M12 3c1 4 5 5.5 5 10a5 5 0 0 1-10 0c0-2 1-3 2-4 .5 1.5 1 2 2 2 0-3-.5-5 1-8z',
  },
  {
    feature_id: 'ramses_debugger',
    icon: 'M4 5h16v14H4zM7 9l3 3-3 3M13 15h4',
  },
  {
    feature_id: 'hvac_fan_card',
    icon: 'M4 14h16v6H4zM8 17h.01M12 17h.01M12 14v-4M8.5 7a5 5 0 0 1 7 0M6 4.5a8.5 8.5 0 0 1 12 0',
  },
  {
    feature_id: 'ramses_rf_ui',
    settings_sections: [
      {
        step_id: 'panel_ui',
        label: 'User Interface',
        group: 'extras',
        after: 'advanced_settings',
        icon: 'M4 5h16v11H4zM10 20h4M12 16v4',
      },
    ],
  },
];

/** Give the panel the contribution module the backend manifest points to. */
const useDebuggerContribution = () => {
  window.ramsesExtras = {
    ...(window.ramsesExtras ?? {}),
    featureModules: {
      ...(window.ramsesExtras?.featureModules ?? {}),
      'ramses_debugger/panel-contribution.js': debuggerPanelModule,
    },
  };
};
/** Give the panel the simulator contribution module. */
const useSimulatorContribution = () => {
  window.ramsesExtras = {
    ...(window.ramsesExtras ?? {}),
    featureModules: {
      ...(window.ramsesExtras?.featureModules ?? {}),
      'device_simulator/panel-contribution.js': simulatorPanelModule,
    },
  };
};
/** Give the panel the feature-owned example modules. */
const useExampleModules = () => {
  window.ramsesExtras = {
    ...(window.ramsesExtras ?? {}),
    featureModules: {
      ...(window.ramsesExtras?.featureModules ?? {}),
      ...EXAMPLE_MODULES,
    },
  };
};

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
const panelUiItem = () =>
  $$('.nav-item').find((el) => el.querySelector('.nav-label')?.textContent === 'User Interface');
const panelUi = () => $('.panel-ui-settings');
const openOn = () => panelUi()?.querySelector('#panel-open-on');
const panelExamplesTick = () => panelUi()?.querySelector('#panel-examples');
const openPanelUi = async () => {
  if (!$('.settings')) await click(gear());
  await click(panelUiItem());
  await wait(50);
};
/** Which commands Home Assistant was sent. */
const asked = () => hass.callWS.mock.calls.map(([m]) => m.type);

const open = async ({ hash = '' } = {}) => {
  panel?.disconnectedCallback();
  document.body.replaceChildren();
  const Panel = customElements.get('ramses-extras-panel');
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
      if (type === `${WS}/settings`) return JSON.parse(DESCRIBED);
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
    panel_contributions: [DEBUGGER_PANEL],
    panel_settings: PANEL_SETTINGS,
    panel_examples: PANEL_EXAMPLES,
  };
  useDebuggerContribution();
  useExampleModules();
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
    expect(boxes()).toEqual(['Devices', 'Heating', 'Ventilation']);

    tree.ventilation = [];
    await open();
    expect(boxes()).toEqual(['Devices', 'Heating']);
    expect(parts()).toEqual(['Overview', 'Devices', 'Heating']);

    // A house with only ventilation.
    tree.systems = [];
    tree.ventilation = [mainFan()];
    await open();
    expect(boxes()).toEqual(['Devices', 'Ventilation']);
  });

  test('devices: how many the scan found, are new or have a problem', async () => {
    await open();
    expect(rows('Devices')).toEqual([
      ['Controllers', '1'],
      ['Devices found', '2'],
      ['New devices', '1', 'new'],
    ]);
    // Only how many: which ones is on the page itself.
    expect(words(box('Devices'))).not.toContain(CTL);

    scan.devices = [
      { device_id: '04:000002', status: 'lost', in_schema: true },
      { device_id: '04:000003', status: 'accepted', in_schema: true },
      { device_id: '18:000001', status: 'accepted', in_schema: true },
    ];
    await open();
    expect(rows('Devices')).toEqual([
      ['Controllers', '1'],
      ['Devices found', '2'],
      ['Problems', '1', 'warn'],
    ]);

    Object.assign(scan, { scan_enabled: false, devices: [] });
    await open();
    expect(rows('Devices')).toEqual([['Controllers', '1'], ['The device scan is off']]);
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

  test('heating: a small screen counts the zones, with the hot water', async () => {
    small = true;
    await open();
    expect(rows('Heating')).toEqual([
      ['Zones heating', '2 of 3'],
      ['Hot water', '54.2°'],
    ]);
    expect(box('Heating').classList.contains('bad')).toBe(false);
  });

  test('heating: two controllers together, without hot water', async () => {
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
    expect(rows('Heating')).toEqual([]);
    expect($$('.zone-line i, .zone-line b b, .sys-line i').length).toBe(0);

    tree.systems = [system(CTL, [], null)];
    await open();
    expect(zones()).toEqual([[CTL, 'No zones yet']]);
  });

  test('the zones are only on a big screen, and the boxes are all alike', async () => {
    await open();
    expect($$('.boxes > .box-place > .box').length).toBe(3);
    expect($$('.zone-line').length).toBe(4);
    expect($('.zone-line > span').title).toBe('Zone 00');

    small = true;
    await open();
    expect($$('.boxes > .box-place > .box').length).toBe(4);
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
    expect(boxes()).toEqual(['Devices', 'Heating', 'Ventilation', 'Gateways']);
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
    await open();
    const before = asked();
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
    expect(parts()).toEqual(['Overview', 'Devices', 'Heating', 'Ventilation']);
    expect(words($('.parts .on'))).toBe('Overview');
    expect(inner()).toEqual([]);
    expect(arrow()).toBeNull();
    // The settings are the gear, as in the other panel.
    expect(gear().getAttribute('aria-label')).toBe('Settings');
    expect($('header').textContent).not.toContain('Settings');
  });

  test('the heating, the devices and the ventilation have one page each', async () => {
    await open();
    await click(box('Heating'));
    expect(inner()).toEqual([]);
    expect($('#search')).toBeNull();
    expect($('.home .system')).not.toBeNull();

    await click($('.parts [data-tab="devices"]'));
    expect(words($('.parts .on'))).toContain('Devices');
    expect(inner()).toEqual([]);
    expect($('#search')).not.toBeNull();
    expect($('.table-wrap')).not.toBeNull();

    await click($('.parts [data-tab="ventilation"]'));
    expect(inner()).toEqual([]);
    expect($('.fan-system')).not.toBeNull();
  });

  test('the devices are in the same place in every house', async () => {
    for (const [systems, ventilation, heating_enabled] of [
      [tree.systems, tree.ventilation, true],
      [[], tree.ventilation, true],
      [tree.systems, [], false],
      [[], [], false],
    ]) {
      Object.assign(tree, { systems, ventilation, heating_enabled });
      await open();
      expect($$('.parts .to-accept').length).toBe(1);
      expect($('.parts [data-tab="devices"] .to-accept').textContent).toBe('1');
      await click(box('Devices'));
      expect(words($('.table-wrap'))).toContain('04:000001');
    }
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
    expect($('.parts [data-tab="devices"] .to-accept').textContent).toBe('2');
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
    expect(boxes().length).toBe(4);
  });

  test('the devices have the same page there', async () => {
    await open();
    await click(box('Heating'));
    expect(title()).toBe('Heating');
    await click(arrow());
    await click(box('Devices'));
    expect(title()).toBe('Devices');
    expect($('nav')).toBeNull();
    expect($$('.filter').length).toBe(7);
    expect($('#search')).not.toBeNull();
    expect(words($('.table-wrap'))).toContain('04:000001');
  });

  test('the arrow is a step back in the history, not one more', async () => {
    await open();
    const length = window.history.length;
    for (const name of ['Devices', 'Heating', 'Ventilation', 'Gateways']) {
      await click(box(name));
      await click(arrow());
      expect(boxes().length).toBe(4);
    }
    expect(window.history.length).toBe(length + 1);
    expect(window.location.hash).not.toBe('#gateways');
  });

  test('the arrow finds the overview when it was not opened from there', async () => {
    // From a link.
    await open({ hash: '#ventilation' });
    expect(title()).toBe('Ventilation');
    await click(arrow());
    expect(boxes().length).toBe(4);

    // From another page of the same component.
    tree.debugger = { errors: 0, warnings: 0, messages: 1 };
    await open();
    await click(box('Debugger'));
    await click($('nav [data-tab="traffic"]'));
    await click(arrow());
    expect(boxes().length).toBe(5);
  });

  test('the settings: the list first, and the overview from a section too', async () => {
    await open();
    await click(gear());
    await wait(500);
    expect(title()).toBe('Settings');
    expect(panelUiItem()).not.toBeUndefined();
    expect(openOn()).toBeUndefined();
    // New data is not drawn over them.
    await later();
    expect($('.settings')).not.toBeNull();

    await click(panelUiItem());
    await wait(50);
    expect(openOn()).not.toBeNull();
    expect($('.settings').classList.contains('in-section')).toBe(true);
    await click(arrow());
    expect(boxes().length).toBe(4);
  });

  test('the User Interface section comes from the declared metadata', async () => {
    tree.panel_settings = tree.panel_settings.filter(
      ({ feature_id }) => feature_id !== 'ramses_rf_ui'
    );
    await open();
    await click(gear());
    await wait(500);
    expect(panelUiItem()).toBeUndefined();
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

describe('The devices', () => {
  const listed = () => $$('tbody tr').map((tr) => tr.textContent.match(/\d\d:\d{6}/)[0]);
  const filter = (name) => $(`[data-filter="${name}"]`);

  beforeEach(() => {
    scan.devices = [
      { device_id: '04:000001', status: 'new' },
      { device_id: '04:000002', status: 'accepted', weak_signal: '-97 dBm' },
      { device_id: '04:000003', status: 'accepted', orphaned: 'No controller' },
      { device_id: '04:000004', status: 'accepted', weak_signal: '-97', weak_signal_dismissed: 1 },
      { device_id: '04:000005', status: 'lost' },
    ];
  });

  test('those with a problem are in the same list, behind a filter', async () => {
    await open({ hash: '#devices' });
    expect($$('.filter').map(words)).toEqual([
      'all 5',
      'new 1',
      'problems 3',
      'accepted 3',
      'lost 1',
      'discarded 0',
      'removed 0',
    ]);
    expect(listed().length).toBe(5);
    const chips = $$('tbody .chip.warn').map((el) => [words(el), el.title]);
    expect(chips.sort()).toEqual([
      ['Orphaned', 'No controller'],
      ['Weak signal', '-97 dBm'],
    ]);

    await click(filter('problems'));
    expect(filter('problems').classList.contains('on')).toBe(true);
    expect(listed().sort()).toEqual(['04:000002', '04:000003', '04:000005']);
    // New data does not change what is looked at.
    scan.devices[3].orphaned = 'No controller';
    await later();
    expect(listed().length).toBe(4);
    $('#search').value = '000003';
    $('#search').dispatchEvent(new Event('input'));
    expect(listed()).toEqual(['04:000003']);

    scan.devices = scan.devices.slice(0, 1);
    await open({ hash: '#devices' });
    await click(filter('problems'));
    expect(words($('.empty'))).toBe('No health problems. 🎉');
    await click(filter('lost'));
    expect(words($('.empty'))).toBe('No devices.');
  });

  test.each(['all', 'problems'])('a weak signal can be dismissed in: %s', async (name) => {
    window.confirm = jest.fn(() => true);
    await open({ hash: '#devices' });
    await click(filter(name));
    // Not for one that was dismissed, or has another problem.
    expect($$('[data-weak]').map((b) => [b.dataset.weak, b.dataset.id])).toEqual([
      ['suppress', '04:000002'],
      ['dismiss', '04:000002'],
    ]);
    for (const action of ['dismiss', 'suppress']) {
      await click($(`[data-weak="${action}"]`));
      expect(hass.callWS).toHaveBeenCalledWith({
        type: `${WS}/health/weak_signal`,
        device_id: '04:000002',
        action,
      });
    }
    expect(window.confirm).toHaveBeenCalledTimes(1);
    delete window.confirm;
  });

  test('the last seen of a silent device has the colour of its mark', async () => {
    const at = new Date(Date.now() - 9 * 24 * 3600 * 1000).toISOString();
    scan.devices.forEach((d) => (d.last_seen = at));
    await open({ hash: '#devices' });
    // The orphaned and the lost one, and no other.
    const marked = $$('td.silent');
    expect(marked.map(words)).toEqual(['9 d ago', '9 d ago']);
    const ids = marked.map((td) => td.closest('tr').textContent.match(/04:\d+/)[0]);
    expect(ids.sort()).toEqual(['04:000003', '04:000005']);
    // Bold, in the colour of the marks "lost" and "Orphaned".
    const style = $('style').textContent;
    const [, look] = style.match(/\.silent \{([^}]*)\}/);
    const [, mark] = style.match(/\.chip\.lost, \.chip\.warn \{\s*background: ([^;]*);/);
    expect(look).toContain(`color: ${mark};`);
    expect(look).toContain('font-weight: 700;');
  });

  describe('Keep', () => {
    const kept = () => $$('[data-keep]').map((b) => b.dataset.keep);

    beforeEach(() => {
      scan.can_keep = true;
      const silent = { status: 'lost', enabled: true, in_schema: true };
      scan.devices = [
        { ...silent, device_id: '04:000001' },
        { ...silent, device_id: '04:000002', status: 'accepted', orphaned: 'Not seen' },
        // Nothing to keep: heard, not in the schema, or no record of it.
        { ...silent, device_id: '04:000003', status: 'accepted' },
        { ...silent, device_id: '04:000004', in_schema: false },
        { ...silent, device_id: '04:000005', recorded: false },
        // A lost faked sensor can only be forgotten.
        { ...silent, device_id: '03:000006', was_faked: '01:000001_00' },
        { ...silent, device_id: '04:000007', status: 'new', orphaned: 'Not seen' },
      ];
    });

    test.each(['all', 'problems'])('is there for a silent device in: %s', async (name) => {
      await open({ hash: '#devices' });
      await click(filter(name));
      expect(kept()).toEqual(['04:000001', '04:000002']);
      const row = $('[data-keep="04:000001"]').closest('tr');
      expect([...row.querySelectorAll('.actions button')].map(words)).toEqual([
        'Keep',
        'Disable',
        'Remove',
      ]);

      await click($('[data-keep="04:000001"]'));
      expect(hass.callWS).toHaveBeenCalledWith({
        type: `${WS}/health/keep`,
        device_id: '04:000001',
      });
    });

    test('is not there when ramses_cc cannot keep one', async () => {
      scan.can_keep = false;
      await open({ hash: '#devices' });
      expect(kept()).toEqual([]);
    });

    test('says why it did not work', async () => {
      await open({ hash: '#devices' });
      const { callWS } = hass;
      hass.callWS = jest.fn((msg) =>
        msg.type.endsWith('/keep') ? Promise.reject(new Error('No <b>')) : callWS(msg)
      );
      await click($('[data-keep="04:000002"]'));
      expect(words($('.error'))).toContain('Keep 04:000002: No <b>');
      // It can be tried again.
      expect(kept()).toContain('04:000002');
    });
  });
});

describe('With the heating off', () => {
  beforeEach(() => {
    tree.heating_enabled = false;
    tree.systems.push(system('01:000002', ['idle']));
    tree.systems[0].schema_name = 'Main house';
  });

  test('the page is there, and counts the controllers with the devices', async () => {
    await open();
    expect(title()).toBe('RAMSES RF');
    expect(parts()).toEqual(['Overview', 'Devices', 'Ventilation']);
    expect(boxes()).toEqual(['Devices', 'Ventilation']);
    expect(rows('Devices')).toEqual([
      ['Controllers', '2'],
      ['Devices found', '2'],
      ['New devices', '1', 'new'],
    ]);
    expect(words(box('Devices'))).not.toContain('Main house');
    // Nothing of the heating itself: zones are not of the devices.
    expect(words(box('Devices'))).not.toMatch(/zone/i);
    expect($('.zone-lines')).toBeNull();
    expect(words($('main'))).not.toContain('Heating');
    expect(words($('.gateway-bar'))).toContain('18:000001');

    expect($('.parts [data-tab="devices"] .to-accept').textContent).toBe('1');
    await click(box('Devices'));
    expect(words($('main'))).toContain('04:000001');
    expect($('[data-action="accept"][data-id="04:000001"]')).not.toBeNull();
  });

  test('of which only the page is off, no example of it is offered', async () => {
    // Its card is still on, and so is the feature.
    tree.features = [
      { id: 'heating_control', name: 'Heating Control', description: '', enabled: true },
      { id: 'co2_control', name: 'CO2 Control', description: '', enabled: false },
    ];
    await open();
    expect(parts()).toEqual(['Overview', 'Devices', 'Ventilation']);
    expect($$('[data-example]').map((el) => el.dataset.example)).toEqual(['co2_control']);
  });

  test('new devices can be accepted before anything is known', async () => {
    Object.assign(tree, { systems: [], ventilation: [], debugger: null });
    await open();
    expect(boxes()).toEqual(['Devices']);
    expect(rows('Devices')).toEqual([
      ['Controllers', '0'],
      ['Devices found', '2'],
      ['New devices', '1', 'new'],
    ]);
    await click(box('Devices'));
    expect($('[data-action="accept"][data-id="04:000001"]')).not.toBeNull();
  });

  test('a box opens them on a small screen, with an arrow back', async () => {
    small = true;
    await open();
    expect(boxes()).toEqual(['Devices', 'Ventilation', 'Gateways']);
    await click(box('Devices'));
    expect(title()).toBe('Devices');
    expect($('.filters')).not.toBeNull();
    await click(arrow());
    expect(title()).toBe('RAMSES RF');
  });

  test('a link to the heating, or opening on it, shows the overview', async () => {
    await open({ hash: '#home' });
    expect($('.parts .on').dataset.tab).toBe('overview');

    // Picked while it was on.
    tree.heating_enabled = true;
    await open();
    await openPanelUi();
    openOn().value = 'home';
    openOn().dispatchEvent(new Event('change'));
    await open();
    expect($('.parts .on').dataset.tab).toBe('home');
    tree.heating_enabled = false;
    await open();
    expect($('.parts .on').dataset.tab).toBe('overview');
    await openPanelUi();
    expect(openOn().selectedOptions[0].textContent).toBe('Overview');
  });

  test('turning it on or off shows without opening the page anew', async () => {
    await open();
    tree.heating_enabled = true;
    await later();
    expect(parts()).toEqual(['Overview', 'Devices', 'Heating', 'Ventilation']);
    expect(words(box('Devices'))).not.toContain('Main house');
    await click($('.parts [data-tab="home"]'));
    tree.heating_enabled = false;
    await later();
    expect(parts()).toEqual(['Overview', 'Devices', 'Ventilation']);
    expect($('.parts .on').dataset.tab).toBe('overview');
  });
});

describe('An alert says where to go, for the page it is read on', () => {
  const BAR = 'Sync topology under Actions in the bar at the top';
  const PAGE = 'Sync topology on the Gateways page';
  const gone = (id, zone, more) => ({ id, name: 'Bath', zone: `${CTL}_${zone}`, ...more });
  const alert = (look) => words($(`.note.${look}`));

  beforeEach(() => {
    tree.faked_restorable = [
      gone('03:000001', '01', { lost: true }),
      gone('03:000002', '02', { missing: true }),
    ];
    // On the line of the controller, that is on Devices.
    scan.devices.push({ device_id: CTL, status: 'accepted', in_schema: true });
  });

  test.each([
    ['on the heating of a PC', false, '#home', BAR, 'Else use Forget in the Devices tab.'],
    ['on the heating of a phone', true, '#home', PAGE, 'Else use Forget on the Devices page.'],
    ['on the devices of a PC', false, '#devices', BAR, 'Else use Forget.'],
    ['on the devices of a phone', true, '#devices', PAGE, 'Else use Forget.'],
  ])('%s', async (_name, isSmall, hash, sync, forget) => {
    small = isSmall;
    await open({ hash });
    expect(alert('lost-faked')).toContain(`press ${sync}: once it is reported`);
    expect(alert('lost-faked')).toContain(`${forget} Dismiss`);
    expect(alert('missing-faked')).toContain(
      `then use Restore faked ${
        hash === '#devices' ? 'on its line' : 'in its zone or under Other devices'
      }. If the controller no longer has it, use Forget above.`
    );
  });

  test.each([
    [false, BAR],
    [true, PAGE],
  ])('the owner that was saved, small screen: %s', async (isSmall, sync) => {
    small = isSmall;
    scan.root_owner = 'home';
    scan.devices.push({
      device_id: '04:000003',
      status: 'removed',
      in_schema: true,
      schema_owner: 'home',
    });
    await open({ hash: '#devices' });
    panel._ownerFixed.add('04:000003');
    panel._render();
    expect(words($('main'))).toContain(`Press ${sync} twice, or wait about 10 minutes.`);
  });

  test('before a device is accepted: where the schema is', async () => {
    await open({ hash: '#devices' });
    const note = $$('.note').find((el) => words(el).startsWith('Before you accept'));
    expect(words(note)).toContain('change it by hand in → System schema.');
    expect(note.querySelector('svg.gear')).not.toBeNull();
  });
});

describe('The features that are off', () => {
  // As Ramses Extras has them, in its order.
  const NAMES = {
    humidity_control: 'Humidity Control',
    temp_control: 'Temperature Control',
    hvac_fan_card: 'HVAC Fan Card',
    hello_world: 'Hello World Switch Card',
    sensor_control: 'FAN Configuration',
    co2_control: 'CO2 Control',
    ramses_debugger: 'Ramses Debugger',
    device_status_card: 'Ramses Device Status Card',
    device_simulator: 'Device Simulator',
    heating_control: 'Heating Control',
    floorplan_helper: 'Floorplan Helper',
  };
  const setFeatures = (...on) => {
    tree.features = Object.entries(NAMES).map(([id, name]) => ({
      id,
      name,
      description: `About ${name}`,
      enabled: on.includes(id),
    }));
    tree.heating_enabled = on.includes('heating_control');
  };
  const more = () => $('.more');
  const examples = () => $$('.example').map((el) => el.dataset.example);
  const example = (id) => $(`[data-example="${id}"]`);
  const shown = (id) => words(example(id).querySelector('.example-page'));
  const tick = () => $('#examples');
  const setTick = async (on) => {
    tick().checked = on;
    tick().dispatchEvent(new Event('change'));
    await wait();
  };

  const onlyTheTick = (title = 'More features') => {
    expect(words(more())).toBe(`${title} Show examples`);
    expect(tick().checked).toBe(false);
    expect(examples()).toEqual([]);
  };

  beforeEach(() => {
    Object.assign(tree, { ventilation: [], debugger: null });
    setFeatures();
  });

  test('have an example each when nothing is on, next to the devices', async () => {
    await open();
    expect(boxes()).toEqual(['Devices']);
    expect($('.overview').classList.contains('alone')).toBe(true);
    // The components first, the ones for developers last.
    expect(examples()).toEqual([
      'heating_control',
      'hvac_fan_card',
      'humidity_control',
      'co2_control',
      'temp_control',
      'sensor_control',
      'device_status_card',
      'floorplan_helper',
      'ramses_debugger',
      'device_simulator',
      'hello_world',
    ]);
    expect(words(more())).toContain('Please turn on a feature to enjoy');
    expect(words(more())).toContain('These are examples, with made-up values.');
    expect(words(example('co2_control').querySelector('h3'))).toBe('CO2 Control');
    expect(words(example('co2_control'))).toContain('About CO2 Control');
    // Nothing else is there to see: they cannot be hidden.
    expect(tick()).toBeNull();

    small = true;
    await open();
    expect(boxes()).toEqual(['Devices', 'Gateways']);
    expect(examples().length).toBe(11);
    // The gateways are always there: still nothing is on.
    expect(words(more())).toContain('Please turn on a feature to enjoy');
    expect(tick()).toBeNull();
  });

  test('of which one is only a card: a box says so once it is on', async () => {
    const card = () => $('[data-card-only]');
    await open();
    expect(card()).toBeNull();
    expect(example('device_status_card').querySelector('[data-turn-on]')).not.toBeNull();

    setFeatures('device_status_card', 'hello_world');
    await open();
    expect($$('[data-card-only]')).toHaveLength(1);
    expect(card().dataset.cardOnly).toBe('device_status_card');
    expect(words(card().querySelector('.box'))).toBe(
      'Ramses Device Status Card No settings here, just use the card ' +
        'On a Home Assistant dashboard: Add card, then Ramses Device Status Card'
    );
    expect(examples()).not.toContain('device_status_card');
    // Nothing to open or to press, also not in the picture behind it.
    expect(card().querySelector('.box').matches('button, [data-tab]')).toBe(false);
    expect(card().querySelectorAll('.box :is(a, button)')).toHaveLength(0);
    expect(card().querySelector('.behind[inert][aria-hidden="true"]')).not.toBeNull();
    // Also with the examples hidden, and when the page is opened that way.
    await setTick(false);
    expect(card()).not.toBeNull();
    await open();
    expect(examples()).toEqual([]);
    expect(words(card().querySelector('.behind'))).toContain('Garage');
  });

  test('look like the real ones, with a house that is not there', async () => {
    await open();
    expect(example('heating_control').querySelectorAll('.system .zone').length).toBe(2);
    // With the icon that the feature itself has given.
    expect(example('heating_control').querySelector('h3 path').getAttribute('d')).toBe(
      PANEL_SETTINGS[0].icon
    );
    expect(shown('heating_control')).toMatch(
      /My home.*Living room.*20\.6°.*→ 21\.0°.*Bedroom.*18\.2°/
    );
    expect(shown('humidity_control')).toMatch(
      /Ventilation unit.*Humidity boost.*Dehumidify active 40–60%/
    );
    expect(shown('co2_control')).toMatch(/CO2 boost.*CO21140 ppm.*CO2 control active 1000 ppm/);
    expect(shown('temp_control')).toMatch(/Temperature boost.*Temp control active medium/);
    expect(shown('hvac_fan_card')).toMatch(/21\.4 °C.*AUTO.*Away.*Medium/);
    expect(shown('sensor_control')).toContain('sensor.bathroom_humidity');
    expect(shown('device_status_card')).toMatch(/Garage.*offline/);
    expect(shown('floorplan_helper')).toMatch(/Kitchen19\.2°/);
    expect(shown('ramses_debugger')).toMatch(/WARNING \[ramses_cc\] Weak signal/);
    expect(shown('device_simulator')).toContain('Scenarios');
    expect(shown('hello_world')).toContain('The switch is on');
    // Without a mark on the names, or a value that is missing.
    expect($$('.example .name-mark').length).toBe(0);
    expect(words($('.examples'))).not.toMatch(/--|undefined|null|NaN/);
    // Nothing of them is read out, or can be pressed.
    expect($$('.example-page').length).toBe(11);
    for (const page of $$('.example-page')) {
      expect(page.getAttribute('aria-hidden')).toBe('true');
      expect(page.hasAttribute('inert')).toBe(true);
    }
    // And they are nowhere else.
    expect(words($('.boxes'))).not.toContain('My home');
    expect(states['climate.example']).toBeUndefined();
  });

  test('have a button to turn them on, and say what needs a fan', async () => {
    await open();
    const foot = (id) => words(example(id).querySelector('.example-foot'));
    expect(foot('heating_control')).toBe('Turn on');
    expect(foot('co2_control')).toBe('Needs a fanTurn on');
    // It asks something first.
    expect(foot('device_simulator')).toBe('Turn on in the settings');
    const labels = $$('[data-turn-on]').map((b) => b.getAttribute('aria-label'));
    expect(labels).toContain('Turn on: Heating Control');
    expect(new Set(labels).size).toBe(11);

    tree.ventilation = [mainFan()];
    await open();
    expect(foot('co2_control')).toBe('Turn on');
  });

  test('stay below the others when some are on, until they are hidden', async () => {
    setFeatures('heating_control', 'ramses_debugger');
    tree.debugger = { errors: 0, warnings: 0, messages: 1 };
    await open();
    expect(boxes()).toEqual(['Devices', 'Heating', 'Debugger']);
    expect($('.overview').classList.contains('alone')).toBe(false);
    expect(examples().length).toBe(9);
    expect(examples()).not.toContain('heating_control');
    expect(words($('.more h2'))).toBe('More features');
    expect(words(more())).not.toContain('Please turn on');
    expect(tick().checked).toBe(true);

    await setTick(false);
    onlyTheTick();
    expect(boxes().length).toBe(3);
    // The tick has them back, also with the tree read again in between.
    await later();
    onlyTheTick();
    await setTick(true);
    expect(examples().length).toBe(9);
    expect(tick().checked).toBe(true);
    // It is the one of the settings, and there the next time.
    await setTick(false);
    await open();
    onlyTheTick();
    await openPanelUi();
    expect(panelExamplesTick().checked).toBe(false);
    panelExamplesTick().checked = true;
    panelExamplesTick().dispatchEvent(new Event('change'));
    await wait();
    await click(gear());
    expect(examples().length).toBe(9);
    await open();
    expect(examples().length).toBe(9);
  });

  test.each([
    ['a feature without a page', () => setFeatures('hello_world'), 10, []],
    ['a fan', () => (tree.ventilation = [mainFan()]), 11, ['Ventilation']],
    ['the heating', () => setFeatures('heating_control'), 10, ['Heating']],
    [
      'the debugger',
      () => {
        setFeatures('ramses_debugger');
        tree.debugger = {};
      },
      10,
      ['Debugger'],
    ],
  ])('can be hidden with %s, and are back without it', async (_name, turnOn, left, shows) => {
    const nothing = JSON.parse(JSON.stringify(tree));
    turnOn();
    await open();
    expect(boxes()).toEqual(['Devices', ...shows]);
    expect($('.overview').classList.contains('alone')).toBe(!shows.length);
    expect(examples().length).toBe(left);
    await setTick(false);
    onlyTheTick(shows.length ? 'More features' : 'There is more to see');
    // With nothing at all the page says again what can be done.
    tree = nothing;
    await later();
    expect(examples().length).toBe(11);
    expect(tick()).toBeNull();
  });

  test('are not loaded while they are hidden', async () => {
    setFeatures('heating_control');
    window.localStorage.setItem('ramses_cc.examples', '0');
    const key = 'hvac_fan_card/panel-example.js';
    const module = window.ramsesExtras.featureModules[key];
    let reads = 0;
    Object.defineProperty(window.ramsesExtras.featureModules, key, {
      configurable: true,
      get: () => {
        reads += 1;
        return module;
      },
    });

    await open();
    onlyTheTick();
    expect(reads).toBe(0);

    await setTick(true);
    expect(reads).toBeGreaterThan(0);
    expect(example('hvac_fan_card').querySelector('.example-page')).not.toBeNull();
  });

  test('are not there when all are on', async () => {
    setFeatures(...Object.keys(NAMES));
    await open();
    expect(more()).toBeNull();
    // Nor a tick for what is not there.
    window.localStorage.setItem('ramses_cc.examples', '0');
    await open();
    expect(more()).toBeNull();
  });

  test('a new one has its text before it has an example', async () => {
    tree.features.unshift({
      id: 'new_one',
      name: 'New <one>',
      description: 'What <it> does',
      enabled: false,
    });
    await open();
    expect(examples().at(-1)).toBe('new_one');
    expect(words(example('new_one'))).toBe('New <one> What <it> does Turn on');
    expect(example('new_one').querySelector('svg')).not.toBeNull();
    expect(example('new_one').querySelector('.example-page')).toBeNull();
  });

  test('are on no other page', async () => {
    await open();
    await click(box('Devices'));
    expect(more()).toBeNull();
    await click(gear());
    expect(more()).toBeNull();
  });

  test('are not there before it is known what is on', async () => {
    down = new Error('Not loaded yet');
    await open();
    expect(more()).toBeNull();
    down = null;
    await later();
    expect(more()).not.toBeNull();
  });
});

describe('Cards per row of the overview', () => {
  const per = (n) => $(`[data-per-row="${n}"]`);
  const shown = () => [...$('.overview').classList].filter((c) => /^per-/.test(c));
  const pressed = () =>
    $$('[data-per-row]')
      .filter((b) => b.getAttribute('aria-pressed') === 'true')
      .map((b) => b.dataset.perRow);

  test.each([
    ['a big screen', false],
    ['a phone', true],
  ])('is what fits, until 1, 2 or 3 is picked: on %s', async (_name, phone) => {
    small = phone;
    await open();
    expect($$('[data-per-row]').map(words)).toEqual(['Auto', '1', '2', '3']);
    expect(words($('.phone-cols'))).toMatch(/^Cards per row /);
    expect(pressed()).toEqual(['Auto']);
    expect(shown()).toEqual([]);

    for (const n of ['1', '2', '3']) {
      await click(per(n));
      expect(pressed()).toEqual([n]);
      expect(shown()).toEqual(['per-row', `per-${n}`]);
      // The devices are still the first.
      expect(boxes()[0]).toBe('Devices');
      // Also the next time.
      await open();
      expect(pressed()).toEqual([n]);
      expect(shown()).toEqual(['per-row', `per-${n}`]);
    }

    await click(per('Auto'));
    expect(shown()).toEqual([]);
    await open();
    expect(pressed()).toEqual(['Auto']);
    expect(shown()).toEqual([]);
  });

  test('is what fits when something else was kept', async () => {
    localStorage.setItem('ramses_cc.cards_per_row', '7');
    await open();
    expect(pressed()).toEqual(['Auto']);
    expect(shown()).toEqual([]);
  });

  test('is not the zones per row of the heating', async () => {
    small = true;
    await open();
    await click(per(3));
    await click(box('Heating'));
    expect(per(3)).toBeNull();
    const zones = () => $$('[data-phone-cols]').map((b) => b.dataset.phoneCols);
    const zonesOn = () => $('[data-phone-cols].on').dataset.phoneCols;
    expect(zones()).toEqual(['1', '2']);
    expect(zonesOn()).toBe('2');
    await click($('[data-phone-cols="1"]'));
    expect(zonesOn()).toBe('1');
    await click(arrow());
    expect(pressed()).toEqual(['3']);
  });
});

describe('The picture behind a box', () => {
  /** What is behind the boxes, {name: text}. */
  const behind = () =>
    Object.fromEntries(
      $$('.box-place').map((el) => [
        words(el.querySelector('.box-head')),
        words(el.querySelector('.behind')),
      ])
    );

  beforeEach(() => {
    tree.debugger = { errors: 0, warnings: 0, messages: 0 };
  });

  test('is that of its component, also with the examples hidden', async () => {
    for (const examples of ['1', '0']) {
      window.localStorage.setItem('ramses_cc.examples', examples);
      small = false;
      await open();
      expect(behind()).toEqual({
        Devices: expect.stringMatching(/^Device status.*Garage.*offline/),
        Heating: expect.stringMatching(/My home.*Living room.*20\.6°.*Bedroom/),
        Ventilation: expect.stringMatching(/21\.4 °C.*AUTO.*Away.*Medium/),
        Debugger: expect.stringMatching(/WARNING \[ramses_cc\] Weak signal/),
      });

      small = true;
      await open();
      expect(Object.keys(behind())).toEqual(boxes());
      expect(behind().Gateways).toMatch(/^Gateways.*Attic.*USB.*connected/);
    }
  });

  test('is the same as the example of the feature that is off', async () => {
    await open();
    const picture = $$('.behind')[1].innerHTML;
    tree.heating_enabled = false;
    tree.features = [{ id: 'heating_control', name: 'Heating Control', enabled: false }];
    await open();
    expect($('.example-page').innerHTML.trim()).toBe(picture.trim());
  });

  test('is only to look at, and none of it is in the box itself', async () => {
    await open();
    expect($$('.behind').length).toBe(4);
    for (const el of $$('.behind')) {
      expect(el.getAttribute('aria-hidden')).toBe('true');
      expect(el.hasAttribute('inert')).toBe(true);
      expect(el.closest('.box')).toBeNull();
    }
    expect($$('.box').map(words).join(' ')).not.toMatch(/My home|Garage|AUTO|Weak signal/);
    expect(zones()[0][0]).toBe(CTL);
    await click(box('Heating'));
    expect($('.behind')).toBeNull();
    expect($$('.system').length).toBeGreaterThan(0);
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

  const ALL = ['Overview', 'Devices', 'Heating', 'Ventilation'];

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
    expect($$('.box').length).toBe(tabs.length ? 3 : 4);
    expect($$('.gateway-bar').length).toBe(tabs.length ? 1 : 0);
  });
});

describe('The debugger', () => {
  // Stand-ins for the cards of the ramses_debugger feature.
  const CARDS = [
    'ramses-log-explorer',
    'ramses-traffic-analyser',
    'ramses-packet-log-explorer',
    'ramses-debug-downloads',
  ];
  const card = () => $('#feature-slot').firstElementChild;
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
    expect(boxes()).toEqual(['Devices', 'Heating', 'Ventilation']);
    expect(parts()).toEqual(['Overview', 'Devices', 'Heating', 'Ventilation']);
    expect(made).toEqual([]);
  });

  test('a contribution that cannot be loaded keeps a box with the error', async () => {
    window.ramsesExtras.featureModules['ramses_debugger/panel-contribution.js'] = {};
    tree.features = [
      {
        id: 'ramses_debugger',
        name: 'Ramses Debugger',
        description: 'Debug the log',
        enabled: true,
      },
    ];

    await open();

    expect(parts()).toEqual(['Overview', 'Devices', 'Heating', 'Ventilation']);
    expect(boxes()).toEqual(['Devices', 'Heating', 'Ventilation', 'Ramses Debugger']);
    expect(rows('Ramses Debugger')).toEqual([['Panel contribution', 'could not be loaded', 'bad']]);
    expect(box('Ramses Debugger').tagName).toBe('DIV');
    expect(box('Ramses Debugger').dataset.tab).toBeUndefined();
  });

  test('has a box and a tab when it is on', async () => {
    await open();
    expect(boxes()).toEqual(['Devices', 'Heating', 'Ventilation', 'Debugger']);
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
    expect(inner()).toEqual(['log', 'traffic', 'packet-log', 'downloads']);
    expect(innerNames()).toEqual(['Log', 'Traffic', 'Packet log', 'Downloads']);
    expect(card().id).toBe('ramses-log-explorer');
    expect(card().setConfig).toHaveBeenCalledWith({ name: 'ramses-log-explorer' });
    expect(card().hass).toBe(hass);

    await click(tab('traffic'));
    expect(card().id).toBe('ramses-traffic-analyser');
    expect(root.querySelector('#ramses-log-explorer')).toBeNull();
    await click(tab('packet-log'));
    expect(card().id).toBe('ramses-packet-log-explorer');
    await click(tab('downloads'));
    expect(card().id).toBe('ramses-debug-downloads');
    expect(made.length).toBe(4);

    // The same card again: it still has what the user picked.
    await click(tab('log'));
    expect(card()).toBe(made[0]);
    expect(made.length).toBe(4);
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
    const slot = $('#feature-slot');
    const shown = card();
    tree.debugger = { errors: 1, warnings: 0, messages: 18350 };
    scan.devices.push({ device_id: '04:000003', status: 'new' });
    await wait(31_000);
    expect($('#feature-slot')).toBe(slot);
    expect(card()).toBe(shown);
    // Both rows of tabs.
    expect($('.parts [data-tab="log"] .missing-count').textContent).toBe('1');
    expect($('.parts [data-tab="devices"] .to-accept').textContent).toBe('2');
    expect(tab('log').querySelector('.missing-count').textContent).toBe('1');
    // And they still work.
    await click(tab('traffic'));
    expect(card().id).toBe('ramses-traffic-analyser');
    await click($('.parts [data-tab="ventilation"]'));
    expect($('#feature-slot')).toBeNull();
  });

  test('is left for the overview when it is turned off', async () => {
    await open();
    await click(box('Debugger'));
    tree.debugger = null;
    await wait(31_000);
    expect($('#feature-slot')).toBeNull();
    expect(boxes()).toEqual(['Devices', 'Heating', 'Ventilation']);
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
    expect(inner()).toEqual(['log', 'traffic', 'packet-log', 'downloads']);
    await click(arrow());
    expect(boxes()).toContain('Debugger');
  });

  test('says so when a card cannot be loaded, and tries it again', async () => {
    known.clear();
    await open();
    await click(box('Debugger'));
    // A real import of a file that is not there: that takes real time.
    jest.useRealTimers();
    for (let i = 0; i < 100 && panel._contributionLoads.log !== null; i += 1)
      await new Promise((r) => {
        setTimeout(r, 10);
      });
    expect(words($('#feature-slot'))).toBe('This page of the debugger could not be loaded.');
    expect(made).toEqual([]);
    // Free for the next try.
    expect(panel._contributionLoads.log).toBeNull();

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
    panel._contributionLoads.log = new Promise((resolve) => {
      loaded = resolve;
    });
    await click(box('Debugger'));
    expect(words($('#feature-slot'))).toBe('Loading…');
    await click(tab('traffic'));
    known.add('ramses-log-explorer');
    loaded();
    await wait();
    expect(made.map(({ id }) => id)).toEqual(['ramses-traffic-analyser']);
    expect(card()).toBe(made[0]);
  });

  test('its cards believe that it is on when the browser has an old list', async () => {
    window.ramsesExtras = { features: { ramses_debugger: false, hvac_fan_card: false } };
    useDebuggerContribution();
    await open();
    expect(window.ramsesExtras.features.ramses_debugger).toBe(false);
    await click(box('Debugger'));
    expect(window.ramsesExtras.features).toEqual({ ramses_debugger: true, hvac_fan_card: false });
  });
});

describe('The Device Simulator contribution', () => {
  let create;
  let defaultGet;
  let made;

  beforeEach(() => {
    made = [];
    defaultGet = customElements.get.getMockImplementation();
    customElements.get.mockImplementation((name) =>
      name?.startsWith('device-simulator-') ? class {} : defaultGet(name)
    );
    const real = document.createElement.bind(document);
    create = jest.spyOn(document, 'createElement').mockImplementation((name) => {
      if (!name.startsWith('device-simulator-')) return real(name);
      const el = real('div');
      el.id = name;
      el.getDefaultConfig = () => ({});
      el.setConfig = jest.fn();
      made.push(el);
      return el;
    });
    tree.panel_contributions = [SIMULATOR_PANEL];
    useSimulatorContribution();
  });

  afterEach(() => {
    customElements.get.mockImplementation(defaultGet);
    create.mockRestore();
  });

  test('its overview box does not fall back to gateway rows', async () => {
    await open();
    expect(rows('Simulator')).toEqual([]);
  });

  test('a contribution with one page does not repeat it as a second tab level', async () => {
    const part = simulatorPanelModule.panelContribution.parts[0];
    window.ramsesExtras.featureModules['device_simulator/panel-contribution.js'] = {
      panelContribution: {
        ...simulatorPanelModule.panelContribution,
        parts: [{ ...part, pages: [part.pages[0]] }],
      },
    };
    await open();
    expect(parts().at(-1)).toBe('Simulator');

    await click(box('Simulator'));
    expect(inner()).toEqual([]);
    expect($('#feature-slot').firstElementChild.id).toBe('device-simulator-profiles-card');
  });

  test('connects a contribution card before giving it hass', async () => {
    const connectedWhenHass = [];
    const originalCreate = create.getMockImplementation();
    create.mockImplementation((tag) => {
      const el = originalCreate(tag);
      if (tag === 'device-simulator-profiles-card') {
        Object.defineProperty(el, 'hass', {
          configurable: true,
          set() {
            connectedWhenHass.push(el.isConnected);
          },
        });
      }
      return el;
    });

    await open();
    await click(box('Simulator'));

    expect(connectedWhenHass).toContain(true);
  });

  test('does not give a disconnected contribution card hass before it can resume', async () => {
    const connectedWhenHass = [];
    const originalCreate = create.getMockImplementation();
    create.mockImplementation((tag) => {
      const el = originalCreate(tag);
      if (tag === 'device-simulator-profiles-card') {
        Object.defineProperty(el, 'hass', {
          configurable: true,
          set() {
            connectedWhenHass.push(el.isConnected);
          },
        });
      }
      return el;
    });

    await open();
    await click(box('Simulator'));
    connectedWhenHass.length = 0;
    await click($('.parts [data-tab="overview"]'));
    expect(made[0].isConnected).toBe(false);

    panel.hass = hass;
    await wait();
    expect(connectedWhenHass).toEqual([]);

    await click(box('Simulator'));
    expect(connectedWhenHass).toContain(true);
    expect(connectedWhenHass).not.toContain(false);
  });

  test('mounts separate unconfigured section cards on its shell pages', async () => {
    await open();
    await click(box('Simulator'));
    expect(inner()).toEqual([
      'simulator-profiles',
      'simulator-scenarios',
      'simulator-options',
      'simulator-devices',
      'simulator-events',
    ]);
    expect(innerNames()).toEqual(['Profiles', 'Scenarios', 'Options', 'Devices', 'Events']);
    expect(made.length).toBe(1);
    expect(made[0].id).toBe('device-simulator-profiles-card');
    expect(made[0].setConfig).toHaveBeenLastCalledWith({});

    const tab = (name) => $(`nav:not(.parts) [data-tab="${name}"]`);
    await click(tab('simulator-scenarios'));
    expect(made.length).toBe(2);
    expect(made[1].id).toBe('device-simulator-scenarios-card');
    expect($('#feature-slot').firstElementChild).toBe(made[1]);
    expect(made[1].setConfig).toHaveBeenLastCalledWith({});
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
  const PAGES = ['overview', 'home', 'ventilation', 'devices', 'log', 'settings'];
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
    expect(boxes().length).toBe(4);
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
      subscribeMessage: jest.fn(async (fn, msg) => {
        if (msg.type === 'ramses_extras/ramses_rf_ui/gateways/packets') packet = fn;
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
    const beats = connection.subscribeMessage.mock.calls.filter(
      ([, msg]) => msg.type === 'ramses_extras/ramses_rf_ui/gateways/packets'
    );
    expect(beats).toHaveLength(1);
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
    expect($('.parts [data-tab="devices"] .to-accept').textContent).toBe('1');
    expect(rows('Devices')).toContainEqual(['New devices', '1', 'new']);
    panel._setTab('devices');
    await wait();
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

  test('their health problems are on their line, and not on Devices', async () => {
    scan.devices.push(
      inSchema('18:000001', { weak_signal: 'RSSI <i>"-97"</i>', name_mismatch: 'Other name' }),
      inSchema('18:000002', { status: 'lost', name_mismatch: 'Other name' })
    );
    await open();
    const chips = (id) => [...below(id).querySelectorAll('.chip.warn')].map(words);
    expect(chips('18:000001')).toEqual(['Weak signal', 'Name mismatch']);
    expect(below('18:000001').querySelector('.chip').title).toBe('RSSI <i>"-97"</i>');
    expect(chips('18:000002')).toEqual(['Lost', 'Name mismatch']);
    // What can be done is behind Actions, like all else.
    expect(buttons(below('18:000001'))).toEqual([]);
    await click(more());
    expect(chips('18:000001').length).toBe(2);
    expect(buttons(below('18:000001'))).toEqual(['Suppress', 'Dismiss', 'Disable', 'Remove']);
    expect(buttons(below('18:000002'))).not.toContain('Dismiss');
    await click(button(below('18:000001'), 'Dismiss'));
    expect(hass.callWS).toHaveBeenCalledWith({
      type: `${WS}/health/weak_signal`,
      device_id: '18:000001',
      action: 'dismiss',
    });
    expect(rows('Devices').map(([name]) => name)).not.toContain('Problems');
    await click(box('Devices'));
    expect(words($('[data-filter="problems"]'))).toBe('problems 0');

    small = true;
    await open();
    // Each once, also when both have it.
    expect(rows('Gateways').at(-1)).toEqual(['Health', 'Weak signal, Name mismatch, Lost', 'warn']);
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
    // The settings have one of their own.
    const made = [];
    window.ResizeObserver = class {
      constructor(resized) {
        Object.assign(this, { resized, watched: [] });
        made.push(this);
      }
      observe(el) {
        this.watched.push(el);
      }
      disconnect() {
        this.watched.length = 0;
      }
    };
    await open();
    const { watched, resized } = made.find((one) => one.watched.length);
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
      expect(boxes()).toEqual(['Devices', 'Heating', 'Ventilation', 'Gateways', 'Debugger']);
      expect(rows('Gateways')).toEqual([
        ['Gateways', '2'],
        ['Status', 'all connected', 'good'],
        ['New gateways', '1', 'new'],
      ]);
      // The list of the devices does not have it.
      expect(rows('Devices')).toContainEqual(['New devices', '1', 'new']);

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
      expect(boxes().length).toBe(5);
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
      expect(boxes().length).toBe(4);
      bar().scrollTop = 40;
      small = true;
      for (const changed of screenChanged) changed();
      expect($$('.gateway-bar').length).toBe(0);
      // Nothing of it is left to draw.
      panel._refreshBar();
      expect($$('.gateway-bar').length).toBe(0);
    });
  });
});

test('it is the one page: the class it is made from is none by itself', async () => {
  await open();
  const { RamsesRfUiPanel } =
    await import('../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-panel.js');
  expect(panel).toBeInstanceOf(RamsesRfUiPanel);
  expect(customElements.get('ramses-rf-ui-panel')).toBeUndefined();
  expect(customElements.get('ramses-extras-panel')).toBe(panel.constructor);
});

describe('The page it opens on', () => {
  const choices = () => [...openOn().options].map((o) => o.text);
  const chosen = () => openOn().selectedOptions[0].text;
  const pick = async (name) => {
    await openPanelUi();
    openOn().value = [...openOn().options].find((o) => o.text === name).value;
    openOn().dispatchEvent(new window.Event('change'));
  };
  const LAST = 'The page I used last';

  test('the overview, whatever was used last', async () => {
    await open();
    expect(boxes().length).toBe(3);
    await click(box('Ventilation'));
    await open();
    expect(boxes().length).toBe(3);
  });

  test('one of the parts that are there', async () => {
    tree.debugger = { errors: 0, warnings: 0, messages: 1 };
    await open();
    await openPanelUi();
    expect(choices()).toEqual(['Overview', 'Devices', 'Heating', 'Ventilation', 'Debugger', LAST]);
    expect(chosen()).toBe('Overview');
    await click(gear());

    for (const [name, tab] of [
      ['Heating', 'home'],
      ['Ventilation', 'ventilation'],
      ['Devices', 'devices'],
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
      await openPanelUi();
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
    expect(boxes()).toEqual(['Devices', 'Heating', 'Ventilation']);
    await openPanelUi();
    expect(choices()).not.toContain('Debugger');
    expect(chosen()).toBe('Overview');

    // Turned on in the settings that are open: it can be picked there.
    const select = openOn();
    const [first] = select.options;
    panel._refresh();
    // The same: an open list stays open.
    expect(select.options[0] === first).toBe(true);
    tree.debugger = { errors: 0, warnings: 0, messages: 1 };
    panel._settingsSaved();
    await wait(1100);
    expect(openOn() === select).toBe(true);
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
    expect(boxes().length).toBe(4);
  });

  test('the page used last, once the user asks for that', async () => {
    await open();
    await pick(LAST);
    await click($('.parts [data-tab="devices"]'));
    await open();
    expect($('.parts .on').dataset.tab).toBe('devices');
    await openPanelUi();
    expect(chosen()).toBe(LAST);

    // Not the settings: the page before them.
    await open();
    expect($('.parts .on').dataset.tab).toBe('devices');

    await pick('Overview');
    await click($('.parts [data-tab="ventilation"]'));
    await open();
    expect(boxes().length).toBe(3);
  });

  test('a page of a shell part, like the fan cards, counts as well', async () => {
    tree.ventilation_card = {
      feature_id: 'hvac_fan_card',
      element: 'hvac-fan-card',
      module: 'hvac-fan-card.js',
    };
    await open();
    await pick(LAST);
    await click($('.parts [data-tab="ventilation"]'));
    await click($('nav:not(.parts) [data-tab="ventilation-cards"]'));
    expect(window.history.state.ramsesRfUiTab).toBe('ventilation-cards');
    await open();
    expect(window.history.state.ramsesRfUiTab).toBe('ventilation-cards');
    expect(words($('nav:not(.parts) .on'))).toBe('Fan cards');
  });

  test('the overview is a page too', async () => {
    await open();
    await click(box('Ventilation'));
    // The next visit starts, and stays, on the overview.
    await open();
    await pick(LAST);
    await open();
    expect(boxes().length).toBe(3);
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
    expect($('.parts .on').dataset.tab).toBe('devices');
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
    expect(boxes().length).toBe(3);
    await openPanelUi();
    expect(chosen()).toBe('Overview');
    await open({ hash: '#gateways' });
    expect(boxes().length).toBe(3);
  });

  test('the overview when the page used last is gone', async () => {
    await open();
    await pick(LAST);
    await click($('.parts [data-tab="ventilation"]'));
    tree.ventilation = [];
    await open();
    expect(boxes()).toEqual(['Devices', 'Heating']);
  });

  test('a link to the ventilation works at the first visit too', async () => {
    window.localStorage.removeItem('ramses_cc.tree');
    await open({ hash: '#ventilation' });
    expect(words($('.parts .on'))).toContain('Ventilation');
    expect($('.fan-system')).not.toBeNull();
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

describe('The change subscription of the ramses_cc entry', () => {
  const asConnection = (fn) => ({
    subscribeMessage: jest.fn(async (callback) => {
      fn.callback = callback;
      return fn.unsubscribe;
    }),
  });

  test('a change of the schema or the options loads anew, ahead of the timer', async () => {
    await open();
    const ws = [];
    panel._hass = { ...hass, callWS: jest.fn(async (m) => (ws.push(m.type), {})) };
    const conn = { callback: null, unsubscribe: jest.fn() };
    const connection = asConnection(conn);
    panel.hass = { ...hass, connection, callWS: panel._hass.callWS };
    await wait(1100);
    // Subscribed once, for the changes of the ramses_cc entry.
    const calls = connection.subscribeMessage.mock.calls.filter(
      ([, msg]) => msg.type === 'ramses_extras/ramses_rf_ui/systems/changes'
    );
    expect(calls).toHaveLength(1);
    // The push loads anew: the tree and the devices are asked for.
    ws.length = 0;
    conn.callback({ changed: ['schema'] });
    await wait(100);
    expect(ws).toContain('ramses_extras/ramses_rf_ui/systems/tree');
    expect(ws).toContain('ramses_extras/ramses_rf_ui/discovery/devices');
  });

  test('a failed ask is tried again at the next load', async () => {
    await open();
    let tries = 0;
    const connection = {
      subscribeMessage: jest.fn(async (callback, msg) => {
        if (msg.type !== 'ramses_extras/ramses_rf_ui/systems/changes') return jest.fn();
        tries += 1;
        if (tries === 1) throw new Error('not there yet');
        return jest.fn();
      }),
    };
    panel.hass = { ...hass, connection };
    await wait(100);
    expect(tries).toBe(1);
    // The retry comes with the next load, not at once.
    await panel._load();
    expect(tries).toBe(2);
  });

  test('leaving the panel unsubscribes', async () => {
    await open();
    const conn = { callback: null, unsubscribe: jest.fn() };
    const connection = asConnection(conn);
    panel.hass = { ...hass, connection };
    await wait(100);
    panel.disconnectedCallback();
    await wait(100);
    expect(conn.unsubscribe).toHaveBeenCalled();
  });
});
