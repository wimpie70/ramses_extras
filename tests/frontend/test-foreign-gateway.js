/**
 * Tests for the note about a gateway that ramses_cc takes for another
 * owner's: when it is red, which repairs it offers, and its dismissal.
 */

import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';

const GWY = '18:199999';
const KEY = 'ramses_cc.foreign_gateway_dismissed';
const LIST = 'ramses_extras/ramses_rf_ui/discovery/devices';
const OWNER = 'ramses_extras/ramses_rf_ui/devices/owner';

/** The gateway of the issue: a neighbour's, next to one of our own. */
const facts = (more = {}) => ({
  scan_enabled: true,
  accepted: { hgi: true, controller: true },
  owner: 'me',
  root_owner: 'me',
  owners: ['me', 'neighbor'],
  foreign_gateways: [{ id: GWY, owner: 'neighbor' }],
  other_gateway: true,
  adoptable_owners: [],
  devices: [],
  ...more,
});

const ALONE = { other_gateway: false };
const ALL_OTHER = { ...ALONE, adoptable_owners: ['neighbor'] };

/** A panel that draws what the server answers, on a tab. */
const panelWith = async (more, tab = 'devices', user = { is_admin: true }) => {
  const Panel = customElements.get('ramses-extras-panel');
  const panel = new Panel();
  const root = document.createElement('div');
  root.getElementById = (id) => root.querySelector(`#${id}`);
  panel.shadowRoot = root;
  panel._tab = tab;
  panel.server = facts(more);
  panel._hass = {
    states: {},
    devices: {},
    entities: {},
    user,
    callWS: jest.fn(async ({ type }) => (type === LIST ? panel.server : {})),
  };
  await panel._load();
  panel._render();
  return panel;
};

const note = (panel) => panel.shadowRoot.querySelector('.foreign');
const text = (panel) => note(panel).textContent.replace(/\s+/g, ' ');
const buttons = (panel) => [...note(panel).querySelectorAll('button')].map((b) => b.textContent);
const press = async (panel, label) => {
  [...note(panel).querySelectorAll('button')].find((b) => b.textContent === label).click();
  await new Promise((done) => setTimeout(done));
};
const saved = (panel) =>
  panel._hass.callWS.mock.calls.map(([m]) => m).filter((m) => m.type === OWNER);

const MINE = 'Use this gateway as mine';
const FOR_ALL = 'Use "neighbor" for the whole schema';

beforeEach(() => {
  localStorage.clear();
  window.confirm = jest.fn(() => true);
});

afterEach(() => {
  jest.restoreAllMocks();
});

describe('the note about a gateway of another owner', () => {
  test('there is none without such a gateway', async () => {
    expect(note(await panelWith({ foreign_gateways: [] }))).toBeNull();
  });

  test.each(['home', 'devices'])('on %s it is calm while there is another gateway', async (tab) => {
    const panel = await panelWith({}, tab);
    expect(note(panel).classList.contains('error')).toBe(false);
    expect(text(panel)).toContain(`Gateway ${GWY} is not used.`);
    expect(text(panel)).toContain('Its owner is "neighbor"');
    expect(text(panel)).toContain('own owner is "me"');
    expect(text(panel)).toContain("If it is a neighbour's, there is nothing to do.");
    expect(text(panel)).not.toContain('No devices are detected');
    expect(buttons(panel)).toEqual([MINE, 'Dismiss']);
  });

  test('it is red, and cannot be dismissed, without another gateway', async () => {
    localStorage.setItem(KEY, JSON.stringify([`${GWY} neighbor`]));
    const panel = await panelWith(ALONE);
    expect(note(panel).classList.contains('error')).toBe(true);
    expect(text(panel)).toContain('there is no other gateway');
    expect(text(panel)).toContain('No devices are detected');
    expect(buttons(panel)).toEqual([MINE]);
  });

  test('the whole schema is offered only when its owner is not in use', async () => {
    const panel = await panelWith(ALL_OTHER);
    expect(buttons(panel)).toEqual([FOR_ALL, MINE]);
    expect(text(panel)).toContain('Other devices have the owner "neighbor" too');
    const other = await panelWith({ adoptable_owners: ['HomeG'] });
    expect(buttons(other)).toEqual([MINE, 'Dismiss']);
    expect(text(other)).not.toContain('whole schema');
  });

  test('it says nothing of the list, where no gateway ever is', async () => {
    const row = { device_id: GWY, status: 'removed', in_schema: true };
    for (const devices of [[], [row]]) {
      const panel = await panelWith({ devices });
      expect(text(panel)).toContain(`Gateway ${GWY} is not used`);
      expect(text(panel)).not.toContain('the list');
      expect(panel.shadowRoot.querySelector('table')?.textContent ?? '').not.toContain(GWY);
    }
  });

  test('a user who is not an administrator gets no buttons', async () => {
    expect(buttons(await panelWith({}, 'home', { is_admin: false }))).toEqual([]);
  });

  test('an owner name is shown as text, not as HTML', async () => {
    const owner = '"><img src=x>';
    const panel = await panelWith({
      foreign_gateways: [{ id: GWY, owner }],
      adoptable_owners: [owner],
    });
    expect(note(panel).querySelector('img')).toBeNull();
    expect(text(panel)).toContain(`Its owner is "${owner}"`);
  });
});

describe('its repairs', () => {
  test('"as mine" gives only the gateway the own owner', async () => {
    const panel = await panelWith();
    panel.server = facts({ foreign_gateways: [] });
    await press(panel, MINE);
    expect(window.confirm.mock.calls[0][0]).toContain('from "neighbor" to "me"');
    expect(saved(panel)).toEqual([
      expect.objectContaining({ device_id: GWY, owner: 'me', set_root: false }),
    ]);
    expect(note(panel)).toBeNull();
  });

  test('"for the whole schema" makes the name the own owner', async () => {
    const panel = await panelWith(ALL_OTHER);
    await press(panel, FOR_ALL);
    const asked = window.confirm.mock.calls[0][0];
    expect(asked).toContain('whole schema from "me" to "neighbor"');
    expect(asked).toContain('is a neighbour');
    expect(saved(panel)).toEqual([
      expect.objectContaining({
        device_id: GWY,
        owner: 'neighbor',
        set_root: true,
      }),
    ]);
  });

  test.each([MINE, FOR_ALL])('"%s" saves nothing when cancelled', async (label) => {
    window.confirm = jest.fn(() => false);
    const panel = await panelWith(ALL_OTHER);
    await press(panel, label);
    expect(window.confirm).toHaveBeenCalledTimes(1);
    expect(saved(panel)).toEqual([]);
  });
});

describe('its dismissal', () => {
  test('hides this gateway only, also after a reload of the page', async () => {
    const two = {
      foreign_gateways: [
        { id: GWY, owner: 'neighbor' },
        { id: '18:000002', owner: 'neighbor' },
      ],
    };
    const panel = await panelWith(two);
    await press(panel, 'Dismiss');
    expect(panel.shadowRoot.querySelectorAll('.foreign')).toHaveLength(1);
    expect(text(panel)).toContain('18:000002');
    expect(saved(panel)).toEqual([]);
    expect(text(await panelWith(two))).toContain('18:000002');
    expect(note(await panelWith())).toBeNull();
  });

  test('ends when the gateway gets another owner', async () => {
    const panel = await panelWith();
    await press(panel, 'Dismiss');
    expect(note(panel)).toBeNull();
    panel.server = facts({ foreign_gateways: [{ id: GWY, owner: 'jan' }] });
    await panel._load();
    expect(text(panel)).toContain('Its owner is "jan"');
  });

  test('ends when the gateway was ours in between', async () => {
    const panel = await panelWith();
    await press(panel, 'Dismiss');
    panel.server = facts({ foreign_gateways: [] });
    await panel._load();
    panel.server = facts();
    await panel._load();
    expect(note(panel)).not.toBeNull();
  });

  test('stays while the scan is off and nothing is known', async () => {
    const panel = await panelWith();
    await press(panel, 'Dismiss');
    panel.server = { scan_enabled: false, devices: [] };
    await panel._load();
    panel.server = facts();
    await panel._load();
    expect(note(panel)).toBeNull();
  });
});
