/**
 * Tests for the Bound to column of the RAMSES RF UI panel: a controller
 * has no parent, so the device the scan has there is not shown. A new
 * device shows where the radio scan saw it, an accepted one where the
 * schema has it.
 */

import { describe, expect, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';

const TRV = '04:120170';

const panelWith = (row) => {
  const Panel = customElements.get('ramses-extras-panel');
  const panel = new Panel();
  panel._tab = 'devices';
  panel._hass = { states: {}, devices: {}, entities: {} };
  panel._data = { devices: [{ status: 'accepted', zone_index: '00', ...row }] };
  return panel;
};

const boundCell = (panel) => {
  const body = document.createElement('tbody');
  body.innerHTML = panel._renderRow(panel._data.devices[0]);
  return body.querySelector('tr').cells[3].textContent.trim();
};

describe('Bound to', () => {
  test.each([
    ['01:', { device_id: '01:087800' }],
    ['23:', { device_id: '23:087800' }],
    ['CTL type', { device_id: '12:087800', likely_type: 'CTL' }],
  ])('a controller (%s) shows no device and no zone', (_, row) => {
    const panel = panelWith({ ...row, bound_to: TRV });

    expect(boundCell(panel)).toBe('–');
    panel._search = TRV;
    expect(panel._devices()).toEqual([]);
  });

  test('another device shows its controller and zone, also in the search', () => {
    const panel = panelWith({ device_id: TRV, likely_type: 'TRV', bound_to: '01:087800' });

    expect(boundCell(panel)).toBe('01:087800 · zone 00');
    panel._search = '01:087800';
    expect(panel._devices()).toHaveLength(1);
  });
});

const [CTL, OTHER] = ['01:145038', '01:223344'];

/** The Bound to cell of a device: its text and its hint. */
const cell = (row) => {
  const panel = panelWith({ device_id: TRV, likely_type: 'TRV', ...row });
  const table = document.createElement('table');
  table.innerHTML = panel._renderRow(panel._data.devices[0]);
  const td = table.querySelectorAll('td')[3];
  return { text: td.textContent.replace(/\s+/g, ' ').trim(), hint: td.title };
};

const seen = (bound_to, zone_index) => ({ bound_to, zone_index });
const inSchema = (schema_bound_to, schema_zone_index) => ({
  in_schema: true,
  schema_bound_to,
  schema_zone_index,
});

describe('Bound to, from the scan or the schema', () => {
  test('of a new device is where the scan saw it', () => {
    expect(cell({ status: 'new', ...seen(CTL, '03') })).toEqual({
      text: `${CTL} · zone 03`,
      hint: 'Seen in its packets',
    });
    expect(cell({ status: 'new', ...seen(null, '03') }).text).toBe('– · zone 03');
    expect(cell({ status: 'new', ...seen(null, null) }).text).toBe('–');
  });

  test('of an accepted device is its place in the schema, also when nothing was seen', () => {
    expect(cell({ ...inSchema(CTL, '03'), ...seen(null, null) })).toEqual({
      text: `${CTL} · zone 03`,
      hint: 'From the schema',
    });
  });

  test('follows a move to another controller and zone, not the scan', () => {
    expect(cell({ ...inSchema(OTHER, '05'), ...seen(CTL, '03') })).toEqual({
      text: `${OTHER} · zone 05`,
      hint: `From the schema. Seen in its packets: ${CTL} · zone 03`,
    });
  });

  test('of a device that is still new is what the scan saw, even if the schema has it', () => {
    const row = { status: 'new', ...inSchema(OTHER, '05') };
    expect(cell({ ...row, ...seen(CTL, '03') })).toEqual({
      text: `${CTL} · zone 03`,
      hint: 'Seen in its packets',
    });
    expect(cell({ ...row, ...seen(null, null) }).text).toBe('–');
  });

  test('of a lost device is still its place in the schema', () => {
    const row = { status: 'lost', ...inSchema(OTHER, '05'), ...seen(CTL, '03') };
    expect(cell(row).text).toBe(`${OTHER} · zone 05`);
  });

  test('has no zone for a device that is only under the controller', () => {
    const boiler = { device_id: '10:000001', likely_type: 'OTB' };
    expect(cell({ ...boiler, ...inSchema(CTL, null), ...seen(null, '03') }).text).toBe(CTL);
  });

  test('says "seen" for an accepted device the schema has no controller for', () => {
    expect(cell({ ...inSchema(null, null), ...seen(CTL, '03') })).toEqual({
      text: `seen: ${CTL} · zone 03`,
      hint: 'Seen in its packets. The schema has no controller or fan for it.',
    });
    expect(cell({ ...inSchema(null, null), ...seen(null, null) }).text).toBe('–');
  });

  test.each(['01:145038', '23:000001'])('of the controller %s is always –', (device_id) => {
    const row = { device_id, likely_type: 'CTL', ...seen('04:000001', '03') };
    expect(cell({ ...row, status: 'new' }).text).toBe('–');
    expect(cell({ ...row, ...inSchema(null, null) }).text).toBe('–');
    expect(cell({ ...row, ...inSchema(OTHER, '03') }).text).toBe('–');
  });

  test('is what the search box finds', () => {
    const panel = panelWith({ device_id: TRV, ...inSchema(OTHER, '05'), ...seen(CTL, '03') });
    panel._search = OTHER;
    expect(panel._devices()).toHaveLength(1);
    panel._search = CTL;
    expect(panel._devices()).toHaveLength(0);
  });
});

describe('Bound to, in a ventilation system', () => {
  const [FAN, OTHER_FAN, REM] = ['32:155617', '32:222222', '37:168270'];
  const remote = { device_id: REM, likely_type: 'REM' };

  test('of an accepted remote or sensor is its fan in the schema, not the scan', () => {
    expect(cell({ ...remote, ...inSchema(FAN, null), ...seen(null, null) })).toEqual({
      text: FAN,
      hint: 'From the schema',
    });
    expect(cell({ ...remote, ...inSchema(FAN, null), ...seen(OTHER_FAN, null) })).toEqual({
      text: FAN,
      hint: `From the schema. Seen in its packets: ${OTHER_FAN}`,
    });
  });

  test('of a new remote is the fan the scan saw', () => {
    expect(cell({ ...remote, status: 'new', ...seen(FAN, null) }).text).toBe(FAN);
  });

  test('of a fan is always –, whatever the scan saw it with', () => {
    const fan = { device_id: FAN, likely_type: 'FAN', ...seen(REM, null) };
    expect(cell({ ...fan, status: 'new' }).text).toBe('–');
    expect(cell({ ...fan, ...inSchema(null, null) }).text).toBe('–');
  });

  test('of a remote the scan takes for a fan is still its fan in the schema', () => {
    const row = { device_id: '29:123456', likely_type: 'FAN', ...seen(null, null) };
    expect(cell({ ...row, ...inSchema(FAN, null) }).text).toBe(FAN);
  });
});
