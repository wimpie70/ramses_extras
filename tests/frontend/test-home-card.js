/**
 * The dashboard card of the heating on a page where the dashboard is off:
 * only the file of the card is loaded, as each has a switch of its own.
 */

import { expect, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-card.js';

test('the card is there without the dashboard', () => {
  expect(customElements.get('ramses-rf-ui-home-card')).toBeDefined();
  expect(window.customCards.map(({ type }) => type)).toEqual(['ramses-rf-ui-home-card']);

  expect(customElements.get('ll-strategy-dashboard-ramses-rf-ui')).toBeUndefined();
  expect(customElements.get('ramses-rf-ui-dashboard-view')).toBeUndefined();
  expect(window.customStrategies).toBeUndefined();
});
