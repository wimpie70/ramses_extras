/**
 * Tests for the browser history of the RAMSES RF UI panel tabs: each
 * tab gets its own entry, so Back returns to the tab before instead of
 * leaving the panel.
 *
 * The suite setup mocks HTMLElement, so the panel is driven through its
 * methods with the drawing stubbed; history and location are jsdom's.
 */

import { beforeEach, describe, expect, jest, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';

globalThis.console = {
  log: jest.fn(),
  warn: jest.fn(),
  error: jest.fn(),
  debug: jest.fn(),
};

const STATE = 'ramsesRfUiTab';

/** A panel that is connected, with its drawing stubbed out. */
const open = () => {
  const Panel = customElements.get('ramses-extras-panel');
  const panel = new Panel();
  panel._render = jest.fn();
  panel.connectedCallback();
  return panel;
};

const popTo = (state, hash) => {
  window.history.replaceState(state, '', `#${hash}`);
  window.dispatchEvent(new window.PopStateEvent('popstate', { state }));
};

describe('panel tab history', () => {
  beforeEach(() => {
    window.history.replaceState(null, '', '/');
  });

  test('marks the first entry and starts on the overview', () => {
    const panel = open();

    expect(panel._tab).toBe('overview');
    expect(window.history.state[STATE]).toBe('overview');
    panel.disconnectedCallback();
  });

  test('starts on the tab named in the URL hash', () => {
    window.history.replaceState(null, '', '/#devices');

    const panel = open();

    expect(panel._tab).toBe('devices');
    expect(window.history.state[STATE]).toBe('devices');
    panel.disconnectedCallback();
  });

  test('opening a tab adds a history entry', () => {
    const panel = open();
    const before = window.history.length;

    panel._setTab('devices');

    expect(panel._tab).toBe('devices');
    expect(window.history.length).toBe(before + 1);
    expect(window.location.hash).toBe('#devices');
    expect(window.history.state[STATE]).toBe('devices');
    expect(panel._render).toHaveBeenCalled();
    panel.disconnectedCallback();
  });

  test('opening the tab already open adds nothing', () => {
    const panel = open();
    const before = window.history.length;

    panel._setTab('overview');

    expect(window.history.length).toBe(before);
    panel.disconnectedCallback();
  });

  test('Back and Forward switch between the tabs', () => {
    const panel = open();
    panel._setTab('devices');

    popTo({ [STATE]: 'home' }, 'home');
    expect(panel._tab).toBe('home');
    popTo({ [STATE]: 'devices' }, 'devices');
    expect(panel._tab).toBe('devices');
    panel.disconnectedCallback();
  });

  test('a hash changed by hand opens the shown tab it names', () => {
    const panel = open();

    popTo(null, 'devices');

    expect(panel._tab).toBe('devices');
    panel.disconnectedCallback();
  });

  test('an entry that is not one of the tabs is left alone', () => {
    const panel = open();
    panel._setTab('devices');

    popTo({ other: 1 }, 'elsewhere');

    expect(panel._tab).toBe('devices');
    panel.disconnectedCallback();
  });

  test('stops listening once removed', () => {
    const panel = open();
    panel._setTab('devices');
    panel.disconnectedCallback();

    popTo({ [STATE]: 'home' }, 'home');

    expect(panel._tab).toBe('devices');
  });
});
