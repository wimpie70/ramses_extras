/**
 * Tests for the Ventilation and Gateways tabs of the RAMSES RF UI panel:
 * the fan cards with their airflow and areas blocks, the tab visibility
 * by what the systems tree has, and the zoomed hvac-fan-card view.
 */

import { describe, expect, jest, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-panel.js';
import {
  renderVentilation,
  renderGateways,
  fanZoomView,
} from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-home.js';

const [FAN, FAN2, REM, CO2] = ['32:155617', '32:200000', '37:168270', '29:099990'];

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
  ...extra,
});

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
  hvac_fan_card_enabled: true,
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

  test('the view toggle only when the fan card feature is on', () => {
    expect(
      render([fan()], { zoomEnabled: true }).querySelector('[data-fan-view="cards"]')
    ).not.toBeNull();
    expect(render([fan()], { zoomEnabled: false }).querySelector('[data-fan-view]')).toBeNull();
  });

  test('card mode: slots instead of the summary blocks, without areas and rename', () => {
    const box = render([fan()], { zoomEnabled: true, cardMode: true, editable: true });
    expect(box.querySelector(`[data-fan-slot="${FAN}"]`)).not.toBeNull();
    expect(box.querySelector('.fan-system')).toBeNull();
    expect(box.textContent).not.toContain('Areas & control');
    expect(box.querySelector('[data-rename-device]')).toBeNull();
    // Summary mode is unchanged.
    const summary = render([fan()], { zoomEnabled: true, cardMode: false, editable: true });
    expect(summary.querySelector('.fan-system')).not.toBeNull();
    expect(summary.querySelector('[data-fan-slot]')).toBeNull();
  });

  test('card mode needs the feature on: summary shows without it', () => {
    const box = render([fan()], { zoomEnabled: false, cardMode: true });
    expect(box.querySelector('[data-fan-slot]')).toBeNull();
    expect(box.querySelector('.fan-system')).not.toBeNull();
  });

  test('card mode: one slot per fan, all of them in a row', () => {
    const other = fan({ id: '32:999999', schema_name: 'Other fan' });
    const box = render([fan(), other], { zoomEnabled: true, cardMode: true });
    const slots = [...box.querySelectorAll('.fan-cards-row [data-fan-slot]')].map(
      (s) => s.dataset.fanSlot
    );
    expect(slots).toEqual([FAN, '32:999999']);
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

describe('renderGateways', () => {
  const gw = {
    id: '18:001234',
    type: 'HGI',
    schema_name: '',
    entities: [],
    transport: 'mqtt',
    active: true,
    pool: { connected: true, pkts_received: 42 },
  };
  const tree = { ...treeOf([]), gateways: [gw] };

  test('the gateways, with the actions when editable', () => {
    const box = document.createElement('div');
    box.innerHTML = renderGateways(hass, tree, null, {
      editable: true,
      gatewayActions: { services: ['force_update'], busy: null, note: null, error: null },
    });
    expect(box.textContent).toContain('Gateways');
    expect(box.textContent).toContain('18:001234');
    expect(box.textContent).toContain('MQTT');
    expect(box.querySelector('[data-gateway-action="force_update"]')).not.toBeNull();
  });

  test('no actions where it is not editable, and the empty state', () => {
    const box = document.createElement('div');
    box.innerHTML = renderGateways(hass, tree, null, {});
    expect(box.querySelector('[data-gateway-action]')).toBeNull();
    box.innerHTML = renderGateways(hass, { ...tree, gateways: [] }, null, {});
    expect(box.textContent).toContain('No gateway found yet');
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
  const Panel = customElements.get('ramses-rf-ui-panel');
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

const tabsIn = (root) => [...root.querySelectorAll('nav [data-tab]')].map((b) => b.dataset.tab);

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

  test('no Ventilation tab without fans, Gateways always there', () => {
    const { root } = panelWith('home', treeOf([], { systems: [heating] }));
    expect(tabsIn(root)).toEqual(['home', 'gateways', 'devices', 'health']);
  });

  test('Ventilation appears with a fan, next to Home', () => {
    const { root } = panelWith('home', treeOf([fan()], { systems: [heating] }));
    expect(tabsIn(root)).toEqual(['home', 'ventilation', 'gateways', 'devices', 'health']);
  });

  test('Home is hidden in a ventilation-only house', () => {
    const { root } = panelWith('ventilation', treeOf([fan()]));
    expect(tabsIn(root)).toEqual(['ventilation', 'gateways', 'devices', 'health']);
  });

  test('Home stays while the tree is not in yet', () => {
    const { root } = panelWith('home', null);
    expect(tabsIn(root)).toContain('home');
  });

  test('a tab the tree has nothing for is left for the first shown one', () => {
    const { panel } = panelWith('home', treeOf([fan()]));
    expect(panel._tab).toBe('ventilation');
  });

  test('the Gateways tab draws the gateways, Home does not', () => {
    const gw = {
      id: '18:001234',
      type: 'HGI',
      schema_name: '',
      entities: [],
      transport: 'mqtt',
      pool: { connected: true },
    };
    const tree = treeOf([fan()], { systems: [heating], gateways: [gw] });
    const onGw = panelWith('gateways', tree);
    expect(onGw.root.textContent).toContain('18:001234');
    const onHome = panelWith('home', tree);
    expect(onHome.root.textContent).not.toContain('18:001234');
  });

  test('a disconnected gateway counts in the corner of the tab', () => {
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
    const btn = root.querySelector('[data-tab="gateways"]');
    expect(btn.textContent).toContain('Gateways');
    expect(btn.querySelector('.missing-count').textContent).toBe('1');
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
      if (tag === 'hvac-fan-card') {
        el.setConfig = function (config) {
          this.config = config;
        };
      }
      return el;
    });
    origGet = customElements.get.bind(customElements);
    jest
      .spyOn(customElements, 'get')
      .mockImplementation((name) => (name === 'hvac-fan-card' ? class {} : origGet(name)));
  });
  afterEach(() => {
    jest.restoreAllMocks();
  });

  test('the toggle switches to slots and back, and survives in localStorage', async () => {
    const { panel, root } = panelWith('ventilation', treeOf([fan()]));
    expect(panel._fanCardsMode).toBe(false);
    root.querySelector('[data-fan-view="cards"]').click();
    await Promise.resolve();
    expect(panel._fanCardsMode).toBe(true);
    expect(localStorage.getItem('ramses_cc.fanCards')).toBe('1');
    expect(root.querySelector(`[data-fan-slot="${FAN}"]`)).not.toBeNull();
    expect(root.querySelector('.fan-system')).toBeNull();

    root.querySelector('[data-fan-view="summary"]').click();
    await Promise.resolve();
    expect(panel._fanCardsMode).toBe(false);
    expect(root.querySelector('.fan-system')).not.toBeNull();
    expect(localStorage.getItem('ramses_cc.fanCards')).toBe('0');
  });

  test('a live hvac-fan-card is mounted in the slot, with config and hass', async () => {
    const { panel, root } = panelWith('ventilation', treeOf([fan()]));
    panel._fanCardsMode = true;
    panel._render();
    await Promise.resolve();
    const card = root.querySelector(`[data-fan-slot="${FAN}"] hvac-fan-card`);
    expect(card).not.toBeNull();
    expect(card.config).toEqual({ device_id: FAN });
    expect(card.hass).toBe(panel._hass);
  });

  test('the card element survives a redraw: moved, not replaced', async () => {
    const { panel, root } = panelWith('ventilation', treeOf([fan()]));
    panel._fanCardsMode = true;
    panel._render();
    await Promise.resolve();
    const before = root.querySelector(`[data-fan-slot="${FAN}"] hvac-fan-card`);
    panel._render();
    await Promise.resolve();
    const after = root.querySelector(`[data-fan-slot="${FAN}"] hvac-fan-card`);
    expect(after).toBe(before);
  });

  test('a fan that leaves the tree lets its card go', async () => {
    const { panel, root } = panelWith('ventilation', treeOf([fan()]));
    panel._fanCardsMode = true;
    panel._render();
    await Promise.resolve();
    expect(panel._fanCardEls[FAN]).not.toBeUndefined();
    panel._tree = treeOf([]);
    panel._render();
    await Promise.resolve();
    expect(panel._fanCardEls?.[FAN]).toBeUndefined();
  });
});
