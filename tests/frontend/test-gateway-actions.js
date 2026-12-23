/**
 * Tests for the buttons of the Gateways card of the RAMSES RF UI panel:
 * the ramses_cc actions Home Assistant has as buttons on every gateway.
 */

import { describe, expect, jest, test } from '@jest/globals';

import {
  GATEWAY_ACTIONS,
  renderHome,
} from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-home.js';
import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-panel.js';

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
