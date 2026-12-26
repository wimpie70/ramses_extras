/**
 * Tests for "Not mine" in Device management: it discards a controller of
 * somebody else together with the new devices heard with it, and later
 * the ones heard after that. And for Accept, which takes a discard back.
 */

import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-panel.js';

const OURS = '01:000001';
const THEIRS = '01:000002';
const LIST = 'ramses_extras/ramses_rf_ui/discovery/devices';

const device = (device_id, status, bound_to, more = {}) => ({
  device_id,
  status,
  bound_to,
  enabled: status === 'accepted',
  in_schema: status === 'accepted',
  schema_owner: status === 'accepted' ? 'me' : null,
  likely_type: device_id.startsWith('01:') ? 'CTL' : 'TRV',
  last_seen: '2026-01-10T12:00:00',
  ...more,
});

/** Our controller with a new valve, and theirs with two. */
const neighbours = (status = 'new') => [
  device(OURS, 'accepted'),
  device('04:000010', 'accepted', OURS),
  device('04:000011', 'new', OURS),
  device(THEIRS, status, '04:000020'),
  device('04:000020', 'new', THEIRS, { name: 'Attic' }),
  device('04:000021', 'new', THEIRS),
];

/** A panel whose list follows what is discarded, as ramses_cc does. */
const panelWith = async (devices, tab = 'devices') => {
  const Panel = customElements.get('ramses-rf-ui-panel');
  const panel = new Panel();
  const root = document.createElement('div');
  root.getElementById = (id) => root.querySelector(`#${id}`);
  panel.shadowRoot = root;
  panel._tab = tab;
  panel.devices = devices;
  panel._hass = {
    states: {},
    devices: {},
    entities: {},
    user: { is_admin: true },
    callWS: jest.fn(async ({ type }) =>
      type === LIST
        ? {
            scan_enabled: true,
            accepted: { hgi: true, controller: true },
            controllers: panel.devices
              .filter((d) => d.in_schema && d.likely_type === 'CTL')
              .map((d) => d.device_id),
            owner: 'me',
            root_owner: 'me',
            owners: ['me'],
            devices: panel.devices.map((d) => ({ ...d })),
          }
        : {}
    ),
    callService: jest.fn(async (_domain, _service, { device_id }) => {
      Object.assign(
        panel.devices.find((d) => d.device_id === device_id),
        { status: 'discarded' }
      );
    }),
  };
  await panel._load();
  panel._render();
  return panel;
};

const $ = (panel, css) => panel.shadowRoot.querySelector(css);
const inRow = (panel) => $(panel, 'td [data-not-mine]');
const note = (panel) => $(panel, '.strangers');
const noteText = (panel) => note(panel).textContent.replace(/\s+/g, ' ');
const press = async (button) => {
  button.click();
  await new Promise((done) => setTimeout(done));
};
const discarded = (panel) =>
  panel._hass.callService.mock.calls.map(([domain, service, data]) => {
    expect([domain, service]).toEqual(['ramses_cc', 'discard_discovered_device']);
    return data.device_id;
  });
const asked = () => window.confirm.mock.calls.map(([text]) => text);
/** Let the services wait: each call of the result lets one of them go. */
const slowly = (panel) => {
  const real = panel._hass.callService;
  const waiting = [];
  panel._hass.callService = jest.fn((...call) => {
    const gone = real(...call);
    return new Promise((done) => waiting.push(done)).then(() => gone);
  });
  return async () => {
    waiting.shift()();
    await new Promise((done) => setTimeout(done));
  };
};

beforeEach(() => {
  localStorage.clear();
  window.confirm = jest.fn(() => true);
});

afterEach(() => {
  jest.restoreAllMocks();
});

describe('Not mine on a new controller', () => {
  test('is next to Accept and Discard, and says how many go with it', async () => {
    const panel = await panelWith(neighbours());
    const all = [...panel.shadowRoot.querySelectorAll('td [data-not-mine]')];
    expect(all.map((b) => b.dataset.notMine)).toEqual([THEIRS]);
    const labels = [...all[0].parentElement.children].map((b) => b.textContent);
    expect(labels).toEqual(['Accept', 'Discard', 'Not mine']);
    expect(all[0].title).toBe('Discard it, and the 2 new devices heard with it');
    expect(note(panel)).toBeNull();
  });

  test('discards its new devices, then the controller, nothing else', async () => {
    const panel = await panelWith(neighbours());
    await press(inRow(panel));
    expect(discarded(panel)).toEqual(['04:000020', '04:000021', THEIRS]);
    expect(panel.devices.filter((d) => d.status === 'new').map((d) => d.device_id)).toEqual([
      '04:000011',
    ]);
    expect(inRow(panel)).toBeNull();
    expect(panel._busy.size).toBe(0);
  });

  test('asks first, with every device it is about', async () => {
    window.confirm = jest.fn(() => false);
    const panel = await panelWith(neighbours());
    await press(inRow(panel));
    expect(asked()).toHaveLength(1);
    expect(asked()[0]).toContain(`Discard controller ${THEIRS} and the 2 new devices`);
    expect(asked()[0]).toContain('04:000020  TRV  Attic\n04:000021  TRV\n');
    expect(asked()[0]).toContain('Check that none of them is yours.');
    expect(asked()[0]).not.toContain('04:000011');
    expect(discarded(panel)).toEqual([]);
  });

  test.each([
    ['accepted by us', { status: 'accepted', in_schema: true }],
    ['in the schema', { in_schema: true }],
    ['a faked sensor', { faked: true }],
    ['a faked sensor of before', { was_faked: `${OURS}_01` }],
    ['discarded already', { status: 'discarded' }],
    ['a gateway', { device_id: '18:000001', likely_type: 'HGI' }],
    ['a controller', { device_id: '01:000003', likely_type: 'CTL' }],
    ['heard with nothing', { bound_to: null }],
  ])('leaves out a device that is %s', async (_what, more) => {
    const devices = neighbours();
    Object.assign(devices[5], more);
    const panel = await panelWith(devices);
    await press(inRow(panel));
    expect(discarded(panel)).toEqual(['04:000020', THEIRS]);
  });

  test('is not there without new devices: Discard does the same', async () => {
    const panel = await panelWith(neighbours().slice(0, 4));
    expect(inRow(panel)).toBeNull();
    expect($(panel, `[data-action="discard"][data-id="${THEIRS}"]`)).not.toBeNull();
  });

  test('stops at an error, says which, and can be pressed again', async () => {
    const panel = await panelWith(neighbours());
    const discard = panel._hass.callService;
    panel._hass.callService = jest.fn(async (...call) => {
      if (call[2].device_id === '04:000021') throw new Error('no radio');
      return discard(...call);
    });
    await press(inRow(panel));
    expect($(panel, '.error').textContent).toContain('Not mine 04:000021: no radio');
    expect(panel._busy.size).toBe(0);
    expect(inRow(panel).title).toContain('the 1 new device heard');
    panel._hass.callService = discard;
    await press(inRow(panel));
    expect(discarded(panel)).toEqual(['04:000020', '04:000021', THEIRS]);
    expect($(panel, '.error')).toBeNull();
  });

  test('the buttons are dots while it is busy', async () => {
    const panel = await panelWith(neighbours());
    let go;
    panel._hass.callService = jest.fn(() => new Promise((done) => (go = done)));
    await press(inRow(panel));
    expect(inRow(panel)).toBeNull();
    const dots = [...panel.shadowRoot.querySelectorAll('.decide')].filter(
      (cell) => cell.textContent === '…'
    );
    expect(dots).toHaveLength(3);
    for (let i = 0; i < 3; i += 1) {
      go();
      await new Promise((done) => setTimeout(done));
    }
    expect(panel._busy.size).toBe(0);
  });
});

describe('Accept on a discarded device', () => {
  const accept = async (panel, id) => {
    const services = [];
    panel._hass.callService = jest.fn(async (_domain, service, data) => {
      services.push([service, data]);
      Object.assign(
        panel.devices.find((d) => d.device_id === data.device_id),
        { status: 'accepted', in_schema: true, schema_owner: 'me' }
      );
    });
    await press($(panel, `[data-action="accept"][data-id="${id}"]`));
    return services;
  };

  test('takes back what Not mine discarded, one at a time', async () => {
    const panel = await panelWith(neighbours());
    await press(inRow(panel));
    window.confirm.mockClear();
    expect(await accept(panel, THEIRS)).toEqual([
      ['accept_discovered_device', { device_id: THEIRS, owner: 'me' }],
    ]);
    expect(asked()).toEqual([]);
    const status = (id) => panel.devices.find((d) => d.device_id === id).status;
    expect([status(THEIRS), status('04:000020')]).toEqual(['accepted', 'discarded']);
    expect(await accept(panel, '04:000020')).toHaveLength(1);
    expect(status('04:000020')).toBe('accepted');
  });

  test('waits for its own controller, also when we accepted another one', async () => {
    const panel = await panelWith(neighbours());
    await press(inRow(panel));
    const valve = () => $(panel, '[data-action="accept"][data-id="04:000020"]');
    const why = () => valve().closest('td').querySelector('div.muted')?.textContent;
    expect(valve().disabled).toBe(true);
    expect(why()).toBe(`Accept controller ${THEIRS} first.`);
    // Our own new valve does not have to wait.
    expect($(panel, '[data-action="accept"][data-id="04:000011"]').disabled).toBe(false);
    expect(await accept(panel, '04:000020')).toEqual([]);
    await accept(panel, THEIRS);
    expect(valve().disabled).toBe(false);
    expect(why()).toBeUndefined();
  });

  test('makes it ours, not of the other owner it has in the schema', async () => {
    const devices = neighbours('discarded');
    Object.assign(devices[3], { in_schema: true, schema_owner: 'not-me' });
    const services = await accept(await panelWith(devices), THEIRS);
    expect(services).toEqual([['accept_discovered_device', { device_id: THEIRS, owner: 'me' }]]);
  });

  test('is the only button: not Discard, nor Not mine', async () => {
    const panel = await panelWith(neighbours('discarded'));
    const cell = $(panel, `[data-action="accept"][data-id="${THEIRS}"]`).closest('td');
    expect([...cell.querySelectorAll('button')].map((b) => b.textContent)).toEqual(['Accept']);
  });
});

describe('The note about devices heard later', () => {
  test('names the new devices of a controller you discarded', async () => {
    const panel = await panelWith(neighbours('discarded'));
    expect(noteText(panel)).toContain(
      `2 new devices heard with controller ${THEIRS}, which you discarded: 04:000020, 04:000021.`
    );
    await press(note(panel).querySelector('button'));
    expect(asked()[0]).toContain(`Discard the 2 new devices heard with controller ${THEIRS}?`);
    expect(discarded(panel)).toEqual(['04:000020', '04:000021']);
    expect(note(panel)).toBeNull();
  });

  test('also for a controller that has another owner in the schema', async () => {
    const devices = neighbours('removed');
    Object.assign(devices[3], { in_schema: true, schema_owner: 'not-me' });
    const panel = await panelWith(devices);
    expect(noteText(panel)).toContain("which is another owner's: 04:000020, 04:000021.");
    await press(note(panel).querySelector('button'));
    expect(discarded(panel)).toEqual(['04:000020', '04:000021']);
  });

  test('its button is off until all of them are discarded', async () => {
    const panel = await panelWith(neighbours('discarded'));
    const next = slowly(panel);
    const button = () => note(panel).querySelector('button');
    expect(button().disabled).toBe(false);
    await press(button());
    expect(button().disabled).toBe(true);
    await press(button());
    // Nor can the controller be accepted meanwhile.
    expect($(panel, `[data-action="accept"][data-id="${THEIRS}"]`)).toBeNull();
    // One that is heard just now does not turn it on.
    panel.devices.push(device('04:000022', 'new', THEIRS));
    await next();
    await panel._load();
    expect(button().disabled).toBe(true);
    await next();
    expect(asked()).toHaveLength(1);
    expect(discarded(panel)).toEqual(['04:000020', '04:000021']);
    expect(panel._busy.size).toBe(0);
    expect(noteText(panel)).toContain('1 new device heard');
    expect(button().disabled).toBe(false);
    expect($(panel, `[data-action="accept"][data-id="${THEIRS}"]`).disabled).toBe(false);
  });

  test('two clicks while an owner is still saved are one', async () => {
    const panel = await panelWith(neighbours('discarded'));
    let saved;
    panel._ownerSaving = new Promise((done) => (saved = done));
    note(panel).querySelector('button').click();
    note(panel).querySelector('button').click();
    expect(asked()).toEqual([]);
    saved();
    await new Promise((done) => setTimeout(done));
    expect(asked()).toHaveLength(1);
    expect(discarded(panel)).toEqual(['04:000020', '04:000021']);
  });

  test.each([
    ['in the note', 'discarded', note],
    ['on the controller', 'new', (panel) => inRow(panel).parentElement],
  ])('the button %s is off while one of them is being accepted', async (_where, status, at) => {
    const panel = await panelWith(neighbours(status));
    const button = () => at(panel).querySelector('[data-not-mine]');
    expect(button().disabled).toBe(false);
    panel._busy.add('04:000021');
    panel._render();
    expect(button().disabled).toBe(true);
    await panel._notMine(THEIRS);
    expect(asked()).toEqual([]);
    // Another device does not matter.
    panel._busy.delete('04:000021');
    panel._busy.add('04:000011');
    panel._render();
    expect(button().disabled).toBe(false);
  });

  test.each([
    ['new', {}],
    ['removed by us', { status: 'removed' }],
    ['ours', { status: 'accepted', in_schema: true, schema_owner: 'me' }],
    ['ours, without an owner', { status: 'new', in_schema: true, schema_owner: null }],
  ])('there is none for a controller that is %s', async (_what, more) => {
    const devices = neighbours();
    Object.assign(devices[3], more);
    expect(note(await panelWith(devices))).toBeNull();
  });

  test('there is none without new devices, or outside Device management', async () => {
    expect(note(await panelWith(neighbours('discarded').slice(0, 4)))).toBeNull();
    expect(note(await panelWith(neighbours('discarded'), 'health'))).toBeNull();
  });
});
