/**
 * Tests for the settings of the panel of all components: the options of
 * Ramses Extras are in the list with those of ramses_cc, and in the
 * debugger the gear opens only the settings of the debugger.
 *
 * The options flows answer as those of Home Assistant do: each has its own
 * id, is gone once it is closed, and the one of Ramses Extras goes back to
 * its menu after a save.
 */

import { readFileSync } from 'fs';
import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';
import * as debuggerPanelModule from '../../custom_components/ramses_extras/features/ramses_debugger/www/ramses_debugger/panel-contribution.js';

const { options: TEXTS } = JSON.parse(
  readFileSync(
    new URL('../../custom_components/ramses_extras/translations/en.json', import.meta.url),
    'utf8'
  )
);
const WS = 'ramses_extras/ramses_rf_ui';
const DEBUGGER_PANEL = { feature_id: 'ramses_debugger', module: 'panel-contribution.js' };
const PANEL_SETTINGS = [
  {
    feature_id: 'heating_control',
    icon: 'M12 3c1 4 5 5.5 5 10a5 5 0 0 1-10 0c0-2 1-3 2-4 .5 1.5 1 2 2 2 0-3-.5-5 1-8z',
    needs_change: true,
    bare: true,
  },
  {
    feature_id: 'ramses_debugger',
    icon: 'M4 5h16v14H4zM7 9l3 3-3 3M13 15h4',
    needs_change: true,
  },
  {
    feature_id: 'hvac_fan_card',
    icon: 'M4 14h16v6H4zM8 17h.01M12 17h.01M12 14v-4M8.5 7a5 5 0 0 1 7 0M6 4.5a8.5 8.5 0 0 1 12 0',
  },
];
const PANEL_EXAMPLES = [
  { feature_id: 'hvac_fan_card', module: 'panel-example.js', order: 20 },
  { feature_id: 'ramses_debugger', module: 'panel-example.js', order: 90 },
  {
    feature_id: 'device_simulator',
    module: 'panel-example.js',
    order: 100,
    turn_on_in_settings: true,
  },
  { feature_id: 'heating_control', module: 'panel-example.js', order: 10 },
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
const POLL = 'ramses_debugger_default_poll_ms';
const DEBUGGER = 'Ramses Debugger';
const FEATURES = 'Enable/Disable Features';
const HEATING = 'Heating Control';
const OTHER_OPTIONS = ['config', 'packet_log'];
const CARDS = ['ramses-log-explorer', 'ramses-traffic-analyser', 'ramses-packet-log-explorer'];

let hass;
let panel;
let root;
let tree;
let states;
/** What Ramses Extras has saved, and which features are on. */
let saved;
let on;
let modified;
/** The open flows, by id: `{domain, step}`. */
let flows;
let started;
/** The integrations that do not answer now. */
let down;
/** A section that gives the menu instead of a form. */
let broken;
let small;

const FEATURE_OPTIONS = [
  { value: 'hvac_fan_card', label: 'HVAC Fan Card - Advanced fan card' },
  { value: 'ramses_debugger', label: 'Ramses Debugger - Traffic analyser' },
  { value: 'heating_control', label: 'Heating Control - Heating and its dashboard card' },
  { value: 'device_simulator', label: 'Device Simulator - Simulate devices' },
];
const field = (name, value, more = {}) => ({ name, optional: true, default: value, ...more });
const select = (options, more = {}) => ({ selector: { select: { options, ...more } } });
/** What to show of the heating: the page, the card and the dashboard. */
const PARTS = ['heating_control_page', 'ramses_rf_ui_card', 'heating_control_dashboard'];
const PART_NAMES = [
  'Heating page in the RAMSES RF UI',
  'Heating card for Home Assistant dashboards',
  'Heating dashboard in Home Assistant',
];
const partsForm = () => PARTS.map((name) => field(name, saved[name] ?? true, { type: 'boolean' }));
const extrasForm = (id) => {
  if (id === 'features')
    return [
      field('features', [...on], select(FEATURE_OPTIONS, { multiple: true })),
      { type: 'expandable', name: 'heating_control', optional: true, schema: partsForm() },
    ];
  if (id === 'advanced_settings')
    return [
      field('log_level', saved.log_level, select([], { mode: 'dropdown' })),
      field('action', 'save', select([], { mode: 'list' })),
    ];
  if (id === 'feature_ramses_debugger')
    return [
      field('ramses_debugger_log_path', saved.path, { type: 'string' }),
      field(POLL, saved[POLL], { type: 'integer', valueMin: 250, valueMax: 60000 }),
    ];
  if (id === 'feature_heating_control') return partsForm();
  return [];
};
const menuOf = (domain) =>
  domain === 'ramses_cc'
    ? { type: 'menu', step_id: 'init', menu_options: OTHER_OPTIONS }
    : {
        type: 'menu',
        step_id: 'main_menu',
        menu_options: [
          'features',
          'advanced_settings',
          ...[...on].sort().map((feature) => `feature_${feature}`),
        ],
      };

const refuse = (body) => Object.assign(new Error('Bad request'), { status_code: 400, body });

/** What a flow answers to what is sent; it goes to that step. */
const answer = (flow, body) => {
  const { domain } = flow;
  const go = (step) => {
    flow.step = step.step_id;
    return step;
  };
  const form = (id, data_schema, more) =>
    go({ type: 'form', step_id: id, data_schema, errors: null, ...more });
  if (body.next_step_id) {
    if (!flow.step.match(/init|main_menu/)) throw refuse({ message: 'User input malformed' });
    const id = body.next_step_id;
    if (id === broken) return go(menuOf(domain));
    if (domain === 'ramses_cc') return form(id, [field('every', 60, { type: 'integer' })]);
    return form(id, extrasForm(id));
  }
  if (domain === 'ramses_cc') return { type: 'create_entry' };
  if (flow.step === 'features') {
    const { features } = body;
    Object.assign(flow, { features, parts: body.heating_control ?? {} });
    if (features.includes('device_simulator'))
      return form('device_simulator_warning', [field('acknowledge', false, { type: 'boolean' })]);
    const lines = FEATURE_OPTIONS.filter(
      ({ value }) => on.has(value) !== features.includes(value)
    ).map(
      ({ value, label }) =>
        `- ${label.split(' - ')[0]} (${value}): ${on.has(value) ? 'DISABLED' : 'ENABLED'}`
    );
    return form('confirm', [], { description_placeholders: { info: lines.join('\n') } });
  }
  if (flow.step === 'confirm') {
    const heating = flow.features.includes('heating_control');
    const changed = heating && PARTS.some((p) => (flow.parts[p] ?? true) !== (saved[p] ?? true));
    if (changed || String(flow.features) !== String([...on])) modified += 1;
    on = new Set(flow.features);
    if (changed) saved = { ...saved, ...flow.parts };
  } else if (flow.step === 'feature_ramses_debugger') {
    if (body[POLL] < 250) throw refuse({ errors: { [POLL]: 'value must be at least 250' } });
    saved = { ...saved, path: body.ramses_debugger_log_path, [POLL]: body[POLL] };
    modified += 1;
  } else if (body.action === 'save') {
    saved = { ...saved, log_level: body.log_level };
    modified += 1;
  }
  return go(menuOf(domain));
};

const callApi = async (method, path, body) => {
  const id = path.split('/')[4];
  if (method === 'DELETE') {
    flows.delete(id);
    return {};
  }
  if (body.handler) {
    const domain = body.handler === 'cc' ? 'ramses_cc' : 'ramses_extras';
    if (down.includes(domain)) throw new Error('Entry not loaded');
    started.push(domain);
    const step = menuOf(domain);
    flows.set(`flow${started.length}`, { domain, step: step.step_id });
    return { ...step, flow_id: `flow${started.length}` };
  }
  if (!flows.has(id)) throw refuse({ message: 'Invalid flow specified' });
  const step = answer(flows.get(id), body);
  if (step.type === 'create_entry') flows.delete(id);
  return { ...step, flow_id: id };
};

const localize = (key, placeholders = {}) => {
  const [, domain, , ...path] = key.split('.');
  // Those of ramses_cc: only that they are asked from ramses_cc.
  if (domain === 'ramses_cc') return path[0] === 'step' ? `cc ${path.at(-1)}` : '';
  const text = path.reduce((texts, name) => texts?.[name], TEXTS) ?? '';
  return text.replace(/\{(\w+)\}/g, (all, name) => placeholders[name] ?? all);
};

const makeHass = () => ({
  states,
  devices: {},
  entities: {},
  services: {},
  user: { is_admin: true },
  localize: jest.fn(localize),
  callService: jest.fn(),
  callApi: jest.fn(callApi),
  callWS: jest.fn(async ({ type, domain }) => {
    if (type === 'config_entries/get')
      return [
        domain === 'ramses_cc'
          ? { entry_id: 'cc', state: 'loaded', modified_at: 1 }
          : { entry_id: 'extras', state: 'loaded', modified_at: modified },
      ];
    return JSON.parse(
      JSON.stringify(
        type === `${WS}/systems/tree` ? tree : { scan_enabled: true, owners: [], devices: [] }
      )
    );
  }),
});

const wait = (ms = 20) => jest.advanceTimersByTimeAsync(ms);
const $ = (sel) => root.querySelector(sel);
const $$ = (sel) => [...root.querySelectorAll(sel)];
const words = (el) => el.textContent.replace(/\s+/g, ' ').trim();
const click = async (el) => {
  el.click();
  await wait();
};
const gear = () => $('#open-settings');
const tab = (id) => $(`[data-tab="${id}"]`);
const labels = () => $$('.nav-item').map((el) => words(el.querySelector('.nav-label')));
const item = (label) => $$('.nav-item').find((el) => words(el).includes(label));
const heading = () => words($('.settings-head h2'));
const form = (name) => $$('ha-form').find((f) => f.schema[0].name === name);
/** A list of checkboxes can be in parts. */
const formsOf = (name) => $$('ha-form').filter((f) => f.schema[0].name === name);
const valueOf = (name) =>
  Array.isArray(form(name).data[name])
    ? formsOf(name).flatMap((f) => f.data[name])
    : form(name).data[name];
/** Tick or untick one, as Home Assistant's own list does. */
const press = (value) => {
  const list = $$('ha-form').find((f) =>
    f.schema[0].selector?.select?.options.some((o) => o.value === value)
  );
  const [{ name }] = list.schema;
  const was = list.data[name];
  const now = was.includes(value) ? was.filter((v) => v !== value) : [...was, value];
  list.dispatchEvent(
    new window.CustomEvent('value-changed', { detail: { value: { [name]: now } } })
  );
};
const partsRow = () => $('.choice-parts');
/** The features that can be ticked. */
const offered = () => formsOf('features').flatMap((f) => f.schema[0].selector.select.options);
const fill = (name, value) =>
  form(name).dispatchEvent(
    new window.CustomEvent('value-changed', { detail: { value: { [name]: value } } })
  );
const save = () => $('.form-actions .accept');
const note = () => $('.save-note').textContent;
const dialog = () => $('dialog');
const changes = () => $$('dialog li').map(words);
/** Answer the question about what is not saved yet. */
const say = async (text) => {
  await click($$('dialog .act').find((el) => words(el) === text));
  await wait(50);
};
const goBack = async (step = -1) => {
  window.history.go(step);
  await wait(50);
};
const loads = () => hass.callWS.mock.calls.filter(([m]) => m.type.endsWith('tree')).length;

const open = async ({ hash = '' } = {}) => {
  // One at a time, as in a browser: it listens to Back until it is gone.
  panel?.disconnectedCallback();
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
  hass = makeHass();
  panel.connectedCallback();
  panel.hass = hass;
  await wait();
};

beforeEach(() => {
  jest.useFakeTimers();
  window.localStorage.clear();
  states = {};
  tree = {
    systems: [{ id: '01:000001', type: 'CTL', entities: [], dhw: null, zones: [], devices: [] }],
    ventilation: [],
    gateways: [],
    other_devices: [],
    device_names: {},
    zone_device_types: [],
    debugger: { errors: 0, warnings: 0, messages: 12 },
    panel_contributions: [DEBUGGER_PANEL],
    panel_settings: PANEL_SETTINGS,
    panel_examples: PANEL_EXAMPLES,
  };
  useDebuggerContribution();
  saved = { log_level: 'info', path: '/config/home-assistant.log', [POLL]: 1000 };
  on = new Set(['hvac_fan_card', 'ramses_debugger', 'heating_control']);
  modified = 100;
  flows = new Map();
  started = [];
  down = [];
  broken = null;
  small = false;
  // Not in jsdom.
  window.Element.prototype.scrollIntoView = jest.fn();
  window.matchMedia = (query) => ({
    matches: query.includes('max-width') && small,
    addEventListener: () => {},
    removeEventListener: () => {},
  });
  const real = customElements.get.bind(customElements);
  jest.spyOn(customElements, 'get').mockImplementation((name) => {
    if (name === 'ha-form') return HTMLElement;
    // The cards of the debugger have their own tests.
    if (CARDS.includes(name)) return class {};
    return real(name);
  });
  const make = document.createElement.bind(document);
  jest.spyOn(document, 'createElement').mockImplementation((name) => {
    const el = make(name);
    if (CARDS.includes(name)) el.setConfig = () => {};
    return el;
  });
});

afterEach(() => {
  panel?.disconnectedCallback();
  panel = null;
  document.createElement.mockRestore();
  customElements.get.mockRestore();
  document.body.replaceChildren();
  delete window.matchMedia;
  jest.useRealTimers();
});

describe('The list of the settings', () => {
  test('has the options of Ramses Extras, then those of RAMSES RF', async () => {
    await open();
    await click(gear());
    expect(labels()).toEqual([
      FEATURES,
      'Advanced Settings',
      HEATING,
      'Hvac Fan Card',
      DEBUGGER,
      'cc config',
      'cc packet_log',
    ]);
    expect($$('.nav-group').map(words)).toEqual(['Ramses Extras', 'Connection', 'Tools']);
    expect($$('.nav-item .nav-icon svg').length).toBe(7);
    // No way out of the panel is needed any more.
    expect($$('main a')).toEqual([]);
  });

  test('starts with Ramses Extras from the overview, else with RAMSES RF', async () => {
    await open();
    await click(gear());
    expect(heading()).toBe(FEATURES);
    await click(gear());
    await click(tab('home'));
    await click(gear());
    expect(heading()).toBe('cc config');
    // One that was picked stays, from a page of the same integration.
    await click(item('cc packet_log'));
    await click(gear());
    await click(gear());
    expect(heading()).toBe('cc packet_log');
    await click(gear());
    await click(tab('overview'));
    await click(gear());
    expect(heading()).toBe(FEATURES);
    // Drawn again, as when the sidebar of Home Assistant is hidden.
    await click(item('cc config'));
    panel.narrow = true;
    await wait();
    expect(heading()).toBe('cc config');
  });

  test('has one flow open at a time, and none when the panel is left', async () => {
    await open();
    await click(gear());
    expect(started).toEqual(['ramses_cc', 'ramses_extras']);
    expect(flows.size).toBe(1);
    await click(item('cc config'));
    await click(item(DEBUGGER));
    expect([...flows.values()]).toEqual([
      { domain: 'ramses_extras', step: 'feature_ramses_debugger' },
    ]);
    panel.disconnectedCallback();
    await wait();
    expect(flows.size).toBe(0);
  });

  test('has the ones of the integration that answers, and tries again', async () => {
    down = ['ramses_cc'];
    await open();
    await click(gear());
    expect(labels()).toContain(FEATURES);
    expect(labels()).not.toContain('cc config');
    expect(words($('.settings .error'))).toBe('RAMSES RF: Entry not loaded');
    // Its section is open and can be used.
    expect(heading()).toBe(FEATURES);
    expect(form('features')).toBeDefined();

    down = [];
    await click(gear());
    await click(gear());
    expect(labels()).toContain('cc config');
    expect($('.settings .error')).toBeNull();
  });

  test('does not try again over what is not saved yet', async () => {
    down = ['ramses_cc'];
    await open();
    await click(gear());
    fill('features', ['heating_control']);
    down = [];
    // As when the panel is put back on the page.
    panel._settings.show();
    await wait();
    expect(valueOf('features')).toEqual(['heating_control']);
    expect(note()).toBe('Not saved yet');
    expect(labels()).not.toContain('cc config');
  });

  test('starts where it is opened from, also after the page was hidden', async () => {
    await open({ hash: '#home' });
    await click(gear());
    expect(heading()).toBe('cc config');
    await click(tab('overview'));
    panel.disconnectedCallback();
    await wait(600000);
    panel.connectedCallback();
    await wait();
    await click(gear());
    expect(heading()).toBe(FEATURES);
    expect(form('features')).toBeDefined();
  });

  describe('from the features that are off', () => {
    /** What Ramses Extras says of them, as they are on now. */
    const know = () => {
      tree.features = FEATURE_OPTIONS.map(({ value, label }) => ({
        id: value,
        name: label.split(' - ')[0],
        description: label.split(' - ')[1],
        enabled: on.has(value),
      }));
      tree.heating_enabled = on.has('heating_control');
    };
    const choose = async () => {
      if ($('#choose-features') === null) await click(tab('overview'));
      await click($('#choose-features'));
    };
    beforeEach(() => {
      tree.debugger = null;
      on = new Set(['hvac_fan_card']);
      know();
    });

    test('opens on the features, whatever was open before', async () => {
      await open();
      await choose();
      expect(heading()).toBe(FEATURES);
      expect(window.location.hash).toBe('#settings');
      // One of the same integration, and one of the other.
      for (const other of ['Advanced Settings', 'cc packet_log']) {
        await click(item(other));
        expect(heading()).toBe(other);
        await choose();
        expect(heading()).toBe(FEATURES);
        expect(form('features')).toBeDefined();
      }
      // The gear still opens on the one that was picked.
      await click(item('Advanced Settings'));
      await click(gear());
      await click(gear());
      expect(heading()).toBe('Advanced Settings');
    });

    test('the heating goes once it is turned on there', async () => {
      await open();
      await choose();
      expect(partsRow().hidden).toBe(true);
      press('heating_control');
      // What to show of it, all of it on.
      expect(partsRow().hidden).toBe(false);
      expect(valueOf('heating_control')).toEqual(PARTS);
      press('heating_control_dashboard');
      await click(save());
      expect(on.has('heating_control')).toBe(false);
      // Once more, to confirm.
      await click(save());
      expect(on.has('heating_control')).toBe(true);
      expect(PARTS.map((part) => saved[part])).toEqual([true, true, false]);
      know();
      await click(tab('overview'));
      await wait(1100);
      expect($('[data-example="heating_control"]')).toBeNull();
      expect(tab('home')).not.toBeNull();
    });

    describe('a button turns on its feature', () => {
      const button = (feature) => $(`[data-turn-on="${feature}"]`);
      const problem = () => $('main .error');
      const HEAT = 'heating_control';
      const asked = () => $('.overlay .dialog');
      const ticks = () => $$('.dialog input');
      const answerWith = (text) => click($$('.dialog button').find((el) => words(el) === text));
      /** Press the button, and leave everything on. */
      const turnOn = async () => {
        await click(button(HEAT));
        await answerWith('Turn on');
      };

      test('and asks what to show of the heating', async () => {
        await open();
        await click(button(HEAT));
        expect(words($('.dialog h2'))).toBe('Turn on Heating Control');
        expect(ticks().map((el) => words(el.parentElement))).toEqual(PART_NAMES);
        expect(ticks().map((el) => el.checked)).toEqual([true, true, true]);
        expect(on.has(HEAT)).toBe(false);

        // Another state comes in: what was picked stays.
        ticks()[1].checked = false;
        ticks()[1].dispatchEvent(new window.Event('change'));
        panel.hass = { ...hass, states: { 'sensor.other': { state: '1' } } };
        panel._render();
        await wait(1100);
        expect(ticks().map((el) => el.checked)).toEqual([true, false, true]);

        await answerWith('Turn on');
        expect(asked()).toBeNull();
        expect(on.has(HEAT)).toBe(true);
        expect(PARTS.map((part) => saved[part])).toEqual([true, false, true]);
        expect(words(button(HEAT))).toBe('Turning on…');
        expect(flows.size).toBe(0);
      });

      test.each([
        ['Cancel', () => answerWith('Cancel')],
        ['a click beside it', () => click($('.overlay'))],
        [
          'Escape',
          async () => {
            window.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape' }));
            await wait();
          },
        ],
      ])('and nothing has changed after %s', async (_name, cancel) => {
        await open();
        await click(button(HEAT));
        // In the dialog itself: that is not beside it.
        await click($('.dialog h2'));
        expect(asked()).not.toBeNull();
        await cancel();
        expect(asked()).toBeNull();
        expect([...on]).toEqual(['hvac_fan_card']);
        expect(modified).toBe(100);
        expect(flows.size).toBe(0);
        expect(problem()).toBeNull();
        // Still on the overview, and it can be pressed again.
        expect(window.location.hash).not.toBe('#settings');
        expect(words(button(HEAT))).toBe('Turn on');
        expect(button(HEAT).disabled).toBe(false);
        await turnOn();
        expect(on.has(HEAT)).toBe(true);
      });

      test('and the question is gone when the page is left', async () => {
        await open();
        await click(button(HEAT));
        await click(tab('devices'));
        expect(asked()).toBeNull();
        expect(flows.size).toBe(0);
        await click(tab('overview'));
        expect(asked()).toBeNull();
        expect(button(HEAT).disabled).toBe(false);

        // Before it was even asked: not on another page, which goes on.
        button(HEAT).click();
        await click(tab('devices'));
        expect(asked()).toBeNull();
        expect(panel._openDialog()).toBeFalsy();
        expect(flows.size).toBe(0);
        await click(tab('overview'));
        expect(asked()).toBeNull();

        // Another page of Home Assistant.
        await click(button(HEAT));
        expect(flows.size).toBe(1);
        panel.disconnectedCallback();
        await wait();
        expect(flows.size).toBe(0);
        panel.connectedCallback();
        await wait();
        expect(asked()).toBeNull();
        expect(on.has(HEAT)).toBe(false);
      });

      test('with those that were on, and leaves nothing open', async () => {
        await open();
        button(HEAT).click();
        // Pressed: neither of them can be pressed now.
        expect(words(button(HEAT))).toBe('Turning on…');
        expect($$('[data-turn-on]').every((b) => b.disabled)).toBe(true);
        await wait();
        await answerWith('Turn on');
        expect([...on].sort()).toEqual([HEAT, 'hvac_fan_card']);
        expect(started).toEqual(['ramses_extras']);
        expect(flows.size).toBe(0);
        expect(problem()).toBeNull();
        // Until Ramses Extras has it.
        expect(words(button(HEAT))).toBe('Turning on…');

        know();
        await wait(4000);
        expect(button(HEAT)).toBeNull();
        expect(tab('home')).not.toBeNull();
        expect($('.parts .on').dataset.tab).toBe('overview');

        // Off again: it can be pressed again.
        on.delete(HEAT);
        know();
        await click($('#refresh'));
        await wait(1100);
        expect(words(button(HEAT))).toBe('Turn on');
        expect(button(HEAT).disabled).toBe(false);
      });

      test('the debugger too', async () => {
        await open();
        await click(button('ramses_debugger'));
        // Nothing to choose of this one.
        expect(asked()).toBeNull();
        expect([...on].sort()).toEqual(['hvac_fan_card', 'ramses_debugger']);
        know();
        tree.debugger = { errors: 0, warnings: 0, messages: 1 };
        await wait(4000);
        expect(tab('log')).not.toBeNull();
      });

      test('the settings that were open before know of it', async () => {
        await open();
        await choose();
        expect(labels()).not.toContain(HEATING);
        await click(tab('overview'));
        await turnOn();
        know();
        await wait(4000);
        await click(gear());
        expect(labels()).toContain(HEATING);
        expect(valueOf('features')).toContain(HEAT);
        expect(flows.size).toBe(1);
      });

      test('says what went wrong, and can be pressed again', async () => {
        down = ['ramses_extras'];
        await open();
        await click(button(HEAT));
        expect(words(problem())).toBe('Heating Control: Entry not loaded');
        expect(button(HEAT).disabled).toBe(false);
        expect(on.has(HEAT)).toBe(false);

        down = [];
        await turnOn();
        expect(problem()).toBeNull();
        expect(on.has(HEAT)).toBe(true);
      });

      test('one that asks something first is turned on in the settings', async () => {
        await open();
        await click(button('device_simulator'));
        expect(heading()).toBe(FEATURES);
        // Not tried first: the list was only asked for by the settings.
        const lists = hass.callApi.mock.calls.filter(([, , b]) => b?.next_step_id === 'features');
        expect(lists).toHaveLength(1);
        expect(on.has('device_simulator')).toBe(false);
        expect(valueOf('features')).toEqual(['hvac_fan_card']);
      });

      test('the settings open too when it is not known what is asked', async () => {
        await open();
        // Another answer than the list of the features.
        broken = 'features';
        button(HEAT).click();
        await wait(0);
        broken = null;
        await wait(50);
        expect(heading()).toBe(FEATURES);
        expect(on.has(HEAT)).toBe(false);
        // Only that of the settings.
        expect(flows.size).toBe(1);
        await click(tab('overview'));
        expect(button(HEAT).disabled).toBe(false);
      });

      test('can be pressed again when it does not come', async () => {
        await open();
        await click(button(HEAT));
        // The time to think about the question does not count.
        await wait(80000);
        await answerWith('Turn on');
        await wait(50000);
        expect(button(HEAT).disabled).toBe(true);
        await wait(45000);
        expect(button(HEAT).disabled).toBe(false);
        expect(words(button(HEAT))).toBe('Turn on');
      });
    });

    test('on a phone: straight to the features, and Back by the list', async () => {
      small = true;
      await open();
      await choose();
      expect($('.settings').classList.contains('in-section')).toBe(true);
      expect(heading()).toBe(FEATURES);
      await goBack();
      expect($('.settings').classList.contains('in-section')).toBe(false);
      expect(labels()).toContain(FEATURES);
      // The arrow is a step back too, not one more.
      const steps = window.history.length;
      await click($('#to-overview'));
      await wait(50);
      expect($('#choose-features')).not.toBeNull();
      expect(window.history.length).toBe(steps);
      expect(window.location.hash).toBe('');
    });
  });

  test('says what is wrong when it is the one to start with', async () => {
    down = ['ramses_extras'];
    await open();
    await click(gear());
    expect(words($('.settings .error'))).toBe('Entry not loaded');
    expect(labels()).toEqual(['cc config', 'cc packet_log']);
    await click(item('cc config'));
    expect(heading()).toBe('cc config');
    expect($('.settings .error')).toBeNull();
  });
});

describe('A section of Ramses Extras', () => {
  const openSection = async (label) => {
    await open();
    await click(gear());
    await click(item(label));
  };

  test('is saved, and shows what is stored then', async () => {
    await openSection(DEBUGGER);
    expect(words($('.field-name'))).toBe('Home Assistant log path');
    expect(save().disabled).toBe(true);
    fill(POLL, 2000);
    expect(save().disabled).toBe(false);
    await click(save());
    expect(saved[POLL]).toBe(2000);
    expect(saved.path).toBe('/config/home-assistant.log');
    expect(heading()).toBe(DEBUGGER);
    expect(valueOf(POLL)).toBe(2000);
    expect(note()).toBe('Settings saved.');
    expect($('.nav-item.on .nav-label').textContent).toBe(DEBUGGER);

    // And again: it goes on in the flow that is back at its menu.
    const before = started.length;
    fill(POLL, 3000);
    await click(save());
    expect(saved[POLL]).toBe(3000);
    expect(note()).toBe('Settings saved.');
    expect(started.length).toBe(before);
    expect(flows.size).toBe(1);
  });

  test('says at the field that a value is not allowed, and keeps it', async () => {
    await openSection(DEBUGGER);
    fill(POLL, 1);
    await click(save());
    expect(form(POLL).error).toEqual({ [POLL]: 'value must be at least 250' });
    expect(form('ramses_debugger_log_path').error).toEqual({});
    expect(valueOf(POLL)).toBe(1);
    expect(note()).toBe('Not saved yet');
    expect($('.settings .error')).toBeNull();
    expect(saved[POLL]).toBe(1000);

    fill(POLL, 250);
    await click(save());
    expect(saved[POLL]).toBe(250);
    expect(form(POLL).error).toEqual({});
    expect(note()).toBe('Settings saved.');
  });

  test('does not say saved after a "back" that saved nothing', async () => {
    await openSection('Advanced Settings');
    fill('action', 'back');
    const before = loads();
    await click(save());
    await wait(4000);
    expect(heading()).toBe('Advanced Settings');
    expect(note()).toBe('');
    expect(valueOf('action')).toBe('save');
    expect(loads()).toBe(before);

    fill('log_level', 'debug');
    await click(save());
    await wait(4000);
    expect(saved.log_level).toBe('debug');
    expect(note()).toBe('Settings saved.');
    // The rest of the panel then has what changed.
    expect(loads()).toBeGreaterThan(before);
  });

  test('turning a feature off asks first, and takes it out of the list', async () => {
    await open();
    await click(gear());
    expect(save().disabled).toBe(true);
    fill('features', ['hvac_fan_card', 'heating_control']);
    await click(save());
    expect(heading()).toBe('Confirm Feature Removal');
    expect(labels()).toContain(DEBUGGER);
    expect(on.has('ramses_debugger')).toBe(true);

    await click(save());
    expect(on.has('ramses_debugger')).toBe(false);
    expect(heading()).toBe(FEATURES);
    expect(note()).toBe('Settings saved.');
    expect(labels()).not.toContain(DEBUGGER);
    // The others, and those of RAMSES RF, are still there, in their order.
    expect(labels()).toEqual([
      FEATURES,
      'Advanced Settings',
      HEATING,
      'Hvac Fan Card',
      'cc config',
      'cc packet_log',
    ]);
  });

  test('of the features has only the checkboxes, without a text', async () => {
    await open();
    await click(gear());
    expect(heading()).toBe(FEATURES);
    const { select } = form('features').schema[0].selector;
    expect(select).toMatchObject({ multiple: true, mode: 'list' });
    expect(offered()).toEqual(FEATURE_OPTIONS);
    expect($('.settings .description')).toBeNull();
    expect($$('.settings .field-name')).toHaveLength(0);
    // For who cannot see the page, the group still has its name.
    expect($('.settings .field').getAttribute('aria-label')).toBe('Features to Enable');

    // What is about to change is still said, and the others keep theirs.
    fill('features', ['ramses_debugger', 'heating_control']);
    await click(save());
    expect(heading()).toBe('Confirm Feature Removal');
    expect($('.settings .description')).not.toBeNull();
    await click(item(DEBUGGER));
    expect($('.settings .description')).not.toBeNull();
    expect($$('.settings .field-name').length).toBeGreaterThan(1);
  });

  test('of the features has the heating as one of them, and not the page itself', async () => {
    await open();
    await click(gear());
    expect(offered()).toEqual(FEATURE_OPTIONS);

    fill('features', ['hvac_fan_card', 'ramses_debugger']);
    await click(tab('home'));
    expect(changes()).toEqual(['Heating Control: off']);
    await say('Keep editing');
    await click(save());
    expect(heading()).toBe('Confirm Feature Removal');
    expect(words($('.settings .description'))).toBe(
      '- Heating Control (heating_control): DISABLED'
    );
    expect([...flows.values()].at(-1).features).toEqual(['hvac_fan_card', 'ramses_debugger']);
  });

  describe('of the features has what to show of the heating', () => {
    const lists = () => $$('.settings .choices ha-form').map((f) => f.schema[0]);
    const partsIn = () => valueOf('heating_control');

    test('below it, while it is ticked', async () => {
      saved.ramses_rf_ui_card = false;
      await open();
      await click(gear());
      // The features up to the heating, its ticks, the other features.
      expect(lists().map(({ selector }) => selector.select.options.map((o) => o.label))).toEqual([
        FEATURE_OPTIONS.slice(0, 3).map((o) => o.label),
        PART_NAMES,
        FEATURE_OPTIONS.slice(3).map((o) => o.label),
      ]);
      expect(lists().every(({ selector: { select: s } }) => s.multiple && s.mode === 'list')).toBe(
        true
      );
      expect(partsRow().hidden).toBe(false);
      expect(partsRow().getAttribute('aria-label')).toBe('What to show of Heating Control');
      expect(partsIn()).toEqual(['heating_control_page', 'heating_control_dashboard']);
      expect(partsRow().scrollIntoView).not.toHaveBeenCalled();

      press('heating_control');
      expect(partsRow().hidden).toBe(true);
      press('ramses_debugger');
      expect(partsRow().hidden).toBe(true);
      expect(partsRow().scrollIntoView).not.toHaveBeenCalled();
      press('heating_control');
      expect(partsRow().hidden).toBe(false);
      // It can open below what is in view.
      expect(partsRow().scrollIntoView).toHaveBeenCalledTimes(1);
      press('ramses_debugger');
      expect(partsRow().scrollIntoView).toHaveBeenCalledTimes(1);
      // Everything as it was.
      expect(note()).toBe('');
      expect(save().disabled).toBe(true);
    });

    test('saved with the features, also when only that is changed', async () => {
      await open();
      await click(gear());
      press('ramses_rf_ui_card');
      expect(partsIn()).toEqual(['heating_control_page', 'heating_control_dashboard']);
      expect(note()).toBe('Not saved yet');
      await click(save());
      expect(saved.ramses_rf_ui_card).toBeUndefined();
      await click(save());
      expect(PARTS.map((part) => saved[part])).toEqual([true, false, true]);
      expect([...on]).toEqual(['hvac_fan_card', 'ramses_debugger', 'heating_control']);
      expect(note()).toBe('Settings saved.');
      expect(partsIn()).toEqual(['heating_control_page', 'heating_control_dashboard']);
    });

    test('without losing a tick in the other part of the list', async () => {
      await open();
      await click(gear());
      press('device_simulator');
      press('hvac_fan_card');
      expect(valueOf('features')).toEqual([
        'ramses_debugger',
        'heating_control',
        'device_simulator',
      ]);
      expect(partsIn()).toEqual(PARTS);
      // What is sent too, not only what the lists show.
      await click(save());
      const { features, parts } = [...flows.values()].at(-1);
      expect([...features].sort()).toEqual([
        'device_simulator',
        'heating_control',
        'ramses_debugger',
      ]);
      expect(parts).toEqual(Object.fromEntries(PARTS.map((part) => [part, true])));
    });

    test('which is no change while the heating stays off', async () => {
      on.delete('heating_control');
      await open();
      await click(gear());
      expect(partsRow().hidden).toBe(true);
      press('heating_control');
      press('heating_control_page');
      expect(note()).toBe('Not saved yet');
      press('heating_control');
      expect(note()).toBe('');
      expect(save().disabled).toBe(true);
      // Nothing to ask.
      await click(item('Advanced Settings'));
      expect(dialog()).toBeNull();
      expect(heading()).toBe('Advanced Settings');
    });

    test('and says by name what is not saved yet', async () => {
      await open();
      await click(gear());
      press('hvac_fan_card');
      press('heating_control_dashboard');
      await click(item('Advanced Settings'));
      expect(changes()).toEqual(['HVAC Fan Card: off', `${PART_NAMES[2]}: off`]);
      await say('Save');
      expect(on.has('hvac_fan_card')).toBe(false);
      expect(saved.heating_control_dashboard).toBe(false);
      expect(heading()).toBe('Advanced Settings');
    });
  });

  test('of the heating has three switches: with their names, without an introduction', async () => {
    await openSection(HEATING);
    expect(started.at(-1)).toBe('ramses_extras');
    expect([...flows.values()].at(-1).step).toBe('feature_heating_control');
    expect(heading()).toBe(HEATING);
    expect($('.settings .description')).toBeNull();
    // Without them nobody knows what the switches are for.
    expect($$('.settings .field-name').map(words)).toEqual(PART_NAMES);
    for (const [i, part] of PARTS.entries()) {
      await openSection(HEATING);
      fill(part, false);
      await click(tab('home'));
      expect(words(dialog())).toContain('Changed in Heating Control, but not saved yet:');
      expect(changes()).toEqual([PART_NAMES[i]]);
      await say('Discard');
    }
  });

  test('that cannot be opened says so, and does not keep asking', async () => {
    broken = 'feature_hvac_fan_card';
    await openSection('Hvac Fan Card');
    expect(words($('.settings .error'))).toBe('This section could not be opened.');
    const calls = hass.callApi.mock.calls.length;
    await wait(5000);
    expect(hass.callApi.mock.calls.length).toBe(calls);
    await click(item(DEBUGGER));
    expect(heading()).toBe(DEBUGGER);
    expect($('.settings .error')).toBeNull();
  });

  test.each([
    ['in the list', '#settings', 7],
    ['of only the debugger', '#debugger-settings', 0],
  ])('%s is opened again when the page was hidden for a while', async (_what, hash, listed) => {
    await open({ hash });
    if (listed) await click(item(DEBUGGER));
    panel.disconnectedCallback();
    await wait(600000);
    expect(flows.size).toBe(0);
    panel.connectedCallback();
    await wait();
    expect(heading()).toBe(DEBUGGER);
    expect(words($('.settings .notice'))).toContain('not saved is gone');
    expect($$('.nav-item').length).toBe(listed);
    fill(POLL, 2000);
    await click(save());
    expect(saved[POLL]).toBe(2000);
    expect(note()).toBe('Settings saved.');
  });

  test('one of RAMSES RF is saved as before', async () => {
    await openSection('cc config');
    fill('every', 90);
    await click(save());
    expect(heading()).toBe('cc config');
    expect(note()).toBe('Settings saved.');
    expect(started.at(-1)).toBe('ramses_cc');
  });
});

describe('What is not saved yet', () => {
  const openChanged = async () => {
    await open();
    await click(gear());
    await click(item(DEBUGGER));
    fill(POLL, 2000);
  };
  const stays = () => {
    expect(dialog()).toBeNull();
    expect(window.location.hash).toBe('#settings');
    expect(heading()).toBe(DEBUGGER);
    expect(valueOf(POLL)).toBe(2000);
    expect(note()).toBe('Not saved yet');
  };

  test.each([
    ['another section', () => click(item('cc config')), () => expect(heading()).toBe('cc config')],
    ['a tab', () => click(tab('home')), () => expect(window.location.hash).toBe('#home')],
    ['the gear', () => click(gear()), () => expect(window.location.hash).toBe('#overview')],
    ['Back', () => goBack(), () => expect(window.location.hash).toBe('')],
  ])('is asked about before %s opens', async (_what, leave, isThere) => {
    await openChanged();
    const entries = window.history.length;
    for (let time = 0; time < 2; time += 1) {
      await leave();
      expect(dialog().hasAttribute('open')).toBe(true);
      expect(words(dialog())).toContain(`Changed in ${DEBUGGER}, but not saved yet:`);
      expect(changes()).toEqual(['Default polling interval (ms)']);
      expect($$('dialog').length).toBe(1);
      await say('Keep editing');
      stays();
    }
    expect(saved[POLL]).toBe(1000);
    expect(window.history.length).toBe(entries);

    await leave();
    await say('Discard');
    isThere();
    expect(dialog()).toBeNull();
    expect(saved[POLL]).toBe(1000);
    if (!$('.settings')) await click(gear());
    await click(item(DEBUGGER));
    expect(valueOf(POLL)).toBe(1000);

    fill(POLL, 3000);
    await leave();
    await say('Save');
    isThere();
    expect(saved[POLL]).toBe(3000);
    expect(dialog()).toBeNull();
  });

  test('is not asked about without a change, nor while it is being saved', async () => {
    await open();
    await click(gear());
    // Off and on again: the same, in another order.
    fill('features', ['ramses_debugger', 'heating_control']);
    expect(note()).toBe('Not saved yet');
    fill('features', ['ramses_debugger', 'heating_control', 'hvac_fan_card']);
    expect(note()).toBe('');
    await click(item(DEBUGGER));
    expect(heading()).toBe(DEBUGGER);

    fill(POLL, 2000);
    save().click();
    tab('home').click();
    expect(dialog()).toBeNull();
    await wait();
    expect(window.location.hash).toBe('#home');
    expect(saved[POLL]).toBe(2000);
  });

  test('says which features go on and off, and saves them in one go', async () => {
    await open();
    await click(gear());
    fill('features', ['heating_control', 'ramses_debugger']);
    await click(tab('home'));
    expect(changes()).toEqual(['HVAC Fan Card: off']);
    await say('Keep editing');

    // The debugger is where to go to, and it is turned off.
    fill('features', ['heating_control', 'hvac_fan_card']);
    await click(item(DEBUGGER));
    expect(changes()).toEqual(['Ramses Debugger: off']);
    await say('Save');
    expect([...on]).toEqual(['heating_control', 'hvac_fan_card']);
    expect(heading()).toBe(FEATURES);
    expect(note()).toBe('Settings saved.');
    expect(labels()).not.toContain(DEBUGGER);

    fill('features', ['heating_control', 'hvac_fan_card', 'ramses_debugger']);
    await click(item('Hvac Fan Card'));
    expect(changes()).toEqual(['Ramses Debugger: on']);
    await say('Save');
    expect(on.has('ramses_debugger')).toBe(true);
    expect(heading()).toBe('Hvac Fan Card');
    expect($$('.nav-item.on').map(words)).toEqual(['Hvac Fan Card']);
  });

  test('stays open for what is still to be answered, or is refused', async () => {
    await open();
    await click(gear());
    fill('features', ['heating_control', 'device_simulator']);
    await click(tab('home'));
    await say('Save');
    expect(window.location.hash).toBe('#settings');
    expect(form('acknowledge')).toBeDefined();
    expect(on.has('device_simulator')).toBe(false);

    await click(item(DEBUGGER));
    fill(POLL, 100);
    await click(tab('home'));
    await say('Save');
    expect(window.location.hash).toBe('#settings');
    expect(valueOf(POLL)).toBe(100);
    expect(form(POLL).error[POLL]).toContain('at least 250');
    expect(dialog()).toBeNull();
  });

  test('is asked about in the settings of only the debugger', async () => {
    await open({ hash: '#log' });
    await click(gear());
    fill(POLL, 2000);
    await goBack();
    expect(window.location.hash).toBe('#debugger-settings');
    await say('Keep editing');
    expect(valueOf(POLL)).toBe(2000);
    await click(tab('traffic'));
    await say('Save');
    expect(window.location.hash).toBe('#traffic');
    expect(saved[POLL]).toBe(2000);
  });

  test('after Back and an answer the overview is still one step back', async () => {
    await openChanged();
    await goBack();
    await say('Keep editing');
    await click(tab('overview'));
    const goesBack = jest.spyOn(window.history, 'back');
    await say('Discard');
    expect(goesBack).toHaveBeenCalledTimes(1);
    goesBack.mockRestore();
    expect($('.settings')).toBeNull();
  });

  test('is asked about once when Back is pressed again', async () => {
    await openChanged();
    await goBack();
    await goBack();
    expect($$('dialog')).toHaveLength(1);
    await say('Keep editing');
    stays();

    // The settings are a step of their own as before.
    await click(tab('home'));
    await say('Discard');
    expect(window.location.hash).toBe('#home');
    await goBack();
    expect(window.location.hash).toBe('#settings');
    expect($('.settings')).not.toBeNull();
    expect(dialog()).toBeNull();
  });

  test('is kept when the question is closed with Escape', async () => {
    await openChanged();
    await click(tab('home'));
    dialog().dispatchEvent(new window.Event('close'));
    stays();
  });

  test('is asked about by a link to another page of Home Assistant', async () => {
    const link = document.createElement('a');
    link.href = '/lovelace';
    link.append(document.createElement('span'));
    document.body.append(link);
    let gone = 0;
    link.addEventListener('click', (e) => {
      e.preventDefault();
      gone += 1;
    });
    const press = async (more = {}) => {
      link.firstChild.dispatchEvent(
        new window.MouseEvent('click', { bubbles: true, cancelable: true, composed: true, ...more })
      );
      await wait();
    };
    await openChanged();
    await press();
    expect(gone).toBe(0);
    await say('Keep editing');
    expect(gone).toBe(0);
    stays();
    // In a new browser tab: this page stays.
    await press({ ctrlKey: true });
    expect(gone).toBe(1);
    link.target = '_blank';
    await press();
    expect(gone).toBe(2);
    link.target = '';
    await press();
    await say('Save');
    expect(gone).toBe(3);
    expect(saved[POLL]).toBe(2000);
    await press();
    expect(gone).toBe(4);

    // Nor when the panel is not on the page.
    fill(POLL, 3000);
    panel.disconnectedCallback();
    await press();
    expect(gone).toBe(5);
  });

  test('is asked about by the browser when its tab is closed', async () => {
    const closes = () =>
      window.dispatchEvent(new window.Event('beforeunload', { cancelable: true }));
    await openChanged();
    expect(closes()).toBe(false);
    fill(POLL, 1000);
    expect(closes()).toBe(true);
    fill(POLL, 2000);
    panel.disconnectedCallback();
    expect(closes()).toBe(true);
  });
});

describe('The gear in the debugger', () => {
  test('opens only the settings of the debugger', async () => {
    await open({ hash: '#traffic' });
    await click(gear());
    expect(heading()).toBe(DEBUGGER);
    expect(form(POLL)).toBeDefined();
    expect($$('.nav-item')).toEqual([]);
    expect($('#open-on')).toBeNull();
    expect($('.settings-back')).toBeNull();
    // Still in the debugger, with its pages next to it.
    expect(words($('.parts .on'))).toBe('Debugger');
    expect($$('nav:not(.parts) .tab').map(words)).toEqual([
      'Log',
      'Traffic',
      'Packet log',
      'Downloads',
    ]);
    expect($$('nav:not(.parts) .on')).toEqual([]);
    expect(gear().getAttribute('aria-pressed')).toBe('true');
    // Nothing is asked of RAMSES RF for it.
    expect(started).toEqual(['ramses_extras']);

    fill(POLL, 2000);
    await click(save());
    expect(saved[POLL]).toBe(2000);
    expect(note()).toBe('Settings saved.');
    expect($$('.nav-item')).toEqual([]);

    await click(gear());
    expect(window.location.hash).toBe('#traffic');
    expect($('#feature-slot')).not.toBeNull();
    panel.disconnectedCallback();
    await wait();
    expect(flows.size).toBe(0);
  });

  test('from any other page it opens them all', async () => {
    await open({ hash: '#log' });
    await click(gear());
    await click(tab('overview'));
    await click(tab('home'));
    await click(gear());
    expect(labels()).toContain(DEBUGGER);
    expect(labels()).toContain('cc config');
    expect(heading()).toBe('cc config');
  });

  test('Back and Forward keep the two apart', async () => {
    await open();
    await click(gear());
    await click(tab('log'));
    await click(gear());
    expect($$('.nav-item')).toEqual([]);
    await goBack();
    expect($('#feature-slot')).not.toBeNull();
    await goBack();
    expect(labels()).toContain(FEATURES);
    await goBack(2);
    expect($$('.nav-item')).toEqual([]);
    expect(heading()).toBe(DEBUGGER);
    // The gear goes to a page, never to the other settings.
    await click(gear());
    expect($('.settings')).toBeNull();
  });

  test('a reload stays there, and the gear then goes to the log', async () => {
    await open({ hash: '#debugger-settings' });
    expect(heading()).toBe(DEBUGGER);
    await click(gear());
    expect(window.location.hash).toBe('#log');
  });

  test('is left for the overview when the debugger is turned off', async () => {
    await open({ hash: '#debugger-settings' });
    tree.debugger = null;
    panel._load();
    await wait(1100);
    expect($('.settings')).toBeNull();
    expect($$('.box').length).toBeGreaterThan(0);
  });

  test('is not redrawn while it is open', async () => {
    await open({ hash: '#debugger-settings' });
    fill(POLL, 2000);
    const slot = $('#settings-slot');
    tree.debugger.errors = 3;
    panel._load();
    await wait(1100);
    expect($('#settings-slot')).toBe(slot);
    expect($('.parts [data-tab="log"] .missing-count').textContent).toBe('3');
    expect(valueOf(POLL)).toBe(2000);
  });

  test('the counts are loaded again after a save, and when it is closed', async () => {
    // On a big screen the gateways next to it are kept up to date anyway.
    small = true;
    await open({ hash: '#debugger-settings' });
    const before = loads();
    await wait(60000);
    expect(loads()).toBe(before);
    fill(POLL, 2000);
    await click(save());
    expect(loads()).toBe(before + 1);
    await wait(120000);
    const after = loads();
    await click(gear());
    expect(loads()).toBe(after + 1);
  });

  test('is not the page used last', async () => {
    await open();
    await click(gear());
    $('#open-on').value = 'last';
    $('#open-on').dispatchEvent(new window.Event('change'));
    await click(tab('traffic') ?? tab('log'));
    await click(gear());
    panel.disconnectedCallback();
    await open();
    expect($('.settings')).toBeNull();
    expect(words($('.parts .on'))).toBe('Debugger');
  });

  test('on a phone: the form, without a list to go back to', async () => {
    small = true;
    await open({ hash: '#log' });
    await click(gear());
    expect($('.settings').classList.contains('in-section')).toBe(true);
    expect($('.settings-back')).toBeNull();
    expect(words($('h1'))).toBe('Debugger');
    await goBack();
    expect($('#feature-slot')).not.toBeNull();

    // From the overview: the list first.
    await click($('#to-overview'));
    await click(gear());
    expect($('.settings').classList.contains('in-section')).toBe(false);
    expect(labels()[0]).toBe(FEATURES);
    expect($('#open-on')).not.toBeNull();
  });
});
