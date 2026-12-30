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
  let fan = null;
  let group = null;
  let invalidOnce = false;
  const hass = {
    posted,
    invalidateNextSave: () => {
      invalidOnce = true;
    },
    localize: (key) => key,
    loadBackendTranslation: jest.fn(async () => {}),
    callWS: jest.fn(async ({ type, domain }) => {
      expect(type).toBe('config_entries/get');
      expect(domain).toBe('ramses_extras');
      return [{ entry_id: 'extras-entry', state: 'loaded' }];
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
  });

  afterEach(() => {
    customElements.get.mockRestore?.();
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
    ]);
    expect(root.querySelector('ha-form')).not.toBeNull();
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

  test('reconnecting after another panel page re-enters the same fan and task', async () => {
    await open('area_sensors');
    card.disconnectedCallback();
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

  test('a control-settings link carries the selected fan as shared context', async () => {
    await open();
    const seen = [];
    card.dispatchEvent = (event) => {
      seen.push(event.detail);
      return true;
    };

    root.querySelector('[data-control="feature_humidity_control"]').click();

    expect(seen).toEqual([
      {
        domain: 'ramses_extras',
        section: 'feature_humidity_control',
        deviceId: '32:111111',
      },
    ]);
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
