/**
 * Tests for the Gateways card of the RAMSES RF UI: how a gateway is
 * connected, and in the panel the buttons for the ramses_cc actions Home
 * Assistant has on every gateway.
 */

import { describe, expect, jest, test } from '@jest/globals';

import {
  GATEWAY_ACTIONS,
  renderHome,
} from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-home.js';
import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-panel.js';
import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-cards.js';

const ALL = GATEWAY_ACTIONS.map((a) => a.service);
const gateway = (id) => ({ id, type: 'HGI', entities: [] });
const tree = {
  systems: [],
  gateways: [gateway('18:000001'), gateway('18:000002')],
  other_devices: [],
};

const buttons = (opts) => {
  const box = document.createElement('div');
  box.innerHTML = renderHome({ states: {}, devices: {}, entities: {} }, tree, null, 'all', opts);
  return [...box.querySelectorAll('[data-gateway-action]')];
};

const panelWith = (callService) => {
  const Panel = customElements.get('ramses-rf-ui-panel');
  const panel = new Panel();
  panel._render = jest.fn();
  panel._load = jest.fn();
  panel._hass = { callService };
  return panel;
};

describe('Gateways card connection', () => {
  const row = (editable, pool = {}) => {
    const gwy = {
      ...gateway('18:000001'),
      transport: 'mqtt',
      pool: { port_name: 'mqtt://***@broker:1883', connected: true, pkts_received: 7, ...pool },
    };
    const box = document.createElement('div');
    const hass = { states: {}, devices: {}, entities: {} };
    box.innerHTML = renderHome(hass, { ...tree, gateways: [gwy] }, null, 'all', { editable });
    return box;
  };

  test.each([true, false])('is a badge (editable: %s)', (editable) => {
    expect(row(editable).querySelector('[title="Connected through"]').textContent).toBe('MQTT');
    expect(row(editable).textContent).toContain('7 packets');
  });

  test.each([
    [true, 'connected', 'good'],
    [false, 'not connected', 'bad'],
  ])('is green when connected and red when not (%s)', (connected, text, color) => {
    const chip = row(false, { connected }).querySelector('.chip.good, .chip.warn, .chip.bad');

    expect(chip.textContent).toBe(text);
    expect(chip.classList.contains(color)).toBe(true);
  });

  test.each([
    [{}, true],
    [{ show_other_devices: false }, false],
    [{ controller: '01:145038' }, false],
  ])('is on the card with %j: %s', (config, shown) => {
    const card = new (customElements.get('ramses-rf-ui-home-card'))();
    card._render = jest.fn();
    card.setConfig(config);
    card._tree = tree;

    expect(card._visibleTree().gateways).toEqual(shown ? tree.gateways : []);
  });

  test('has the address in the panel, not on a card or dashboard', () => {
    expect(row(true).textContent).toContain('broker');
    expect(row(false).innerHTML).not.toContain('broker');
  });
});

describe('Gateways card buttons', () => {
  test('are shown once, also with two gateways', () => {
    const shown = buttons({ editable: true, gatewayActions: { services: ALL } });

    expect(shown.map((b) => b.dataset.gatewayAction)).toEqual(ALL);
  });

  test('only those ramses_cc has, and none when not editable', () => {
    const one = { services: ['force_update'] };

    expect(buttons({ editable: true, gatewayActions: one })).toHaveLength(1);
    expect(buttons({ editable: false, gatewayActions: { services: ALL } })).toEqual([]);
    expect(buttons({ editable: true })).toEqual([]);
  });

  test('are all disabled while one runs', () => {
    const shown = buttons({
      editable: true,
      gatewayActions: { services: ALL, busy: 'sync_topology' },
    });

    expect(shown.every((b) => b.disabled)).toBe(true);
    expect(shown[2].textContent).toBe('Working…');
  });

  test.each(ALL)('%s calls its ramses_cc action and says how it went', async (service) => {
    const callService = jest.fn().mockResolvedValue(undefined);
    const panel = panelWith(callService);

    const running = panel._runGatewayAction(service);
    expect(panel._gatewayAction.busy).toBe(service);
    // A second press meanwhile does nothing.
    await panel._runGatewayAction(service);
    await running;

    expect(callService.mock.calls).toEqual([['ramses_cc', service, {}]]);
    expect(panel._gatewayAction).toMatchObject({ busy: null, error: null });
    expect(panel._gatewayAction.note).not.toBeNull();
    expect(panel._load).toHaveBeenCalled();
  });

  test('a failed action shows its error', async () => {
    const panel = panelWith(jest.fn().mockRejectedValue(new Error('no radio')));

    await panel._runGatewayAction('force_update');

    expect(panel._gatewayAction).toEqual({
      busy: null,
      note: null,
      error: 'Force update: no radio',
    });
  });
});
