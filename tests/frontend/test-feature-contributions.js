/**
 * Tests for the reusable panel-contribution loader: feature modules are
 * validated, bad ones are isolated, and card modules are loaded lazily.
 */

import { afterEach, describe, expect, jest, test } from '@jest/globals';

import { panelContribution as simulatorContribution } from '../../custom_components/ramses_extras/features/device_simulator/www/device_simulator/panel-contribution.js';
import { createPanelContribution as createDebuggerContribution } from '../../custom_components/ramses_extras/features/ramses_debugger/www/ramses_debugger/panel-contribution.js';
import {
  contributionParts,
  ensureCustomElement,
  featureModuleUrl,
  featureTranslator,
  loadPanelContributions,
  loadPanelExamples,
  panelContributionOf,
  panelExampleOf,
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

  test('accepts a settings-only part with a lazy feature-owned editor', () => {
    const settingsOnly = {
      featureId: 'feature_one',
      parts: [
        {
          ...part,
          pages: [],
          settingsSection: 'feature_feature_one',
          settingsPage: {
            element: 'feature-settings-editor',
            module: 'feature-settings-editor.js',
            config: { embedded: true },
            absorbsSections: ['feature_temp_control'],
          },
        },
      ],
    };

    expect(panelContributionOf({ panelContribution: settingsOnly }, 'feature_one')).toBe(
      settingsOnly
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
    [
      'with a bad shared key',
      {
        featureId: 'feature_one',
        parts: [{ ...part, pages: [{ ...page, shared: 'not valid!' }] }],
      },
    ],
    [
      'with a non-object page config',
      {
        featureId: 'feature_one',
        parts: [{ ...part, pages: [{ ...page, config: 'profiles' }] }],
      },
    ],
    [
      'with a settings editor but no settings section',
      {
        featureId: 'feature_one',
        parts: [
          {
            ...part,
            pages: [],
            settingsPage: { element: 'feature-editor', module: 'feature-editor.js' },
          },
        ],
      },
    ],
    [
      'with an unsafe settings editor module',
      {
        featureId: 'feature_one',
        parts: [
          {
            ...part,
            pages: [],
            settingsSection: 'feature_feature_one',
            settingsPage: { element: 'feature-editor', module: '../feature-editor.js' },
          },
        ],
      },
    ],
    [
      'with non-list absorbed settings sections',
      {
        featureId: 'feature_one',
        parts: [
          {
            ...part,
            pages: [],
            settingsSection: 'feature_feature_one',
            settingsPage: {
              element: 'feature-editor',
              module: 'feature-editor.js',
              absorbsSections: 'feature_temp_control',
            },
          },
        ],
      },
    ],
    [
      'with an invalid absorbed settings section',
      {
        featureId: 'feature_one',
        parts: [
          {
            ...part,
            pages: [],
            settingsSection: 'feature_feature_one',
            settingsPage: {
              element: 'feature-editor',
              module: 'feature-editor.js',
              absorbsSections: ['feature-temp-control'],
            },
          },
        ],
      },
    ],
  ])('rejects one %s', (_name, bad) => {
    expect(() => panelContributionOf({ panelContribution: bad }, 'feature_one')).toThrow(
      /Invalid|Duplicate/
    );
  });
});

describe('feature translations', () => {
  test('builds the debugger contribution with feature-local translations', () => {
    const contribution = createDebuggerContribution({
      t: (key) =>
        ({
          'panel.part.name': 'Debugger-NL',
          'panel.pages.log': 'Log-NL',
          'panel.pages.traffic': 'Verkeer',
          'panel.pages.packet_log': 'Pakketlog',
          'panel.pages.downloads': 'Downloads',
        })[key] ?? key,
    });

    expect(panelContributionOf({ panelContribution: contribution }, 'ramses_debugger')).toBe(
      contribution
    );
    expect(contribution.parts[0].name).toBe('Debugger-NL');
    expect(contribution.parts[0].pages.map(({ name }) => name)).toEqual([
      'Log-NL',
      'Verkeer',
      'Pakketlog',
      'Downloads',
    ]);
  });

  test('uses the selected language first and English as fallback', async () => {
    window.ramsesExtras = { assetBase: '/local/ramses_extras' };
    const responses = {
      '/local/ramses_extras/features/feature_one/translations/nl.json': {
        panel: { present: 'aanwezig', interpolation: 'Hallo {name}' },
      },
      '/local/ramses_extras/features/feature_one/translations/en.json': {
        panel: { fallback: 'fallback', present: 'present' },
      },
    };
    const previousFetch = globalThis.fetch;
    globalThis.fetch = jest.fn(async (url) => {
      const path = String(url).split('?')[0];
      return {
        ok: path in responses,
        json: async () => responses[path],
      };
    });

    const t = await featureTranslator('feature_one', 'nl-NL');

    expect(t('panel.present')).toBe('aanwezig');
    expect(t('panel.fallback')).toBe('fallback');
    expect(t('panel.interpolation', { name: 'Willem' })).toBe('Hallo Willem');
    expect(t('panel.missing')).toBe('panel.missing');
    globalThis.fetch = previousFetch;
  });

  test('a failed translation load is not cached and fails the contribution once', async () => {
    const factory = jest.fn(({ t }) => ({
      featureId: 'retry_feature',
      parts: [{ ...part, name: t('panel.part.name') }],
    }));
    window.ramsesExtras = {
      assetBase: '/local/ramses_extras',
      featureModules: {
        'retry_feature/panel-contribution.js': {
          createPanelContribution: factory,
        },
      },
    };
    const previousFetch = globalThis.fetch;
    let fail = true;
    globalThis.fetch = jest.fn(async () => {
      if (fail) throw new Error('Home Assistant is restarting');
      return {
        ok: true,
        json: async () => ({ panel: { part: { name: 'Retry feature' } } }),
      };
    });
    const manifest = [{ feature_id: 'retry_feature', module: 'panel-contribution.js' }];

    try {
      const first = await loadPanelContributions(manifest, [], 'nl');
      expect(first.contributions.has('retry_feature')).toBe(false);
      expect(first.errors.get('retry_feature').message).toBe('Home Assistant is restarting');

      fail = false;
      const second = await loadPanelContributions(manifest, [], 'nl');
      expect(second.errors.size).toBe(0);
      expect(second.contributions.get('retry_feature').parts[0].name).toBe('Retry feature');
    } finally {
      globalThis.fetch = previousFetch;
    }
  });
});

describe('device simulator contribution', () => {
  test('declares separate lazy section pages through the contribution contract', () => {
    expect(
      panelContributionOf({ panelContribution: simulatorContribution }, 'device_simulator')
    ).toBe(simulatorContribution);
    const pages = simulatorContribution.parts[0].pages;
    expect(pages.map(({ id }) => id)).toEqual([
      'simulator-profiles',
      'simulator-scenarios',
      'simulator-options',
      'simulator-devices',
      'simulator-events',
    ]);
    expect(pages.map(({ name }) => name)).toEqual([
      'Profiles',
      'Scenarios',
      'Options',
      'Devices',
      'Events',
    ]);
    for (const [index, page] of pages.entries()) {
      const tab = ['profiles', 'scenarios', 'options', 'devices', 'events'][index];
      expect(page).toMatchObject({
        element: `device-simulator-${tab}-card`,
        module: `device-simulator-${tab}-card.js`,
      });
      expect(page.shared).toBeUndefined();
      expect(page.config).toBeUndefined();
    }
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

describe('panel examples', () => {
  test('accepts a function or an object with a page function', () => {
    const page = () => '<span>Example</span>';
    expect(panelExampleOf(page, 'feature_one')).toBe(page);
    expect(panelExampleOf({ page }, 'feature_one')).toBe(page);
    expect(() => panelExampleOf({}, 'feature_one')).toThrow('Invalid panel example');
  });

  test('loads feature-owned examples with shared shell fixtures and isolates errors', async () => {
    const support = { card: jest.fn() };
    const page = () => '<span>Example</span>';
    const factory = jest.fn(() => page);
    window.ramsesExtras = {
      featureModules: {
        'feature_one/panel-example.js': { createOverviewExample: factory },
        'broken/panel-example.js': { overviewExample: 'not a function' },
      },
    };

    const { examples, errors } = await loadPanelExamples(
      [
        { feature_id: 'feature_one', module: 'panel-example.js' },
        { feature_id: 'broken', module: 'panel-example.js' },
        { feature_id: 'missing', module: 'panel-example.js' },
      ],
      support
    );

    expect(factory).toHaveBeenCalledWith(support);
    expect(examples.get('feature_one')).toBe(page);
    expect(errors.has('broken')).toBe(true);
    expect(errors.has('missing')).toBe(true);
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
