/**
 * Tests for the settings of the RAMSES RF UI panel: the gear that opens
 * them, the list of the sections with what it says of each, the form of a
 * section, and what a phone shows of the two.
 */

import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import { renderHome } from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-home.js';
import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';

const WS = 'ramses_extras/ramses_rf_ui';
const CTL = '01:145038';
const LABELS = {
  choose_serial_port: 'Connection / Port',
  manage_pool: 'HGI Pool Management',
  config: 'Gateway configuration',
  schema: 'System schema',
  advanced_features: 'Advanced features',
  packet_log: 'Packet log',
  review_discovered: 'Review discovered devices',
  review_device_health: 'Review device health',
  clear_cache: 'Clear cache',
};
const TEXTS = {
  ...Object.fromEntries(
    Object.entries(LABELS).map(([id, text]) => [`step.init.menu_options.${id}`, text])
  ),
  'step.advanced_features.data.passive_scan': 'Passive device scan',
  'step.advanced_features.data_description.passive_scan': 'Finds unknown devices.',
  'step.advanced_features.data.lost_days': 'Days until lost',
  'step.port_config.title': 'Serial port config',
  'error.invalid_regex': 'Invalid regular expression',
  'abort.cache_cleared': 'Cache cleared.',
};

/** The fields of each step, `[name, value, selector]`. */
const FIELDS = {
  advanced_features: [
    ['passive_scan', true, { boolean: {} }],
    ['lost_days', 7, { number: { mode: 'box' } }],
    ['events', '31DA', { text: {} }],
  ],
  clear_cache: [['clear_packets', false, { boolean: {} }]],
  choose_serial_port: [['port', '/dev/ttyACM0', { select: { mode: 'list', options: [] } }]],
  port_config: [['ack', false, { boolean: {} }]],
};

const gateway = (id, transport, connected, active = false) => ({
  id,
  type: 'HGI',
  entities: [],
  transport,
  active,
  pool: { connected },
});
const makeTree = () => ({
  systems: [
    {
      id: CTL,
      type: 'CTL',
      entities: [],
      dhw: null,
      devices: [],
      zones: [
        { id: `${CTL}_00`, index: '00', name: 'Hall', entities: [], devices: [] },
        { id: `${CTL}_01`, index: '01', name: 'Attic', entities: [], devices: [] },
        // Not in the schema.
        { id: `${CTL}_05`, index: '05', name: null, entities: [], devices: [], learned: true },
      ],
    },
  ],
  gateways: [gateway('18:000002', 'usb', false), gateway('18:000001', 'mqtt', true, true)],
  other_devices: [],
  device_names: {},
  zone_device_types: [],
});
const makeScan = () => ({
  scan_enabled: true,
  accepted: { hgi: true, controller: true },
  owners: ['me'],
  devices: [
    { device_id: '04:000001', status: 'new' },
    { device_id: '04:000002', status: 'accepted', in_schema: true },
  ],
  settings: { scan_interval: 60, packet_log: true, packet_log_days: 7 },
});

let hass;
let panel;
let root;
let tree;
let scan;
let sections;
/** What the last step sent answers, when it is not simply saved. */
let answer;
/** What RAMSES RF answers while it reloads. */
let down;
let phone;
/** A tablet: cards instead of tabs, but as wide as a computer. */
let tablet;

const makeHass = () => {
  let step = 'init';
  const stepOf = (id, more = {}) => {
    step = id;
    return {
      type: 'form',
      step_id: id,
      flow_id: 'flow',
      data_schema: (FIELDS[id] ?? []).map(([name, value, selector]) => ({
        name,
        selector,
        description: { suggested_value: more.values?.[name] ?? value },
      })),
      ...more,
    };
  };
  return {
    states: {},
    devices: {},
    entities: {},
    user: { is_admin: true },
    localize: (key) => TEXTS[key.replace('component.ramses_cc.options.', '')] ?? '',
    callService: jest.fn(),
    callWS: jest.fn(async ({ type, domain }) => {
      if (type === 'config_entries/get') return [{ entry_id: domain, state: 'loaded' }];
      if (down) throw down;
      return type === `${WS}/systems/tree` ? tree : scan;
    }),
    callApi: jest.fn(async (method, _path, body) => {
      if (method === 'DELETE') return {};
      if (body.handler) {
        // Those of Ramses Extras have their own tests: test-extras-settings.js.
        const menu_options = body.handler === 'ramses_cc' ? sections : [];
        return { type: 'menu', step_id: 'init', flow_id: 'flow', menu_options };
      }
      if (body.next_step_id) return stepOf(body.next_step_id);
      return answer?.(body, stepOf, step) ?? { type: 'create_entry', flow_id: 'flow' };
    }),
  };
};

const wait = (ms = 10) => jest.advanceTimersByTimeAsync(ms);
const $ = (sel) => root.querySelector(sel);
const $$ = (sel) => [...root.querySelectorAll(sel)];
const click = async (el) => {
  el.click();
  await wait();
};
const item = (id) => $$('.nav-item').find((el) => el.textContent.includes(LABELS[id] ?? id));
const pick = (id) => click(item(id));
const says = (id) => item(id).querySelector('.muted')?.textContent;
const badge = (id) => item(id).querySelector('.chip');
const form = (name) => $$('ha-form').find((f) => f.schema[0].name === name);
/** The user fills in a field. */
const fill = (name, value) =>
  form(name).dispatchEvent(
    new window.CustomEvent('value-changed', { detail: { value: { [name]: value } } })
  );
const save = () => $('.form-actions .accept');
const reset = () => $$('.form-actions .act').find((el) => el.textContent === 'Reset');
const note = () => $('.save-note').textContent;
/** What is answered when something is not saved yet. */
const reply = (text) => $$('dialog .act').find((el) => el.textContent === text);
const sent = () => hass.callApi.mock.calls.at(-1)[2];
const answers = () => hass.callApi.mock.calls.map((c) => c[2]).filter((b) => b && !b.handler);
const loads = () => hass.callWS.mock.calls.filter(([m]) => m.type.endsWith('tree')).length;

/** Which of the two a phone shows. */
const shown = () => ($('.settings').classList.contains('in-section') ? 'section' : 'list');

const openPanel = async (tab = 'settings') => {
  const Panel = customElements.get('ramses-extras-panel');
  panel = new Panel();
  // The suite setup mocks the shadow root: use a real element.
  root = document.createElement('div');
  document.body.append(root);
  root.getElementById = (id) => root.querySelector(`#${id}`);
  panel.shadowRoot = root;
  panel.isConnected = true;
  window.history.pushState(null, '', `/#${tab}`);
  hass = makeHass();
  panel.connectedCallback();
  panel.hass = hass;
  await wait();
};

beforeEach(() => {
  jest.useFakeTimers();
  window.localStorage?.clear?.();
  tree = makeTree();
  scan = makeScan();
  sections = Object.keys(LABELS);
  answer = null;
  down = null;
  phone = false;
  tablet = false;
  window.matchMedia = (query) => ({
    matches:
      (query.includes('max-width') && phone) || (query.includes('pointer: coarse') && tablet),
    addEventListener() {},
    removeEventListener() {},
  });
  // Home Assistant's form is there; the suite setup cannot make one.
  const real = customElements.get.bind(customElements);
  jest
    .spyOn(customElements, 'get')
    .mockImplementation((name) => (name === 'ha-form' ? HTMLElement : real(name)));
});

afterEach(() => {
  panel?.disconnectedCallback();
  customElements.get.mockRestore();
  document.body.replaceChildren();
  delete window.matchMedia;
  jest.useRealTimers();
});

describe('The gear', () => {
  test('opens the settings, which are no tab', async () => {
    await openPanel('home');
    const gear = $('header [data-tab="settings"]');
    expect(gear.getAttribute('aria-label')).toBe('Settings');
    expect(gear.getAttribute('aria-pressed')).toBe('false');
    expect($$('nav .tab').map((el) => el.dataset.tab)).toEqual(['overview', 'devices', 'home']);
    // Only the picture, no word.
    expect($('header').textContent).not.toContain('Settings');

    await click(gear);
    expect($('.settings')).not.toBeNull();
    expect($('header [data-tab="settings"]').getAttribute('aria-pressed')).toBe('true');
    expect($$('nav .tab.on')).toEqual([]);
    expect(window.location.hash).toBe('#settings');

    await click($('[data-tab="home"]'));
    expect($('.settings')).toBeNull();
  });

  test('pressed again closes them, back to the tab before', async () => {
    await openPanel('home');
    const gear = () => $('header [data-tab="settings"]');
    for (const tab of ['devices', 'home']) {
      await click($(`.parts [data-tab="${tab}"]`));
      await click(gear());
      expect(gear().title).toBe('Close the settings');
      await click(gear());
      expect($('.settings')).toBeNull();
      expect($('.parts .on').dataset.tab).toBe(tab);
      expect(window.location.hash).toBe(`#${tab}`);
      expect(gear().title).toBe('Settings');
    }
  });

  test('closes them to the overview when they were opened first', async () => {
    await openPanel('settings');
    await click($('header [data-tab="settings"]'));
    expect($('nav .tab.on').dataset.tab).toBe('overview');
  });

  test('has a background only on a header of its own color', async () => {
    await openPanel('home');
    let header = 'rgb(3, 169, 244)';
    const real = window.getComputedStyle;
    const spy = jest.spyOn(window, 'getComputedStyle').mockImplementation((el, ...args) => {
      if (el.id === 'open-settings') return { color: 'rgb(3, 169, 244)' };
      if (el.matches('header')) return { backgroundColor: header };
      return real.call(window, el, ...args);
    });
    try {
      const gear = () => $('#open-settings');
      await click(gear());
      expect(gear().className).toBe('icon on on-blue');
      await click(gear());
      expect(gear().className.trim()).toBe('icon');
      header = 'rgb(28, 28, 28)';
      await click(gear());
      expect(gear().className).toBe('icon on');
    } finally {
      spy.mockRestore();
    }
  });

  test('stands where a text says how to turn the device scan on', async () => {
    scan = { ...scan, scan_enabled: false, devices: [] };
    await openPanel('devices');
    const text = $$('main p').find((el) => el.textContent.includes('Advanced features'));
    expect(text.querySelector('svg.gear').getAttribute('aria-label')).toBe('Settings');
    expect(text.textContent).not.toContain('Settings');
  });

  test('a dashboard says where it is: only the panel has it', () => {
    const empty = { systems: [], gateways: [], other_devices: [] };
    const text = (opts) => {
      const el = document.createElement('div');
      el.innerHTML = renderHome({ states: {} }, empty, null, 'all', opts);
      expect(el.querySelector('svg.gear')).not.toBeNull();
      return el.textContent.replace(/\s+/g, ' ');
    };
    expect(text({ editable: true })).toContain('Configure one in → System schema');
    expect(text({})).toContain('Configure one in RAMSES RF UI → → System schema');
  });

  test('the tabs have their numbers when the settings are opened first', async () => {
    scan.devices.push({ device_id: '04:000003', status: 'new' });
    await openPanel();
    const waiting = () => $('nav [data-tab="devices"] .to-accept').textContent.trim();
    expect(waiting()).toBe('2');
    // Scrolled sideways in a small window, they stay there.
    const nav = $('nav');
    nav.scrollLeft = 40;
    scan.devices.pop();
    await click($('#refresh'));
    expect(waiting()).toBe('1');
    expect($('nav').scrollLeft).toBe(40);

    await click($('[data-tab="home"]'));
    expect($('.settings')).toBeNull();
  });
});

describe('The list', () => {
  test('has the sections in groups, each with an icon', async () => {
    await openPanel();
    const texts = [...$('.settings-nav').children].map(
      (el) => el.querySelector('.nav-label')?.textContent ?? `[${el.textContent}]`
    );
    expect(texts).toEqual([
      '[Connection]',
      'Connection / Port',
      'HGI Pool Management',
      'Gateway configuration',
      '[System]',
      'System schema',
      'Review discovered devices',
      'Review device health',
      '[Tools]',
      'Advanced features',
      'Packet log',
      'Clear cache',
    ]);
    const icons = $$('.nav-item .nav-icon path').map((el) => el.getAttribute('d'));
    expect(new Set(icons).size).toBe(9);
  });

  test('keeps a section it does not know, and leaves out an empty group', async () => {
    sections = ['schema', 'brand_new'];
    await openPanel();
    expect($$('.nav-group').map((el) => el.textContent)).toEqual(['System', 'Tools']);
    expect(item('brand_new').querySelector('path')).not.toBeNull();
    await pick('brand_new');
    expect(answers().at(-1)).toEqual({ next_step_id: 'brand_new' });
  });

  test('says how each section stands', async () => {
    await openPanel();
    expect(sections.map((id) => [id, says(id)])).toEqual([
      // Of the gateway RAMSES RF sends through.
      ['choose_serial_port', 'MQTT, connected'],
      ['manage_pool', '2 gateways'],
      ['config', 'Scan every 60 s'],
      ['schema', '1 controller, 2 zones'],
      ['advanced_features', 'Device scan on'],
      ['packet_log', 'On, kept for 7 days'],
      ['review_discovered', 'Accept or decline'],
      ['review_device_health', 'No problems'],
      ['clear_cache', 'Reloads RAMSES RF'],
    ]);
    expect(badge('review_discovered').textContent).toBe('1 new');
    expect(badge('review_device_health')).toBeNull();
  });

  test('says what is off, and what is wrong', async () => {
    tree.gateways = [gateway('18:000001', null, false)];
    scan.settings = { scan_interval: 120, packet_log: false, packet_log_days: 7 };
    scan.devices = [
      { device_id: '04:000001', status: 'lost' },
      // Twice, but one device.
      { device_id: '04:000002', status: 'accepted', weak_signal: '-95', orphaned: 'yes' },
      { device_id: '04:000003', status: 'accepted', class_mismatch: 'TRV, THM' },
      { device_id: '04:000004', status: 'accepted', weak_signal: '-95', weak_signal_dismissed: 1 },
    ];
    await openPanel();
    expect(says('choose_serial_port')).toBe('Gateway, not connected');
    expect(says('manage_pool')).toBe('1 gateway');
    expect(says('config')).toBe('Scan every 120 s');
    expect(says('packet_log')).toBe('Off');
    expect(says('review_discovered')).toBe('1 with another type or name');
    expect(badge('review_discovered')).toBeNull();
    expect(says('review_device_health')).toBe('Lost, orphaned or weak signal');
    expect(badge('review_device_health').textContent).toBe('2');
  });

  test('says nothing of what it does not know', async () => {
    scan = { scan_enabled: false, devices: [] };
    tree.gateways = [];
    await openPanel();
    expect(says('advanced_features')).toBe('Device scan off');
    for (const id of ['choose_serial_port', 'manage_pool', 'config', 'packet_log'])
      expect(says(id)).toBeUndefined();
    expect(says('review_discovered')).toBeUndefined();
  });

  test('says it before RAMSES RF answered, and also when it never does', async () => {
    down = { code: 'not_loaded', message: 'Not loaded' };
    await openPanel();
    expect($$('.nav-item')).toHaveLength(9);
    expect(says('clear_cache')).toBe('Reloads RAMSES RF');
    expect(says('schema')).toBeUndefined();
  });
});

describe('The form', () => {
  const start = async () => {
    await openPanel();
    await pick('advanced_features');
  };

  test('has a row for each field, with its name and help', async () => {
    await start();
    expect($('.settings-head h2').textContent).toBe('Advanced features');
    expect($$('.field').map((el) => el.getAttribute('aria-label'))).toEqual([
      'Passive device scan',
      'Days until lost',
      // No text for it: its own name.
      'events',
    ]);
    expect($$('.field .help').map((el) => el.textContent)).toEqual(['Finds unknown devices.']);

    // Home Assistant's own form fills in only that field, without the name.
    const scanForm = form('passive_scan');
    expect(scanForm.schema).toHaveLength(1);
    expect(scanForm.data).toEqual({ passive_scan: true });
    expect(scanForm.computeLabel(scanForm.schema[0])).toBe('');
    expect(scanForm.computeHelper(scanForm.schema[0])).toBe('');
    // One inside it has no row: the form writes its name.
    expect(scanForm.computeLabel({ name: 'lost_days' })).toBe('Days until lost');
  });

  test('puts only what fits next to its name', async () => {
    const options = (n) => Array.from({ length: n }, (_, i) => `${i}`);
    const kinds = {
      yes_no: [{ boolean: {} }, true],
      number: [{ number: {} }, true],
      text: [{ text: {} }, true],
      long_text: [{ text: { multiline: true } }, false],
      yaml: [{ object: {} }, false],
      dropdown: [{ select: { mode: 'dropdown', options: options(2) } }, true],
      radio: [{ select: { mode: 'list', options: options(8) } }, false],
      few: [{ select: { options: options(5) } }, false],
      many: [{ select: { options: options(6) } }, true],
      several: [{ select: { mode: 'dropdown', multiple: true, options: options(6) } }, false],
    };
    FIELDS.config = Object.entries(kinds).map(([name, [selector]]) => [name, '', selector]);
    await openPanel();
    await pick('config');
    const beside = $$('.field').map((el) => [
      el.getAttribute('aria-label'),
      el.classList.contains('beside'),
    ]);
    expect(beside).toEqual(Object.entries(kinds).map(([name, [, fits]]) => [name, fits]));
    expect($$('.field.switch')).toHaveLength(1);
    delete FIELDS.config;
  });

  test('has checkboxes where several can be picked', async () => {
    const options = (n) => Array.from({ length: n }, (_, i) => `${i}`);
    const several = (n, more) => ({ select: { multiple: true, options: options(n), ...more } });
    const kinds = {
      few: [several(5), 'list'],
      many: [several(6), 'list'],
      chips: [several(12, { mode: 'dropdown' }), 'list'],
      // One you can type yourself needs the chips.
      own: [several(6, { custom_value: true }), undefined],
      // Only one to pick: as it is.
      one: [{ select: { options: options(6) } }, undefined],
      dropdown: [{ select: { mode: 'dropdown', options: options(6) } }, 'dropdown'],
    };
    FIELDS.config = Object.entries(kinds).map(([name, [selector]]) => [name, '', selector]);
    await openPanel();
    await pick('config');
    for (const [name, [{ select }, mode]] of Object.entries(kinds)) {
      const [shown] = form(name).schema;
      expect([name, shown.selector.select.mode]).toEqual([name, mode]);
      // Nothing else of it is changed.
      expect(shown.selector.select).toEqual({ ...select, ...(mode && { mode }) });
      expect(shown.name).toBe(name);
    }
    delete FIELDS.config;
  });

  test('can only be saved with a change', async () => {
    await start();
    expect([note(), save().disabled, reset().hidden]).toEqual(['', true, true]);

    const typing = form('lost_days');
    fill('lost_days', 9);
    expect([note(), save().disabled, reset().hidden]).toEqual(['Not saved yet', false, false]);
    // The form is not drawn again: the cursor stays in the field.
    expect(form('lost_days')).toBe(typing);
    expect(typing.data).toEqual({ lost_days: 9 });

    fill('lost_days', 7);
    expect([note(), save().disabled, reset().hidden]).toEqual(['', true, true]);
  });

  test('sends all fields, and says that they are saved', async () => {
    await start();
    fill('passive_scan', false);
    fill('lost_days', 9);
    let body;
    answer = (b) => void (body = b);
    await click(save());
    expect(body).toEqual({ passive_scan: false, lost_days: 9, events: '31DA' });
    expect(note()).toBe('Settings saved.');
    expect($('.settings-head h2').textContent).toBe('Advanced features');

    // Not of the next section, nor of the next change.
    fill('lost_days', 8);
    expect(note()).toBe('Not saved yet');
    await pick('clear_cache');
    await click(reply('Discard'));
    expect(note()).toBe('');
  });

  test('that has another step stays open for it', async () => {
    await openPanel();
    answer = (_body, stepOf, step) =>
      step === 'choose_serial_port' ? stepOf('port_config', { last_step: true }) : null;
    await pick('choose_serial_port');
    fill('port', '/dev/ttyACM1');
    await click($('[data-tab="home"]'));
    await click(reply('Save'));
    expect(sent()).toEqual({ port: '/dev/ttyACM1' });
    expect(form('ack')).toBeDefined();
    expect($('dialog')).toBeNull();
  });

  test('stays on the screen until the saved one is here', async () => {
    await start();
    fill('lost_days', 9);
    const { callApi } = hass;
    hass.callApi = jest.fn(async (...args) => {
      await new Promise((resolve) => setTimeout(resolve, 100));
      return callApi(...args);
    });
    save().click();
    await wait(150);
    expect($$('.field')).toHaveLength(3);
    expect(save().disabled).toBe(true);
    await wait(1000);
    expect(note()).toBe('Settings saved.');

    // Not of another section: that one is on its way.
    item('clear_cache').click();
    await wait(50);
    expect($$('.field')).toHaveLength(0);
    expect($('.settings .card').textContent).toContain('Loading');
    expect(item('clear_cache').classList.contains('on')).toBe(true);
    await wait(1000);
    expect($$('.field')).toHaveLength(1);
  });

  test('keeps what was refused, with the error at its field', async () => {
    await start();
    fill('events', '(');
    answer = (values, stepOf, step) =>
      stepOf(step, { errors: { events: 'invalid_regex', base: 'odd' }, values });
    await click(save());
    expect(form('events').data).toEqual({ events: '(' });
    expect(form('events').error).toEqual({ events: 'Invalid regular expression' });
    expect(form('lost_days').error).toEqual({});
    // Of the whole form: above it. Without a text it is the code.
    expect($('.card .error').textContent).toBe('odd');
    expect([note(), save().disabled]).toEqual(['Not saved yet', false]);

    await click(reset());
    expect(form('events').data).toEqual({ events: '31DA' });
    expect(note()).toBe('');
  });

  test('goes through the steps of a section without a change', async () => {
    await openPanel();
    answer = (_values, stepOf, step) =>
      step === 'choose_serial_port' ? stepOf('port_config', { last_step: true }) : null;
    await pick('choose_serial_port');
    expect(save().disabled).toBe(false);
    await click(save());
    expect(sent()).toEqual({ port: '/dev/ttyACM0' });
    expect($('.settings-head h2').textContent).toBe('Serial port config');
    expect([note(), save().disabled]).toEqual(['', false]);
    await click(save());
    expect(note()).toBe('Settings saved.');
  });

  test('clears the cache only when something is picked', async () => {
    await openPanel();
    await pick('clear_cache');
    expect(save().textContent).toBe('Clear');
    expect(save().disabled).toBe(true);
    fill('clear_packets', true);
    answer = () => ({ type: 'abort', reason: 'cache_cleared' });
    await click(save());
    expect($('.notice').textContent).toBe('Cache cleared.');
  });
});

describe('On a phone', () => {
  /** The browser goes to another entry in its own, real time. */
  const inRealTime = async (act) => {
    jest.useRealTimers();
    // The panel hears of it first: it listens since before.
    const there = new Promise((resolve) =>
      window.addEventListener('popstate', resolve, { once: true })
    );
    act();
    await there;
    jest.useFakeTimers();
  };
  const back = () => inRealTime(() => window.history.back());
  const arrow = () => inRealTime(() => $('.settings-back').click());

  beforeEach(() => {
    phone = true;
  });

  test('shows the list, then the section, and goes back by the browser', async () => {
    await openPanel();
    expect(shown()).toBe('list');
    await pick('packet_log');
    expect(shown()).toBe('section');
    await back();
    expect(shown()).toBe('list');
    expect(window.location.hash).toBe('#settings');
    expect($('.settings')).not.toBeNull();

    // The arrow does the same, so the next Back leaves the settings.
    await pick('schema');
    const goesBack = jest.spyOn(window.history, 'back');
    await arrow();
    expect(goesBack).toHaveBeenCalledTimes(1);
    goesBack.mockRestore();
    expect(shown()).toBe('list');
  });

  test('the gear closes a section too, and starts with the list', async () => {
    await openPanel('devices');
    await click($('[data-tab="settings"]'));
    expect(shown()).toBe('list');
    await pick('packet_log');
    await click($('[data-tab="settings"]'));
    expect($('.settings')).toBeNull();
    expect($('.filters')).not.toBeNull();

    await click($('[data-tab="settings"]'));
    expect(shown()).toBe('list');
  });

  test('does not leave what is not saved yet without asking', async () => {
    await openPanel();
    await pick('advanced_features');
    fill('lost_days', 9);
    const asked = answers().length;
    for (const leave of [back, arrow]) {
      await leave();
      expect($('dialog p').textContent).toContain('Advanced features');
      await click(reply('Keep editing'));
      expect($('dialog')).toBeNull();
      expect(shown()).toBe('section');
      expect(form('lost_days').data).toEqual({ lost_days: 9 });
    }
    expect(answers()).toHaveLength(asked);

    // To the list, not further; then the next Back leaves the settings.
    await back();
    await inRealTime(() => reply('Discard').click());
    expect(shown()).toBe('list');
    expect(window.location.hash).toBe('#settings');
    expect(answers()).toHaveLength(asked);
    await pick('advanced_features');
    expect(form('lost_days').data).toEqual({ lost_days: 7 });
  });

  test('is saved on the way to the list', async () => {
    await openPanel();
    await pick('advanced_features');
    fill('lost_days', 9);
    await back();
    await inRealTime(() => reply('Save').click());
    expect(answers()).toContainEqual({ passive_scan: true, lost_days: 9, events: '31DA' });
    expect($('dialog')).toBeNull();
    expect(shown()).toBe('list');
  });

  test('has the help behind a button', async () => {
    await openPanel();
    await pick('advanced_features');
    expect($$('.info')).toHaveLength(1);
    const row = $('.field');
    expect($('.info').getAttribute('aria-label')).toBe('What is this: Passive device scan');
    for (const open of [true, false]) {
      await click($('.info'));
      expect($('.info').getAttribute('aria-expanded')).toBe(String(open));
      expect(row.classList.contains('show-help')).toBe(open);
    }
  });

  test('a wide screen has both, and no extra step back', async () => {
    phone = false;
    await openPanel();
    const entries = window.history.length;
    await pick('packet_log');
    expect(window.history.length).toBe(entries);
  });

  test('shows what went wrong when there is no list', async () => {
    await openPanel('home');
    hass.callApi.mockRejectedValue(new Error('No answer'));
    await click($('[data-tab="settings"]'));
    expect(shown()).toBe('section');
    expect($('.settings .error').textContent).toBe('No answer');
  });
});

describe('After a save', () => {
  const start = async () => {
    await openPanel();
    await pick('advanced_features');
    fill('lost_days', 9);
    hass.callWS.mockClear();
  };

  test('the list says what RAMSES RF then has, once it is back', async () => {
    await start();
    down = { code: 'not_loaded', message: 'Not loaded' };
    await click(save());
    expect(says('config')).toBe('Scan every 60 s');
    await wait(8000);
    down = null;
    scan.settings.scan_interval = 90;
    fill('lost_days', 10);
    const typing = form('lost_days');
    await wait(2500);
    expect(says('config')).toBe('Scan every 90 s');
    // What is being filled in stays, and the cursor in its field.
    expect(form('lost_days')).toBe(typing);
    expect(form('lost_days').data).toEqual({ lost_days: 10 });
    expect(note()).toBe('Not saved yet');

    // Its gateway connects a little later.
    tree = makeTree();
    tree.gateways[1].pool.connected = false;
    await wait(30000);
    expect(says('choose_serial_port')).toBe('MQTT, not connected');
  });

  // On a computer it goes on: the gateways stay in view above the settings.
  test('it is only asked for a minute', async () => {
    tablet = true;
    await start();
    await click(save());
    await wait(60000);
    expect(loads()).toBeGreaterThan(2);
    hass.callWS.mockClear();
    await wait(600000);
    expect(loads()).toBe(0);
  });

  test('also after the cache was cleared, but not without either', async () => {
    tablet = true;
    await start();
    await wait(60000);
    expect(loads()).toBe(0);
    await pick('clear_cache');
    await click(reply('Discard'));
    fill('clear_packets', true);
    answer = () => ({ type: 'abort', reason: 'cache_cleared' });
    await click(save());
    expect(loads()).toBe(1);
  });

  test('or cleared on the way to another page', async () => {
    await openPanel();
    await pick('clear_cache');
    fill('clear_packets', true);
    answer = () => ({ type: 'abort', reason: 'cache_cleared' });
    await click($('[data-tab="home"]'));
    expect($('.settings')).not.toBeNull();
    await click(reply('Clear'));
    expect(answers().at(-1)).toMatchObject({ clear_packets: true });
    expect($('.settings')).toBeNull();
  });
});
