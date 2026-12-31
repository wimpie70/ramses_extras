/**
 * Tests for the ready-made RAMSES RF UI dashboard: every view is a panel
 * view, so its card has the whole page. A sections view would make it as
 * wide as a phone on any screen.
 */

import { describe, expect, jest, test } from '@jest/globals';

const FEATURES = '../../custom_components/ramses_extras/features';
const CARD = 'custom:ramses-rf-ui-dashboard-view';
const [MAIN, ANNEX] = ['01:145038', '01:223344'];
// The tabs of the dashboard pick the controller, not buttons in the card.
const HOME_CARD = { type: CARD, controller_buttons: false };

const system = (id, schema_name) => ({ id, schema_name, entities: [], devices: [], zones: [] });

/** The views for these systems; an error when the tree cannot be read. */
const viewsOf = async (systems) => {
  const Strategy = customElements.get('ll-strategy-dashboard-ramses-rf-ui');
  const callWS = async () => {
    if (!systems) throw new Error('not loaded');
    return { systems, gateways: [], other_devices: [] };
  };
  const hass = { states: {}, devices: {}, entities: {}, callWS };
  return (await Strategy.generate({}, hass)).views;
};

const home = { title: 'Home', path: 'home', icon: 'ramses:logo', type: 'panel' };

describe('The card and the dashboard', () => {
  const there = (name) => customElements.get(name) !== undefined;
  const offered = (list) => (window[list] ?? []).map(({ type }) => type);

  // Each has a switch, that decides whether the browser gets its file. The
  // order matters: what is loaded stays, also for the tests below.
  test('are each there without the other', async () => {
    const card = 'ramses-rf-ui-home-card';
    await import(`${FEATURES}/heating_dashboard/frontend/ramses-rf-ui-dashboard.js`);
    expect(there('ll-strategy-dashboard-ramses-rf-ui')).toBe(true);
    expect(offered('customStrategies')).toEqual(['ramses-rf-ui']);
    // Its views can be shown, but are not in the list of the cards.
    expect(there('ramses-rf-ui-dashboard-view')).toBe(true);
    expect(there(card)).toBe(false);
    expect(offered('customCards')).toEqual([]);

    await import(`${FEATURES}/heating_card/frontend/ramses-rf-ui-card.js`);
    expect(there(card)).toBe(true);
    expect(offered('customCards')).toEqual([card]);
    expect(offered('customStrategies')).toEqual(['ramses-rf-ui']);
  });
});

describe('The ready-made dashboard', () => {
  test('is one page-wide card with one controller', async () => {
    expect(await viewsOf([system(MAIN, 'House')])).toEqual([{ ...home, cards: [HOME_CARD] }]);
  });

  test('has a page-wide card per controller too, when there are more', async () => {
    expect(await viewsOf([system(MAIN, 'House'), system(ANNEX, 'Annex')])).toEqual([
      { ...home, cards: [HOME_CARD] },
      {
        title: 'House',
        path: '01_145038',
        icon: undefined,
        type: 'panel',
        cards: [{ type: CARD, controller: MAIN }],
      },
      {
        title: 'Annex',
        path: '01_223344',
        icon: undefined,
        type: 'panel',
        cards: [{ type: CARD, controller: ANNEX }],
      },
    ]);
  });

  test('still has the card, with its own error, when nothing could be read', async () => {
    expect(await viewsOf(null)).toEqual([{ ...home, cards: [HOME_CARD] }]);
  });
});

describe('The card in a view of its own', () => {
  /** A card with attributes: the suite setup mocks HTMLElement without. */
  const makeCard = () => {
    const card = new (customElements.get('ramses-rf-ui-home-card'))();
    const attributes = new Set();
    card.toggleAttribute = (name, on) => (on ? attributes.add(name) : attributes.delete(name));
    card.hasAttribute = (name) => attributes.has(name);
    return card;
  };

  test('knows from Home Assistant that it is a whole page', () => {
    const card = makeCard();
    expect(card.hasAttribute('page')).toBe(false);
    card.layout = 'panel';
    expect(card.hasAttribute('page')).toBe(true);
    // Moved to another view, or shown in the card picker.
    for (const layout of ['grid', undefined]) {
      card.layout = layout;
      expect(card.hasAttribute('page')).toBe(false);
    }
  });

  test('also when Home Assistant said so before the card was loaded', () => {
    const card = makeCard();
    Object.defineProperty(card, 'layout', { value: 'panel', configurable: true, writable: true });
    card.connectedCallback();
    card.disconnectedCallback();
    expect(card.hasAttribute('page')).toBe(true);
  });
});

describe('The buttons to pick a controller', () => {
  /** What a card with this configuration shows for two controllers. */
  const cardWith = async (config) => {
    jest.useFakeTimers();
    const card = new (customElements.get('ramses-rf-ui-home-card'))();
    const root = document.createElement('div');
    root.getElementById = (id) => root.querySelector(`#${id}`);
    card.shadowRoot = root;
    card.isConnected = true;
    const systems = [system(MAIN, 'House'), system(ANNEX, 'Annex')];
    card.setConfig(config);
    card.connectedCallback();
    card.hass = {
      states: {},
      devices: {},
      entities: {},
      callWS: async () => ({ systems, gateways: [], other_devices: [] }),
    };
    await jest.advanceTimersByTimeAsync(10);
    card.disconnectedCallback();
    jest.useRealTimers();
    return {
      buttons: [...root.querySelectorAll('[data-system]')].map((b) => b.dataset.system),
      names: [...root.querySelectorAll('.system-name')].map((n) => n.textContent.trim()),
    };
  };

  test('are not on the dashboard, which still shows every controller', async () => {
    const [view] = await viewsOf([system(MAIN, 'House'), system(ANNEX, 'Annex')]);
    const { buttons, names } = await cardWith(view.cards[0]);
    expect(buttons).toEqual([]);
    expect(names).toHaveLength(2);
    expect(names[0]).toContain('House');
    expect(names[1]).toContain('Annex');
  });

  test('stay on a card of your own', async () => {
    expect((await cardWith({})).buttons).toEqual(['all', MAIN, ANNEX]);
  });
});
