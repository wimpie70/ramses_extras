/**
 * Tests for the fan-centric FAN Configuration workspace and its options-flow
 * navigation driver.
 */

import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import {
  collectionOf,
  FanConfigurationFlow,
  groupsOf,
  objectsOf,
  OPEN_SETTINGS_EVENT,
} from '../../custom_components/ramses_extras/features/sensor_control/www/sensor_control/fan-configuration-flow.js';
import { createPanelContribution } from '../../custom_components/ramses_extras/features/sensor_control/www/sensor_control/panel-contribution.js';
import '../../custom_components/ramses_extras/features/sensor_control/www/sensor_control/ramses-fan-configuration.js';
import {
  loadPanelContributions,
  panelContributionOf,
} from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/feature-contributions.js';

const FLOW = 'config/config_entries/options/flow';
const FANS = [
  { value: '32:111111', label: 'Bathroom fan' },
  { value: '32:222222', label: 'Kitchen fan' },
];
const GROUPS = [
  { value: 'internal_fan_sensors', label: 'Internal fan sensors' },
  { value: 'area_sensors', label: 'Area sensors' },
  { value: 'aggregation', label: 'Multi-sensor aggregation' },
  { value: 'zones', label: 'Zones' },
  { value: 'rems', label: 'REMs' },
  { value: 'done', label: 'Finish editing device' },
];
const SETTINGS_WS = 'ramses_extras/ramses_rf_ui/settings';
const CONTROL_FEATURES = [
  ['temp_control', 'feature_temp_control', 'Temperature Control'],
  ['humidity_control', 'feature_humidity_control', 'Humidity Control'],
  ['co2_control', 'feature_co2_control', 'CO2 Control'],
];
const clone = (value) => JSON.parse(JSON.stringify(value));
const controlDescription = () => ({
  groups: [],
  features: CONTROL_FEATURES.map(([id, , name]) => ({
    id,
    name,
    description: `${name} description`,
    on: true,
    parts: [],
  })),
  sections: Object.fromEntries(
    CONTROL_FEATURES.map(([featureId, stepId]) => [
      stepId,
      {
        settings: [],
        groups: [],
        device_settings: [
          {
            key: 'enabled',
            name: 'Enabled',
            help: `Use ${featureId} for this fan.`,
            default: false,
            value: false,
          },
          {
            key: 'comfort_delta_activate',
            name: 'Comfort delta on',
            help: 'Start cooling above this difference.',
            default: 1,
            value: 1,
            minimum: 0.1,
            maximum: 5,
            unit: '°C',
            factor: 1,
            integer: false,
            step: 0.1,
          },
        ],
        devices: FANS.map(({ value, label }, index) => ({
          id: value,
          name: label,
          enabled: index === 0,
          settings: {
            enabled: index === 0,
            comfort_delta_activate: index === 0 ? 1.7 : 1.2,
          },
        })),
      },
    ])
  ),
});

const select = (options) => ({ select: { options, mode: 'list' } });
const dropdown = (options) => ({ select: { options, mode: 'dropdown' } });
const field = (name, selector, more = {}) => ({ name, selector, ...more });
const step = (data_schema, more = {}) => ({
  type: 'form',
  step_id: 'feature_config',
  flow_id: 'flow',
  data_schema,
  description_placeholders: { info: 'Backend-owned description' },
  ...more,
});

const deviceStep = () => step([field('device_id', select(FANS.map((fan) => ({ ...fan }))))]);
const groupStep = () => step([field('action', select(GROUPS.map((group) => ({ ...group }))))]);
const internalStep = () =>
  step([
    field('indoor_temperature_kind', dropdown([{ value: 'internal', label: 'Internal' }])),
    field('indoor_humidity_kind', dropdown([{ value: 'internal', label: 'Internal' }])),
  ]);
const aggregationStep = () =>
  step([field('aggregation_strategy', dropdown([{ value: 'first_valid', label: 'First valid' }]))]);
const areaMenuStep = () =>
  step([
    field(
      'action',
      select([
        { value: 'add', label: 'Add area sensor' },
        { value: 'edit', label: 'Edit area sensor' },
        { value: 'delete', label: 'Delete area sensor' },
        { value: 'back', label: 'Back' },
      ])
    ),
    field(
      'area_id',
      dropdown([
        { value: '', label: '(select area sensor)' },
        { value: 'bathroom', label: 'Area sensor: bathroom' },
      ])
    ),
  ]);
const areaEditStep = (errors = null) =>
  step(
    [
      field('area_id', { text: {} }),
      field('temperature_entity', { entity: {} }),
      field('humidity_entity', { entity: {} }),
    ],
    errors ? { errors } : {}
  );
const remMenuStep = () =>
  step([
    field(
      'action',
      select([
        { value: 'add', label: 'Add REM' },
        { value: 'edit', label: 'Edit REM' },
        { value: 'delete', label: 'Delete REM' },
        { value: 'back', label: 'Back' },
      ])
    ),
    field(
      'rem_id',
      dropdown([
        { value: '', label: '(select REM)' },
        { value: '18:123456', label: 'REM: 18:123456' },
      ])
    ),
  ]);

/** A small server-side state machine with the shape of the real flow. */
const makeHass = () => {
  const posted = [];
  const controlSaves = [];
  const controlValues = {};
  let fan = null;
  let group = null;
  let invalidOnce = false;
  let invalidControlOnce = false;
  const controlNow = () => {
    const payload = controlDescription();
    for (const [featureId, devices] of Object.entries(controlValues))
      for (const [deviceId, values] of Object.entries(devices)) {
        const device = payload.sections[`feature_${featureId}`].devices.find(
          ({ id }) => id === deviceId
        );
        Object.assign(device.settings, values);
        if (values.enabled !== undefined) device.enabled = values.enabled;
      }
    return payload;
  };
  const parameterSchema = {
    31: {
      name: 'Bypass position',
      description: 'Bypass position',
      min_value: 0,
      max_value: 100,
      precision: 1,
      unit: '%',
    },
  };
  const serviceCalls = [];
  const hass = {
    posted,
    controlSaves,
    serviceCalls,
    states: {
      'number.fan_32_111111_param_31': {
        state: '7',
        attributes: {
          friendly_name: 'Bathroom bypass position',
          min: 0,
          max: 100,
          step: 1,
          unit_of_measurement: '%',
        },
      },
      'number.fan_32_222222_param_31': {
        state: '12',
        attributes: {
          friendly_name: 'Kitchen bypass position',
          min: 0,
          max: 100,
          step: 1,
          unit_of_measurement: '%',
        },
      },
    },
    invalidateNextSave: () => {
      invalidOnce = true;
    },
    invalidateNextControlSave: () => {
      invalidControlOnce = true;
    },
    localize: (key) => key,
    loadBackendTranslation: jest.fn(async () => {}),
    callWS: jest.fn(async (message) => {
      const { type, domain } = message;
      if (type === SETTINGS_WS) return controlNow();
      if (type === 'ramses_extras/get_2411_schema') return parameterSchema;
      if (type === `${SETTINGS_WS}/save`) {
        controlSaves.push(clone(message));
        if (invalidControlOnce) {
          invalidControlOnce = false;
          return {
            errors: {
              'device:temp_control:32:111111:comfort_delta_activate': 'Between 0.1 and 5 °C.',
            },
          };
        }
        for (const [featureId, devices] of Object.entries(message.device_options ?? {}))
          for (const [deviceId, values] of Object.entries(devices)) {
            controlValues[featureId] ??= {};
            controlValues[featureId][deviceId] = {
              ...(controlValues[featureId][deviceId] ?? {}),
              ...values,
            };
          }
        return controlNow();
      }
      expect(type).toBe('config_entries/get');
      expect(domain).toBe('ramses_extras');
      return [{ entry_id: 'extras-entry', state: 'loaded' }];
    }),
    callService: jest.fn(async (domain, service, data) => {
      serviceCalls.push({ domain, service, data: clone(data) });
      return {};
    }),
    callApi: jest.fn(async (method, path, body = {}) => {
      if (method === 'DELETE') return {};
      if (path === FLOW) return { type: 'menu', step_id: 'init', flow_id: 'flow' };
      posted.push(body);
      if (body.next_step_id) return deviceStep();
      if (body.device_id) {
        fan = body.device_id;
        return groupStep();
      }
      if (GROUPS.some(({ value }) => value === body.action)) {
        group = body.action;
        if (group === 'area_sensors') return areaMenuStep();
        if (group === 'aggregation') return aggregationStep();
        if (group === 'rems') return remMenuStep();
        return internalStep();
      }
      if (group === 'area_sensors' && body.action === 'add') return areaEditStep();
      if (group === 'area_sensors' && body.action === 'edit') return areaEditStep();
      if (group === 'area_sensors' && body.action === 'delete') return areaMenuStep();
      if (group === 'area_sensors' && 'area_id' in body) {
        if (invalidOnce) {
          invalidOnce = false;
          return areaEditStep({ area_id: 'area_id_exists' });
        }
        return groupStep();
      }
      if ('indoor_temperature_kind' in body || 'aggregation_strategy' in body) return groupStep();
      return groupStep();
    }),
  };
  return hass;
};

const settle = async () => {
  for (let n = 0; n < 50; n += 1) await Promise.resolve();
};

describe('FanConfigurationFlow', () => {
  test('chooses the first fan and enters the first task without a save form', async () => {
    const hass = makeHass();
    const flow = new FanConfigurationFlow(hass);
    const state = await flow.open();

    expect(state.selectedFan).toBe('32:111111');
    expect(state.group).toBe('internal_fan_sensors');
    expect(state.groups.map(({ value }) => value)).not.toContain('done');
    expect(hass.posted).toEqual([
      { next_step_id: 'feature_sensor_control' },
      { device_id: '32:111111' },
      { action: 'internal_fan_sensors' },
    ]);
  });

  test('changing the fan keeps the same top-level task as navigation only', async () => {
    const hass = makeHass();
    const flow = new FanConfigurationFlow(hass);
    await flow.open({ group: 'area_sensors' });
    hass.posted.length = 0;

    const state = await flow.selectFan('32:222222');

    expect(state.selectedFan).toBe('32:222222');
    expect(state.group).toBe('area_sensors');
    expect(state.collection).toEqual({ id: 'area_sensors', objectField: 'area_id' });
    expect(hass.posted).toEqual([
      { next_step_id: 'feature_sensor_control' },
      { device_id: '32:222222' },
      { action: 'area_sensors' },
    ]);
  });

  test('parses area and REM collection rows from backend-owned menu schemas', () => {
    const area = areaMenuStep();
    expect(collectionOf(area)).toEqual({ id: 'area_sensors', objectField: 'area_id' });
    expect(objectsOf(area, collectionOf(area))).toEqual([
      { id: 'bathroom', label: 'Area sensor: bathroom' },
    ]);

    const rems = remMenuStep();
    expect(collectionOf(rems)).toEqual({ id: 'rems', objectField: 'rem_id' });
    expect(objectsOf(rems, collectionOf(rems))).toEqual([
      { id: '18:123456', label: 'REM: 18:123456' },
    ]);
  });

  test('a successful save returns to the same workspace task', async () => {
    const hass = makeHass();
    const flow = new FanConfigurationFlow(hass);
    await flow.open({ group: 'area_sensors' });
    await flow.collectionAction('add');
    hass.posted.length = 0;

    const state = await flow.submit({ area_id: 'bathroom' });

    expect(state.collection?.id).toBe('area_sensors');
    expect(hass.posted).toEqual([{ area_id: 'bathroom' }, { action: 'area_sensors' }]);
  });

  test('backend validation errors stay on the edit form', async () => {
    const hass = makeHass();
    const flow = new FanConfigurationFlow(hass);
    await flow.open({ group: 'area_sensors' });
    await flow.collectionAction('add');
    hass.invalidateNextSave();

    const state = await flow.submit({ area_id: 'bathroom' });

    expect(state.step.errors).toEqual({ area_id: 'area_id_exists' });
    expect(state.collection).toBeNull();
  });
});

describe('fan workspace element', () => {
  let card;
  let root;
  let hass;
  let realGet;

  beforeEach(() => {
    realGet = customElements.get.bind(customElements);
    jest
      .spyOn(customElements, 'get')
      .mockImplementation((name) => (name === 'ha-form' ? HTMLElement : realGet(name)));
    hass = makeHass();
    const Card = realGet('ramses-fan-configuration');
    card = new Card();
    root = document.createElement('div');
    document.body.append(root);
    root.getElementById = (id) => root.querySelector(`#${id}`);
    card.shadowRoot = root;
    window.confirm = jest.fn(() => true);
    window.Element.prototype.scrollIntoView = jest.fn();
  });

  afterEach(() => {
    customElements.get.mockRestore?.();
    delete window.Element.prototype.scrollIntoView;
    root.remove();
  });

  const open = async (group = 'internal_fan_sensors') => {
    card.hass = hass;
    await settle();
    if (group !== 'internal_fan_sensors') {
      root.querySelector(`[data-group="${group}"]`).click();
      await settle();
    }
  };
  const payloads = () => hass.posted.map((body) => ({ ...body }));

  test('renders the shared fan selector and backend task tabs', async () => {
    await open();

    expect(root.getElementById('fanSelect').value).toBe('32:111111');
    expect([...root.querySelectorAll('[data-group]')].map((el) => el.dataset.group)).toEqual([
      'internal_fan_sensors',
      'area_sensors',
      'aggregation',
      'zones',
      'rems',
      'controls',
      'parameters',
    ]);
    expect(root.querySelector('ha-form')).not.toBeNull();
    const style = card.shadowRoot.querySelector('style').textContent;
    expect(style).toContain('.form-actions[hidden] { display: none; }');
    expect(style).toContain('.control-links {');
    expect(style).toContain('position: sticky');
    expect(style).toContain('scroll-margin-top');
    expect(style).toContain('top: var(--gateway-bar, 0px)');
  });

  test('changing the fan navigates immediately and preserves the open task', async () => {
    await open('area_sensors');
    hass.posted.length = 0;

    const picker = root.getElementById('fanSelect');
    picker.value = '32:222222';
    picker.dispatchEvent(new Event('change'));
    await settle();

    expect(payloads()).toEqual([
      { next_step_id: 'feature_sensor_control' },
      { device_id: '32:222222' },
      { action: 'area_sensors' },
    ]);
    expect(root.querySelector('[data-group="area_sensors"]').classList.contains('on')).toBe(true);
  });

  test('opens a structured area edit without using the old select-and-save menu', async () => {
    await open('area_sensors');
    hass.posted.length = 0;

    root.querySelector('[data-edit="bathroom"]').click();
    await settle();

    expect(payloads()).toEqual([{ action: 'edit', area_id: 'bathroom' }]);
    expect(root.querySelector('ha-form')).not.toBeNull();
  });

  test('a transient settings redraw does not restart the open flow', async () => {
    await open('area_sensors');
    hass.posted.length = 0;

    card.disconnectedCallback();
    card.connectedCallback();
    await settle();

    expect(payloads()).toEqual([]);
    expect(root.querySelector('[data-group="area_sensors"]').classList.contains('on')).toBe(true);
  });

  test('reconnecting after another panel page re-enters the same fan and task', async () => {
    await open('area_sensors');
    card.disconnectedCallback();
    await new Promise((resolve) => setTimeout(resolve, 0));
    hass.posted.length = 0;

    card.connectedCallback();
    await settle();

    expect(payloads()).toEqual([
      { next_step_id: 'feature_sensor_control' },
      { device_id: '32:111111' },
      { action: 'area_sensors' },
    ]);
    expect(root.querySelector('[data-group="area_sensors"]').classList.contains('on')).toBe(true);
  });

  test('the Controls tab opens fan-scoped control settings without flow navigation', async () => {
    await open();
    hass.posted.length = 0;

    root.querySelector('[data-group="controls"]').click();
    await settle();

    expect(payloads()).toEqual([]);
    expect(root.querySelector('[data-group="controls"]').classList.contains('on')).toBe(true);
    const boxes = [...root.querySelectorAll('.device-setting-feature')];
    expect(boxes.map((box) => box.dataset.section)).toEqual([
      'temp_control',
      'humidity_control',
      'co2_control',
    ]);
    expect(boxes[0].querySelector('ha-form').data.comfort_delta_activate).toBe(1.7);
  });

  test('control shortcut buttons only show under the Controls tab', async () => {
    await open('area_sensors');

    expect(root.querySelector('[data-control]')).toBeNull();
    expect(root.querySelector('[data-scroll-top]')).toBeNull();
    expect(root.querySelector('.control-links')).toBeNull();

    root.querySelector('[data-group="controls"]').click();
    await settle();

    expect(root.querySelector('[data-control]')).not.toBeNull();
  });

  test('control shortcut buttons open the matching control section locally', async () => {
    await open('controls');
    hass.posted.length = 0;

    const shortcuts = [...root.querySelectorAll('[data-control]')];
    expect(shortcuts.map((button) => button.dataset.control)).toEqual([
      'feature_temp_control',
      'feature_humidity_control',
      'feature_co2_control',
    ]);
    expect(shortcuts.map((button) => button.textContent.trim())).toEqual([
      'Temperature',
      'Humidity',
      'CO2',
    ]);
    shortcuts[1].click();
    await settle();

    expect(payloads()).toEqual([]);
    expect(root.querySelector('[data-group="controls"]').classList.contains('on')).toBe(true);
    expect(root.getElementById('fanSelect').value).toBe('32:111111');
    const target = root.querySelector('[data-section="humidity_control"]');
    expect(target.classList.contains('deep-target')).toBe(true);
    expect(window.Element.prototype.scrollIntoView).toHaveBeenCalled();
  });

  test('the strip is back when a control shortcut is used from a deep link', async () => {
    await open('area_sensors');
    expect(root.querySelector('[data-control]')).toBeNull();

    card.openTarget({ section: 'feature_co2_control', deviceId: '32:111111' });
    await settle();

    expect(root.querySelector('[data-group="controls"]').classList.contains('on')).toBe(true);
    expect(root.querySelector('[data-control]')).not.toBeNull();
  });

  test('the control links include a workspace top shortcut', async () => {
    await open('controls');

    const top = root.querySelector('[data-scroll-top]');
    expect(top).not.toBeNull();
    expect(top.getAttribute('aria-label')).toBe('Back to the top of FAN Configuration');
    expect(card.shadowRoot.querySelector('style').textContent).toContain('margin-left: auto');

    top.click();

    expect(window.Element.prototype.scrollIntoView).toHaveBeenCalledWith({
      block: 'start',
      behavior: 'smooth',
    });
  });

  test('control target alignment repeats while lazy forms expand', async () => {
    await open('controls');
    root.querySelector('[data-control="feature_co2_control"]').click();
    await settle();
    const firstCalls = window.Element.prototype.scrollIntoView.mock.calls.length;

    await new Promise((resolve) => setTimeout(resolve, 260));

    expect(firstCalls).toBeGreaterThan(0);
    expect(window.Element.prototype.scrollIntoView.mock.calls.length).toBeGreaterThan(firstCalls);
  });

  test('the Controls tab omits control features that are globally disabled', async () => {
    await open();
    const description = controlDescription();
    description.features.find(({ id }) => id === 'temp_control').on = false;
    hass.callWS.mockImplementationOnce(async () => description);

    root.querySelector('[data-group="controls"]').click();
    await settle();

    expect(
      [...root.querySelectorAll('.device-setting-feature')].map((box) => box.dataset.section)
    ).toEqual(['humidity_control', 'co2_control']);
  });

  test('changing the fan on the Controls tab is local and keeps the tab open', async () => {
    await open();
    root.querySelector('[data-group="controls"]').click();
    await settle();
    hass.posted.length = 0;

    const picker = root.getElementById('fanSelect');
    picker.value = '32:222222';
    picker.dispatchEvent(new Event('change'));
    await settle();

    expect(payloads()).toEqual([]);
    expect(root.querySelector('[data-group="controls"]').classList.contains('on')).toBe(true);
    const form = root.querySelector('[data-section="temp_control"] ha-form');
    expect(form.data.comfort_delta_activate).toBe(1.2);
    expect(card.dirty).toBe(false);
  });

  test('a control deep link opens its feature for the asked fan locally', async () => {
    await open();
    hass.posted.length = 0;

    expect(card.openTarget({ section: 'feature_humidity_control', deviceId: '32:222222' })).toBe(
      true
    );
    await settle();

    expect(payloads()).toEqual([]);
    expect(root.getElementById('fanSelect').value).toBe('32:222222');
    expect(root.querySelector('[data-group="controls"]').classList.contains('on')).toBe(true);
    const target = root.querySelector('[data-section="humidity_control"]');
    expect(target.classList.contains('deep-target')).toBe(true);
    expect(window.Element.prototype.scrollIntoView).toHaveBeenCalled();
  });

  test('a control deep link that arrives while the flow loads keeps its fan target', async () => {
    card.hass = hass;
    expect(card.openTarget({ section: 'feature_temp_control', deviceId: '32:222222' })).toBe(true);
    await settle();

    expect(root.getElementById('fanSelect').value).toBe('32:222222');
    expect(root.querySelector('[data-group="controls"]').classList.contains('on')).toBe(true);
    const form = root.querySelector('[data-section="temp_control"] ha-form');
    expect(form.data.comfort_delta_activate).toBe(1.2);
  });

  test('the Device parameters tab lists fan-scoped 2411 entities without flow navigation', async () => {
    await open();
    hass.posted.length = 0;

    root.querySelector('[data-group="parameters"]').click();
    await settle();

    expect(payloads()).toEqual([]);
    expect(root.querySelector('[data-group="parameters"]').classList.contains('on')).toBe(true);
    expect(root.textContent).toContain('Device parameters (2411)');
    expect(root.textContent).toContain('Bypass position');
    const input = root.querySelector('[data-param-row="31"] input');
    expect(input.value).toBe('7');
    expect(input.dataset.entity).toBe('number.fan_32_111111_param_31');
  });

  test('changing the fan on Device parameters is local and reloads its rows', async () => {
    await open();
    root.querySelector('[data-group="parameters"]').click();
    await settle();
    hass.posted.length = 0;

    const picker = root.getElementById('fanSelect');
    picker.value = '32:222222';
    picker.dispatchEvent(new Event('change'));
    await settle();

    expect(payloads()).toEqual([]);
    expect(root.querySelector('[data-group="parameters"]').classList.contains('on')).toBe(true);
    expect(root.querySelector('[data-param-row="31"] input').value).toBe('12');
    expect(card.dirty).toBe(false);
  });

  test('live parameter states update an untouched input but not a typed one', async () => {
    await open();
    root.querySelector('[data-group="parameters"]').click();
    await settle();
    const input = root.querySelector('[data-param-row="31"] input');
    const states = {
      ...hass.states,
      'number.fan_32_111111_param_31': {
        ...hass.states['number.fan_32_111111_param_31'],
        state: '8',
      },
    };

    card.hass = { ...hass, states };
    expect(input.value).toBe('8');

    input.value = '42';
    card.hass = {
      ...hass,
      states: {
        ...states,
        'number.fan_32_111111_param_31': {
          ...states['number.fan_32_111111_param_31'],
          state: '9',
        },
      },
    };
    expect(input.value).toBe('42');
  });

  test('parameter update and refresh use the ramses_cc services for the selected fan', async () => {
    await open();
    root.querySelector('[data-group="parameters"]').click();
    await settle();

    const input = root.querySelector('[data-param-row="31"] input');
    input.value = '42';
    root.querySelector('[data-param="31"]').click();
    await settle();

    expect(hass.serviceCalls[0]).toEqual({
      domain: 'ramses_cc',
      service: 'set_fan_param',
      data: { device_id: '32:111111', param_id: '31', value: '42' },
    });
    expect(root.querySelector('[data-param-row="31"]').classList.contains('success')).toBe(true);

    root.querySelector('[data-refresh-parameters]').click();
    await settle();
    expect(hass.serviceCalls[1]).toEqual({
      domain: 'ramses_cc',
      service: 'update_fan_params',
      data: { device_id: '32:111111' },
    });
    expect(root.textContent).toContain('Parameter refresh requested.');
  });

  test('an out-of-range parameter is refused locally before a device write', async () => {
    await open();
    root.querySelector('[data-group="parameters"]').click();
    await settle();

    const input = root.querySelector('[data-param-row="31"] input');
    input.value = '101';
    root.querySelector('[data-param="31"]').click();
    await settle();

    expect(hass.serviceCalls).toEqual([]);
    expect(root.querySelector('[data-param-row="31"]').classList.contains('failed')).toBe(true);
    expect(root.querySelector('[data-param-row="31"] .parameter-status').textContent).toBe(
      'Invalid'
    );
  });

  const changeControl = async (value) => {
    const form = root.querySelector('[data-section="temp_control"] ha-form');
    form.dispatchEvent(
      new CustomEvent('value-changed', {
        detail: {
          value: { enabled: true, comfort_delta_activate: value },
        },
      })
    );
    await settle();
  };

  test('control edits save through the nested device settings websocket', async () => {
    await open();
    root.querySelector('[data-group="controls"]').click();
    await settle();

    await changeControl(1.25);
    expect(card.dirty).toBe(true);
    expect(card.changes()).toEqual(['FAN Configuration: unsaved control settings']);
    expect(root.querySelector('.control-actions').hidden).toBe(false);

    root.querySelector('.control-actions .save').click();
    await settle();

    expect(hass.controlSaves[0].device_options).toEqual({
      temp_control: { '32:111111': { comfort_delta_activate: 1.25 } },
    });
    expect(card.dirty).toBe(false);
    expect(root.textContent).toContain('Settings saved.');
  });

  test('backend control validation errors stay on their feature field', async () => {
    await open();
    root.querySelector('[data-group="controls"]').click();
    await settle();
    await changeControl(0.05);
    hass.invalidateNextControlSave();

    root.querySelector('.control-actions .save').click();
    await settle();

    expect(card.dirty).toBe(true);
    expect(root.textContent).toContain('correct the highlighted control settings');
    const form = root.querySelector('[data-section="temp_control"] ha-form');
    expect(form.error).toEqual({ comfort_delta_activate: 'Between 0.1 and 5 °C.' });
  });

  test('discarding control edits restores the fan-scoped values', async () => {
    await open();
    root.querySelector('[data-group="controls"]').click();
    await settle();
    await changeControl(1.1);

    card.discard();
    await settle();

    expect(card.dirty).toBe(false);
    expect(card._controlData.temp_control.comfort_delta_activate).toBe(1.7);
  });

  test('fan and task selection do not show save actions until a value is edited', async () => {
    await open();

    const actions = root.querySelector('.form-actions');
    expect(actions.hidden).toBe(true);

    root.querySelector('ha-form').dispatchEvent(
      new CustomEvent('value-changed', {
        detail: { value: { indoor_temperature_kind: 'internal' } },
      })
    );

    expect(actions.hidden).toBe(false);
    expect(root.querySelector('.save').disabled).toBe(false);
    expect(root.querySelector('.discard').disabled).toBe(false);
  });

  test('embedded settings rendering omits the duplicate card title and outer card', async () => {
    card.setConfig({ embedded: true });
    await open();

    expect(root.querySelector('ha-card')).toBeNull();
    expect(root.querySelector('h2')).toBeNull();
    expect(root.querySelector('.content.embedded')).not.toBeNull();
    expect(root.getElementById('fanSelect')).not.toBeNull();
  });

  test('validation errors are shown without losing the typed value', async () => {
    await open('area_sensors');
    root.querySelector('[data-add]').click();
    await settle();
    const form = root.querySelector('ha-form');
    form.dispatchEvent(
      new CustomEvent('value-changed', { detail: { value: { area_id: 'bathroom' } } })
    );
    hass.invalidateNextSave();

    root.querySelector('.save').click();
    await settle();

    expect(card._data.area_id).toBe('bathroom');
    expect(root.textContent).toContain('Not saved');
    expect(root.textContent).toContain('area_id_exists');
  });
});

describe('panel contribution', () => {
  test('declares a valid feature-owned FAN Configuration page', () => {
    const contribution = createPanelContribution({
      t: (key) =>
        ({ 'panel.part.name': 'FAN Configuration', 'panel.pages.configuration': 'Configure' })[
          key
        ] ?? key,
    });

    expect(panelContributionOf({ panelContribution: contribution }, 'sensor_control')).toBe(
      contribution
    );
    expect(contribution.parts[0].settingsSection).toBe('feature_sensor_control');
    expect(contribution.parts[0].pages).toEqual([]);
    expect(contribution.parts[0].settingsPage).toEqual({
      element: 'ramses-fan-configuration',
      module: 'ramses-fan-configuration.js',
      config: { embedded: true },
      absorbsSections: ['feature_temp_control', 'feature_humidity_control', 'feature_co2_control'],
    });
  });

  test('the backend task selector hides only its finish action', () => {
    expect(groupsOf(groupStep()).map(({ value }) => value)).toEqual([
      'internal_fan_sensors',
      'area_sensors',
      'aggregation',
      'zones',
      'rems',
    ]);
  });

  test('loads through the shell contribution registry without id conflicts', async () => {
    window.ramsesExtras = {
      ...(window.ramsesExtras ?? {}),
      featureModules: {
        ...(window.ramsesExtras?.featureModules ?? {}),
        'sensor_control/panel-contribution.js':
          await import('../../custom_components/ramses_extras/features/sensor_control/www/sensor_control/panel-contribution.js'),
      },
    };

    const { contributions, errors } = await loadPanelContributions([
      { feature_id: 'sensor_control', module: 'panel-contribution.js' },
    ]);

    expect(errors.size).toBe(0);
    expect(contributions.get('sensor_control')?.parts[0]?.settingsPage?.element).toBe(
      'ramses-fan-configuration'
    );
    delete window.ramsesExtras.featureModules['sensor_control/panel-contribution.js'];
  });
});
