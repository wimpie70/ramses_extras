/**
 * Tests for the Ventilation tab and the Gateways page of the RAMSES RF UI panel:
 * the fan cards with their airflow and areas blocks, the tab visibility
 * by what the systems tree has, and the zoomed hvac-fan-card view.
 */

import { describe, expect, jest, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';
import {
  renderVentilation,
  fanZoomView,
  ventilationFanCardsPage,
} from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-home.js';

const [FAN, FAN2, REM, CO2] = ['32:155617', '32:200000', '37:168270', '29:099990'];

const controlRows = () => [
  {
    feature_id: 'humidity_control',
    label: 'Dehumidify',
    boost_label: 'Humidity boost',
    switch_prefix: 'switch.dehumidify_32_155617',
    active_prefix: 'binary_sensor.dehumidifying_active_32_155617',
    trigger_prefixes: ['binary_sensor.dehumidifying_active_32_155617'],
    knob_prefixes: [
      'number.relative_humidity_minimum_32_155617',
      'number.relative_humidity_maximum_32_155617',
    ],
    knob_kind: 'pct-range',
  },
  {
    feature_id: 'co2_control',
    label: 'CO2 control',
    boost_label: 'CO2 boost',
    switch_prefix: 'switch.co2_control_32_155617',
    active_prefix: 'binary_sensor.co2_active_32_155617',
    trigger_prefixes: ['sensor.co2_zone_status_32_155617'],
    knob_prefixes: ['number.co2_threshold_32_155617'],
    knob_kind: 'ppm',
  },
  {
    feature_id: 'temp_control',
    label: 'Temp control',
    boost_label: 'Temperature boost',
    switch_prefix: 'switch.temp_control_32_155617',
    active_prefix: 'binary_sensor.temp_control_active_32_155617',
    trigger_prefixes: ['sensor.temp_control_status_32_155617'],
    knob_prefixes: ['select.temp_control_desired_speed_32_155617'],
    knob_kind: 'select',
  },
];

/** A fan node as the systems tree has it. */
const fan = (extra = {}) => ({
  id: FAN,
  type: 'FAN',
  learned: false,
  accepted: true,
  scheme: 'orcon',
  bound_remote: REM,
  schema_name: 'Attic fan',
  faked: false,
  weak_signal: null,
  entities: [
    'sensor.32_155617_indoor_temp',
    'sensor.32_155617_outdoor_temp',
    'sensor.32_155617_supply_temp',
    'sensor.32_155617_exhaust_temp',
    'sensor.32_155617_indoor_humidity',
    'sensor.32_155617_fan_mode',
    'binary_sensor.32_155617_bypass_position',
    'sensor.fan_control_mode_32_155617',
  ],
  remotes: [
    {
      id: REM,
      type: 'REM',
      role: 'remote',
      schema_name: 'Bedroom remote',
      entities: [],
      bound_command: true,
    },
  ],
  sensors: [{ id: CO2, type: 'CO2', role: 'sensor', schema_name: '', entities: [] }],
  areas: [],
  control: null,
  control_rows: controlRows(),
  ...extra,
});

const AREA_CONTROL = {
  feature_id: 'sensor_control',
  label: 'sensor_control',
  set_enabled_command: 'ramses_extras/sensor_control/set_area_enabled',
};

const state = (entity_id, st, attributes = {}) => ({
  entity_id,
  state: st,
  attributes,
});

const hass = {
  states: {
    'sensor.32_155617_indoor_temp': state('sensor.32_155617_indoor_temp', '21.4', {
      device_class: 'temperature',
    }),
    'sensor.32_155617_outdoor_temp': state('sensor.32_155617_outdoor_temp', '4.2', {
      device_class: 'temperature',
    }),
    'sensor.32_155617_supply_temp': state('sensor.32_155617_supply_temp', '18.9', {
      device_class: 'temperature',
    }),
    'sensor.32_155617_exhaust_temp': state('sensor.32_155617_exhaust_temp', '20.1', {
      device_class: 'temperature',
    }),
    'sensor.32_155617_indoor_humidity': state('sensor.32_155617_indoor_humidity', '45'),
    'sensor.32_155617_fan_mode': state('sensor.32_155617_fan_mode', 'auto'),
    'binary_sensor.32_155617_bypass_position': state(
      'binary_sensor.32_155617_bypass_position',
      'off'
    ),
    'sensor.fan_control_mode_32_155617': state(
      'sensor.fan_control_mode_32_155617',
      'auto_by_extras'
    ),
  },
  devices: {},
  entities: {},
  user: { is_admin: true },
};

const treeOf = (fans, extra = {}) => ({
  systems: [],
  ventilation: fans,
  gateways: [],
  other_devices: [],
  device_names: {},
  ventilation_card: {
    feature_id: 'hvac_fan_card',
    element: 'hvac-fan-card',
    module: 'hvac-fan-card.js',
  },
  ...extra,
});

const render = (fans, opts = {}, hassObj = hass) => {
  const box = document.createElement('div');
  box.innerHTML = renderVentilation(hassObj, treeOf(fans), null, 'all', opts);
  return box;
};

describe('renderVentilation', () => {
  test('a fan card: name, id, scheme and the zoom button', () => {
    const box = render([fan()], { zoomEnabled: true });
    const text = box.textContent;
    expect(text).toContain('Attic fan');
    expect(text).toContain(FAN);
    expect(box.querySelector('.chip').textContent).toBe('orcon');
    expect(box.querySelector(`[data-zoom-fan="${FAN}"]`)).not.toBeNull();
    expect(box.querySelector('.dtype.big-type').textContent).toBe('FAN');
  });

  test('no zoom button when the fan card feature is off', () => {
    expect(render([fan()], { zoomEnabled: false }).querySelector('[data-zoom-fan]')).toBeNull();
  });

  test('the control chip sits in the title line, not in the header stats', () => {
    const box = render([fan()]);
    const ctrlLine = box.querySelector('.system-title .fan-ctrl-line');
    expect(ctrlLine).not.toBeNull();
    expect(ctrlLine.textContent).toContain('Extras auto');
    expect(ctrlLine.textContent).toContain(FAN);
    const stats = box.querySelector('.system-head .stats');
    expect(stats.textContent).not.toContain('Extras auto');
  });

  test('no view toggle in the summary: the fan cards are a page of the panel', () => {
    expect(render([fan()], { zoomEnabled: true }).querySelector('[data-fan-view]')).toBeNull();
    expect(render([fan()], { zoomEnabled: true }).querySelector('[data-fan-slot]')).toBeNull();
  });

  test('the Fan cards page: slots instead of the summary blocks', () => {
    const box = document.createElement('div');
    box.innerHTML = ventilationFanCardsPage(hass, treeOf([fan()]), 'all');
    expect(box.querySelector(`[data-fan-slot="${FAN}"]`)).not.toBeNull();
    expect(box.querySelector('.fan-system')).toBeNull();
  });

  test('the Fan cards page: one slot per fan, all of them in a row', () => {
    const other = fan({ id: '32:999999', schema_name: 'Other fan' });
    const box = document.createElement('div');
    box.innerHTML = ventilationFanCardsPage(hass, treeOf([fan(), other]), 'all');
    const slots = [...box.querySelectorAll('.fan-cards-row [data-fan-slot]')].map(
      (s) => s.dataset.fanSlot
    );
    expect(slots).toEqual([FAN, '32:999999']);
  });

  test('the Fan cards page shares the fan picker of the summary', () => {
    const other = fan({ id: '32:999999', schema_name: 'Other fan' });
    const box = document.createElement('div');
    box.innerHTML = ventilationFanCardsPage(hass, treeOf([fan(), other]), '32:999999');
    expect(box.querySelectorAll('[data-fan]')).toHaveLength(3);
    const slots = [...box.querySelectorAll('[data-fan-slot]')].map((s) => s.dataset.fanSlot);
    expect(slots).toEqual(['32:999999']);
  });

  test('the airflow block shows the temperatures, humidity and bypass', () => {
    const box = render([fan()]);
    const rows = [...box.querySelectorAll('.air-block .air-row')].map((r) =>
      r.textContent.replace(/\s+/g, ' ').trim()
    );
    expect(rows).toContain('Supply18.9°');
    expect(rows).toContain('Exhaust20.1°');
    expect(rows).toContain('Indoor21.4°');
    expect(rows).toContain('Outdoor4.2°');
    expect(rows).toContain('Indoor RH45%');
    expect(rows.some((r) => r.startsWith('Bypass'))).toBe(true);
  });

  test('rows without an entity are left out of the airflow block', () => {
    const f = fan({ entities: ['sensor.32_155617_indoor_temp'] });
    const box = render([f]);
    const text = box.querySelector('.air-block').textContent;
    expect(text).toContain('Indoor');
    expect(text).not.toContain('Supply');
    expect(text).not.toContain('Bypass');
  });

  test('no airflow block at all without any of its entities', () => {
    const f = fan({ entities: [] });
    expect(render([f]).querySelector('.air-block')).toBeNull();
  });

  test('the control chip: extras auto mode', () => {
    const box = render([fan()]);
    const chips = [...box.querySelectorAll('.system-head .chip')].map((c) => c.textContent);
    expect(chips).toContain('Extras auto');
  });

  test('the control chip: manual override and boost win over the mode', () => {
    const manual = fan({ control: { manual_override_active: true, active_demands: [] } });
    expect(render([manual]).textContent).toContain('Manual');
    const boost = fan({
      control: {
        manual_override_active: false,
        winning_demand: { feature_id: 'humidity_control', reason: 'high_humidity' },
        active_demands: [{ feature_id: 'humidity_control', reason: 'high_humidity' }],
      },
    });
    expect(render([boost]).textContent).toContain('Humidity boost');
  });

  test('the fan speed shows in the header stats', () => {
    const box = render([fan()]);
    const stat = [...box.querySelectorAll('.stat')].find((s) => s.textContent.includes('Fan'));
    expect(stat.textContent).toContain('auto');
  });

  test('the command channel remote is marked, and rename in edit mode', () => {
    const box = render([fan()], { editable: true });
    expect(box.textContent).toContain('command channel');
    expect(box.textContent).toContain('Bedroom remote');
    expect(box.querySelector(`[data-rename-device="${REM}"]`)).not.toBeNull();
    expect(box.querySelector(`[data-rename-device="${FAN}"]`)).not.toBeNull();
  });

  test('no rename buttons where it is not editable', () => {
    expect(render([fan()]).querySelector('[data-rename-device]')).toBeNull();
  });

  test('the areas block: live values, active highlight and control note', () => {
    const hassAreas = {
      ...hass,
      states: {
        ...hass.states,
        'sensor.living_temp': state('sensor.living_temp', '20.5', {
          device_class: 'temperature',
        }),
        'sensor.living_rh': state('sensor.living_rh', '61'),
      },
    };
    const f = fan({
      areas: [
        {
          area_id: 'living',
          source_id: 'living',
          label: 'Living room',
          enabled: true,
          temperature_entity: 'sensor.living_temp',
          humidity_entity: 'sensor.living_rh',
          area_co2_enabled: false,
          co2_entity: null,
        },
      ],
      control: {
        control_mode: 'auto_by_extras',
        resolved_command: 'high',
        winning_demand: { feature_id: 'humidity_control', reason: 'high_humidity' },
        active_demands: [
          { feature_id: 'humidity_control', source_id: 'living', reason: 'high_humidity' },
        ],
      },
    });
    const box = render([f], {}, hassAreas);
    const row = box.querySelector('.area-active');
    expect(row).not.toBeNull();
    expect(row.textContent).toContain('Living room');
    expect(row.textContent).toContain('20.5°');
    expect(row.textContent).toContain('61%');
    expect(box.textContent).toContain('high humidity');
  });

  test('a picker only when there is more than one fan', () => {
    expect(render([fan()]).querySelector('[data-fan]')).toBeNull();
    const two = render([fan(), fan({ id: FAN2, schema_name: 'Flat fan' })]);
    expect(two.querySelectorAll('[data-fan]')).toHaveLength(3);
    expect(two.textContent).toContain('All fans');
  });

  test('one fan picked: only its card', () => {
    const box = document.createElement('div');
    box.innerHTML = renderVentilation(
      hass,
      treeOf([fan(), fan({ id: FAN2, schema_name: 'Flat fan' })]),
      null,
      FAN2,
      {}
    );
    // Only its card: the picker still names both fans.
    const cards = [...box.querySelectorAll('.fan-system .system-name')].map((n) => n.textContent);
    expect(cards).toHaveLength(1);
    expect(cards[0]).toContain('Flat fan');
  });

  test('the empty states', () => {
    const box = document.createElement('div');
    box.innerHTML = renderVentilation(hass, treeOf([]), null, 'all', {});
    expect(box.textContent).toContain('No ventilation system found yet');
    box.innerHTML = renderVentilation(hass, null, null, 'all', {});
    expect(box.textContent).toContain('Loading');
    box.innerHTML = renderVentilation(hass, treeOf([]), 'Broken', 'all', {});
    expect(box.textContent).toContain('Broken');
  });
});

describe('fanZoomView', () => {
  test('an overlay with a close button on a wide view', () => {
    const box = document.createElement('div');
    box.innerHTML = fanZoomView(hass, fan(), { narrow: false });
    expect(box.querySelector('.fan-zoom-overlay')).not.toBeNull();
    expect(box.querySelector('[data-close-zoom]')).not.toBeNull();
    expect(box.querySelector('#fan-zoom-slot')).not.toBeNull();
    expect(box.textContent).toContain('Attic fan');
  });

  test('inline with a back button on a narrow view', () => {
    const box = document.createElement('div');
    box.innerHTML = fanZoomView(hass, fan(), { narrow: true });
    expect(box.querySelector('.fan-zoom-overlay')).toBeNull();
    expect(box.textContent).toContain('Back to ventilation');
    expect(box.querySelector('#fan-zoom-slot')).not.toBeNull();
  });
});

/** A panel drawn in a real element: the suite setup mocks the shadow root. */
const panelWith = (tab, tree, narrow = false) => {
  const Panel = customElements.get('ramses-extras-panel');
  const panel = new Panel();
  const root = document.createElement('div');
  document.body.append(root);
  root.getElementById = (id) => root.querySelector(`#${id}`);
  panel.shadowRoot = root;
  panel._tab = tab;
  panel._narrow = narrow;
  panel._hass = { ...hass, callWS: jest.fn().mockResolvedValue({}) };
  panel._tree = tree;
  panel._data = { devices: [] };
  panel._render();
  return { panel, root };
};

const partsIn = (root) =>
  [...root.querySelectorAll('nav.parts [data-tab]')].map((b) => b.dataset.tab);

describe('panel tab visibility', () => {
  const heating = {
    id: '01:145038',
    type: 'CTL',
    main: true,
    schema_name: '',
    entities: [],
    devices: [],
    dhw: null,
    zones: [],
  };

  test('no Ventilation without fans', () => {
    const { root } = panelWith('home', treeOf([], { systems: [heating] }));
    expect(partsIn(root)).toEqual(['overview', 'devices', 'home']);
  });

  test('Ventilation appears with a fan, next to Heating', () => {
    const { root } = panelWith('home', treeOf([fan()], { systems: [heating] }));
    expect(partsIn(root)).toEqual(['overview', 'devices', 'home', 'ventilation']);
  });

  test('Heating is hidden in a ventilation-only house', () => {
    const { root } = panelWith('ventilation', treeOf([fan()]));
    expect(partsIn(root)).toEqual(['overview', 'devices', 'ventilation']);
  });

  test('Heating stays while the tree is not in yet', () => {
    const { root } = panelWith('home', null);
    expect(partsIn(root)).toContain('home');
  });

  test('a tab the tree has nothing for is left for the first shown one', () => {
    const { panel } = panelWith('home', treeOf([fan()]));
    expect(panel._tab).toBe('overview');
  });

  test('the gateways are in the bar, not in the heating', () => {
    const gw = {
      id: '18:001234',
      type: 'HGI',
      schema_name: '',
      entities: [],
      transport: 'mqtt',
      pool: { connected: true },
    };
    const tree = treeOf([fan()], { systems: [heating], gateways: [gw] });
    const { root } = panelWith('home', tree);
    expect(root.querySelector('.gateway-bar').textContent).toContain('18:001234');
    expect(root.querySelector('main').textContent).not.toContain('18:001234');
  });

  test('a disconnected gateway is red in the bar', () => {
    const gw = (id, connected) => ({
      id,
      type: 'HGI',
      schema_name: '',
      entities: [],
      pool: { connected },
    });
    const tree = treeOf([], {
      systems: [heating],
      gateways: [gw('18:000001', true), gw('18:000002', false)],
    });
    const { root } = panelWith('home', tree);
    const links = [...root.querySelectorAll('.gateway-bar li')].map((li) => {
      const chip = li.querySelector('.chip.good, .chip.bad');
      return [li.querySelector('.mono').textContent, chip.className, chip.textContent];
    });
    expect(links).toEqual([
      ['18:000001', 'chip good', 'connected'],
      ['18:000002', 'chip bad', 'not connected'],
    ]);
  });
});

describe('the page of the gateways, on a small screen', () => {
  const gw = {
    id: '18:001234',
    type: 'HGI',
    schema_name: '',
    entities: [],
    transport: 'mqtt',
    active: true,
    pool: { connected: true, pkts_received: 42 },
  };
  const page = (gateways, is_admin) => {
    const tree = treeOf([fan()], { gateways });
    const { panel, root } = panelWith('gateways', tree);
    const services = { ramses_cc: { force_update: {} } };
    panel._hass = { ...panel._hass, user: { is_admin }, services };
    panel._render();
    return root.querySelector('main');
  };

  beforeEach(() => {
    window.matchMedia = () => ({ matches: true, addEventListener() {}, removeEventListener() {} });
  });
  afterEach(() => {
    delete window.matchMedia;
  });

  test('the gateways, with the actions for who may use them', () => {
    const main = page([gw], true);
    expect(main.textContent).toContain('18:001234');
    expect(main.textContent).toContain('MQTT');
    expect(main.textContent).toContain('42 packets');
    expect(main.querySelector('[data-gateway-action="force_update"]')).not.toBeNull();
  });

  test('no actions for others, and the empty state', () => {
    const main = page([gw], false);
    expect(main.textContent).toContain('18:001234');
    expect(main.querySelector('[data-gateway-action]')).toBeNull();
    expect(page([], true).textContent).toContain('No gateway found yet');
  });
});

describe('panel zoom', () => {
  test('the zoom opens as an overlay on a wide view', async () => {
    const { panel, root } = panelWith('ventilation', treeOf([fan()]));
    root.querySelector(`[data-zoom-fan="${FAN}"]`).click();
    await Promise.resolve();
    expect(panel._zoomFan).toBe(FAN);
    expect(root.querySelector('.fan-zoom-overlay')).not.toBeNull();
    expect(root.querySelector('#fan-zoom-slot')).not.toBeNull();
  });

  test('inline with a back button on a narrow view', async () => {
    const { root } = panelWith('ventilation', treeOf([fan()]), true);
    root.querySelector(`[data-zoom-fan="${FAN}"]`).click();
    await Promise.resolve();
    expect(root.querySelector('.fan-zoom-overlay')).toBeNull();
    expect(root.textContent).toContain('Back to ventilation');
    // The overview is replaced, not covered.
    expect(root.querySelector('.fan-system')).toBeNull();
  });

  test('closing zooms back out, and a tab switch lets it go', async () => {
    const { panel, root } = panelWith('ventilation', treeOf([fan()]));
    root.querySelector(`[data-zoom-fan="${FAN}"]`).click();
    await Promise.resolve();
    root.querySelector('[data-close-zoom]').click();
    expect(panel._zoomFan).toBeNull();
    expect(root.querySelector('.fan-zoom-overlay')).toBeNull();

    root.querySelector(`[data-zoom-fan="${FAN}"]`).click();
    await Promise.resolve();
    panel._showTab('devices');
    expect(panel._zoomFan).toBeNull();
  });

  test('a fan that leaves the tree does not stay zoomed in', async () => {
    const { panel } = panelWith('ventilation', treeOf([fan()]));
    panel._zoomFan = FAN;
    panel._tree = treeOf([]);
    panel._render();
    expect(panel._zoomFan).toBeNull();
  });
});

describe('panel fan-cards view', () => {
  // jsdom's custom elements are too flaky for a real hvac-fan-card stub:
  // fake the registry lookup, and the element as a plain div with setConfig.
  let origCreate, origGet;
  beforeEach(() => {
    origCreate = document.createElement.bind(document);
    jest.spyOn(document, 'createElement').mockImplementation((tag, ...rest) => {
      // The real tag: without a registry definition jsdom makes an
      // unknown element, which is fine for mounting and querying.
      const el = origCreate(tag, ...rest);
      if (tag === 'hvac-fan-card' || tag === 'test-fan-card') {
        el.setConfig = function (config) {
          this.config = config;
        };
      }
      return el;
    });
    origGet = customElements.get.bind(customElements);
    jest
      .spyOn(customElements, 'get')
      .mockImplementation((name) =>
        name === 'hvac-fan-card' || name === 'test-fan-card' ? class {} : origGet(name)
      );
  });
  afterEach(() => {
    jest.restoreAllMocks();
  });

  test('the Fan cards page is a page of the ventilation part in the nav row', async () => {
    const { root } = panelWith('ventilation', treeOf([fan()]));
    const buttons = [...root.querySelectorAll('nav:not(.parts) [data-tab]')];
    expect(buttons.map((b) => b.dataset.tab)).toEqual(['ventilation', 'ventilation-cards']);
    expect(buttons[0].textContent).toContain('Summary');
    expect(buttons[1].textContent).toContain('Fan cards');
  });

  test('no Fan cards page when the fan card feature is off', async () => {
    const tree = treeOf([fan()]);
    delete tree.ventilation_card;
    const { root } = panelWith('ventilation', tree);
    expect(root.querySelector('[data-tab="ventilation-cards"]')).toBeNull();
  });

  test('the Fan cards page shows slots; the summary keeps its blocks', async () => {
    const { root } = panelWith('ventilation-cards', treeOf([fan()]));
    await Promise.resolve();
    expect(root.querySelector(`[data-fan-slot="${FAN}"]`)).not.toBeNull();
    expect(root.querySelector('.fan-system')).toBeNull();

    const summary = panelWith('ventilation', treeOf([fan()]));
    expect(summary.root.querySelector('.fan-system')).not.toBeNull();
    expect(summary.root.querySelector('[data-fan-slot]')).toBeNull();
  });

  test('the element and module come from the feature-owned manifest', async () => {
    const tree = treeOf([fan()], {
      ventilation_card: {
        feature_id: 'test_card_feature',
        element: 'test-fan-card',
        module: 'test-fan-card.js',
      },
    });
    const { root } = panelWith('ventilation-cards', tree);
    await Promise.resolve();
    const card = root.querySelector(`[data-fan-slot="${FAN}"] test-fan-card`);
    expect(card).not.toBeNull();
    expect(card.config).toEqual({ device_id: FAN });
  });

  test('a live hvac-fan-card is mounted in the slot, with config and hass', async () => {
    const { panel, root } = panelWith('ventilation-cards', treeOf([fan()]));
    await Promise.resolve();
    const card = root.querySelector(`[data-fan-slot="${FAN}"] hvac-fan-card`);
    expect(card).not.toBeNull();
    expect(card.config).toEqual({ device_id: FAN });
    expect(card.hass).toBe(panel._hass);
  });

  test('the card element survives a redraw: moved, not replaced', async () => {
    const { panel, root } = panelWith('ventilation-cards', treeOf([fan()]));
    await Promise.resolve();
    const before = root.querySelector(`[data-fan-slot="${FAN}"] hvac-fan-card`);
    panel._render();
    await Promise.resolve();
    const after = root.querySelector(`[data-fan-slot="${FAN}"] hvac-fan-card`);
    expect(after).toBe(before);
  });

  test('a fan that leaves the tree lets its card go', async () => {
    const { panel, root } = panelWith('ventilation-cards', treeOf([fan()]));
    await Promise.resolve();
    expect(panel._fanCardEls[FAN]).not.toBeUndefined();
    panel._tree = treeOf([]);
    panel._render();
    await Promise.resolve();
    expect(panel._fanCardEls?.[FAN]).toBeUndefined();
  });
});

describe('airflow enrichment rows', () => {
  const fanWith = (entities, statesExtra) => {
    const rows = controlRows().filter((row) => entities.includes(row.switch_prefix));
    const f = fan({
      entities: [...fan().entities, ...entities],
      control_rows: rows,
    });
    const h = {
      ...hass,
      states: { ...hass.states, ...statesExtra },
    };
    return render([f], {}, h);
  };

  test('CO2 falls back to a sensor device when the fan does not report it', () => {
    const f = fan({
      entities: [...fan().entities, 'sensor.32_155617_co2_level'],
      sensors: [
        {
          id: CO2,
          type: 'CO2',
          role: 'sensor',
          schema_name: '',
          entities: ['sensor.29_099990_co2_level'],
        },
      ],
    });
    const h = {
      ...hass,
      states: {
        ...hass.states,
        'sensor.32_155617_co2_level': state('sensor.32_155617_co2_level', 'unknown'),
        'sensor.29_099990_co2_level': state('sensor.29_099990_co2_level', '420'),
      },
    };
    const box = render([f], {}, h);
    const co2row = box.querySelector('.air-row[data-more-info="sensor.29_099990_co2_level"]');
    expect(co2row).not.toBeNull();
    expect(co2row.textContent).toContain('420 ppm');
  });

  test('the fans own CO2 wins over a sensor device when it reports', () => {
    const f = fan({
      entities: [...fan().entities, 'sensor.32_155617_co2_level'],
      sensors: [
        {
          id: CO2,
          type: 'CO2',
          role: 'sensor',
          schema_name: '',
          entities: ['sensor.29_099990_co2_level'],
        },
      ],
    });
    const h = {
      ...hass,
      states: {
        ...hass.states,
        'sensor.32_155617_co2_level': state('sensor.32_155617_co2_level', '610'),
        'sensor.29_099990_co2_level': state('sensor.29_099990_co2_level', '420'),
      },
    };
    const box = render([f], {}, h);
    const airRows = [...box.querySelectorAll('.air-row')];
    expect(airRows.some((r) => r.dataset.moreInfo === 'sensor.32_155617_co2_level')).toBe(true);
    expect(airRows.some((r) => r.dataset.moreInfo === 'sensor.29_099990_co2_level')).toBe(false);
  });

  test('comfort temperature from param 0x75', () => {
    const box = fanWith(['number.32_155617_param_75'], {
      'number.32_155617_param_75': state('number.32_155617_param_75', '18.3'),
    });
    const row = box.querySelector('[data-more-info="number.32_155617_param_75"]');
    expect(row).not.toBeNull();
    expect(row.textContent).toContain('Comfort temp');
    expect(row.textContent).toContain('18.3');
  });

  test('filter remaining, and the dirty warning', () => {
    const box = fanWith(
      [
        'sensor.32_155617_filter_remaining',
        'sensor.fan_32_155617_filter_remaining',
        'binary_sensor.fan_32_155617_filter_dirty',
      ],
      {
        'sensor.32_155617_filter_remaining': state('sensor.32_155617_filter_remaining', '98', {
          unit_of_measurement: 'd',
        }),
        'sensor.fan_32_155617_filter_remaining': state(
          'sensor.fan_32_155617_filter_remaining',
          '66',
          { unit_of_measurement: '%' }
        ),
        'binary_sensor.fan_32_155617_filter_dirty': state(
          'binary_sensor.fan_32_155617_filter_dirty',
          'on'
        ),
      }
    );
    // The fan-owned days entity wins over the percent variant.
    const row = box.querySelector('[data-more-info="sensor.32_155617_filter_remaining"]');
    expect(row).not.toBeNull();
    expect(row.textContent).toContain('Filter');
    expect(row.classList.contains('air-warn')).toBe(true);
  });

  test('override timer only shows when minutes remain', () => {
    const withTimer = fanWith(['sensor.32_155617_remaining_mins'], {
      'sensor.32_155617_remaining_mins': state('sensor.32_155617_remaining_mins', '45'),
    });
    expect(withTimer.textContent).toContain('45 min left');
    const noTimer = fanWith(['sensor.32_155617_remaining_mins'], {
      'sensor.32_155617_remaining_mins': state('sensor.32_155617_remaining_mins', '0'),
    });
    expect(noTimer.textContent).not.toContain('min left');
  });
});

describe('control rows', () => {
  const CONTROL_ENTITIES = [
    'switch.dehumidify_32_155617',
    'binary_sensor.dehumidifying_active_32_155617',
    'number.relative_humidity_minimum_32_155617',
    'number.relative_humidity_maximum_32_155617',
    'switch.co2_control_32_155617',
    'binary_sensor.co2_active_32_155617',
    'number.co2_threshold_32_155617',
    'switch.temp_control_32_155617',
    'binary_sensor.temp_control_active_32_155617',
    'select.temp_control_desired_speed_32_155617',
  ];
  const CONTROL_STATES = {
    'switch.dehumidify_32_155617': state('switch.dehumidify_32_155617', 'on'),
    'binary_sensor.dehumidifying_active_32_155617': state(
      'binary_sensor.dehumidifying_active_32_155617',
      'on'
    ),
    'number.relative_humidity_minimum_32_155617': state(
      'number.relative_humidity_minimum_32_155617',
      '40'
    ),
    'number.relative_humidity_maximum_32_155617': state(
      'number.relative_humidity_maximum_32_155617',
      '60'
    ),
    'switch.co2_control_32_155617': state('switch.co2_control_32_155617', 'off'),
    'binary_sensor.co2_active_32_155617': state('binary_sensor.co2_active_32_155617', 'off'),
    'number.co2_threshold_32_155617': state('number.co2_threshold_32_155617', '800'),
    'switch.temp_control_32_155617': state('switch.temp_control_32_155617', 'on'),
    'binary_sensor.temp_control_active_32_155617': state(
      'binary_sensor.temp_control_active_32_155617',
      'off'
    ),
    'select.temp_control_desired_speed_32_155617': state(
      'select.temp_control_desired_speed_32_155617',
      'medium'
    ),
  };
  const renderControl = (entities = CONTROL_ENTITIES, states = CONTROL_STATES) => {
    const f = fan({ entities: [...fan().entities, ...entities] });
    const h = { ...hass, states: { ...hass.states, ...states } };
    return render([f], {}, h);
  };

  test('three toggles with their state and knobs', () => {
    const box = renderControl();
    const toggles = box.querySelectorAll('[data-fan-toggle]');
    expect(toggles.length).toBe(3);
    const dehum = box.querySelector('[data-fan-toggle="switch.dehumidify_32_155617"]');
    expect(dehum.classList.contains('on')).toBe(true);
    const co2 = box.querySelector('[data-fan-toggle="switch.co2_control_32_155617"]');
    expect(co2.classList.contains('on')).toBe(false);
    expect(box.textContent).toContain('40–60%');
    expect(box.textContent).toContain('800 ppm');
    expect(box.textContent).toContain('medium');
  });

  test('the active badge only on a control that drives the fan now', () => {
    const box = renderControl();
    const rows = [...box.querySelectorAll('.ctl-row')];
    const dehumRow = rows.find((r) => r.textContent.includes('Dehumidify'));
    const co2Row = rows.find((r) => r.textContent.includes('CO2 control'));
    expect(dehumRow.querySelector('.ctl-active')).not.toBeNull();
    expect(co2Row.querySelector('.ctl-active')).toBeNull();
  });

  test('no row for a control whose feature is off — its switch does not exist', () => {
    const box = renderControl(
      CONTROL_ENTITIES.filter((e) => !e.includes('temp_control')),
      Object.fromEntries(
        Object.entries(CONTROL_STATES).filter(([k]) => !k.includes('temp_control'))
      )
    );
    expect(box.textContent).not.toContain('Temp control');
    expect(box.textContent).toContain('Dehumidify');
  });

  test('knobs open their entity more-info dialog', () => {
    const box = renderControl();
    expect(box.querySelector('[data-more-info="number.co2_threshold_32_155617"]')).not.toBeNull();
    expect(
      box.querySelector('[data-more-info="select.temp_control_desired_speed_32_155617"]')
    ).not.toBeNull();
    expect(
      box.querySelector('[data-more-info="number.relative_humidity_minimum_32_155617"]')
    ).not.toBeNull();
  });
});

describe('area trigger highlighting and disabled areas', () => {
  const AREA = {
    area_id: 'potstal',
    source_id: 'potstal',
    label: 'Potstal',
    enabled: true,
    temperature_entity: 'sensor.potstal_temp',
    humidity_entity: 'sensor.potstal_rh',
    area_co2_enabled: true,
    co2_entity: 'sensor.29_099990_co2_level',
  };
  const fanWithArea = (areaExtra = {}, fanExtra = {}) => {
    const f = fan({
      areas: [{ feature_id: 'sensor_control', ...AREA, ...areaExtra }],
      area_controls: [AREA_CONTROL],
      ...fanExtra,
    });
    const h = {
      ...hass,
      states: {
        ...hass.states,
        'sensor.potstal_temp': state('sensor.potstal_temp', '20.5', {
          device_class: 'temperature',
        }),
        'sensor.potstal_rh': state('sensor.potstal_rh', '61'),
        'sensor.29_099990_co2_level': state('sensor.29_099990_co2_level', '420'),
      },
    };
    return [f, h];
  };

  test('an area row shows its live values', () => {
    const [f, h] = fanWithArea();
    const box = render([f], {}, h);
    expect(box.textContent).toContain('Potstal');
    expect(box.textContent).toContain('20.5');
  });

  test('highlights via feature-owned demand trigger metadata', () => {
    const [f, h] = fanWithArea(
      {},
      {
        control: {
          resolved_command: 'fan_medium',
          active_demands: [
            {
              feature_id: 'humidity_control',
              source_id: 'humidity_overrun:potstal',
              requested_speed: 'fan_medium',
              reason: 'humidity_overrun',
              metadata: { trigger_area_id: 'potstal' },
            },
          ],
        },
      }
    );
    const box = render([f], {}, h);
    const row = [...box.querySelectorAll('.air-row')].find((r) =>
      r.textContent.includes('Potstal')
    );
    expect(row.classList.contains('area-active')).toBe(true);
  });

  test('highlights via the co2 zone status trigger attributes', () => {
    const [f, h0] = fanWithArea(
      {},
      {
        entities: [...fan().entities, 'sensor.co2_zone_status_32_155617'],
      }
    );
    const h = {
      ...h0,
      states: {
        ...h0.states,
        'sensor.co2_zone_status_32_155617': state('sensor.co2_zone_status_32_155617', 'triggered', {
          active_trigger_source_ids: ['potstal'],
          triggered_zone_ids: [],
        }),
      },
    };
    const box = render([f], {}, h);
    const row = [...box.querySelectorAll('.air-row')].find((r) =>
      r.textContent.includes('Potstal')
    );
    expect(row.classList.contains('area-active')).toBe(true);
  });

  test('highlights via a triggered entity id of the area', () => {
    const [f, h0] = fanWithArea(
      {},
      {
        entities: [...fan().entities, 'binary_sensor.dehumidifying_active_32_155617'],
      }
    );
    const h = {
      ...h0,
      states: {
        ...h0.states,
        'binary_sensor.dehumidifying_active_32_155617': state(
          'binary_sensor.dehumidifying_active_32_155617',
          'on',
          {
            active_trigger_entity_ids: ['sensor.potstal_rh'],
          }
        ),
      },
    };
    const box = render([f], {}, h);
    const row = [...box.querySelectorAll('.air-row')].find((r) =>
      r.textContent.includes('Potstal')
    );
    expect(row.classList.contains('area-active')).toBe(true);
  });

  test('no highlight without any trigger linkage', () => {
    const [f, h] = fanWithArea();
    const box = render([f], {}, h);
    const row = [...box.querySelectorAll('.air-row')].find((r) =>
      r.textContent.includes('Potstal')
    );
    expect(row.classList.contains('area-active')).toBe(false);
  });

  test('a disabled area is hidden normally and greyed in edit mode', () => {
    const [f, h] = fanWithArea({ enabled: false });
    const plain = render([f], {}, h);
    expect(plain.textContent).not.toContain('Potstal');
    const edit = render([f], { editable: true }, h);
    expect(edit.textContent).toContain('Potstal');
    const row = [...edit.querySelectorAll('.air-row')].find((r) =>
      r.textContent.includes('Potstal')
    );
    expect(row.classList.contains('area-off')).toBe(true);
    expect(row.textContent).toContain('off');
    // A disabled area never highlights as a trigger.
    expect(row.classList.contains('area-active')).toBe(false);
  });
});

describe('area enable toggles', () => {
  const AREA = {
    area_id: 'potstal',
    label: 'Potstal',
    enabled: true,
    temperature_entity: 'sensor.potstal_temp',
    humidity_entity: null,
    area_co2_enabled: false,
  };
  const fanWith = (enabled) => {
    const f = fan({
      areas: [{ feature_id: 'sensor_control', ...AREA, enabled }],
      area_controls: [AREA_CONTROL],
    });
    const h = {
      ...hass,
      states: {
        ...hass.states,
        'sensor.potstal_temp': state('sensor.potstal_temp', '20.5', {
          device_class: 'temperature',
        }),
      },
    };
    return [f, h];
  };

  test('edit mode: an on/off toggle per area row, none outside edit mode', () => {
    const [f, h] = fanWith(true);
    const plain = render([f], {}, h);
    expect(plain.querySelector('[data-area-toggle]')).toBeNull();
    const edit = render([f], { editable: true }, h);
    const btn = edit.querySelector('[data-area-toggle]');
    expect(btn).not.toBeNull();
    expect(btn.dataset.areaDevice).toBe('32:155617');
    expect(btn.dataset.areaId).toBe('potstal');
    expect(btn.dataset.areaOn).toBe('1');
    expect(btn.classList.contains('on')).toBe(true);
  });

  test('no toggle when the owning feature does not declare the command', () => {
    const [f, h] = fanWith(true);
    delete f.area_controls;
    const edit = render([f], { editable: true }, h);
    expect(edit.querySelector('[data-area-toggle]')).toBeNull();
  });

  test('the panel sends the command declared by the owning feature', async () => {
    const [f, h] = fanWith(true);
    const { panel, root } = panelWith('ventilation', treeOf([f]));
    panel._hass = { ...h, callWS: jest.fn().mockResolvedValue({}) };
    panel._render();
    root.querySelector('[data-area-toggle]').click();
    await Promise.resolve();
    expect(panel._hass.callWS).toHaveBeenCalledWith({
      type: 'ramses_extras/sensor_control/set_area_enabled',
      device_id: FAN,
      area_id: 'potstal',
      enabled: false,
    });
  });

  test('a disabled area shows its toggle as off in edit mode', () => {
    const [f, h] = fanWith(false);
    const edit = render([f], { editable: true }, h);
    const btn = edit.querySelector('[data-area-toggle]');
    expect(btn.dataset.areaOn).toBe('0');
    expect(btn.classList.contains('on')).toBe(false);
  });
});
