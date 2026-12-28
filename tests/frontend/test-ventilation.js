/**
 * Tests for fans, remotes and other ventilation devices in the RAMSES RF
 * UI: they go in no heating zone and wait for no heating controller, but
 * can be named.
 */

import { describe, expect, jest, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';
import { renderHome } from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-home.js';

const [CTL, FAN, REM, TRV] = ['01:145038', '32:155617', '37:168270', '04:056053'];

const other = (id, type, extra) => ({
  id,
  type,
  role: 'other',
  schema_name: '',
  entities: [],
  ventilation: ['FAN', 'REM'].includes(type),
  ...extra,
});
const fan = other(FAN, 'FAN');
const remote = other(REM, 'REM');
const valve = other(TRV, 'TRV');

const heating = {
  id: CTL,
  type: 'CTL',
  main: true,
  schema_name: '',
  entities: [],
  devices: [],
  dhw: null,
  zones: [{ id: `${CTL}_00`, index: '00', name: 'Hall', entities: [], devices: [] }],
};
const makeTree = (systems, other_devices) => ({
  systems,
  other_devices,
  gateways: [],
  device_names: {},
});

const hass = { states: {}, devices: {}, entities: {} };

/** Other devices on Home: its hint and, by device id, each row. */
const home = (systems, others, opts = { editable: true }) => {
  const box = document.createElement('div');
  box.innerHTML = renderHome(hass, makeTree(systems, others), null, 'all', opts);
  const section = [...box.querySelectorAll('.system')].find(
    (s) => s.querySelector('.system-name')?.textContent === 'Other devices'
  );
  const rows = [...section.querySelectorAll('li')].map((li) => [
    li.querySelector('.mono').textContent,
    {
      button: li.querySelector('button')?.textContent ?? null,
      opens: li.querySelector('button')?.dataset.renameDevice ?? null,
      drag: li.draggable || li.getAttribute('draggable') === 'true',
    },
  ]);
  return {
    hint: section.querySelector('.hint')?.textContent.replace(/\s+/g, ' ').trim() ?? null,
    rows: Object.fromEntries(rows),
  };
};

const toZone = { button: 'Add to zone', opens: null, drag: true };
const rename = (id) => ({ button: 'Rename', opens: id, drag: false });
const DROP = "Drop a zone's device here to take it out of its zone.";

describe('Other devices on Home', () => {
  test('a fan and a remote can be named, not put in a zone or dragged', () => {
    const { rows, hint } = home([heating], [fan, remote, valve]);

    expect(rows).toEqual({ [FAN]: rename(FAN), [REM]: rename(REM), [TRV]: toZone });
    expect(hint).toBe(`Drag a device onto its zone, or use Add to zone. ${DROP}`);
  });

  test('with only ventilation devices there, the hint does not speak of adding', () => {
    expect(home([heating], [fan, remote]).hint).toBe(DROP);
  });

  test('no zone the scan "saw" shows on a ventilation device', () => {
    const suggested_zone = { controller: CTL, index: '00' };
    const box = document.createElement('div');
    const others = [
      { ...fan, suggested_zone },
      { ...valve, suggested_zone },
    ];
    box.innerHTML = renderHome(hass, makeTree([heating], others), null, 'all', { editable: true });
    expect(box.textContent.match(/seen in zone 00/g)).toHaveLength(1);
  });

  test('without a heating system they can be named too', () => {
    const { rows, hint } = home([], [fan, remote]);

    expect(rows).toEqual({ [FAN]: rename(FAN), [REM]: rename(REM) });
    expect(hint).toBeNull();
  });

  test('where nothing can be edited, as on a dashboard, there is no button', () => {
    const none = { button: null, opens: null, drag: false };
    expect(home([heating], [fan, valve], {}).rows).toEqual({ [FAN]: none, [TRV]: none });
  });
});

/** A panel drawn in a real element: the suite setup mocks the shadow root. */
const panelWith = (tab, tree, data) => {
  const Panel = customElements.get('ramses-extras-panel');
  const panel = new Panel();
  const root = document.createElement('div');
  root.getElementById = (id) => root.querySelector(`#${id}`);
  panel.shadowRoot = root;
  panel._tab = tab;
  panel._hass = { ...hass, user: { is_admin: true }, callWS: jest.fn().mockResolvedValue({}) };
  panel._tree = tree;
  panel._data = data;
  panel._render();
  return { panel, root };
};

test('Rename of a fan saves only its name', () => {
  const { panel, root } = panelWith('home', makeTree([heating], [fan]), { devices: [] });

  root.querySelector(`[data-rename-device="${FAN}"]`).click();
  const name = root.querySelector('#renamezone-name');
  name.value = ' Attic fan ';
  name.dispatchEvent(new Event('input'));
  root.querySelector('[data-renamezone-save]').click();

  expect(panel._hass.callWS.mock.calls[0]).toEqual([
    { type: 'ramses_extras/ramses_rf_ui/devices/name', device_id: FAN, name: 'Attic fan' },
  ]);
});

describe('Accept without a heating controller', () => {
  const accept = (device, accepted = { hgi: true, controller: false }) => {
    const row = { status: 'new', in_schema: false, ...device };
    const { panel } = panelWith('devices', makeTree([], []), { devices: [row], accepted });
    const table = document.createElement('table');
    table.innerHTML = panel._renderRow(row);
    const button = [...table.querySelectorAll('button')].find((b) => b.textContent === 'Accept');
    return {
      off: button.disabled,
      waits: table.textContent.includes('Accept a controller first.'),
    };
  };
  const [ready, waiting] = [
    { off: false, waits: false },
    { off: true, waits: true },
  ];

  // In ramses_rf's DEV_TYPE_MAP every HVAC slug is keyed by None (no id
  // prefix), whereas 30: is shared with RFG in HEAT_PREFIXES — detected
  // type must win over prefix.
  test('works for a fan, also with an id that starts as a heating device', () => {
    const type = { likely_type: 'FAN', ventilation: true };
    expect(accept({ device_id: '30:082155', ...type })).toEqual(ready);
    expect(accept({ device_id: FAN, ...type })).toEqual(ready);
  });

  test('still waits for a heating device, by its type or else its id', () => {
    const no = { ventilation: false };
    expect(accept({ device_id: '30:000001', likely_type: 'RFG', ...no })).toEqual(waiting);
    expect(accept({ device_id: '30:000001', likely_type: 'unknown', ...no })).toEqual(waiting);
    expect(accept({ device_id: TRV, likely_type: 'TRV', ...no })).toEqual(waiting);
  });
});
