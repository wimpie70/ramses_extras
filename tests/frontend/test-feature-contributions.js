/**
 * Tests for the reusable panel-contribution loader: feature modules are
 * validated, bad ones are isolated, and card modules are loaded lazily.
 */

import { afterEach, describe, expect, jest, test } from '@jest/globals';

import {
  contributionParts,
  ensureCustomElement,
  featureModuleUrl,
  loadPanelContributions,
  panelContributionOf,
} from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/feature-contributions.js';

const page = {
  id: 'log',
  name: 'Log',
  element: 'feature-log-explorer',
  module: 'feature-log-explorer.js',
};
const part = {
  id: 'feature',
  name: 'Feature',
  icon: 'M4 5h16v14H4z',
  pages: [page],
};
const contribution = { featureId: 'feature_one', parts: [part] };

afterEach(() => {
  delete window.ramsesExtras;
  customElements.get.mockRestore?.();
});

describe('panelContributionOf', () => {
  test('accepts a complete contribution', () => {
    expect(panelContributionOf({ panelContribution: contribution }, 'feature_one')).toBe(
      contribution
    );
  });

  test.each([
    ['of another feature', { featureId: 'other', parts: [part] }],
    ['without parts', { featureId: 'feature_one', parts: 'no' }],
    [
      'with an unsafe page module',
      {
        featureId: 'feature_one',
        parts: [{ ...part, pages: [{ ...page, module: '../feature.js' }] }],
      },
    ],
    [
      'with a bad settings tab',
      {
        featureId: 'feature_one',
        parts: [{ ...part, settingsTab: 'feature', settingsSection: 'feature_one' }],
      },
    ],
    [
      'with a duplicate tab',
      { featureId: 'feature_one', parts: [{ ...part, pages: [page, page] }] },
    ],
  ])('rejects one %s', (_name, bad) => {
    expect(() => panelContributionOf({ panelContribution: bad }, 'feature_one')).toThrow(
      /Invalid|Duplicate/
    );
  });
});

describe('loadPanelContributions', () => {
  test('loads good modules and isolates bad or missing ones', async () => {
    window.ramsesExtras = {
      featureModules: {
        'feature_one/panel-contribution.js': { panelContribution: contribution },
        'broken/panel-contribution.js': { panelContribution: { featureId: 'wrong' } },
      },
    };

    const { contributions, errors } = await loadPanelContributions([
      { feature_id: 'feature_one', module: 'panel-contribution.js' },
      { feature_id: 'broken', module: 'panel-contribution.js' },
    ]);

    expect(contributions.get('feature_one')).toBe(contribution);
    expect(errors.has('broken')).toBe(true);
    expect(contributionParts(contributions)[0]).toMatchObject({
      featureId: 'feature_one',
      id: 'feature',
    });
  });

  test('rejects duplicate and shell-reserved tab ids', async () => {
    const second = {
      featureId: 'feature_two',
      parts: [{ ...part, id: 'second', pages: [{ ...page, id: 'log' }] }],
    };
    const reserved = {
      featureId: 'feature_three',
      parts: [{ ...part, id: 'third', pages: [{ ...page, id: 'settings' }] }],
    };
    window.ramsesExtras = {
      featureModules: {
        'feature_one/panel-contribution.js': { panelContribution: contribution },
        'feature_two/panel-contribution.js': { panelContribution: second },
        'feature_three/panel-contribution.js': { panelContribution: reserved },
      },
    };

    const { contributions, errors } = await loadPanelContributions(
      ['feature_one', 'feature_two', 'feature_three'].map((feature_id) => ({
        feature_id,
        module: 'panel-contribution.js',
      })),
      ['settings']
    );

    expect([...contributions.keys()]).toEqual(['feature_one']);
    expect(errors.get('feature_two').message).toContain('Duplicate');
    expect(errors.get('feature_three').message).toContain('reserved');
  });
});

describe('feature module loading', () => {
  test('uses the deployed feature path, with a new stamp only for a retry', () => {
    window.ramsesExtras = { assetBase: '/local/ramses_extras', version: '1.2.3' };

    const first = featureModuleUrl('feature_one', 'panel-contribution.js');
    const again = featureModuleUrl('feature_one', 'panel-contribution.js');
    const retry = featureModuleUrl('feature_one', 'panel-contribution.js', 2);

    expect(first).toMatch(
      /^\/local\/ramses_extras\/features\/feature_one\/panel-contribution\.js\?v=1\.2\.3&_=/
    );
    expect(again).toBe(first);
    expect(retry).not.toBe(first);
  });

  test('only imports a card module until its element is registered', async () => {
    window.ramsesExtras = {
      featureModules: { 'feature_one/feature-log-explorer.js': {} },
    };
    const real = customElements.get.bind(customElements);
    let registered = false;
    jest.spyOn(customElements, 'get').mockImplementation((name) => {
      if (name !== page.element) return real(name);
      if (!registered) {
        registered = true;
        return undefined;
      }
      return class {};
    });

    expect(await ensureCustomElement('feature_one', page)).toBe(true);
    expect(await ensureCustomElement('feature_one', { ...page, module: null })).toBe(true);
  });
});
