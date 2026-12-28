/**
 * Tests for the settings of the panel of all components: the options of
 * Ramses Extras are in the list with those of ramses_cc, and in the
 * debugger the gear opens only the settings of the debugger.
 *
 * What the features describe of their settings is what the backend really
 * says: test_settings_page.py checks that file against it.
 *
 * The options flows answer as those of Home Assistant do: each has its own
 * id, is gone once it is closed, and the one of Ramses Extras goes back to
 * its menu after a save.
 */

import { readFileSync } from 'fs';
import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';

const { options: TEXTS } = JSON.parse(
  readFileSync(
    new URL('../../custom_components/ramses_extras/translations/en.json', import.meta.url),
    'utf8'
  )
);
/** The settings while nothing is saved and every feature is off. */
const DESCRIBED = readFileSync(
  new URL('../features/ramses_rf_ui/settings_page.json', import.meta.url),
  'utf8'
);
const WS = 'ramses_extras/ramses_rf_ui';
const POLL = 'ramses_debugger_default_poll_ms';
const DASHBOARD = 'heating_control_dashboard';
const DEBUGGER = 'Ramses Debugger';
const ADVANCED = 'Advanced Settings';
/** One that is still a form of the options flow, and a field in it. */
const FAN = 'Hvac Fan Card';
const SPEED = 'max_speed';
const FEATURES = 'Enable/Disable Features';
const HEATING = 'Heating Control';
const OTHER_OPTIONS = ['config', 'packet_log'];
const CARDS = ['ramses-log-explorer', 'ramses-traffic-analyser', 'ramses-packet-log-explorer'];

let hass;
let panel;
let root;
let tree;
let states;
/** The options Ramses Extras has saved, and which features are on. */
let saved;
let on;
let modified;
/** The open flows, by id: `{domain, step}`. */
let flows;
let started;
/** What was sent to save the settings that are described. */
let sent;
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
  if (id === 'feature_hvac_fan_card')
    return [
      field('note', saved.note ?? '', { type: 'string' }),
      field(SPEED, saved[SPEED] ?? 1000, { type: 'integer' }),
      field('action', 'save', select([], { mode: 'list' })),
    ];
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
  } else if (flow.step === 'feature_hvac_fan_card' && body.action === 'save') {
    if (body[SPEED] < 250) throw refuse({ errors: { [SPEED]: 'value must be at least 250' } });
    saved = { ...saved, note: body.note, [SPEED]: body[SPEED] };
    modified += 1;
  } else if (flow.step === 'advanced_settings') {
    return form(`advanced_yaml_${body.action.split('_')[0]}`, [field('action', 'back')]);
  } else if (flow.step.startsWith('advanced_yaml')) {
    // Back gives the form of the section, an import the menu.
    if (body.action === 'back') return form('advanced_settings', []);
    on = new Set(['heating_control']);
    saved = { log_level: 'error' };
    modified += 1;
  }
  return go(menuOf(domain));
};

/** What the backend says of the settings, with what is saved now. */
const settings = () => {
  const now = JSON.parse(DESCRIBED);
  const its = (step) => on.has(step.replace('feature_', ''));
  now.menu = menuOf('ramses_extras').menu_options.filter(
    (s) => !s.startsWith('feature_') || its(s)
  );
  for (const feature of now.features) feature.on = on.has(feature.id);
  for (const { settings: all } of Object.values(now.sections))
    for (const setting of all) setting.value = saved[setting.key] ?? setting.default;
  return now;
};

/** Saving them: all of it, or nothing and why. */
const saveSettings = ({ features, options, understood }) => {
  sent.push({ features, options, understood });
  if (down.includes('save')) throw new Error('Connection lost');
  const errors = {};
  const known = Object.values(settings().sections).flatMap((section) => section.settings);
  for (const [key, value] of Object.entries(options)) {
    const { minimum, maximum } = known.find((setting) => setting.key === key);
    if (value < minimum || value > maximum || value === '/refused') errors[key] = 'No, sorry.';
  }
  if (features.device_simulator && !understood.device_simulator) errors.device_simulator = 'Read.';
  if (Object.keys(errors).length) return { errors };
  for (const [id, now] of Object.entries(features)) on[now ? 'add' : 'delete'](id);
  saved = { ...saved, ...options };
  modified += 1;
  return settings();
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
  callWS: jest.fn(async ({ type, domain, ...more }) => {
    if (type === `${WS}/settings`) {
      if (down.includes('ramses_extras')) throw new Error('Entry not loaded');
      return settings();
    }
    if (type === `${WS}/settings/save`) {
      await new Promise((done) => setTimeout(done, 5));
      return saveSettings(more);
    }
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
const valueOf = (name) => form(name).data[name];
const fill = (name, value) =>
  form(name).dispatchEvent(
    new window.CustomEvent('value-changed', { detail: { value: { [name]: value } } })
  );
const save = () => $('.form-actions .accept');
const note = () => $('.save-note').textContent;
const dialog = () => $('dialog');
const changes = () => $$('dialog li').map(words);

// What is described: checkboxes, and sentences with values in them.
const tick = (text) =>
  $$('.setting-tick')
    .find((el) => words(el).startsWith(text))
    ?.querySelector('input');
const press = (text) => {
  const box = tick(text);
  box.checked = !box.checked;
  box.dispatchEvent(new window.Event('change'));
};
const partsRow = () => $('.tick-more[aria-label^="What to show"]');
const sentences = () => $$('.sentence').map(words);
const value = (key) => $(`.value[data-setting="${key}"]`);
const editor = () => $('.editor');
const pick = (text) => click($$('.pick').find((el) => words(el) === text));
const type = (text) => {
  const input = editor().querySelector('input');
  input.value = text;
  input.dispatchEvent(new window.Event('input'));
};
/** Open a value, and type another one. */
const change = async (key, text) => {
  if (value(key).getAttribute('aria-expanded') === 'false') await click(value(key));
  type(text);
};
const bar = () => $('.unsaved');
/** What the bar says is changed: "name: old new". */
const listed = () => $$('.unsaved li > span').map(words);
const said = () => words($('.unsaved p'));
const button = (text) => $$('.unsaved .act').find((el) => words(el).startsWith(text));
const pressBar = (text) => click(button(text));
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
  };
  saved = {};
  sent = [];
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
      ADVANCED,
      HEATING,
      FAN,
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
    // None for what is described; that of RAMSES RF was only for its list.
    expect(started).toEqual(['ramses_cc']);
    expect(flows.size).toBe(0);
    await click(item('cc config'));
    expect(flows.size).toBe(1);
    await click(item(DEBUGGER));
    expect(flows.size).toBe(0);
    await click(item(FAN));
    expect([...flows.values()]).toEqual([
      { domain: 'ramses_extras', step: 'feature_hvac_fan_card' },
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
    expect(tick(HEATING).checked).toBe(true);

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
    press(DEBUGGER);
    down = [];
    // As when the panel is put back on the page.
    panel._settings.show();
    await wait();
    expect(tick(DEBUGGER).checked).toBe(false);
    expect(listed()).toEqual([`${DEBUGGER}: on off`]);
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
    expect(tick(HEATING)).toBeDefined();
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
      for (const other of [ADVANCED, 'cc packet_log']) {
        await click(item(other));
        expect(heading()).toBe(other);
        await choose();
        expect(heading()).toBe(FEATURES);
        expect(tick(HEATING)).toBeDefined();
      }
      // The gear still opens on the one that was picked.
      await click(item(ADVANCED));
      await click(gear());
      await click(gear());
      expect(heading()).toBe(ADVANCED);
    });

    test('the heating goes once it is turned on there', async () => {
      await open();
      await choose();
      expect(partsRow().hidden).toBe(true);
      press(HEATING);
      // What to show of it, all of it on.
      expect(partsRow().hidden).toBe(false);
      expect(PART_NAMES.map((name) => tick(name).checked)).toEqual([true, true, true]);
      press(PART_NAMES[2]);
      expect(on.has('heating_control')).toBe(false);
      await pressBar('Save');
      expect(on.has('heating_control')).toBe(true);
      expect(saved).toEqual({ [DASHBOARD]: false });
      know();
      await click(tab('overview'));
      await wait(1100);
      expect($('[data-example="heating_control"]')).toBeNull();
      expect(tab('home')).not.toBeNull();
    });

    describe('a button turns on its feature', () => {
      const turn = (feature) => $(`[data-turn-on="${feature}"]`);
      const problem = () => $('main .error');
      const HEAT = 'heating_control';
      const asked = () => $('.overlay .dialog');
      const ticks = () => $$('.dialog input');
      const answerWith = (text) => click($$('.dialog button').find((el) => words(el) === text));
      /** Press the button, and leave everything on. */
      const turnOn = async () => {
        await click(turn(HEAT));
        await answerWith('Turn on');
      };

      test('and asks what to show of the heating', async () => {
        await open();
        await click(turn(HEAT));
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
        expect(words(turn(HEAT))).toBe('Turning on…');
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
        await click(turn(HEAT));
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
        expect(words(turn(HEAT))).toBe('Turn on');
        expect(turn(HEAT).disabled).toBe(false);
        await turnOn();
        expect(on.has(HEAT)).toBe(true);
      });

      test('and the question is gone when the page is left', async () => {
        await open();
        await click(turn(HEAT));
        await click(tab('devices'));
        expect(asked()).toBeNull();
        expect(flows.size).toBe(0);
        await click(tab('overview'));
        expect(asked()).toBeNull();
        expect(turn(HEAT).disabled).toBe(false);

        // Before it was even asked: not on another page, which goes on.
        turn(HEAT).click();
        await click(tab('devices'));
        expect(asked()).toBeNull();
        expect(panel._openDialog()).toBeFalsy();
        expect(flows.size).toBe(0);
        await click(tab('overview'));
        expect(asked()).toBeNull();

        // Another page of Home Assistant.
        await click(turn(HEAT));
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
        turn(HEAT).click();
        // Pressed: neither of them can be pressed now.
        expect(words(turn(HEAT))).toBe('Turning on…');
        expect($$('[data-turn-on]').every((b) => b.disabled)).toBe(true);
        await wait();
        await answerWith('Turn on');
        expect([...on].sort()).toEqual([HEAT, 'hvac_fan_card']);
        expect(started).toEqual(['ramses_extras']);
        expect(flows.size).toBe(0);
        expect(problem()).toBeNull();
        // Until Ramses Extras has it.
        expect(words(turn(HEAT))).toBe('Turning on…');

        know();
        await wait(4000);
        expect(turn(HEAT)).toBeNull();
        expect(tab('home')).not.toBeNull();
        expect($('.parts .on').dataset.tab).toBe('overview');

        // Off again: it can be pressed again.
        on.delete(HEAT);
        know();
        await click($('#refresh'));
        await wait(1100);
        expect(words(turn(HEAT))).toBe('Turn on');
        expect(turn(HEAT).disabled).toBe(false);
      });

      test('the debugger too', async () => {
        await open();
        await click(turn('ramses_debugger'));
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
        expect(tick(HEATING).checked).toBe(true);
        expect(flows.size).toBe(0);
      });

      test('says what went wrong, and can be pressed again', async () => {
        down = ['ramses_extras'];
        await open();
        await click(turn(HEAT));
        expect(words(problem())).toBe('Heating Control: Entry not loaded');
        expect(turn(HEAT).disabled).toBe(false);
        expect(on.has(HEAT)).toBe(false);

        down = [];
        await turnOn();
        expect(problem()).toBeNull();
        expect(on.has(HEAT)).toBe(true);
      });

      test('one that asks something first is turned on in the settings', async () => {
        await open();
        await click(turn('device_simulator'));
        expect(heading()).toBe(FEATURES);
        // Not tried first.
        const lists = hass.callApi.mock.calls.filter(([, , b]) => b?.next_step_id === 'features');
        expect(lists).toHaveLength(0);
        expect(on.has('device_simulator')).toBe(false);
        expect(tick('Device Simulator').checked).toBe(false);
      });

      test('the settings open too when it is not known what is asked', async () => {
        await open();
        // Another answer than the list of the features.
        broken = 'features';
        turn(HEAT).click();
        await wait(0);
        broken = null;
        await wait(50);
        expect(heading()).toBe(FEATURES);
        expect(on.has(HEAT)).toBe(false);
        expect(flows.size).toBe(0);
        await click(tab('overview'));
        expect(turn(HEAT).disabled).toBe(false);
      });

      test('can be pressed again when it does not come', async () => {
        await open();
        await click(turn(HEAT));
        // The time to think about the question does not count.
        await wait(80000);
        await answerWith('Turn on');
        await wait(50000);
        expect(turn(HEAT).disabled).toBe(true);
        await wait(45000);
        expect(turn(HEAT).disabled).toBe(false);
        expect(words(turn(HEAT))).toBe('Turn on');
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

  describe('on a big screen, longer than the section next to it', () => {
    let observers;
    const main = () => $('.settings-main');
    const sizeOf = () => observers.find(({ watched }) => watched.has(main()));
    /** The section has this height now, and begins there on the screen. */
    const grows = (height, top) => {
      const target = main();
      Object.defineProperty(target, 'offsetHeight', { value: height, configurable: true });
      target.getBoundingClientRect = () => ({ top });
      sizeOf().changed([{ target }]);
    };

    beforeEach(() => {
      observers = [];
      window.ResizeObserver = class {
        constructor(changed) {
          this.changed = changed;
          this.watched = new Set();
          observers.push(this);
        }
        observe(el) {
          this.watched.add(el);
        }
        disconnect() {
          this.watched.clear();
        }
      };
      // The bar with the gateways is above it.
      jest.spyOn(window, 'getComputedStyle').mockReturnValue({ scrollMarginTop: '78px' });
    });

    afterEach(() => {
      delete window.ResizeObserver;
    });

    test('tells how high the section is, to keep it in view', async () => {
      await open();
      await click(gear());
      const first = main();
      grows(400, 300);
      expect($('.settings').style.getPropertyValue('--section')).toBe('400px');
      await click(item(DEBUGGER));
      expect(main()).not.toBe(first);
      expect([...sizeOf().watched]).toEqual([main()]);
      grows(650, 300);
      expect($('.settings').style.getPropertyValue('--section')).toBe('650px');
    });

    test('shows how a section begins when it is picked', async () => {
      await open();
      await click(gear());
      const { scrollIntoView } = window.Element.prototype;
      const shown = () => scrollIntoView.mock.contexts.filter((el) => el === $('.settings')).length;
      // Only when it is picked, not when the settings are opened.
      grows(1200, -40);
      expect(shown()).toBe(0);
      await click(item(DEBUGGER));
      grows(1200, 78);
      expect(shown()).toBe(0);
      grows(1200, 70);
      expect(shown()).toBe(1);

      // A form gets its fields a bit later.
      await click(item('cc config'));
      grows(100, 86);
      await wait(500);
      grows(1200, -40);
      expect(shown()).toBe(2);
      await wait(600);
      grows(1300, -40);
      expect(shown()).toBe(2);
    });

    test.each(['pointerdown', 'keydown', 'wheel'])(
      'stays where the user is after a %s in it',
      async (type) => {
        await open();
        await click(gear());
        await click(item(FEATURES));
        window.Element.prototype.scrollIntoView.mockClear();
        main().dispatchEvent(new window.Event(type, { bubbles: true }));
        // As when a tick has more to show below it.
        grows(1300, -40);
        expect($('.settings').scrollIntoView).not.toHaveBeenCalled();
      }
    );
  });
});

describe('A section of Ramses Extras with a form', () => {
  const openSection = async (label) => {
    await open();
    await click(gear());
    await click(item(label));
  };

  test('is saved, and shows what is stored then', async () => {
    await openSection(FAN);
    expect(words($('.field-name'))).toBe('note');
    fill(SPEED, 2000);
    await click(save());
    expect(saved).toEqual({ note: '', [SPEED]: 2000 });
    expect(heading()).toBe(FAN);
    expect(valueOf(SPEED)).toBe(2000);
    expect(note()).toBe('Settings saved.');
    expect($('.nav-item.on .nav-label').textContent).toBe(FAN);

    // And again: it goes on in the flow that is back at its menu.
    const before = started.length;
    fill(SPEED, 3000);
    await click(save());
    expect(saved[SPEED]).toBe(3000);
    expect(note()).toBe('Settings saved.');
    expect(started.length).toBe(before);
    expect(flows.size).toBe(1);
  });

  test('says at the field that a value is not allowed, and keeps it', async () => {
    await openSection(FAN);
    fill(SPEED, 1);
    await click(save());
    expect(form(SPEED).error).toEqual({ [SPEED]: 'value must be at least 250' });
    expect(form('note').error).toEqual({});
    expect(valueOf(SPEED)).toBe(1);
    expect(note()).toBe('Not saved yet');
    expect($('.settings .error')).toBeNull();
    expect(saved).toEqual({});

    fill(SPEED, 250);
    await click(save());
    expect(saved[SPEED]).toBe(250);
    expect(form(SPEED).error).toEqual({});
    expect(note()).toBe('Settings saved.');
  });

  test('does not say saved after a "back" that saved nothing', async () => {
    await openSection(FAN);
    fill('action', 'back');
    const before = loads();
    await click(save());
    await wait(4000);
    expect(heading()).toBe(FAN);
    expect(note()).toBe('');
    expect(valueOf('action')).toBe('save');
    expect(loads()).toBe(before);

    fill(SPEED, 300);
    await click(save());
    await wait(4000);
    expect(saved[SPEED]).toBe(300);
    expect(note()).toBe('Settings saved.');
    // The rest of the panel then has what changed.
    expect(loads()).toBeGreaterThan(before);
  });

  test('that cannot be opened says so, and does not keep asking', async () => {
    broken = 'feature_hvac_fan_card';
    await openSection(FAN);
    expect(words($('.settings .error'))).toBe('This section could not be opened.');
    const calls = hass.callApi.mock.calls.length;
    await wait(5000);
    expect(hass.callApi.mock.calls.length).toBe(calls);
    await click(item(DEBUGGER));
    expect(heading()).toBe(DEBUGGER);
    expect($('.settings .error')).toBeNull();
  });

  test('says so when Home Assistant has no form to show it in', async () => {
    const real = customElements.get.getMockImplementation();
    customElements.get.mockImplementation((name) => (name === 'ha-form' ? undefined : real(name)));
    down = ['ramses_cc'];
    await openSection(FAN);
    expect(words($('.settings .error'))).toContain('form element could not be loaded');
    // What is described needs none.
    await click(item(DEBUGGER));
    expect(sentences().length).toBeGreaterThan(1);
  });

  test('is opened again when the page was hidden for a while', async () => {
    await openSection(FAN);
    panel.disconnectedCallback();
    await wait(600000);
    expect(flows.size).toBe(0);
    panel.connectedCallback();
    await wait();
    expect(heading()).toBe(FAN);
    expect(words($('.settings .notice'))).toContain('not saved is gone');
    fill(SPEED, 2000);
    await click(save());
    expect(saved[SPEED]).toBe(2000);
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

describe('What is not saved yet in a form', () => {
  const openChanged = async () => {
    await open();
    await click(gear());
    await click(item(FAN));
    fill(SPEED, 2000);
  };
  const stays = () => {
    expect(dialog()).toBeNull();
    expect(window.location.hash).toBe('#settings');
    expect(heading()).toBe(FAN);
    expect(valueOf(SPEED)).toBe(2000);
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
      expect(words(dialog())).toContain(`Changed in ${FAN}, but not saved yet:`);
      expect(changes()).toEqual([SPEED]);
      expect($$('dialog').length).toBe(1);
      await say('Keep editing');
      stays();
    }
    expect(saved).toEqual({});
    expect(window.history.length).toBe(entries);

    await leave();
    await say('Discard');
    isThere();
    expect(dialog()).toBeNull();
    expect(saved).toEqual({});
    if (!$('.settings')) await click(gear());
    await click(item(FAN));
    expect(valueOf(SPEED)).toBe(1000);

    fill(SPEED, 3000);
    await leave();
    await say('Save');
    isThere();
    expect(saved[SPEED]).toBe(3000);
    expect(dialog()).toBeNull();
  });

  test('is not asked about without a change, nor while it is being saved', async () => {
    await openChanged();
    fill(SPEED, 1000);
    expect(note()).toBe('');
    await click(item('cc config'));
    expect(heading()).toBe('cc config');

    await click(item(FAN));
    fill(SPEED, 2000);
    save().click();
    tab('home').click();
    expect(dialog()).toBeNull();
    await wait();
    expect(window.location.hash).toBe('#home');
    expect(saved[SPEED]).toBe(2000);
  });

  test('stays open when it is refused', async () => {
    await openChanged();
    fill(SPEED, 100);
    await click(tab('home'));
    await say('Save');
    expect(window.location.hash).toBe('#settings');
    expect(valueOf(SPEED)).toBe(100);
    expect(form(SPEED).error[SPEED]).toContain('at least 250');
    expect(dialog()).toBeNull();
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
    expect(saved[SPEED]).toBe(2000);
    await press();
    expect(gone).toBe(4);

    // Nor when the panel is not on the page.
    fill(SPEED, 3000);
    panel.disconnectedCallback();
    await press();
    expect(gone).toBe(5);
  });

  test('is asked about by the browser when its tab is closed', async () => {
    const closes = () =>
      window.dispatchEvent(new window.Event('beforeunload', { cancelable: true }));
    await openChanged();
    expect(closes()).toBe(false);
    fill(SPEED, 1000);
    expect(closes()).toBe(true);
    fill(SPEED, 2000);
    panel.disconnectedCallback();
    expect(closes()).toBe(true);
  });
});

/** Open one of the sections that are described. */
const openPage = async (label = FEATURES, options = {}) => {
  await open(options);
  await click(gear());
  if (label !== FEATURES || small) await click(item(label));
};

describe('The features', () => {
  test('are checkboxes with what each is for, and not the page itself', async () => {
    await openPage();
    const { features } = JSON.parse(DESCRIBED);
    const list = $('.features');
    expect(list.getAttribute('aria-label')).toBe('Features');
    const texts = $$('.features > .setting-tick').map(words);
    expect(texts).toEqual(features.map(({ name, description }) => name + description));
    expect(texts).toHaveLength(11);
    expect(texts.join()).not.toMatch(/RAMSES RF UI|Default/);
    expect($$('.features > .setting-tick input:checked').map((el) => el.dataset.setting)).toEqual([
      'on:hvac_fan_card',
      'on:ramses_debugger',
      'on:heating_control',
    ]);
    // Nothing to save, and nothing asked of the options flow.
    expect(bar().hidden).toBe(true);
    expect(started).not.toContain('ramses_extras');
  });

  test('are saved from the bar, and can be undone there', async () => {
    await openPage();
    const all = [FEATURES, ADVANCED, HEATING, FAN, DEBUGGER, 'cc config', 'cc packet_log'];
    press(DEBUGGER);
    press('CO2 Control');
    expect(listed()).toEqual(['CO2 Control: off on', `${DEBUGGER}: on off`]);
    expect(words(button('Save'))).toBe('Save 2 changes');
    expect(labels()).toEqual(all);
    expect(sent).toEqual([]);

    await pressBar('Save');
    expect(sent).toEqual([
      {
        features: { co2_control: true, ramses_debugger: false },
        options: {},
        understood: { co2_control: true },
      },
    ]);
    expect(said()).toBe('Saved.');
    expect(listed()).toEqual([]);
    expect(labels()).not.toContain(DEBUGGER);
    expect(labels()).toContain('CO2 Control');
    expect(tick(DEBUGGER).checked).toBe(false);

    await pressBar('Undo');
    expect([...on].sort()).toEqual(['heating_control', 'hvac_fan_card', 'ramses_debugger']);
    expect(said()).toBe('Undone: as it was before.');
    expect(labels()).toEqual(all);
    expect(tick(DEBUGGER).checked).toBe(true);
    expect($$('.unsaved .act')).toEqual([]);
  });

  test('have what to show of the heating below it, while it is ticked', async () => {
    saved.ramses_rf_ui_card = false;
    await openPage();
    const row = partsRow();
    expect(row.previousElementSibling.contains(tick(HEATING))).toBe(true);
    expect(row.getAttribute('aria-label')).toBe('What to show of Heating Control');
    expect(row.hidden).toBe(false);
    expect(PART_NAMES.map((name) => tick(name).checked)).toEqual([true, false, true]);
    expect(row.scrollIntoView).not.toHaveBeenCalled();

    press(HEATING);
    expect(row.hidden).toBe(true);
    press(DEBUGGER);
    expect(row.scrollIntoView).not.toHaveBeenCalled();
    press(HEATING);
    expect(row.hidden).toBe(false);
    // It can open below what is in view.
    expect(row.scrollIntoView).toHaveBeenCalledTimes(1);
    press(DEBUGGER);
    expect(row.scrollIntoView).toHaveBeenCalledTimes(1);
    // Everything as it was.
    expect(bar().hidden).toBe(true);
  });

  test('have the same ticks for the heating as its own section', async () => {
    await openPage();
    press(PART_NAMES[1]);
    expect(listed()).toEqual([`${PART_NAMES[1]}: on off`]);
    // Marked in the list at both.
    expect($$('.nav-item:has(.nav-dot) .nav-label').map(words)).toEqual([FEATURES, HEATING]);
    await click(item(HEATING));
    expect(sentences()).toEqual(['The heating has a page here, no card and a dashboard.']);
    await pressBar('Save');
    expect(sent).toEqual([{ features: {}, options: { ramses_rf_ui_card: false }, understood: {} }]);
    expect($('.nav-dot')).toBeNull();
    await click(item(FEATURES));
    expect(tick(PART_NAMES[1]).checked).toBe(false);
  });

  test('have no change in those ticks while the heating stays off', async () => {
    on.delete('heating_control');
    await openPage();
    expect(partsRow().hidden).toBe(true);
    press(HEATING);
    press(PART_NAMES[0]);
    expect(listed()).toHaveLength(2);
    press(HEATING);
    expect(bar().hidden).toBe(true);
    // Nothing to ask.
    await click(tab('home') ?? tab('overview'));
    expect(dialog()).toBeNull();
  });

  test('ask to read the warning of the simulator before it is turned on', async () => {
    await openPage();
    const about = () => $('.tick-more[aria-label="About the Device Simulator"]');
    expect(about().hidden).toBe(true);
    press('Device Simulator');
    expect(about().hidden).toBe(false);
    expect(words(about())).toContain('should not be used on your normal HA install');
    expect(about().querySelector('b').textContent).toBe('Warning: Advanced Feature');
    expect(words(about())).not.toContain('*');
    expect($$('.unsaved li.wrong').map(words)[0]).toContain('Read the warning first.');
    expect(button('Save').disabled).toBe(true);

    press('I understand');
    expect($$('.unsaved li.wrong')).toEqual([]);
    press('I understand');
    expect(button('Save').disabled).toBe(true);
    press('I understand');
    await pressBar('Save');
    expect(sent[0].understood).toEqual({ device_simulator: true });
    expect(on.has('device_simulator')).toBe(true);
    // Read once: not while it is on.
    expect(about().hidden).toBe(true);
    press('Device Simulator');
    expect(button('Save').disabled).toBe(false);
    await pressBar('Save');
    press('Device Simulator');
    expect(tick('I understand').checked).toBe(false);
    expect(button('Save').disabled).toBe(true);
  });
});

describe('Settings as sentences', () => {
  test('say what is set', async () => {
    saved = { log_level: 'error', ramses_debugger_packet_log_path: '/config/rf' };
    await openPage(ADVANCED);
    expect(sentences()).toEqual([
      'Of Ramses Extras, the log of Home Assistant gets only errors.',
      'Its cards write information, warnings and errors to the console of the browser.',
    ]);
    await click(item(DEBUGGER));
    expect(sentences()).toEqual([
      'The traffic and the packet log are refreshed every 1 s.',
      'Of the messages, the last 5,000 are kept: up to 500 between two devices, ' +
        'for 2,000 of such pairs.',
      'The traffic is counted for 2,000 pairs of devices.',
      'The log is read from /config/home-assistant.log, and the packet log from /config/rf.',
      'What was read is used again for 1 s, up to 256 answers.',
    ]);
    // Every setting is in one of them.
    const { sections } = JSON.parse(DESCRIBED);
    for (const { settings: all, sentences: texts } of Object.values(sections))
      for (const { key } of all) expect(texts.join()).toContain(`{${key}}`);
    expect($$('ha-form')).toEqual([]);
    expect($('.section-actions')).toBeNull();
  });

  test('write numbers as Home Assistant does', async () => {
    const make = makeHass;
    await openPage(DEBUGGER);
    panel.hass = { ...make(), locale: { language: 'de' } };
    await click(item(HEATING));
    await click(item(DEBUGGER));
    expect(sentences()[1]).toContain('5.000');
  });

  test('open a value below its sentence, one at a time', async () => {
    await openPage(DEBUGGER);
    const poll = value(POLL);
    expect(poll.getAttribute('aria-expanded')).toBe('false');
    await click(poll);
    expect(poll.getAttribute('aria-expanded')).toBe('true');
    expect(editor().getAttribute('aria-label')).toBe('Refreshed every');
    expect(editor().parentElement.previousElementSibling.contains(poll)).toBe(true);
    // Not the field: that opens the keyboard of a phone.
    expect(words(document.activeElement)).toBe('1 s');
    expect(document.activeElement.getAttribute('aria-pressed')).toBe('true');

    await click(value('ramses_debugger_max_flows'));
    expect($$('.editor')).toHaveLength(1);
    expect(poll.getAttribute('aria-expanded')).toBe('false');
    editor().dispatchEvent(new window.KeyboardEvent('keydown', { key: 'a' }));
    expect(editor()).not.toBeNull();
    editor().dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape' }));
    expect(editor()).toBeNull();
    expect(document.activeElement).toBe(value('ramses_debugger_max_flows'));

    await click(poll);
    await click(poll);
    expect(editor()).toBeNull();
    expect(poll.getAttribute('aria-expanded')).toBe('false');
  });

  test('take a choice, and go back to the default', async () => {
    await openPage(ADVANCED);
    await click(value('log_level'));
    expect(editor().querySelector('input')).toBeNull();
    expect($('.back-to-default').hidden).toBe(true);
    await pick('only errors');
    expect(words(value('log_level'))).toBe('only errors');
    expect(value('log_level').classList.contains('changed')).toBe(true);
    expect($$('.pick').map((el) => el.getAttribute('aria-pressed'))).toEqual([
      'false',
      'false',
      'false',
      'true',
    ]);
    expect(listed()).toEqual([
      'Log of Home Assistant: information, warnings and errors only errors',
    ]);
    expect(words($('.back-to-default'))).toBe(
      'Back to the default: information, warnings and errors'
    );
    await click($('.back-to-default'));
    expect(bar().hidden).toBe(true);
    expect($('.back-to-default').hidden).toBe(true);
  });

  test('take a number in the unit it is shown in, and say at once that it is wrong', async () => {
    await openPage(DEBUGGER);
    await click(value(POLL));
    const input = editor().querySelector('input');
    expect([input.value, input.min, input.max]).toEqual(['1', '0.25', '60']);
    for (const [text, shown] of [
      ['0.1', '0.1 s'],
      ['60.001', '60.001 s'],
      ['', '…'],
    ]) {
      type(text);
      expect(words($('.editor .wrong'))).toBe('Between 0.25 and 60 s.');
      expect(input.getAttribute('aria-invalid')).toBe('true');
      expect(value(POLL).classList.contains('wrong')).toBe(true);
      expect(words(value(POLL))).toBe(shown);
      expect(button('Save').disabled).toBe(true);
      expect(words($('.unsaved li.wrong'))).toContain('Between 0.25 and 60 s.');
      // What is typed stays as it is typed.
      expect(input.value).toBe(text);
    }
    for (const text of ['0.25', '60', '2.50']) {
      type(text);
      expect(words($('.editor .wrong'))).toBe('');
      expect(button('Save').disabled).toBe(false);
      expect(input.value).toBe(text);
    }
    expect(words(value(POLL))).toBe('2.5 s');
    await pick('10 s');
    expect(input.value).toBe('10');
    type('2.5');
    await pressBar('Save');
    expect(sent[0].options).toEqual({ [POLL]: 2500 });
    expect(words(value(POLL))).toBe('2.5 s');
    // Done with this one.
    expect(editor()).toBeNull();

    // One that is only whole.
    await change('ramses_debugger_max_flows', '1.5');
    expect(words($('.editor .wrong'))).toBe('A whole number between 1 and 50,000.');
    type('0');
    expect(button('Save').disabled).toBe(true);
    type('50000');
    expect(button('Save').disabled).toBe(false);
  });

  test('take a text, and an empty one is the default', async () => {
    await openPage(DEBUGGER);
    const LOG = 'ramses_debugger_log_path';
    const PACKETS = 'ramses_debugger_packet_log_path';
    await change(LOG, '  /config/other.log ');
    expect(words(value(LOG))).toBe('/config/other.log');
    type('');
    expect(words(value(LOG))).toBe('/config/home-assistant.log');
    expect(editor().querySelector('input').placeholder).toBe('/config/home-assistant.log');
    expect(bar().hidden).toBe(true);

    expect(words(value(PACKETS))).toBe('where RAMSES RF writes it');
    await click(value(PACKETS));
    type('  ');
    expect(bar().hidden).toBe(true);
    type(' /config/rf ');
    expect(listed()).toEqual(['Packet log: where RAMSES RF writes it /config/rf']);
    await pressBar('Save');
    expect(sent[0].options).toEqual({ [PACKETS]: '/config/rf' });
    await click(value(PACKETS));
    await click($('.back-to-default'));
    expect(editor().querySelector('input').value).toBe('');
    await pressBar('Save');
    expect(saved[PACKETS]).toBe('');
  });

  test('keep what is changed while another one is opened, all in one bar', async () => {
    await openPage(DEBUGGER);
    await change(POLL, '2');
    await click(item(HEATING));
    expect(dialog()).toBeNull();
    await click(value('ramses_rf_ui_card'));
    await pick('no card');
    await click(item(ADVANCED));
    await click(value('log_level'));
    await pick('only errors');
    expect(listed().map((text) => text.split(':')[0])).toEqual([
      'Log of Home Assistant',
      'Refreshed every',
      PART_NAMES[1],
    ]);
    expect($$('.nav-item:has(.nav-dot) .nav-label').map(words)).toEqual([
      FEATURES,
      ADVANCED,
      HEATING,
      DEBUGGER,
    ]);

    // One of them back, from here.
    const back = $('.undo-one[aria-label="Leave it as it was: Refreshed every"]');
    back.focus();
    await click(back);
    expect(listed()).toHaveLength(2);
    expect(document.activeElement).toBe(bar());
    await click(item(DEBUGGER));
    expect(words(value(POLL))).toBe('1 s');

    await pressBar('Discard');
    expect(bar().hidden).toBe(true);
    expect($('.nav-dot')).toBeNull();
    expect(sent).toEqual([]);
    await click(item(HEATING));
    expect(sentences()[0]).toContain('a card');
  });

  test('are undone until something else is changed or opened', async () => {
    await openPage(DEBUGGER);
    await change(POLL, '2');
    const before = loads();
    await pressBar('Save');
    // The rest of the panel then has what changed.
    expect(loads()).toBeGreaterThan(before);
    // To another one of these it goes along.
    await click(item(ADVANCED));
    await pressBar('Undo');
    expect(sent.map(({ options }) => options)).toEqual([{ [POLL]: 2000 }, { [POLL]: 1000 }]);

    await click(item(DEBUGGER));
    await change(POLL, '3');
    await pressBar('Save');
    expect(button('Undo')).toBeDefined();
    await change(POLL, '4');
    expect(button('Undo')).toBeUndefined();
    await click($('.undo-one'));
    expect(button('Undo')).toBeUndefined();

    await change(POLL, '5');
    await pressBar('Save');
    await click(item('cc config'));
    expect(bar().hidden).toBe(true);
    await click(item(DEBUGGER));
    expect(bar().hidden).toBe(true);
    expect(words(value(POLL))).toBe('5 s');
  });

  test('go to the features when what is undone was the section that is open', async () => {
    on.delete('heating_control');
    await openPage();
    press(HEATING);
    await pressBar('Save');
    await click(item(HEATING));
    expect(heading()).toBe(HEATING);
    await pressBar('Undo');
    expect(on.has('heating_control')).toBe(false);
    expect(heading()).toBe(FEATURES);
    expect(labels()).not.toContain(HEATING);
    expect(tick(HEATING).checked).toBe(false);
  });

  test('say where it is refused, and save nothing', async () => {
    await openPage(DEBUGGER);
    await change('ramses_debugger_log_path', '/refused');
    await click(value(POLL));
    type('2');
    await pressBar('Save');
    expect(saved).toEqual({});
    expect(said()).toBe('Not saved: see what is red.');
    expect($$('.unsaved li.wrong').map(words)).toHaveLength(1);
    expect(value('ramses_debugger_log_path').classList.contains('wrong')).toBe(true);
    expect(value(POLL).classList.contains('wrong')).toBe(false);
    expect(button('Save').disabled).toBe(true);
    await change('ramses_debugger_log_path', '/config/other.log');
    expect(said()).toBe('');
    await pressBar('Save');
    expect(saved).toEqual({ ramses_debugger_log_path: '/config/other.log', [POLL]: 2000 });
  });

  test('say that it did not work, and keep what was typed', async () => {
    down = ['save'];
    await openPage(DEBUGGER);
    await change(POLL, '2');
    await pressBar('Save');
    expect(said()).toBe('Not saved: Connection lost');
    expect(listed()).toEqual(['Refreshed every: 1 s 2 s']);
    down = [];
    await pressBar('Save');
    expect(said()).toBe('Saved.');
    expect(saved).toEqual({ [POLL]: 2000 });
  });

  test('cannot be changed while they are being saved, nor saved twice', async () => {
    await openPage(DEBUGGER);
    await change(POLL, '2');
    button('Save').click();
    expect(words(button('Saving'))).toBe('Saving…');
    expect($$('.editor input, .pick, .unsaved .act').every((el) => el.disabled)).toBe(true);
    panel._settings._page.save();
    // Nor is it asked about.
    tab('home').click();
    expect(dialog()).toBeNull();
    await wait();
    expect(sent).toHaveLength(1);
    expect(window.location.hash).toBe('#home');
  });

  test.each([
    ['a form', () => click(item('cc config')), () => expect(heading()).toBe('cc config')],
    ['a tab', () => click(tab('home')), () => expect(window.location.hash).toBe('#home')],
    ['the gear', () => click(gear()), () => expect(window.location.hash).toBe('#overview')],
    ['Back', () => goBack(), () => expect(window.location.hash).toBe('')],
  ])('ask before %s opens', async (_what, leave, isThere) => {
    await openPage(DEBUGGER);
    await change(POLL, '2');
    await click(item(HEATING));
    await leave();
    expect(words(dialog())).toContain('Changed, but not saved yet:');
    expect(changes()).toEqual(['Refreshed every: 1 s → 2 s']);
    await say('Keep editing');
    expect(heading()).toBe(HEATING);
    expect(listed()).toHaveLength(1);

    await leave();
    await say('Discard');
    isThere();
    expect(sent).toEqual([]);
    if (!$('.settings')) await click(gear());
    await click(item(DEBUGGER));
    expect(words(value(POLL))).toBe('1 s');

    // It stays when it cannot be saved like this.
    await change(POLL, '0');
    await leave();
    await say('Save');
    expect(heading()).toBe(DEBUGGER);
    expect(sent).toEqual([]);
    type('3');
    await leave();
    await say('Save');
    await wait();
    isThere();
    expect(saved).toEqual({ [POLL]: 3000 });
  });

  test('keep it on a phone when Back goes to the list, without asking', async () => {
    small = true;
    await openPage(DEBUGGER);
    await change(POLL, '2');
    await goBack();
    expect(dialog()).toBeNull();
    expect($('.settings').classList.contains('in-section')).toBe(false);
    expect(listed()).toEqual(['Refreshed every: 1 s 2 s']);
    expect($$('.nav-item:has(.nav-dot) .nav-label').map(words)).toEqual([DEBUGGER]);
    await click(item(DEBUGGER));
    expect(words(value(POLL))).toBe('2 s');
    await click($('.settings-back'));
    await wait(50);
    expect(dialog()).toBeNull();
    // Out of the settings it does ask.
    await goBack();
    expect(changes()).toEqual(['Refreshed every: 1 s → 2 s']);
    await say('Discard');
    expect($('.settings')).toBeNull();
  });

  test('are as they were after the page was hidden for a while', async () => {
    await openPage(DEBUGGER);
    await change(POLL, '2');
    panel.disconnectedCallback();
    await wait(600000);
    panel.connectedCallback();
    await wait();
    expect(heading()).toBe(DEBUGGER);
    expect($('.settings .notice')).toBeNull();
    expect(words(value(POLL))).toBe('2 s');
    expect(editor()).not.toBeNull();
    await pressBar('Save');
    expect(saved).toEqual({ [POLL]: 2000 });
  });

  test('can be exported and imported as before', async () => {
    await openPage(ADVANCED);
    const action = (text) => $$('.section-actions .act').find((el) => words(el) === text);
    await click(value('log_level'));
    await pick('only errors');
    await click(action('Export config to YAML'));
    // What is not saved yet would not be in it.
    expect(changes()).toHaveLength(1);
    await say('Discard');
    expect($$('.subtab').map(words)[0]).toBe(ADVANCED);
    expect([...flows.values()].map(({ step }) => step)).toEqual(['advanced_yaml_export']);
    // Back: its own page again, and nothing was saved.
    const before = loads();
    await click(save());
    expect(sentences()).toHaveLength(2);
    expect(heading()).toBe(ADVANCED);
    expect($('.settings .notice')).toBeNull();
    expect(flows.size).toBe(0);
    expect(loads()).toBe(before);

    await click(action('Import config from YAML'));
    fill('action', 'import');
    await click(save());
    expect(words($('.settings .notice'))).toBe('Settings saved.');
    // What is imported is there at once.
    expect(sentences()[0]).toContain('only errors');
    expect(labels()).not.toContain(DEBUGGER);
    await click(item(FEATURES));
    expect(tick(DEBUGGER).checked).toBe(false);
  });
});

describe('The gear in the debugger', () => {
  test('opens only the settings of the debugger', async () => {
    await open({ hash: '#traffic' });
    await click(gear());
    expect(heading()).toBe(DEBUGGER);
    expect(words(value(POLL))).toBe('1 s');
    expect($$('.nav-item')).toEqual([]);
    expect($('#open-on')).toBeNull();
    expect($('.settings-back')).toBeNull();
    // Still in the debugger, with its pages next to it.
    expect(words($('.parts .on'))).toBe('Debugger');
    expect($$('nav:not(.parts) .tab').map(words)).toEqual(['Log', 'Traffic', 'Packet log']);
    expect($$('nav:not(.parts) .on')).toEqual([]);
    expect(gear().getAttribute('aria-pressed')).toBe('true');
    // Nothing is asked of RAMSES RF for it.
    expect(started).toEqual([]);

    await change(POLL, '2');
    await pressBar('Save');
    expect(saved).toEqual({ [POLL]: 2000 });
    expect(said()).toBe('Saved.');
    expect($$('.nav-item')).toEqual([]);

    await click(gear());
    expect(window.location.hash).toBe('#traffic');
    expect($('#debug-slot')).not.toBeNull();
  });

  test.each([
    ['a computer', false],
    ['a phone', true],
  ])('asks before they are left on %s', async (_what, phone) => {
    small = phone;
    await open({ hash: '#log' });
    await click(gear());
    await change(POLL, '2');
    await goBack();
    expect(window.location.hash).toBe('#debugger-settings');
    await say('Keep editing');
    expect(words(value(POLL))).toBe('2 s');
    await click(tab('traffic'));
    await say('Save');
    await wait();
    expect(window.location.hash).toBe('#traffic');
    expect(saved).toEqual({ [POLL]: 2000 });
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
    expect($('#debug-slot')).not.toBeNull();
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
    await change(POLL, '2');
    const slot = $('#settings-slot');
    tree.debugger.errors = 3;
    panel._load();
    await wait(1100);
    expect($('#settings-slot')).toBe(slot);
    expect($('.parts [data-tab="log"] .missing-count').textContent).toBe('3');
    expect(words(value(POLL))).toBe('2 s');
    expect(editor()).not.toBeNull();
  });

  test('the counts are loaded again after a save, and when it is closed', async () => {
    // On a big screen the gateways next to it are kept up to date anyway.
    small = true;
    await open({ hash: '#debugger-settings' });
    const before = loads();
    await wait(60000);
    expect(loads()).toBe(before);
    await change(POLL, '2');
    await pressBar('Save');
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

  test('on a phone: only its sentences, without a list to go back to', async () => {
    small = true;
    await open({ hash: '#log' });
    await click(gear());
    expect($('.settings').classList.contains('in-section')).toBe(true);
    expect($('.settings-back')).toBeNull();
    expect(words($('h1'))).toBe('Debugger');
    await goBack();
    expect($('#debug-slot')).not.toBeNull();

    // From the overview: the list first.
    await click($('#to-overview'));
    await click(gear());
    expect($('.settings').classList.contains('in-section')).toBe(false);
    expect(labels()[0]).toBe(FEATURES);
    expect($('#open-on')).not.toBeNull();
  });
});
