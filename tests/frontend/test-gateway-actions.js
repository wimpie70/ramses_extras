/**
 * Tests for the gateways in the RAMSES RF UI: how a gateway is connected,
 * on a card and in the bar of the panel, and in that bar the buttons for the
 * ramses_cc actions Home Assistant has on every gateway.
 */

import { describe, expect, jest, test } from '@jest/globals';

import {
  GATEWAY_ACTIONS,
  gatewayRow,
  PacketLights,
  renderHome,
} from '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-home.js';
import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-extras-panel.js';
import '../../custom_components/ramses_extras/features/heating_card/frontend/ramses-rf-ui-card.js';

const ALL = GATEWAY_ACTIONS.map((a) => a.service);
const gateway = (id) => ({ id, type: 'HGI', entities: [] });
const tree = {
  systems: [],
  gateways: [gateway('18:000001'), gateway('18:000002')],
  other_devices: [],
};

/** The buttons in the bar of the panel, when it is opened. */
const buttons = ({ is_admin = true, services = ALL, busy = null } = {}) => {
  const panel = new (customElements.get('ramses-extras-panel'))();
  panel._hass = {
    states: {},
    devices: {},
    entities: {},
    user: { is_admin },
    services: { ramses_cc: Object.fromEntries(services.map((name) => [name, {}])) },
  };
  panel._tree = tree;
  panel._barOpen = true;
  panel._gatewayAction = { busy, note: null, error: null };
  const box = document.createElement('div');
  box.innerHTML = panel._gatewayBar();
  return [...box.querySelectorAll('[data-gateway-action]')];
};

const panelWith = (callService) => {
  const Panel = customElements.get('ramses-extras-panel');
  const panel = new Panel();
  panel._render = jest.fn();
  panel._load = jest.fn();
  panel._hass = { callService };
  return panel;
};

describe('Gateways card name', () => {
  const names = (gwy, name) => {
    const box = document.createElement('div');
    const hass = {
      states: {},
      entities: {},
      devices: { d1: { name, identifiers: [['ramses_cc', '18:000001']] } },
    };
    const gateways = [{ ...gateway('18:000001'), ...gwy }];
    box.innerHTML = renderHome(hass, { ...tree, gateways }, null, 'all', {});
    return box;
  };

  test.each([
    ['the one in Home Assistant', {}, 'Attic', 'Attic', false],
    ['the one in the schema first', { schema_name: 'Hall' }, 'Attic', 'Hall', true],
  ])('is %s', (_what, gwy, haName, shown, marked) => {
    const box = names(gwy, haName);

    expect(box.querySelector('.dname').textContent).toBe(shown);
    expect(box.querySelector('.dev-id').textContent).toBe('18:000001');
    expect(Boolean(box.querySelector('.name-mark'))).toBe(marked);
  });

  test('is left out when there is none', () => {
    const box = names({}, '18:000001');

    expect(box.querySelector('.dname')).toBeNull();
    expect(box.querySelector('.dev-names').textContent).toBe('18:000001');
  });
});

describe('Gateways card packet light', () => {
  const setup = (state = 'off') => {
    const host = document.createElement('div');
    document.body.append(host);
    const root = host.attachShadow({ mode: 'open' });
    const gateways = [1, 2].map((n) => ({
      ...gateway(`18:00000${n}`),
      entities: [`binary_sensor.g${n}`],
    }));
    const states = Object.fromEntries(
      gateways.map(({ entities: [id] }) => [id, { entity_id: id, state, attributes: {} }])
    );
    const draw = () => {
      root.innerHTML = renderHome(
        { states, devices: {}, entities: {} },
        { ...tree, gateways },
        null,
        'all',
        {}
      );
      root.querySelectorAll('.badge').forEach((b) => (b.animate = jest.fn(() => ({}))));
    };
    draw();
    const unsubscribe = jest.fn();
    const subscribeMessage = jest.fn(async () => unsubscribe);
    const lights = new PacketLights(root);
    const badge = (n) => root.querySelector(`[data-packets="18:00000${n}"]`);
    return { host, root, draw, lights, badge, unsubscribe, subscribeMessage };
  };

  test('beats the OK of the gateway that received, also after a redraw', () => {
    const { draw, lights, badge, subscribeMessage } = setup();
    lights.update({ connection: { subscribeMessage } });
    const [received, message] = subscribeMessage.mock.calls[0];
    draw();
    lights.update({ connection: { subscribeMessage } });

    received({ gateways: ['18:000002'] });

    expect(message.type).toBe('ramses_extras/ramses_rf_ui/gateways/packets');
    expect(subscribeMessage).toHaveBeenCalledTimes(1);
    expect(badge(2).textContent).toBe('OK');
    expect(badge(2).animate).toHaveBeenCalledTimes(1);
    expect(badge(1).animate).not.toHaveBeenCalled();
  });

  test('a redraw does not cut a beat short, or repeat one that is over', () => {
    const now = jest.spyOn(Date, 'now').mockReturnValue(1000);
    const { draw, lights, badge, subscribeMessage } = setup();
    const hass = { connection: { subscribeMessage } };
    lights.update(hass);
    subscribeMessage.mock.calls[0][0]({ gateways: ['18:000001'] });
    lights.update(hass);
    expect(badge(1).animate).toHaveBeenCalledTimes(1);

    now.mockReturnValue(1300);
    draw();
    lights.update(hass);
    expect(badge(1).animate).toHaveBeenCalledTimes(1);
    expect(badge(1).animate.mock.results[0].value.currentTime).toBe(300);

    now.mockReturnValue(5000);
    draw();
    lights.update(hass);
    expect(badge(1).animate).not.toHaveBeenCalled();
    now.mockRestore();
  });

  test.each([
    ['no gateway shows any more', ({ root }) => (root.innerHTML = '')],
    ['the page is left', ({ host }) => host.remove()],
  ])('stops asking when %s', async (_when, leave) => {
    const t = setup();
    const hass = { connection: { subscribeMessage: t.subscribeMessage } };
    t.lights.update(hass);
    leave(t);
    t.lights.update(hass);
    await new Promise((resolve) => setTimeout(resolve));

    expect(t.unsubscribe).toHaveBeenCalledTimes(1);
    expect(t.subscribeMessage).toHaveBeenCalledTimes(1);
  });

  test('is not there for a gateway with a problem', () => {
    const { lights, badge, subscribeMessage } = setup('on');
    lights.update({ connection: { subscribeMessage } });

    expect(badge(1)).toBeNull();
    expect(subscribeMessage).not.toHaveBeenCalled();
  });

  test('asks again when it was not available, but not at each draw', async () => {
    const now = jest.spyOn(Date, 'now').mockReturnValue(1000);
    const { lights, subscribeMessage } = setup();
    subscribeMessage.mockRejectedValueOnce(new Error('unknown command'));
    const hass = { connection: { subscribeMessage } };
    lights.update(hass);
    await new Promise((resolve) => setTimeout(resolve));
    lights.update(hass);
    expect(subscribeMessage).toHaveBeenCalledTimes(1);

    now.mockReturnValue(32000);
    lights.update(hass);
    lights.update(hass);
    expect(subscribeMessage).toHaveBeenCalledTimes(2);
    now.mockRestore();
  });

  test('asks again after the connection was lost', () => {
    const { lights, subscribeMessage } = setup();
    const lost = new Set();
    const hass = {
      connection: {
        subscribeMessage,
        addEventListener: (_type, listener) => lost.add(listener),
        removeEventListener: (_type, listener) => lost.delete(listener),
      },
    };
    lights.update(hass);
    expect(subscribeMessage.mock.calls[0][2]).toEqual({ resubscribe: false });
    for (const listener of [...lost]) listener();
    lights.update(hass);

    expect(subscribeMessage).toHaveBeenCalledTimes(2);
    expect(lost.size).toBe(1);
    lights.stop();
    expect(lost.size).toBe(0);
  });

  test('leaves no error behind when it cannot stop asking', async () => {
    const { lights, unsubscribe, subscribeMessage } = setup();
    unsubscribe.mockRejectedValue(new Error('not found'));
    lights.update({ connection: { subscribeMessage } });
    lights.stop();
    await new Promise((resolve) => setTimeout(resolve));

    expect(unsubscribe).toHaveBeenCalledTimes(1);
  });
});

describe('Gateways card connection', () => {
  const row = (editable, pool = {}) => {
    const gwy = {
      ...gateway('18:000001'),
      transport: 'mqtt',
      pool: { port_name: 'mqtt://***@broker:1883', connected: true, pkts_received: 7, ...pool },
    };
    const box = document.createElement('div');
    const hass = { states: {}, devices: {}, entities: {} };
    // In the bar of the panel, or on a card.
    box.innerHTML = editable
      ? gatewayRow(hass, gwy, { edit: true })
      : renderHome(hass, { ...tree, gateways: [gwy] }, null, 'all', {});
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
    // Who is not an administrator gets a tree without them.
    const { gateways: _gateways, ...others } = tree;
    card._tree = others;
    expect(card._visibleTree().gateways).toEqual([]);
  });

  test('is connecting on the card while ramses_cc reloads', () => {
    const hass = { states: {}, devices: {}, entities: {} };
    const gwy = { ...gateway('18:000001'), pool: { connected: false } };
    const box = document.createElement('div');
    box.innerHTML = renderHome(hass, { ...tree, gateways: [gwy] }, null, 'all', {
      reloading: true,
    });

    expect(box.querySelector('.chip.warn').textContent).toBe('connecting');
    expect(box.textContent).not.toContain('not connected');
  });

  test('has the address in the panel, not on a card or dashboard', () => {
    expect(row(true).textContent).toContain('broker');
    expect(row(false).innerHTML).not.toContain('broker');
  });
});

describe('Gateways buttons', () => {
  test('are shown once, also with two gateways', () => {
    const shown = buttons();

    expect(shown.map((b) => b.dataset.gatewayAction)).toEqual(ALL);
  });

  test('only those ramses_cc has, and none when not editable', () => {
    expect(buttons({ services: ['force_update'] })).toHaveLength(1);
    expect(buttons({ is_admin: false })).toEqual([]);
    expect(buttons({ services: [] })).toEqual([]);
  });

  test('are all disabled while one runs', () => {
    const shown = buttons({ busy: 'sync_topology' });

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
