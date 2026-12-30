/**
 * Tests for the shared Device Simulator store and thin section cards.
 */

import { describe, expect, jest, test } from '@jest/globals';

import {
  DeviceSimulatorStore,
  SIMULATOR_STOP_GRACE_MS,
} from '../../custom_components/ramses_extras/features/device_simulator/www/device_simulator/card/simulator-store.js';
import { SCENARIO_LOAD_PROFILE } from '../../custom_components/ramses_extras/features/device_simulator/www/device_simulator/card/constants.js';
import '../../custom_components/ramses_extras/features/device_simulator/www/device_simulator/device-simulator-profiles-card.js';
import '../../custom_components/ramses_extras/features/device_simulator/www/device_simulator/device-simulator-scenarios-card.js';
import '../../custom_components/ramses_extras/features/device_simulator/www/device_simulator/device-simulator-devices-card.js';
import '../../custom_components/ramses_extras/features/device_simulator/www/device_simulator/device-simulator-card.js';

const STATUS = 'ramses_extras/device_simulator/get_status';
const PLAYBACKS = 'ramses_extras/device_simulator/list_saved_playbacks';

/** A Home Assistant websocket double that records subscriptions. */
const makeHass = () => {
  const subscriptions = [];
  const connection = {
    subscribeMessage: jest.fn((callback, message) => {
      const unsubscribe = jest.fn();
      subscriptions.push({ kind: 'message', type: message.type, unsubscribe });
      return Promise.resolve(unsubscribe);
    }),
    subscribeEvents: jest.fn((callback, eventType) => {
      const unsubscribe = jest.fn();
      subscriptions.push({ kind: 'event', type: eventType, unsubscribe });
      return Promise.resolve(unsubscribe);
    }),
  };
  return {
    connection,
    states: {},
    subscriptions,
    callWS: jest.fn(async ({ type }) => {
      if (type === STATUS) {
        return {
          ready: true,
          profiles: [],
          devices: [],
          running_scenarios: [],
          running_metadata: {},
          stats: { rx: 0, tx: 0, devices: 0, active: 0 },
        };
      }
      if (type === PLAYBACKS) return { playbacks: [] };
      return {};
    }),
  };
};

/** Let the immediate websocket promises finish. */
const flush = async (rounds = 20) => {
  for (let index = 0; index < rounds; index += 1) await Promise.resolve();
};

const typesOf = (hass) => hass.subscriptions.map(({ type }) => type);
const ended = (hass) =>
  hass.subscriptions.filter(({ unsubscribe }) => unsubscribe.mock.calls.length > 0);

describe('the shared Device Simulator store', () => {
  test('uses one backend subscription layer for simultaneous consumers', async () => {
    const store = new DeviceSimulatorStore();
    const hass = makeHass();
    const first = {};
    const second = {};

    store.attach(first, hass);
    store.attach(second, hass);
    await flush();

    expect(
      hass.callWS.mock.calls.filter(
        ([payload]) => payload.type === 'ramses_extras/device_simulator/get_rf_config'
      )
    ).toHaveLength(1);
    expect([...typesOf(hass)].sort()).toEqual(
      [
        'ramses_extras/device_simulator/subscribe_devices',
        'ramses_extras/device_simulator/subscribe_scenarios',
        'state_changed',
      ].sort()
    );

    store.detach(first);
    expect(ended(hass)).toEqual([]);

    store.detach(second);
    await new Promise((resolve) => setTimeout(resolve, SIMULATOR_STOP_GRACE_MS + 50));
    expect(ended(hass)).toHaveLength(3);
  });

  test('keeps state and subscriptions across a section handoff', async () => {
    const store = new DeviceSimulatorStore();
    const hass = makeHass();
    const profiles = {};
    const scenarios = {};

    store.attach(profiles, hass);
    await flush();
    store._scenarioParams[SCENARIO_LOAD_PROFILE] = { profile_yaml: 'known_list: {}' };
    const subscriptionTypes = typesOf(hass);

    store.detach(profiles);
    store.attach(scenarios, hass);
    await flush();

    expect(store._scenarioParams[SCENARIO_LOAD_PROFILE].profile_yaml).toBe('known_list: {}');
    expect(typesOf(hass)).toEqual(subscriptionTypes);
    expect(ended(hass)).toEqual([]);

    store.detach(scenarios);
    await new Promise((resolve) => setTimeout(resolve, SIMULATOR_STOP_GRACE_MS + 50));
  });

  test('does not refetch when a consumer reattaches to the same section', async () => {
    const store = new DeviceSimulatorStore();
    const hass = makeHass();
    const consumer = { isConnected: true };

    store.attach(consumer, hass);
    await flush();
    const statusCalls = () =>
      hass.callWS.mock.calls.filter(([payload]) => payload.type === STATUS).length;
    const initialCalls = statusCalls();

    store._setTab('profiles');
    await flush();

    expect(statusCalls()).toBe(initialCalls);

    consumer.isConnected = false;
    store._consumers?.delete(consumer);
    store._active = false;
    store._onDisconnected();
  });

  test('does not attach a consumer that is already disconnected', () => {
    const store = new DeviceSimulatorStore();
    const consumer = { isConnected: false };

    store.attach(consumer, makeHass());

    expect(store._consumers?.has(consumer) ?? false).toBe(false);
    expect(store._active).toBeUndefined();
  });

  test('forgets a consumer whose disconnect callback was not delivered', async () => {
    const store = new DeviceSimulatorStore();
    const hass = makeHass();
    const stale = { isConnected: true };
    const current = { isConnected: true };

    store.attach(stale, hass);
    stale.isConnected = false;
    store.attach(current, hass);
    await flush();

    expect(store._consumers.has(stale)).toBe(false);
    expect(store._consumers.has(current)).toBe(true);

    current.isConnected = false;
    store.detach(current);
    await new Promise((resolve) => setTimeout(resolve, SIMULATOR_STOP_GRACE_MS + 50));
  });

  test('does not keep a device subscription that finishes after detach', async () => {
    const store = new DeviceSimulatorStore();
    const hass = makeHass();
    const unsubscribe = jest.fn();
    let answer;
    hass.connection.subscribeMessage.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          answer = resolve;
        })
    );
    store._hass = hass;
    store._active = true;
    store._ready = true;

    const pending = store._subscribeToDevices();
    await flush(2);
    store._active = false;
    store._onDisconnected();
    answer(unsubscribe);
    await pending;

    expect(unsubscribe).toHaveBeenCalledTimes(1);
    expect(store._deviceSubscription).toBeNull();
  });

  test('starts a fresh backend connection when reattached during a pending connect', async () => {
    const store = new DeviceSimulatorStore();
    const hass = makeHass();
    const first = { isConnected: true };
    const second = { isConnected: true };
    const readinessResolvers = [];
    store._waitForSimulatorReady = jest.fn(
      () => new Promise((resolve) => readinessResolvers.push(resolve))
    );

    store.attach(first, hass);
    await flush();
    expect(store._waitForSimulatorReady).toHaveBeenCalledTimes(1);

    first.isConnected = false;
    store._active = false;
    store._onDisconnected();
    store.attach(second, hass);
    await flush();

    expect(store._waitForSimulatorReady).toHaveBeenCalledTimes(2);
    store._waitForSimulatorReady.mockImplementation(async () => true);
    readinessResolvers.forEach((resolve) => resolve(true));
    await flush();

    expect([...typesOf(hass)].sort()).toEqual(
      [
        'ramses_extras/device_simulator/subscribe_devices',
        'ramses_extras/device_simulator/subscribe_scenarios',
        'state_changed',
      ].sort()
    );

    second.isConnected = false;
    store._consumers?.delete(second);
    store._active = false;
    store._onDisconnected();
  });

  test('stores the auto-answer choice instead of reading it from the DOM', async () => {
    const store = new DeviceSimulatorStore();
    const hass = makeHass();
    store._hass = hass;
    store._profiles = [{ name: 'two_fans', enable_auto_answer: true }];
    store._profileAutoAnswer.two_fans = false;
    store._fetchData = jest.fn();

    await store._loadProfile('two_fans');

    expect(hass.callWS).toHaveBeenCalledWith(
      expect.objectContaining({
        type: 'ramses_extras/device_simulator/load_profile',
        profile: 'two_fans',
        enable_auto_answer: false,
      })
    );
  });
});

describe('the standalone Device Simulator wrapper', () => {
  test('keeps its standalone card registration metadata and size', () => {
    const Wrapper = customElements.get('device-simulator-card');

    expect(Wrapper).toBeTruthy();
    expect(Wrapper.getCardInfo()).toMatchObject({
      type: 'device-simulator-card',
      name: 'Device Simulator',
      description: 'Control and monitor the Ramses device simulator',
      preview: true,
      documentationURL: 'https://github.com/wimpie70/ramses_extras',
    });
    expect(Wrapper.getStubConfig()).toEqual({
      type: 'custom:device-simulator-card',
      layout_options: { grid_columns: 200, rows: 1 },
    });
    expect(new Wrapper().getCardSize()).toBe(6);
  });
});

describe('the Device Simulator section cards', () => {
  test('are registered as separate elements backed by one shared store', () => {
    const Profiles = customElements.get('device-simulator-profiles-card');
    const Scenarios = customElements.get('device-simulator-scenarios-card');
    const Devices = customElements.get('device-simulator-devices-card');

    expect(Profiles).toBeTruthy();
    expect(Scenarios).toBeTruthy();
    expect(Devices).toBeTruthy();

    const profiles = new Profiles();
    const scenarios = new Scenarios();
    expect(profiles._store).toBe(scenarios._store);
    expect(profiles.getFeatureName()).toBe('device_simulator');
  });
});
