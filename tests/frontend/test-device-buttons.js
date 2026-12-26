/**
 * Tests for where the buttons of a device are in Device management of the
 * RAMSES RF UI panel: what a new or discarded device waits for (Accept,
 * Discard) is with its status, the other buttons are at the end of the row.
 */

import { describe, expect, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-panel.js';

const TRV = '04:120170';

/** The status cell and the last cell of the row of a TRV. */
const cellsOf = (
  row,
  { accepted = { hgi: true, controller: true }, busy, tab = 'devices' } = {}
) => {
  const Panel = customElements.get('ramses-rf-ui-panel');
  const panel = new Panel();
  panel._tab = tab;
  panel._hass = { states: {}, devices: {}, entities: {} };
  panel._data = { accepted, owners: ['me'], devices: [] };
  if (busy) panel._busy.add(TRV);
  const body = document.createElement('tbody');
  body.innerHTML = panel._renderRow({ device_id: TRV, likely_type: 'TRV', enabled: true, ...row });
  const { cells } = body.querySelector('tr');
  return { status: cells[2], last: cells[cells.length - 1] };
};

const actions = (cell) =>
  [...cell.querySelectorAll('[data-action]')].map((button) => button.dataset.action);

describe('The buttons of a device', () => {
  test('Accept and Discard are with the status of a new device', () => {
    const { status, last } = cellsOf({ status: 'new' });

    expect(status.querySelector('.chip').textContent).toBe('new');
    expect(actions(status)).toEqual(['accept', 'discard']);
    expect(last.textContent.trim()).toBe('');
  });

  test.each([
    ['accepted', true, ['disable', 'remove']],
    ['accepted', false, ['enable', 'remove']],
    ['lost', true, ['disable', 'remove']],
    ['removed', false, []],
  ])('those of a device that is %s (enabled: %s) are at the end', (state, enabled, expected) => {
    const { status, last } = cellsOf({ status: state, enabled, in_schema: true });

    expect(actions(status)).toEqual([]);
    expect(actions(last)).toEqual(expected);
  });

  test('a discarded device can be accepted after all', () => {
    const { status, last } = cellsOf({ status: 'discarded', enabled: false });

    expect(status.querySelector('.chip').textContent).toBe('discarded');
    expect(actions(status)).toEqual(['accept']);
    expect(status.querySelector('[data-action="accept"]').disabled).toBe(false);
    expect(last.textContent.trim()).toBe('');
  });

  test('what has to be accepted first is said next to Accept', () => {
    const { status, last } = cellsOf({ status: 'new' }, { accepted: { hgi: true } });

    expect(status.querySelector('[data-action="accept"]').disabled).toBe(true);
    expect(status.querySelector('[data-action="discard"]').disabled).toBe(false);
    const again = cellsOf({ status: 'discarded' }, { accepted: { hgi: true } }).status;
    expect(again.querySelector('[data-action="accept"]').disabled).toBe(true);
    expect(again.querySelector('.muted').textContent).toBe('Accept a controller first.');
    expect(status.querySelector('.muted').textContent).toBe('Accept a controller first.');
    expect(last.textContent.trim()).toBe('');
  });

  test('while it is saved, the dots are where the buttons were', () => {
    const isNew = cellsOf({ status: 'new' }, { busy: true });
    expect(isNew.status.querySelector('.decide').textContent).toBe('…');
    expect(isNew.last.textContent.trim()).toBe('');

    const discarded = cellsOf({ status: 'discarded' }, { busy: true });
    expect(discarded.status.querySelector('.decide').textContent).toBe('…');
    expect(discarded.last.textContent.trim()).toBe('');

    const accepted = cellsOf({ status: 'accepted', in_schema: true }, { busy: true });
    expect(accepted.status.querySelector('.decide')).toBeNull();
    expect(accepted.last.textContent.trim()).toBe('…');
  });
});
