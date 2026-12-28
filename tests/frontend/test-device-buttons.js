/**
 * Tests for where the buttons of a device are in Device management of the
 * RAMSES RF UI panel: what a new or discarded device waits for (Accept,
 * Discard) is with its status, the other buttons are at the end of the row.
 */

import { describe, expect, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';

const TRV = '04:120170';

/** The status cell and the last cell of the row of a TRV. */
const cellsOf = (
  row,
  {
    accepted = { hgi: true, controller: true },
    controllers = ['01:000001'],
    main_controller = '01:000001',
    busy,
    tab = 'devices',
  } = {}
) => {
  const Panel = customElements.get('ramses-extras-panel');
  const panel = new Panel();
  panel._tab = tab;
  panel._hass = { states: {}, devices: {}, entities: {} };
  panel._data = { accepted, controllers, main_controller, owners: ['me'], devices: [] };
  if (busy) panel._busy.add(TRV);
  const body = document.createElement('tbody');
  body.innerHTML = panel._renderRow({
    device_id: TRV,
    likely_type: 'TRV',
    enabled: true,
    source_count: 12,
    ...row,
  });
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

  describe('a discarded device that never sent anything', () => {
    const never = { status: 'discarded', enabled: false, last_seen: '', source_count: 0 };
    const hint = (cell) =>
      cell.querySelector('div.muted')?.textContent.replace(/\s+/g, ' ').trim() ?? null;

    test('has no Accept, but says how to take it off the list', () => {
      const { status, last } = cellsOf(never);

      expect(status.querySelector('.chip').textContent).toBe('discarded');
      expect(status.querySelectorAll('button')).toHaveLength(0);
      expect(hint(status)).toBe(
        'It never sent anything: it can be accepted once it does. ' +
          'To take it off the list: → Clear cache → Clear discovery state.'
      );
      expect(status.querySelector('div.muted svg.gear')).not.toBeNull();
      expect(last.textContent.trim()).toBe('');
    });

    test('also when it has a last seen time: a controller answered the faked sensor', () => {
      // As ramses_cc gives it after a faked sensor was bound, and discarded.
      const bound = { last_seen: '2026-01-10T12:00:00', destination_count: 1, confidence: 'low' };
      const { status } = cellsOf({ ...never, ...bound });

      expect(status.querySelectorAll('button')).toHaveLength(0);
      expect(hint(status)).toContain('It never sent anything');
    });

    test.each([
      ['as soon as it sends something', 1],
      ['when ramses_cc does not say how much it sent', undefined],
    ])('has Accept, and no hint, %s', (_when, source_count) => {
      const { status } = cellsOf({ ...never, source_count });

      expect(actions(status)).toEqual(['accept']);
      expect(hint(status)).toBeNull();
    });

    test('also when nothing else is accepted yet: it does not wait for a controller', () => {
      const { status } = cellsOf(never, { accepted: { hgi: true }, controllers: [] });

      expect(hint(status)).toContain('It never sent anything');
      expect(status.textContent).not.toContain('Accept a controller first.');
    });

    test('a gateway keeps Accept: ramses_cc does not count what its own one sends', () => {
      const { status } = cellsOf({ ...never, device_id: '18:000001', likely_type: 'HGI' });

      expect(actions(status)).toEqual(['accept']);
      expect(hint(status)).toBeNull();
    });

    test.each([
      ['new', ['accept', 'discard'], []],
      ['accepted', [], ['disable', 'remove']],
      ['lost', [], ['disable', 'remove']],
      ['removed', [], []],
    ])('one that is %s keeps its buttons, also when it sent nothing', (state, waiting, atEnd) => {
      const { status, last } = cellsOf({ status: state, last_seen: '', source_count: 0 });

      expect(actions(status)).toEqual(waiting);
      expect(actions(last)).toEqual(atEnd);
      expect(hint(status)).toBeNull();
    });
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

  describe('the controller a device was heard with has to be in the schema', () => {
    const OURS = '01:000001';
    const THEIRS = '01:000002';
    /** What Accept waits for, or null when it can be pressed. */
    const waitsFor = (row, options) => {
      const { status } = cellsOf({ status: 'new', ...row }, options);
      const text = status.querySelector('div.muted')?.textContent ?? null;
      expect(status.querySelector('[data-action="accept"]').disabled).toBe(text !== null);
      return text;
    };
    const first = `Accept controller ${THEIRS} first.`;

    test.each([
      ['a new valve', {}],
      ['a discarded valve', { status: 'discarded' }],
      ['a relay, or it becomes our hot water valve', { likely_type: 'BDR' }],
      ['a boiler interface', { likely_type: 'OTB' }],
      ['a hot water sensor', { likely_type: 'DHW' }],
      ['a valve of an unknown type', { likely_type: 'unknown' }],
    ])('%s', (_what, row) => {
      expect(waitsFor({ bound_to: THEIRS, ...row })).toBe(first);
      expect(waitsFor({ bound_to: OURS, ...row })).toBeNull();
      expect(waitsFor({ bound_to: THEIRS, ...row }, { controllers: [OURS, THEIRS] })).toBeNull();
    });

    test('also when only the last time it was heard says which', () => {
      expect(waitsFor({ bound_to: null, scan_bound_to: THEIRS })).toBe(first);
      expect(waitsFor({ bound_to: null, scan_bound_to: OURS })).toBeNull();
      expect(waitsFor({ bound_to: OURS, scan_bound_to: THEIRS })).toBeNull();
    });

    describe('ramses_cc only goes by what it hears now, else by the main controller', () => {
      const both = (main_controller) => ({ controllers: [OURS, THEIRS], main_controller });
      const again = `Wait until RAMSES RF hears it with controller ${THEIRS} again.`;

      test.each([
        ['not heard since a restart', null],
        ['heard with something else last', '18:000001'],
      ])('%s: it waits, or it would go under the wrong one', (_what, bound_to) => {
        const row = { bound_to, scan_bound_to: THEIRS };
        expect(waitsFor(row, both(OURS))).toBe(again);
        expect(waitsFor({ ...row, status: 'discarded' }, both(OURS))).toBe(again);
        expect(waitsFor({ ...row, likely_type: 'BDR' }, both(OURS))).toBe(again);
        // No main one: it would go under none.
        expect(waitsFor(row, both(null))).toBe(again);
        // Its own is the main one: that is where it goes.
        expect(waitsFor(row, both(THEIRS))).toBeNull();
      });

      test('heard with it again: it can be accepted', () => {
        const row = { bound_to: THEIRS, scan_bound_to: THEIRS };
        expect(waitsFor(row, both(OURS))).toBeNull();
      });

      test('its controller comes first when that is not in the schema either', () => {
        const row = { bound_to: null, scan_bound_to: THEIRS };
        expect(waitsFor(row, { main_controller: OURS })).toBe(first);
      });

      test('a device that is not for heating does not wait', () => {
        const row = { bound_to: null, scan_bound_to: THEIRS, ventilation: true };
        expect(waitsFor({ ...row, likely_type: 'REM' }, both(OURS))).toBeNull();
      });
    });

    test('also a controller that is a 23:', () => {
      expect(waitsFor({ bound_to: '23:000001' })).toBe('Accept controller 23:000001 first.');
    });

    test('any controller will do when it was not heard with one', () => {
      expect(waitsFor({ bound_to: null })).toBeNull();
      expect(waitsFor({ bound_to: '30:000001' })).toBeNull();
      const none = { accepted: { hgi: true }, controllers: [] };
      expect(waitsFor({ bound_to: null }, none)).toBe('Accept a controller first.');
      expect(waitsFor({ bound_to: THEIRS }, none)).toBe(first);
    });

    test('not a device that is not for heating: that never goes under a controller', () => {
      expect(waitsFor({ bound_to: THEIRS, likely_type: 'REM', ventilation: true })).toBeNull();
      expect(waitsFor({ bound_to: THEIRS, likely_type: 'HUM', device_id: '32:000001' })).toBeNull();
    });

    test('one that is in the schema, but not accepted, has to be accepted too', () => {
      expect(waitsFor({ bound_to: OURS }, { accepted: { hgi: true } })).toBe(
        'Accept a controller first.'
      );
    });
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
