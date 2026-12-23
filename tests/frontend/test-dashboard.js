/**
 * Tests for the ready-made RAMSES RF UI dashboard: every view is a panel
 * view, so its card has the whole page. A sections view would make it as
 * wide as a phone on any screen.
 */

import { describe, expect, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-cards.js';

const CARD = 'custom:ramses-rf-ui-home-card';
const [MAIN, ANNEX] = ['01:145038', '01:223344'];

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

describe('The ready-made dashboard', () => {
  test('is one page-wide card with one controller', async () => {
    expect(await viewsOf([system(MAIN, 'House')])).toEqual([{ ...home, cards: [{ type: CARD }] }]);
  });

  test('has a page-wide card per controller too, when there are more', async () => {
    expect(await viewsOf([system(MAIN, 'House'), system(ANNEX, 'Annex')])).toEqual([
      { ...home, cards: [{ type: CARD }] },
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
    expect(await viewsOf(null)).toEqual([{ ...home, cards: [{ type: CARD }] }]);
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
