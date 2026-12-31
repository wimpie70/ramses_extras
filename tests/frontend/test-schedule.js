/**
 * Tests for the schedules and setpoints on the heating card and dashboard:
 * the week of ramses_cc and back, a program in words, what is shown, and
 * what is sent to the controller, with what goes wrong on the way.
 */

import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import {
  EXAMPLES,
  WATER_EXAMPLES,
  alike,
  daysText,
  houseNow,
  nextChange,
  partsOf,
  readSchedule,
  readWords,
  valueAt,
  writeSchedule,
} from '../../custom_components/ramses_extras/features/heating_control/www/heating_control/schedule-data.js';
import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-card.js';

const schedules =
  await import('../../custom_components/ramses_extras/features/heating_control/www/heating_control/schedules.js');
const { shared } = schedules;
/** What the systems tree says while the schedules are on. */
const ON = { feature_id: 'heating_control', module: 'schedules.js' };
const MODULE = 'heating_control/schedules.js';

const CTL = '01:145038';
const HOUR = 3600000;
/** What a zone needs for its schedule to be read. */
const TRV = { id: '04:000010', role: 'actuator' };
const [HALL, ATTIC, WATER] = ['climate.hall', 'climate.attic', 'water_heater.stored'];

const clock = (m) =>
  `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
/** A schedule as ramses_cc gives it, with other changes on some days. */
const schedule = (points, others = {}) =>
  [0, 1, 2, 3, 4, 5, 6].map((day) => ({
    day_of_week: day,
    switchpoints: (others[day] ?? points).map(([minute, value]) => ({
      time_of_day: clock(minute),
      ...(typeof value === 'boolean' ? { enabled: value } : { heat_setpoint: value }),
    })),
  }));
const WORK = [
  [390, 21],
  [480, 18],
  [960, 21],
  [1350, 16.5],
];
const REST = [
  [480, 21],
  [1380, 16.5],
];
const HALL_WEEK = schedule(WORK, { 5: REST, 6: REST });
const ATTIC_WEEK = schedule([[420, 19]]);
const WATER_WEEK = schedule([
  [330, true],
  [450, false],
]);

describe('A schedule of ramses_cc', () => {
  test('becomes a week and back without a change', () => {
    for (const list of [HALL_WEEK, WATER_WEEK])
      expect(writeSchedule(readSchedule(list))).toEqual(list);
    // Also as the answer of the service, and in any order.
    const mixed = JSON.parse(JSON.stringify(HALL_WEEK)).reverse();
    mixed[3].switchpoints.reverse();
    expect(writeSchedule(readSchedule({ schedule: mixed }))).toEqual(HALL_WEEK);
  });

  test.each([
    ['nothing', null],
    ['a week with a day missing', HALL_WEEK.slice(1)],
    ['a day without changes', schedule(WORK, { 2: [] })],
    [
      'a time that is none',
      [{ day_of_week: 0, switchpoints: [{ time_of_day: 'x', enabled: true }] }],
    ],
    [
      'a change without a value',
      HALL_WEEK.map((d) => ({ ...d, switchpoints: [{ time_of_day: '06:00' }] })),
    ],
  ])('is not known from %s', (_, list) => {
    expect(readSchedule(list)).toBeNull();
  });
});

describe('A week', () => {
  const week = readSchedule(HALL_WEEK);

  test('goes on over midnight', () => {
    // Monday night still has the value of Sunday evening.
    expect(partsOf(week, 0)[0]).toEqual({ from: 0, to: 390, value: 16.5, index: -1 });
    const late = schedule(WORK, { 6: [[600, 15]] });
    expect(valueAt(readSchedule(late), 0, 0)).toBe(15);
    expect(partsOf(week, 0).at(-1)).toEqual({ from: 1350, to: 1440, value: 16.5, index: 3 });
    expect(valueAt(week, 0, 389)).toBe(16.5);
    expect(valueAt(week, 0, 390)).toBe(21);
    expect(nextChange(week, 0, 390)).toEqual({ day: 0, minute: 480, value: 18 });
    // After the last change of Sunday comes Monday.
    expect(nextChange(week, 6, 1400)).toEqual({ day: 0, minute: 390, value: 21 });
  });

  test('knows the days with the same program', () => {
    expect(alike(week, 2)).toEqual([2, 0, 1, 3, 4]);
    expect(alike(week, 6)).toEqual([6, 5]);
    expect(daysText([2, 0, 1, 3, 4])).toBe('Weekdays');
    expect(daysText([6, 5])).toBe('Weekend');
    expect(daysText([0])).toBe('Monday');
    expect(daysText([3, 0])).toBe('Mon, Thu');
  });

  test('uses the time where the house is', () => {
    const date = new Date('2026-12-30T23:30:00Z');
    expect(houseNow('UTC', date)).toEqual({ day: 2, minute: 23 * 60 + 30 });
    expect(houseNow('Europe/Amsterdam', date)).toEqual({ day: 3, minute: 30 });
  });
});

describe('A program in words', () => {
  test('understands all of its own examples', () => {
    for (const [said] of EXAMPLES) expect(readWords(said, { rest: 15 }).error).toBeUndefined();
    for (const [said] of WATER_EXAMPLES)
      expect(readWords(said, { onOff: true }).error).toBeUndefined();
    expect(readWords(EXAMPLES[5][0], { rest: 15 }).days).toEqual([0, 2]);
  });

  test.each([
    [
      'weekdays 21 from 6:30 to 8, 22 from 17 to 22:30, else 17',
      [0, 1, 2, 3, 4],
      [
        [390, 21],
        [480, 17],
        [1020, 22],
        [1350, 17],
      ],
    ],
    [
      'Saturdays and sun 20.5° from 8 to 23, rest 16',
      [5, 6],
      [
        [480, 20.5],
        [1380, 16],
      ],
    ],
    [
      'fri-mon 20 from 8 until 9',
      [4, 5, 6, 0],
      [
        [480, 20],
        [540, 15],
      ],
    ],
    ['20 all day', [], [[0, 20]]],
    ['weekend 18,5° all day long', [5, 6], [[0, 18.5]]],
    ['Friday the whole day at 19', [4], [[0, 19]]],
    // With other times too, it is for the rest of the day.
    [
      '18 all day, 21 from 6 to 8',
      [],
      [
        [360, 21],
        [480, 18],
      ],
    ],
    // One part right after the other needs no change in between.
    [
      '22 from 6 to 8, 20 from 8 to 9',
      [],
      [
        [360, 22],
        [480, 20],
        [540, 15],
      ],
    ],
    // Up to midnight, the value would else hold until the morning.
    [
      'every day 19 from 20 to 24',
      [0, 1, 2, 3, 4, 5, 6],
      [
        [0, 15],
        [1200, 19],
      ],
    ],
  ])('%s', (said, days, points) => {
    expect(readWords(said, { rest: 15 })).toEqual({ days, points });
  });

  test('for the hot water', () => {
    expect(readWords('weekend on from 7 to 8:30', { onOff: true })).toEqual({
      days: [5, 6],
      points: [
        [420, true],
        [510, false],
      ],
    });
    expect(readWords('on all day', { onOff: true })).toEqual({ days: [], points: [[0, true]] });
    expect(readWords('sunday off all day', { onOff: true })).toEqual({
      days: [6],
      points: [[0, false]],
    });
  });

  test.each([
    ['warmer please', /could not read/],
    ['21 from 8 to 7', /after they start/],
    ['21 from 6:05 to 7', /steps of 10 minutes/],
    ['21 from 6 to 8, 20 from 7 to 9', /overlap/],
    ['40 from 6 to 7', /from 5 to 35/],
    ['21 from 6 to 7, else 3', /from 5 to 35/],
    ['40 all day', /from 5 to 35/],
    ['20.3 all day', /steps of 0.5/],
    ['all day', /could not read/],
    ['20 from 6 to 7, 20 from 8 to 9, 20 from 10 to 11, 20 from 12 to 13', /makes 8 changes/],
  ])('says what is wrong with: %s', (said, error) => {
    expect(readWords(said, { rest: 15 }).error).toMatch(error);
  });
});

// ---- The card --------------------------------------------------------------

const tree = {
  systems: [
    {
      id: CTL,
      type: 'CTL',
      main: true,
      schema_name: 'House',
      entities: [],
      devices: [],
      zones: [
        { id: `${CTL}_00`, index: '00', name: null, entities: [HALL], devices: [TRV] },
        { id: `${CTL}_01`, index: '01', name: 'Attic', entities: [ATTIC], devices: [TRV] },
      ],
      dhw: { entities: [WATER], devices: [] },
    },
  ],
  gateways: [],
  other_devices: [],
};
// A second controller, with a zone that has the week of the hall.
const SHED = 'climate.shed';
const ANNEX = {
  ...tree.systems[0],
  id: '01:223344',
  main: false,
  schema_name: 'Annex',
  zones: [{ id: '01:223344_00', index: '00', name: 'Shed', entities: [SHED], devices: [TRV] }],
  dhw: null,
};
const zoneState = (entity_id, name, attributes) => ({
  entity_id,
  state: 'heat',
  attributes: {
    friendly_name: name,
    current_temperature: 20,
    temperature: 21,
    min_temp: 5,
    max_temp: 35,
    mode: { mode: 'follow_schedule' },
    ...attributes,
  },
});

/**
 * A Home Assistant with ramses_cc: `controller` has the schedules, that an
 * entity shows after they were read or set. `fail` maps a service to an error.
 * The schedules were read just now, unless they are `due`.
 */
const makeHouse = async ({
  known = true,
  config = {},
  attic = {},
  annex = false,
  due = false,
  systems = null,
  on = true,
} = {}) => {
  if (!due) for (const id of [HALL, ATTIC, WATER, SHED]) shared.readAt[id] = Date.now();
  const controller = { [HALL]: HALL_WEEK, [ATTIC]: ATTIC_WEEK, [WATER]: WATER_WEEK };
  if (annex) controller[SHED] = HALL_WEEK;
  const shown = (id) => (known ? controller[id] : null);
  const house = { controller, fail: {}, calls: [], on };
  const show = (id, attributes) => {
    const state = house.hass.states[id];
    house.hass = {
      ...house.hass,
      states: {
        ...house.hass.states,
        [id]: { ...state, attributes: { ...state.attributes, ...attributes } },
      },
    };
    house.card.hass = house.hass;
  };
  house.hass = {
    states: {
      [HALL]: zoneState(HALL, 'Hall', { schedule: shown(HALL) }),
      [ATTIC]: zoneState(ATTIC, 'Attic', { schedule: shown(ATTIC), ...attic }),
      [WATER]: {
        ...zoneState(WATER, 'Hot water', { schedule: shown(WATER) }),
        state: 'auto',
      },
      ...(annex && { [SHED]: zoneState(SHED, 'Shed', { schedule: shown(SHED) }) }),
    },
    config: { time_zone: 'UTC' },
    devices: {},
    entities: {},
    user: { is_admin: false },
    callWS: async () => ({
      ...tree,
      systems: systems ?? (annex ? [...tree.systems, ANNEX] : tree.systems),
      schedules: house.on ? ON : null,
    }),
    callService: async (domain, service, data, _target, _notify, response) => {
      const id = data.entity_id;
      house.calls.push([`${domain}.${service}`, data]);
      if (house.fail[service]) throw new Error(house.fail[service]);
      if (/^get_/.test(service)) {
        show(id, { schedule: controller[id] });
        return response ? { response: { [id]: { schedule: controller[id] } } } : {};
      }
      if (service.endsWith('_schedule')) {
        controller[id] = data.schedule;
        show(id, { schedule: data.schedule });
      }
      return {};
    },
  };
  house.set = (id, state) => {
    house.hass.states[id] = { ...house.hass.states[id], ...state };
    show(id, {});
  };
  const card = new (customElements.get('ramses-rf-ui-home-card'))();
  house.card = card;
  // The suite setup mocks the shadow root: use a real element.
  const root = document.createElement('div');
  document.body.append(root);
  card.shadowRoot = root;
  card.setConfig(config);
  card.connectedCallback();
  card.hass = house.hass;
  await jest.advanceTimersByTimeAsync(10);
  house.root = root;
  const click = async (where, selector) => {
    const el = where.querySelector(selector);
    if (!el) throw new Error(`Not there: ${selector}`);
    el.click();
    await jest.advanceTimersByTimeAsync(10);
  };
  house.click = (selector) => click(root, selector);
  house.window = () => card._schedules._host?.shadowRoot;
  house.press = (selector) => click(house.window(), selector);
  house.sent = () => house.calls.filter(([name]) => /\.set_/.test(name));
  house.week = (id) => readSchedule(controller[id]);
  return house;
};

let day = 0;
let house;
const open = async (options) => (house = await makeHouse(options));
const editHall = async (options) => {
  await open(options);
  await house.click(`[data-sch="open"][data-arg="${HALL}"]`);
};
/** Whether the window has something that can be sent. */
const toSend = () => house.window().querySelector('[data-sch="send"]')?.disabled === false;
const text = (where, selector) =>
  where.querySelector(selector)?.textContent.replace(/\s+/g, ' ').trim();

beforeEach(() => {
  jest.useFakeTimers();
  window.ramsesExtras = { ...window.ramsesExtras, featureModules: { [MODULE]: schedules } };
  // The cards share the tree they loaded last: each test is a week later,
  // always on a Wednesday at 16:40.
  jest.setSystemTime(Date.UTC(2026, 0, 7 + 7 * day++, 16, 40));
  window.HTMLDialogElement.prototype.showModal ??= function showModal() {
    this.open = true;
  };
});

afterEach(() => {
  house?.card.disconnectedCallback();
  house = null;
  document.body.replaceChildren();
  Object.assign(shared, {
    drafts: {},
    basis: {},
    past: [],
    got: {},
    folded: new Set(),
    busy: '',
    message: null,
    readAt: {},
    reading: null,
    failed: {},
  });
  localStorage.removeItem('ramses_extras.schedules_failed');
  jest.useRealTimers();
});

describe('The card', () => {
  test('shows the day of all zones, and what comes next in each', async () => {
    await open();
    const rows = [...house.root.querySelectorAll('.house-name')].map((e) => e.textContent);
    expect(rows).toEqual(['Hall', 'Attic', 'Hot water']);
    expect(text(house.root, '.house-clock')).toBe('Now');
    expect([...house.root.querySelectorAll('.sch-next')].map((e) => e.textContent)).toEqual([
      'Next 22:30 → 16.5°',
      'Next Thu 07:00 → 19.0°',
      'Next Thu 05:30 → On',
    ]);

    await house.click('[data-sch="day"][data-arg="6"]');
    expect(text(house.root, '.house-clock')).toBe('Sun 16:40');
    expect(text(house.root, '.sch-next')).toBe('Sun 16:40: 21.0°');
    expect(text(house.root, '.house-head [data-sch="now"]')).toBe('Back to now');
    await house.click('[data-sch="now"]');
    expect(text(house.root, '.house-clock')).toBe('Now');
    expect(text(house.root, '.house-head [data-sch="now"].on')).toBe('Now');
  });

  test('has the time on the line, also when that is dragged', async () => {
    await open();
    const clockIs = () => {
      const line = house.root.querySelector('.house-head-line');
      return [text(line, '.house-clock'), line.style.getPropertyValue('--at')];
    };
    expect(clockIs()[0]).toBe('Now');
    const rows = house.root.querySelector('[data-scrub]');
    rows.querySelector('.house-head-line').getBoundingClientRect = () => ({ left: 0, width: 1440 });
    const at = (type, clientX) =>
      Object.assign(new window.Event(type, { bubbles: true, cancelable: true }), {
        clientX,
        clientY: 0,
        button: 0,
        pointerId: 1,
      });
    rows.dispatchEvent(at('pointerdown', 360));
    rows.dispatchEvent(at('pointermove', 720));
    expect(clockIs()).toEqual(['Wed 12:00', '50%']);
    rows.dispatchEvent(at('pointerup', 720));
    expect(clockIs()).toEqual(['Wed 12:00', '50%']);
  });

  test('says when a zone does not follow its schedule', async () => {
    await open({ attic: { mode: { mode: 'permanent_override' } } });
    expect(house.root.querySelectorAll('.sch-next')[1].textContent).toMatch(/^In the schedule:/);
  });

  test('asks the controller when the user wants it', async () => {
    await open({ known: false });
    expect(house.root.textContent).toContain('Not read from the controller yet.');
    await jest.advanceTimersByTimeAsync(180000);
    expect(house.calls).toEqual([]);

    await house.click('[data-sch="read"]');
    expect(house.calls).toEqual([
      ['ramses_cc.get_zone_schedule', { entity_id: HALL, force_io: false }],
      ['ramses_cc.get_zone_schedule', { entity_id: ATTIC, force_io: false }],
      ['ramses_cc.get_dhw_schedule', { entity_id: WATER, force_io: false }],
    ]);
    expect(house.root.querySelectorAll('.house-row .band > span')).not.toHaveLength(0);

    // The next time only what changed is read, ramses_cc finds that out.
    house.controller[HALL] = ATTIC_WEEK;
    await house.click('[data-sch="read"]');
    expect(house.calls.at(-1)[1].force_io).toBe(false);
    expect(text(house.root, '.sch-next')).toContain('19');
  });

  test('has no less for a zone or hot water whose mode is not known yet', async () => {
    await open();
    house.set(ATTIC, { state: 'unknown' });
    house.set(WATER, { state: 'unknown' });
    await jest.advanceTimersByTimeAsync(1100);
    for (const id of [ATTIC, WATER])
      for (const what of ['open', 'set'])
        expect(house.root.querySelector(`[data-sch="${what}"][data-arg="${id}"]`)).not.toBeNull();
    // One that is gone can not be controlled.
    house.set(ATTIC, { state: 'unavailable' });
    await jest.advanceTimersByTimeAsync(1100);
    expect(house.root.querySelector(`[data-arg="${ATTIC}"]`)).toBeNull();
  });

  test('has the schedule of a zone right under its name', async () => {
    await open();
    await house.click(`[data-sch="set"][data-arg="${HALL}"]`);
    for (const zone of house.root.querySelectorAll('.zone')) {
      expect(zone.querySelector('.zone-head').nextElementSibling.className).toBe('sch-zone');
      expect(zone.querySelector('.sch-zone').nextElementSibling.className).toBe('zone-temps');
    }
    // The box to set the temperature stays at the temperature.
    const box = house.root.querySelector('.sch-setting');
    expect(house.root.querySelector('.zone').contains(box)).toBe(true);
    expect(box.compareDocumentPosition(house.root.querySelector('.zone-temps'))).toBe(2);
  });

  test('folds the schedules at the top, not those of the zones', async () => {
    await open();
    const title = () => house.root.querySelector('[data-sch="show"]');
    const next = 'Next 22:30 → 16.5°';
    expect(text(house.root, '[data-sch="show"]')).toBe('Schedules');
    expect(title().getAttribute('aria-expanded')).toBe('true');
    await house.click('[data-sch="day"][data-arg="6"]');

    await house.click('[data-sch="show"]');
    expect(title().getAttribute('aria-expanded')).toBe('false');
    expect(house.root.querySelector('.house-rows, [data-sch="day"], [data-sch="now"]')).toBeNull();
    expect(text(house.root, '[data-sch="read"]')).toBe('Read again');
    // The zones stay, and are at the time it is now.
    expect(house.root.querySelectorAll('.sch-zone')).toHaveLength(3);
    expect(text(house.root, '.sch-next')).toBe(next);
    expect(JSON.parse(localStorage.getItem('ramses_extras.schedules_folded'))).toEqual([CTL]);

    await house.click('[data-sch="show"]');
    expect(house.root.querySelectorAll('.house-name')).toHaveLength(3);
    expect(text(house.root, '.sch-next')).toBe(next);
    expect(JSON.parse(localStorage.getItem('ramses_extras.schedules_folded'))).toEqual([]);
  });

  describe('with two controllers', () => {
    const NOW = 'Next 22:30 → 16.5°';
    const part = (n) => house.root.querySelectorAll('.house')[n];
    const press = async (n, selector) => {
      part(n).querySelector(selector).click();
      await jest.advanceTimersByTimeAsync(10);
    };
    /** What the hall, and the shed of the other controller, say. */
    const zones = () =>
      [HALL, SHED].map((id) => text(house.root, `.sch-zone[data-arg="${id}"] .sch-next`));
    const clocks = () => [0, 1].map((n) => text(part(n), '.house-clock'));

    test('moves the line of only one', async () => {
      await open({ annex: true });
      const rows = part(1).querySelector('[data-scrub]');
      rows.querySelector('.house-head-line').getBoundingClientRect = () => ({
        left: 0,
        width: 1440,
      });
      const at = (type) =>
        Object.assign(new window.Event(type, { bubbles: true, cancelable: true }), {
          clientX: 720,
          clientY: 0,
          button: 0,
          pointerId: 1,
        });
      rows.dispatchEvent(at('pointerdown'));
      rows.dispatchEvent(at('pointermove'));
      expect(clocks()).toEqual(['Now', 'Wed 12:00']);
      expect(zones()).toEqual([NOW, 'Wed 12:00: 18.0°']);
      const nowLeft = house.root.querySelector('.sch-now').style.left;
      expect(nowLeft).not.toBe('50%');
      rows.dispatchEvent(at('pointerup'));
      expect(clocks()).toEqual(['Now', 'Wed 12:00']);
      expect(zones()).toEqual([NOW, 'Wed 12:00: 18.0°']);
      expect(house.root.querySelector('.sch-now').style.left).toBe(nowLeft);
    });

    test('picks a day, goes back to now, and folds only one', async () => {
      await open({ annex: true });
      await press(0, '[data-sch="day"][data-arg="6"]');
      await press(1, '[data-sch="day"][data-arg="5"]');
      expect(clocks()).toEqual(['Sun 16:40', 'Sat 16:40']);
      expect(zones()).toEqual(['Sun 16:40: 21.0°', 'Sat 16:40: 21.0°']);
      await press(1, '[data-sch="now"]');
      expect(clocks()).toEqual(['Sun 16:40', 'Now']);

      await press(1, '[data-sch="show"]');
      expect(part(1).querySelector('.house-rows')).toBeNull();
      expect(text(part(0), '.house-clock')).toBe('Sun 16:40');
      await press(0, '[data-sch="show"]');
      expect(zones()).toEqual([NOW, NOW]);
      await press(1, '[data-sch="show"]');
      expect(part(0).querySelector('.house-rows')).toBeNull();
      expect(text(part(1), '.house-clock')).toBe('Now');
    });
  });

  test('has no schedule in a zone that was never read', async () => {
    await open({ known: false });
    expect(house.root.querySelector('.sch-zone')).toBeNull();
    await house.click('[data-sch="show"]');
    expect(text(house.root, '[data-sch="read"]')).toBe('Read the schedules');
    house.fail.get_dhw_schedule = 'timed out';
    await house.click('[data-sch="read"]');
    expect([...house.root.querySelectorAll('.sch-zone')].map((e) => e.dataset.arg)).toEqual([
      HALL,
      ATTIC,
    ]);
  });

  test('says which schedules could not be read', async () => {
    await open({ known: false });
    house.fail.get_dhw_schedule = 'timed out';
    await house.click('[data-sch="read"]');
    expect(text(house.root, '.sch-bad')).toBe('Could not read: Hot water (timed out)');
    expect(text(house.root, '.house-row em')).toBe('not read');

    await jest.advanceTimersByTimeAsync(9900);
    expect(house.root.querySelector('.sch-bad')).not.toBeNull();
    await jest.advanceTimersByTimeAsync(100);
    expect(house.root.querySelector('.sch-bar')).toBeNull();
  });

  test('leaves what was said after that', async () => {
    await open({ known: false });
    house.fail = { get_dhw_schedule: 'timed out', set_zone_mode: 'no answer' };
    await house.click('[data-sch="read"]');
    await house.click('[data-sch="set"]');
    await house.click('[data-sch="hold"]');
    await jest.advanceTimersByTimeAsync(20000);
    expect(text(house.root, '.sch-bad')).toBe('Hall: could not be set. no answer');
  });

  test('can leave them out', async () => {
    await open({ config: { show_schedules: false } });
    expect(house.root.querySelector('[data-sch], .house')).toBeNull();
    expect(text(house.root, '.target')).toBe('→ 21.0°');
  });

  test.each([
    ['until the next change', 0, { mode: 'advanced_override' }],
    ['for hours', 2, { mode: 'temporary_override', duration: { hours: 3 } }],
    ['for good', 3, { mode: 'permanent_override' }],
  ])('sets a zone %s', async (_, hold, mode) => {
    await open();
    await house.click(`[data-sch="set"][data-arg="${HALL}"]`);
    await house.click('[data-sch="step"][data-arg="0.5"]');
    expect(house.calls).toEqual([]);
    await house.click(`[data-sch="hold"][data-arg="${hold}"]`);
    expect(house.calls).toEqual([
      ['ramses_cc.set_zone_mode', { entity_id: HALL, setpoint: 21.5, ...mode }],
    ]);
    expect(house.root.querySelector('.sch-setting')).toBeNull();
  });

  test('switches the hot water, and goes back to a schedule', async () => {
    await open({ attic: { mode: { mode: 'temporary_override' } } });
    await house.click(`[data-sch="set"][data-arg="${WATER}"]`);
    await house.click('[data-sch="switch"][data-arg="true"]');
    await house.click('[data-sch="hold"][data-arg="1"]');
    await house.click(`[data-sch="set"][data-arg="${ATTIC}"]`);
    await house.click('[data-sch="follow"]');
    expect(house.calls).toEqual([
      [
        'ramses_cc.set_dhw_mode',
        { entity_id: WATER, active: true, mode: 'temporary_override', duration: { hours: 1 } },
      ],
      ['ramses_cc.set_zone_mode', { entity_id: ATTIC, mode: 'follow_schedule' }],
    ]);
  });

  test('keeps the setpoint that could not be set', async () => {
    await open();
    house.fail.set_zone_mode = 'no answer';
    await house.click('[data-sch="set"]');
    await house.click('[data-sch="hold"]');
    expect(text(house.root, '.sch-bad')).toBe('Hall: could not be set. no answer');
    expect(house.root.querySelector('.sch-setting')).not.toBeNull();
  });
});

describe('The window of a zone', () => {
  const days = () =>
    [...house.window().querySelectorAll('.ed-tick')].map((e) => e.getAttribute('aria-checked'));
  const title = () => text(house.window(), '.ed-title b');

  test('edits the days with the same program together', async () => {
    await editHall();
    expect(title()).toBe('Weekdays');
    await house.press('[data-sch="warm"][data-arg="0.5"]');
    await house.press('[data-sch="send"]');

    const changed = WORK.map(([m, v], i) => [m, i ? v : 21.5]);
    expect(house.sent()).toEqual([
      [
        'ramses_cc.set_zone_schedule',
        { entity_id: HALL, schedule: schedule(changed, { 5: REST, 6: REST }) },
      ],
    ]);
    expect(text(house.window(), '.sch-bar')).toMatch(/^Stored in the controller\./);
  });

  test('edits one day, and copies it to others without tying them', async () => {
    await editHall();
    await house.press('[data-sch="look"][data-arg="0"]');
    expect(title()).toBe('Monday');
    await house.press('[data-sch="time"][data-arg="10"]');
    await house.press('[data-sch="copy"][data-arg="day"]');
    await house.press('[data-sch="to-day"][data-arg="5"]');
    expect(days()).toEqual(['true', ...Array(6).fill('false')]);
    // Only Monday changes again.
    await house.press('[data-sch="time"][data-arg="10"]');
    await house.press('[data-sch="send"]');

    const at = (minute) => [[minute, 21], ...WORK.slice(1)];
    expect(house.week(HALL)).toEqual([at(410), WORK, WORK, WORK, WORK, at(400), REST]);
  });

  test('gives a ticked day the program, and edits it along', async () => {
    await editHall();
    await house.press('[data-sch="look"][data-arg="5"]');
    await house.press('[data-sch="tick"][data-arg="0"]');
    await house.press('[data-sch="warm"][data-arg="-0.5"]');
    await house.press('[data-sch="send"]');
    const cooler = [[480, 20.5], REST[1]];
    expect(house.week(HALL)).toEqual([cooler, WORK, WORK, WORK, WORK, cooler, REST]);
  });

  test('copies the week to another room, as far as that takes it', async () => {
    await editHall({ attic: { max_temp: 20 } });
    await house.press('[data-sch="copy"][data-arg="zone"]');
    await house.press(`[data-sch="to-zone"][data-arg="${ATTIC}"]`);
    expect(text(house.window(), '[data-part="note"] .sch-bad')).toBe('Attic only takes 5 to 20°.');
    expect(toSend()).toBe(false);
    // Not to the hot water, that is only on or off.
    expect(house.window().querySelector(`[data-sch="to-zone"][data-arg="${WATER}"]`)).toBeNull();
    house.card.disconnectedCallback();

    await editHall();
    await house.press('[data-sch="copy"][data-arg="zone"]');
    await house.press(`[data-sch="to-zone"][data-arg="${ATTIC}"]`);
    await house.press('[data-sch="send"]');
    expect(house.week(ATTIC)).toEqual(house.week(HALL));
    expect(house.sent()).toHaveLength(1);
  });

  test('has examples behind a question mark, to put in the box', async () => {
    await editHall();
    const box = () => house.window().querySelector('input');
    const shown = () =>
      [...house.window().querySelectorAll('[data-sch="example"]')].map((e) => e.textContent);
    expect(shown()).toEqual([]);
    await house.press('[data-sch="help"]');
    expect(shown()).toEqual(EXAMPLES.map(([said]) => said));

    await house.press('[data-sch="example"][data-arg="0"]');
    expect(box().value).toBe('20 all day');
    expect(shared.drafts).toEqual({});
    house
      .window()
      .querySelector('form')
      .dispatchEvent(new window.Event('submit', { cancelable: true }));
    expect(shared.drafts[HALL][0]).toEqual([[0, 20]]);

    await house.press('[data-sch="help"]');
    expect(shown()).toEqual([]);
    await house.press('[data-sch="close"]');
    await house.click(`[data-sch="open"][data-arg="${WATER}"]`);
    await house.press('[data-sch="help"]');
    expect(shown()).toEqual(WATER_EXAMPLES.map(([said]) => said));
  });

  test('takes a program in words', async () => {
    await editHall();
    const root = house.window();
    root.querySelector('input').value = 'weekend 22 from 9 to 23';
    root.querySelector('form').dispatchEvent(new window.Event('submit', { cancelable: true }));
    expect(title()).toBe('Weekend');
    await house.press('[data-sch="send"]');
    const said = [
      [540, 22],
      [1380, 16.5],
    ];
    expect(house.week(HALL)).toEqual([WORK, WORK, WORK, WORK, WORK, said, said]);
  });

  test('adds changes up to what the controller takes, and removes them', async () => {
    await editHall();
    for (let i = 0; i < 3; i++) await house.press('[data-sch="add"]');
    expect(text(house.window(), '.ed-title small')).toMatch(/^6 of 6 changes/);
    expect(text(house.window(), '.sch-bad')).toMatch(/at most 6 changes/);
    for (let i = 0; i < 6; i++) await house.press('[data-sch="remove"]');
    expect(text(house.window(), '.ed-title small')).toMatch(/^1 of 6 changes/);
    expect(text(house.window(), '.sch-bad')).toBe('A day needs at least one change.');
  });

  test('keeps the changes in order', async () => {
    await editHall();
    // 06:30 can go up to ten minutes before 08:00.
    for (let i = 0; i < 12; i++) await house.press('[data-sch="time"][data-arg="10"]');
    expect(text(house.window(), '.ed-step b')).toBe('07:50');
  });

  test('undoes and discards what was not sent', async () => {
    await editHall();
    await house.press('[data-sch="warm"][data-arg="0.5"]');
    await house.press('[data-sch="warm"][data-arg="0.5"]');
    await house.press('[data-sch="undo"]');
    expect(house.window().querySelectorAll('.ed-step b')[1].textContent).toBe('21.5°');
    await house.press('[data-sch="undo"]');
    // As in the controller again: nothing to send.
    expect(toSend()).toBe(false);
    await house.press('[data-sch="warm"][data-arg="0.5"]');
    await house.press('[data-sch="discard"]');
    expect(toSend()).toBe(false);
    expect(house.sent()).toEqual([]);
  });

  test('keeps its buttons when there is nothing to send', async () => {
    const buttons = () =>
      [...house.window().querySelectorAll('.sch-actions button')].map((b) => [
        b.dataset.sch,
        !b.disabled,
      ]);
    const none = [
      ['undo', false],
      ['discard', false],
      ['send', false],
    ];
    await editHall();
    expect(buttons()).toEqual(none);
    expect(text(house.window(), '.sch-bar')).toMatch(/^Nothing to send\./);
    for (const back of ['undo', 'discard']) {
      await house.press('[data-sch="warm"][data-arg="0.5"]');
      expect(buttons()).toEqual(none.map(([name]) => [name, true]));
      await house.press(`[data-sch="${back}"]`);
      expect(buttons()).toEqual(none);
    }
    // The card has no such bar without a reason.
    expect(house.root.querySelector('.sch-bar')).toBeNull();
  });

  describe('discard leaves nothing of', () => {
    const TO_ATTIC = `[data-sch="to-zone"][data-arg="${ATTIC}"]`;
    test.each([
      ['a warmer part', [], ['[data-sch="warm"][data-arg="0.5"]']],
      ['a change that was added', [], ['[data-sch="add"]']],
      ['a change that was removed', [], ['[data-sch="remove"]']],
      ['a day edited along', [], ['[data-sch="tick"][data-arg="5"]']],
      [
        'a copied day',
        ['[data-sch="copy"][data-arg="day"]'],
        ['[data-sch="to-day"][data-arg="5"]'],
      ],
      ['a copied week', ['[data-sch="copy"][data-arg="zone"]'], [TO_ATTIC]],
      ['words', [], ['form [type="submit"]']],
    ])('%s', async (_, before, change) => {
      await editHall();
      for (const selector of before) await house.press(selector);
      const input = house.window().querySelector('input');
      const drawn = () => [house.window().querySelector('.ed').innerHTML, input.value];
      const [was, card] = [drawn(), house.root.innerHTML];
      input.value = '20 all day';
      for (const selector of change) await house.press(selector);
      expect(toSend()).toBe(true);
      await house.press('[data-sch="discard"]');
      expect(drawn()).toEqual(was);
      expect(house.root.innerHTML).toBe(card);
      expect(house.sent()).toEqual([]);
    });
  });

  test('takes a copy to a room back when it is unticked', async () => {
    const tick = `[data-sch="to-zone"][data-arg="${ATTIC}"]`;
    const ticked = () => house.window().querySelector(tick).getAttribute('aria-checked');
    await editHall();
    await house.press('[data-sch="copy"][data-arg="zone"]');
    expect(ticked()).toBe('false');
    await house.press(tick);
    expect(ticked()).toBe('true');
    expect(text(house.window(), '.sch-bar')).toMatch(/^Not sent yet: Attic/);
    await house.press(tick);
    expect(ticked()).toBe('false');
    expect(toSend()).toBe(false);
    // Undo takes the tick along.
    await house.press(tick);
    await house.press('[data-sch="undo"]');
    expect(ticked()).toBe('false');
    // Another program than the room got: that is no copy of this one.
    await house.press(tick);
    await house.press('[data-sch="warm"][data-arg="0.5"]');
    expect(ticked()).toBe('false');
    await house.press(tick);
    await house.press(tick);
    // What the controller has, not the first copy.
    expect(text(house.window(), '.sch-bar')).toMatch(/^Not sent yet: Hall ?Undo/);
  });

  test('gives a room its own changes back when it is unticked', async () => {
    await open();
    await house.click(`[data-sch="open"][data-arg="${ATTIC}"]`);
    await house.press('[data-sch="warm"][data-arg="0.5"]');
    const mine = JSON.stringify(shared.drafts[ATTIC]);
    await house.press('[data-sch="zone"][data-arg="-1"]');
    await house.press('[data-sch="copy"][data-arg="zone"]');
    await house.press(`[data-sch="to-zone"][data-arg="${ATTIC}"]`);
    expect(JSON.stringify(shared.drafts[ATTIC])).not.toBe(mine);
    await house.press(`[data-sch="to-zone"][data-arg="${ATTIC}"]`);
    expect(JSON.stringify(shared.drafts[ATTIC])).toBe(mine);
  });

  test('gives a day its latest changes back when it is unticked', async () => {
    const saturday = () => shared.drafts[HALL][5][0][1];
    await editHall();
    await house.press('[data-sch="copy"][data-arg="day"]');
    await house.press('[data-sch="to-day"][data-arg="5"]');
    // Edited after it got the copy: that is what it has before the next one.
    await house.press('[data-sch="look"][data-arg="5"]');
    await house.press('[data-sch="warm"][data-arg="0.5"]');
    expect(saturday()).toBe(21.5);
    await house.press('[data-sch="look"][data-arg="0"]');
    await house.press('[data-sch="to-day"][data-arg="5"]');
    expect(saturday()).toBe(21);
    await house.press('[data-sch="to-day"][data-arg="5"]');
    expect(saturday()).toBe(21.5);
  });

  test('takes a copy to a day back when it is unticked', async () => {
    const day = (d) => house.window().querySelector(`[data-sch="to-day"][data-arg="${d}"]`);
    await editHall();
    await house.press('[data-sch="look"][data-arg="0"]');
    await house.press('[data-sch="copy"][data-arg="day"]');
    // Tuesday has this program in the controller too: nothing to copy.
    expect([day(1).getAttribute('aria-checked'), day(1).disabled]).toEqual(['true', true]);
    expect([day(5).getAttribute('aria-checked'), day(5).disabled]).toEqual(['false', false]);
    await house.press('[data-sch="to-day"][data-arg="5"]');
    expect(day(5).getAttribute('aria-checked')).toBe('true');
    expect(shared.drafts[HALL][5]).toEqual(shared.drafts[HALL][0]);
    await house.press('[data-sch="to-day"][data-arg="5"]');
    expect(day(5).getAttribute('aria-checked')).toBe('false');
    expect(toSend()).toBe(false);
  });

  describe('when somebody else changed the schedule', () => {
    const OTHER = schedule([[600, 19]]);
    /** Edit the hall, while it is changed on the controller. */
    const clash = async () => {
      await editHall();
      await house.press('[data-sch="warm"][data-arg="0.5"]');
      house.controller[HALL] = OTHER;
      await house.press('[data-sch="send"]');
    };

    test('asks which one to keep, and sends nothing', async () => {
      await clash();
      expect(house.sent()).toEqual([]);
      expect(house.controller[HALL]).toBe(OTHER);
      expect(text(house.window(), '.sch-ask')).toMatch(/^Hall: somebody else changed/);
      // There is nothing else to send, and no way around the question.
      expect(house.window().querySelector('[data-sch="send"]')).toBeNull();
      expect(text(house.root, '.sch-ask')).toMatch(/^Hall: somebody else changed/);
    });

    test('sends mine', async () => {
      await clash();
      await house.press('[data-sch="mine"]');
      expect(house.sent()).toHaveLength(1);
      expect(house.week(HALL)[0][0]).toEqual([390, 21.5]);
      expect(text(house.window(), '.sch-bar')).toMatch(/^Stored in the controller\./);
    });

    test('keeps the other one', async () => {
      await clash();
      await house.press('[data-sch="theirs"]');
      expect(house.sent()).toEqual([]);
      expect(toSend()).toBe(false);
      expect(house.window().querySelectorAll('.grip')).toHaveLength(1);
    });

    test('asks again when it was changed once more', async () => {
      await clash();
      house.controller[HALL] = ATTIC_WEEK;
      await house.press('[data-sch="mine"]');
      expect(house.sent()).toEqual([]);
      expect(text(house.window(), '.sch-ask')).toMatch(/^Hall/);
    });

    test('sends the other rooms, and keeps the question', async () => {
      await clash();
      await house.press('[data-sch="zone"][data-arg="1"]');
      await house.press('[data-sch="warm"][data-arg="0.5"]');
      expect(text(house.window(), '.sch-bar')).toContain('Not sent yet: Attic');
      house.calls.length = 0;
      await house.press('[data-sch="send"]');
      // The controller is not asked for the hall again.
      expect(new Set(house.calls.map(([, { entity_id }]) => entity_id))).toEqual(new Set([ATTIC]));
      expect(house.sent().map(([, { entity_id }]) => entity_id)).toEqual([ATTIC]);
      expect(text(house.window(), '.sch-ask')).toMatch(/^Hall/);
    });

    test('sees it when the window is opened', async () => {
      await open();
      house.controller[HALL] = OTHER;
      await house.click(`[data-sch="open"][data-arg="${HALL}"]`);
      expect(house.calls).toEqual([
        ['ramses_cc.get_zone_schedule', { entity_id: HALL, force_io: false }],
      ]);
      expect(text(house.window(), '[data-part="note"]')).toMatch(/^Somebody else changed/);
      expect(house.window().querySelectorAll('.grip')).toHaveLength(1);
      expect(title()).toBe('Every day');
      expect(house.window().querySelector('.sch-ask')).toBeNull();
    });

    test('asks when it was edited before the controller answered', async () => {
      await open();
      house.controller[HALL] = OTHER;
      let answer;
      const { callService } = house.hass;
      house.hass.callService = async (...call) => {
        await new Promise((resolve) => (answer = resolve));
        return callService(...call);
      };
      await house.click(`[data-sch="open"][data-arg="${HALL}"]`);
      expect(text(house.window(), '.ed-head')).toContain('checking the controller');
      await house.press('[data-sch="warm"][data-arg="0.5"]');
      expect(house.window().querySelector('.sch-ask')).toBeNull();
      answer();
      await jest.advanceTimersByTimeAsync(10);
      expect(text(house.window(), '.sch-ask')).toMatch(/^Hall/);
      expect(text(house.window(), '.ed-head')).not.toContain('checking');
    });

    test('can still be edited when that could not be checked', async () => {
      await open();
      house.fail.get_zone_schedule = 'timed out';
      await house.click(`[data-sch="open"][data-arg="${HALL}"]`);
      expect(text(house.window(), '.ed-head')).not.toContain('checking');
      expect(house.window().querySelectorAll('.grip')).toHaveLength(4);
      // But not sent: it is not known what would be replaced.
      await house.press('[data-sch="warm"][data-arg="0.5"]');
      await house.press('[data-sch="send"]');
      expect(house.sent()).toEqual([]);
      expect(text(house.window(), '.sch-bad')).toBe('Hall: not sent. timed out');
    });
  });

  test('keeps what could not be sent', async () => {
    await editHall();
    await house.press('[data-sch="warm"][data-arg="0.5"]');
    house.fail.set_zone_schedule = 'rejected';
    await house.press('[data-sch="send"]');
    expect(text(house.window(), '.sch-bad')).toBe('Hall: not sent. rejected');
    expect(text(house.window(), '.sch-bar')).toContain('Not sent yet: Hall');
    house.fail = {};
    await house.press('[data-sch="send"]');
    expect(house.week(HALL)[0][0]).toEqual([390, 21.5]);
  });

  test.each([
    ['the same one', HALL_WEEK, 4],
    ['another one', schedule([[600, 18]]), 1],
  ])('stays when ramses_cc drops it while it reads %s', async (_, there, grips) => {
    await open();
    house.controller[HALL] = there;
    let answer;
    house.hass.callService = async () => {
      await new Promise((resolve) => (answer = resolve));
      return { response: { [HALL]: { schedule: there } } };
    };
    const shows = (selector) => house.window().querySelectorAll(selector).length;
    const show = async (value) => {
      const { attributes } = house.hass.states[HALL];
      house.set(HALL, { attributes: { ...attributes, schedule: value } });
      await jest.advanceTimersByTimeAsync(1100);
    };
    const zones = () => house.root.querySelectorAll('.house-row em').length;
    await house.click(`[data-sch="open"][data-arg="${HALL}"]`);
    await show(null);
    expect(text(house.window(), '.chart')).not.toContain('No schedule read');
    expect(shows('.grip')).toBe(4);
    expect(zones()).toBe(0);
    // The answer can be there before the entity has it.
    answer();
    await jest.advanceTimersByTimeAsync(10);
    expect(shows('.grip')).toBe(grips);
    await show(there);
    expect(shows('.grip')).toBe(grips);
  });

  test('opens and closes without drawing the card behind it anew', async () => {
    await open();
    const zone = house.root.querySelector(`[data-sch="open"][data-arg="${HALL}"]`);
    zone.click();
    await jest.advanceTimersByTimeAsync(2000);
    await house.press('[data-sch="look"][data-arg="5"]');
    await house.press('[data-sch="close"]');
    expect(house.window()).toBeUndefined();
    expect(zone.isConnected).toBe(true);
    // But it shows what was changed in the window.
    await house.click(`[data-sch="open"][data-arg="${HALL}"]`);
    await house.press('[data-sch="warm"][data-arg="0.5"]');
    await house.press('[data-sch="close"]');
    expect(text(house.root, '.sch-bar')).toContain('Not sent yet: Hall');
  });

  test('reads a schedule that is not known yet', async () => {
    // Only the attic was read: the hall is the zone before it.
    await open({ known: false, attic: { schedule: ATTIC_WEEK } });
    house.fail.get_zone_schedule = 'timed out';
    await house.click('[data-sch="open"]');
    await house.press('[data-sch="zone"][data-arg="-1"]');
    expect(text(house.window(), '.sch-bad')).toBe('Could not read Hall. timed out');
    expect(text(house.window(), '.chart')).toBe('No schedule read.');
    await house.press('[data-sch="close"]');

    house.fail = {};
    await house.click('[data-sch="open"]');
    await house.press('[data-sch="zone"][data-arg="-1"]');
    expect(title()).toBe('Weekdays');
    expect(house.window().querySelectorAll('.grip')).toHaveLength(4);
  });

  test('follows a drag, as one step to undo', async () => {
    await editHall();
    const chart = house.window().querySelector('[data-chart]');
    chart.getBoundingClientRect = () => ({ left: 0, top: 0, width: 1440, height: 190 });
    const at = (type, clientX, clientY) => {
      const e = new window.Event(type, { bubbles: true, cancelable: true });
      return Object.assign(e, { clientX, clientY, button: 0, pointerId: 1 });
    };
    // Up: ten pixels are a degree here.
    house
      .window()
      .querySelector('[data-index="2"]')
      .dispatchEvent(at('pointerdown', 1000, 100));
    chart.dispatchEvent(at('pointermove', 1000, 90));
    chart.dispatchEvent(at('pointermove', 1000, 85));
    chart.dispatchEvent(at('pointerup', 1000, 85));
    chart.dispatchEvent(at('pointermove', 1000, 10));
    // Sideways: a pixel is a minute, and it stops before the next change.
    house
      .window()
      .querySelector('[data-grip="0"]')
      .dispatchEvent(at('pointerdown', 390, 50));
    chart.dispatchEvent(at('pointermove', 433, 50));
    chart.dispatchEvent(at('pointerup', 433, 50));
    expect(house.card._schedules._week(HALL)[0]).toEqual([
      [430, 21],
      [480, 18],
      [960, 22.5],
      [1350, 16.5],
    ]);
    await house.press('[data-sch="undo"]');
    await house.press('[data-sch="undo"]');
    expect(toSend()).toBe(false);
  });

  test('goes away with the card', async () => {
    await editHall();
    expect(document.body.children).toHaveLength(2);
    house.card.disconnectedCallback();
    expect(document.body.children).toHaveLength(1);
  });
});

describe('Schedules are read by themselves', () => {
  const read = () =>
    house.calls.filter(([name]) => /\.get_/.test(name)).map(([, data]) => data.entity_id);
  const wait = (ms) => jest.advanceTimersByTimeAsync(ms);
  /** Read calls that wait until they are answered. */
  const slow = () => {
    const waiting = [];
    const { callService } = house.hass;
    house.hass.callService = async (...call) => {
      if (/^get_/.test(call[1])) await new Promise((resolve) => waiting.push(resolve));
      return callService(...call);
    };
    const answer = async () => {
      waiting.shift()();
      await wait(10);
    };
    return { waiting, answer };
  };
  const hide = (hidden) => {
    Object.defineProperty(document, 'hidden', { configurable: true, value: hidden });
    document.dispatchEvent(new window.Event('visibilitychange'));
  };
  afterEach(() => delete document.hidden);

  test('when they are first shown', async () => {
    await open({ known: false, due: true });
    expect(read()).toEqual([HALL, ATTIC, WATER]);
    // Only what was changed, ramses_cc finds that out.
    for (const [, data] of house.calls) expect(data.force_io).toBe(false);
    expect(text(house.root, '.sch-next')).toBe('Next 22:30 → 16.5°');
    expect(text(house.root, '[data-sch="read"]')).toBe('Read again');
  });

  test('also when the entities have one, that can be old', async () => {
    await open({ due: true });
    expect(read()).toEqual([HALL, ATTIC, WATER]);
  });

  test('again each hour, as long as they are shown', async () => {
    await open({ due: true });
    house.calls.length = 0;
    await wait(HOUR - 120000);
    expect(read()).toEqual([]);
    house.controller[HALL] = ATTIC_WEEK;
    await wait(180000);
    expect(read()).toEqual([HALL, ATTIC, WATER]);
    expect(text(house.root, '.sch-next')).toContain('19');

    house.calls.length = 0;
    house.card.disconnectedCallback();
    await wait(3 * HOUR);
    expect(read()).toEqual([]);
  });

  test('not in a hidden browser tab, but once it is seen again', async () => {
    await open({ due: true });
    house.calls.length = 0;
    hide(true);
    await wait(2 * HOUR);
    expect(read()).toEqual([]);
    hide(false);
    await wait(10);
    expect(read()).toEqual([HALL, ATTIC, WATER]);
  });

  test('no further once the browser tab is hidden', async () => {
    await open();
    const { answer, waiting } = slow();
    shared.readAt = {};
    await wait(60000);
    hide(true);
    await answer();
    expect(read()).toEqual([HALL]);
    expect(waiting).toHaveLength(0);
    hide(false);
    await wait(10);
    await answer();
    await answer();
    expect(read()).toEqual([HALL, ATTIC, WATER]);
  });

  test('not when the card leaves them out', async () => {
    await open({ due: true, config: { show_schedules: false } });
    await wait(2 * HOUR);
    expect(read()).toEqual([]);
  });

  test('not of a zone without a TRV, or one that is gone', async () => {
    const [sys] = tree.systems;
    const zones = [
      { ...sys.zones[0], devices: [{ id: '13:000012', role: 'actuator' }] },
      sys.zones[1],
    ];
    await open({ known: false, due: true, systems: [{ ...sys, zones }] });
    expect(read()).toEqual([ATTIC, WATER]);
    expect(text(house.root, '.house-row em')).toBe('not read: no TRV');
    // Not when the user asks for all of them either.
    await house.click('[data-sch="read"]');
    expect(read()).toEqual([ATTIC, WATER, ATTIC, WATER]);

    house.calls.length = 0;
    house.set(ATTIC, { state: 'unavailable' });
    await wait(HOUR + 60000);
    expect(read()).toEqual([WATER]);
  });

  test('once for all cards on the page', async () => {
    await open({ known: false, due: true });
    const card = new (customElements.get('ramses-rf-ui-home-card'))();
    card.shadowRoot = document.createElement('div');
    card.setConfig({});
    card.connectedCallback();
    card.hass = house.hass;
    await wait(1100);
    expect(read()).toEqual([HALL, ATTIC, WATER]);
    card.disconnectedCallback();
  });

  test('one that fails is tried again an hour later, without a message', async () => {
    await open({ known: false });
    house.fail.get_zone_schedule = 'timed out';
    shared.readAt = {};
    await wait(60000);
    expect(read()).toEqual([HALL, ATTIC, WATER]);
    expect(house.root.querySelector('.sch-bar')).toBeNull();
    expect(text(house.root, '.house-row em')).toBe('not read');
    house.fail = {};
    await wait(HOUR + 60000);
    expect(read()).toHaveLength(6);
    expect(house.root.querySelector('.house-row em')).toBeNull();
  });

  test('says so, and waits for the window to close', async () => {
    await open();
    const { waiting, answer } = slow();
    shared.readAt = {};
    house.card.hass = house.hass;
    await wait(1100);
    const button = house.root.querySelector('[data-sch="read"]');
    expect([button.textContent, button.disabled]).toEqual(['Reading…', true]);

    // The window looks for changes too, but not at the same time.
    await house.click(`[data-sch="open"][data-arg="${ATTIC}"]`);
    expect(waiting).toHaveLength(1);
    await answer();
    await answer();
    expect(read()).toEqual([HALL, ATTIC]);
    await wait(60000);
    expect(read()).toHaveLength(2);

    await house.press('[data-sch="close"]');
    await wait(60000);
    await answer();
    expect(read()).toEqual([HALL, ATTIC, WATER]);
    expect(text(house.root, '[data-sch="read"]')).toBe('Read again');
  });

  test('after they were sent, to show what the controller has', async () => {
    await editHall();
    await house.press('[data-sch="warm"][data-arg="0.5"]');
    house.calls.length = 0;
    await house.press('[data-sch="send"]');
    expect(house.calls.map(([name, data]) => [name, data.force_io])).toEqual([
      ['ramses_cc.get_zone_schedule', true],
      ['ramses_cc.set_zone_schedule', undefined],
      ['ramses_cc.get_zone_schedule', true],
    ]);
    expect(text(house.window(), '.sch-bar')).toContain('Stored in the controller.');
  });

  test('later, when that did not work: it is stored', async () => {
    await editHall();
    await house.press('[data-sch="warm"][data-arg="0.5"]');
    const { callService } = house.hass;
    house.hass.callService = async (...call) => {
      if (call[1] === 'set_zone_schedule') house.fail.get_zone_schedule = 'timed out';
      return callService(...call);
    };
    await house.press('[data-sch="send"]');
    expect(text(house.window(), '.sch-bar')).toContain('Stored in the controller.');
    expect(toSend()).toBe(false);
    house.fail = {};
    house.calls.length = 0;
    await house.press('[data-sch="close"]');
    await wait(60000);
    expect(read()).toEqual([HALL]);
  });
});

describe('The tick of the schedules in the settings of the heating', () => {
  const there = () => house.root.querySelector('.house, .sch-zone, .sch-target') !== null;

  test('leaves the card as it is when it is off, and asks the controller nothing', async () => {
    await open({ on: false, due: true });
    await jest.advanceTimersByTimeAsync(2 * HOUR);
    expect(there()).toBe(false);
    expect(house.root.querySelectorAll('.zone .target')).toHaveLength(3);
    expect(house.calls).toEqual([]);
  });

  test('works on a card that is open', async () => {
    await open({ on: false });
    house.on = true;
    await jest.advanceTimersByTimeAsync(61000);
    expect(there()).toBe(true);
    await house.click('[data-sch="open"]');
    expect(house.window()).toBeDefined();

    house.on = false;
    await jest.advanceTimersByTimeAsync(61000);
    expect(there()).toBe(false);
    // The window is gone too: only the card is left.
    expect(document.body.children).toHaveLength(1);
  });

  test('loads nothing for a card without schedules', async () => {
    delete window.ramsesExtras.featureModules;
    await open({ config: { show_schedules: false } });
    expect(there()).toBe(false);
    window.ramsesExtras.featureModules = { [MODULE]: schedules };
    house.card.setConfig({});
    await jest.advanceTimersByTimeAsync(10);
    expect(there()).toBe(true);
  });

  test('has the card without schedules when they could not be loaded, and tries again', async () => {
    delete window.ramsesExtras.featureModules;
    await open();
    expect(there()).toBe(false);
    expect(house.root.querySelectorAll('.zone')).toHaveLength(3);
    window.ramsesExtras.featureModules = { [MODULE]: schedules };
    await jest.advanceTimersByTimeAsync(61000);
    expect(there()).toBe(true);
  });
});

describe('A controller that gives no schedules', () => {
  const notice = () => text(house.root, '.sch-notice');
  /** Read all three of a controller, that fail. */
  const fail = async (times) => {
    for (let i = 0; i < times; i++) await house.click('[data-sch="read"]');
  };
  const start = async (options) => {
    await open({ known: false, ...options });
    house.fail = { get_zone_schedule: 'timed out', get_dhw_schedule: 'timed out' };
  };

  test('says so after 30 failed reads, with where to turn them off', async () => {
    await start();
    await fail(9);
    await house.click('[data-sch="read"]');
    expect(shared.failed[CTL].count).toBe(30);
    expect(notice()).toMatch(/^The schedules of House could not be read 30 times in a row\./);
    expect(notice()).toContain('If it keeps failing, please turn them off');
    expect(notice()).toContain('Heating Configuration');
    // Once, and it can still be tried by hand.
    expect(house.root.querySelectorAll('.sch-notice')).toHaveLength(1);
    expect(house.root.querySelector('[data-sch="read"]').disabled).toBe(false);
  });

  test('does not say it before that', async () => {
    await start();
    await fail(9);
    expect(shared.failed[CTL].count).toBe(27);
    expect(notice()).toBeUndefined();
  });

  test('counts what it reads by itself, over many hours', async () => {
    await start();
    shared.readAt = {};
    await jest.advanceTimersByTimeAsync(8 * HOUR);
    expect(notice()).toBeUndefined();
    await jest.advanceTimersByTimeAsync(3 * HOUR);
    expect(notice()).toContain('30 times in a row');
  });

  test('is not named again once dismissed, also not on the next page', async () => {
    await start();
    await fail(10);
    await house.click('[data-sch="dismiss"]');
    expect(notice()).toBeUndefined();
    await fail(1);
    expect(notice()).toBeUndefined();
    const kept = JSON.parse(localStorage.getItem('ramses_extras.schedules_failed'));
    expect(kept).toEqual({ [CTL]: { count: 33, dismissed: true } });
  });

  test('starts over when one could be read', async () => {
    await start();
    await fail(10);
    await house.click('[data-sch="dismiss"]');
    house.fail = {};
    await house.click('[data-sch="read"]');
    expect(shared.failed).toEqual({});
    expect(JSON.parse(localStorage.getItem('ramses_extras.schedules_failed'))).toEqual({});
    house.fail = { get_zone_schedule: 'timed out', get_dhw_schedule: 'timed out' };
    await fail(10);
    expect(notice()).toContain('30 times in a row');
  });

  test('is one of two: the other has no notice', async () => {
    await start({ annex: true });
    await fail(10);
    expect(house.root.querySelectorAll('.sch-notice')).toHaveLength(1);
    expect(notice()).toContain('House');
  });
});

test('The hot water button says that it turns it on or off', async () => {
  await open();
  const button = (id) => house.root.querySelector(`[data-sch="set"][data-arg="${id}"]`);
  expect(button(WATER).title).toBe('Turn the hot water on or off');
  expect(button(HALL).title).toBe('Change the setpoint');
  await house.click(`[data-sch="set"][data-arg="${WATER}"]`);
  expect(text(house.root, '.sch-setting')).toContain(
    'Hot water on or off. Its temperature stays the same.'
  );
});

describe('The cards of two tabs of a dashboard', () => {
  /** Another card, as Home Assistant makes one for each tab. */
  const secondCard = async () => {
    const card = new (customElements.get('ramses-rf-ui-home-card'))();
    const root = document.createElement('div');
    document.body.append(root);
    card.shadowRoot = root;
    card.setConfig({ controller: CTL });
    card.connectedCallback();
    card.hass = house.hass;
    await jest.advanceTimersByTimeAsync(10);
    return { card, root };
  };
  let other;
  afterEach(() => other.card.disconnectedCallback());

  test('both show that the schedules are being read, and do not read twice', async () => {
    await open({ known: false });
    let answer;
    const { callService } = house.hass;
    house.hass.callService = async (...call) => {
      await new Promise((resolve) => (answer = resolve));
      return callService(...call);
    };
    await house.click('[data-sch="read"]');
    // Opened while it goes on.
    other = await secondCard();
    expect(text(other.root, '.sch-bar')).toBe('House: reading Hall (1 of 3)…');
    const button = other.root.querySelector('[data-sch="read"]');
    expect(button.disabled).toBe(true);
    button.disabled = false;
    button.click();
    for (const reading of [
      'House: reading Attic (2 of 3)…',
      'House: reading Hot water (3 of 3)…',
    ]) {
      answer();
      await jest.advanceTimersByTimeAsync(10);
      expect(text(other.root, '.sch-bar')).toBe(reading);
    }
    answer();
    await jest.advanceTimersByTimeAsync(10);
    expect(house.calls).toHaveLength(3);
    expect(other.root.querySelector('.sch-bar')).toBeNull();
    expect(other.root.querySelector('[data-sch="read"]').disabled).toBe(false);
  });

  test('both fold, and are at the time it is now then', async () => {
    await open();
    other = await secondCard();
    await house.click('[data-sch="day"][data-arg="6"]');
    expect(text(house.root, '.sch-next')).toBe('Sun 16:40: 21.0°');
    other.root.querySelector('[data-sch="show"]').click();
    expect(house.root.querySelector('.house-rows')).toBeNull();
    expect(text(house.root, '.sch-next')).toBe('Next 22:30 → 16.5°');
  });

  test('a read goes on when its tab is left, which is not drawn anymore', async () => {
    await open({ known: false });
    let answer;
    const { callService } = house.hass;
    house.hass.callService = async (...call) => {
      await new Promise((resolve) => (answer = resolve));
      return callService(...call);
    };
    await house.click('[data-sch="read"]');
    other = await secondCard();
    house.card.disconnectedCallback();
    const left = house.root.innerHTML;
    // From now on Home Assistant only gives the states to the other one.
    house.card = other.card;
    for (let i = 0; i < 3; i++) {
      answer();
      await jest.advanceTimersByTimeAsync(10);
    }
    expect(house.root.innerHTML).toBe(left);
    expect(house.calls).toHaveLength(3);
    expect(other.root.querySelector('.house-row em')).toBeNull();
    expect(text(other.root, '.sch-next')).toBe('Next 22:30 → 16.5°');
  });

  test('both have what is not sent yet, and each can send it', async () => {
    await editHall();
    other = await secondCard();
    await house.press('[data-sch="warm"][data-arg="0.5"]');
    await house.press('[data-sch="close"]');
    expect(text(other.root, '.sch-bar')).toContain('Not sent yet: Hall');
    // The tab with the change is gone.
    house.card.disconnectedCallback();
    other.root.querySelector('[data-sch="send"]').click();
    await jest.advanceTimersByTimeAsync(10);
    expect(house.week(HALL)[0][0]).toEqual([390, 21.5]);
    expect(text(other.root, '.sch-bar')).toBe('Stored in the controller.');
  });
});
