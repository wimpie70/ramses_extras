/**
 * Tests for the debugger cards when they are not on a dashboard but on a
 * page that is opened and left: a card that is left asks for nothing.
 */

import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_debugger/www/ramses_debugger/ramses-packet-log-explorer.js';
import '../../custom_components/ramses_extras/features/ramses_debugger/www/ramses_debugger/ramses-traffic-analyser.js';

const TRAFFIC = 'ramses_extras/ramses_debugger/traffic';

/** The subscriptions that nobody ended. */
let live;
/** The answers to a subscription that Home Assistant did not give yet. */
let answers;
let hass;

beforeEach(() => {
  jest.useFakeTimers();
  live = new Set();
  answers = [];
  hass = {
    callWS: jest.fn(async () => ({})),
    connection: {
      subscribeMessage: jest.fn(
        (cb, { type }) =>
          new Promise((resolve, reject) => {
            answers.push({
              yes: () => {
                live.add(cb);
                resolve(() => live.delete(cb));
              },
              no: () => reject(new Error('not now')),
              type,
            });
          })
      ),
    },
  };
});

afterEach(() => {
  jest.useRealTimers();
});

const settle = () => jest.advanceTimersByTimeAsync(10);

/** A card that is on the page. */
const place = (tag) => {
  const card = new (customElements.get(tag))();
  card.isConnected = true;
  card._hass = hass;
  card._config = card.getDefaultConfig();
  card.render = jest.fn();
  return card;
};
const leave = (card) => {
  card.isConnected = false;
  card._onDisconnected();
};

describe('The traffic', () => {
  const card = () => place('ramses-traffic-analyser');

  test('is followed while the card is there', async () => {
    const traffic = card();
    traffic._onConnected();
    expect(answers.map(({ type }) => type)).toEqual([`${TRAFFIC}/subscribe_stats`]);
    answers[0].yes();
    await settle();
    expect(live.size).toBe(1);

    leave(traffic);
    expect(live.size).toBe(0);
  });

  test('is not followed when the card is left before Home Assistant answers', async () => {
    const traffic = card();
    traffic._onConnected();
    leave(traffic);
    answers[0].yes();
    await settle();
    expect(live.size).toBe(0);
  });

  test('is not asked for by a card that is gone already', async () => {
    const traffic = card();
    leave(traffic);
    traffic._onConnected();
    await settle();
    expect(answers).toEqual([]);
    expect(hass.callWS).not.toHaveBeenCalled();
  });

  test('is followed once when the card is left and opened again', async () => {
    const traffic = card();
    traffic._onConnected();
    leave(traffic);
    traffic.isConnected = true;
    traffic._onConnected();
    // The late answer to the first one does not replace the second.
    answers[1].yes();
    answers[0].yes();
    await settle();
    expect(live.size).toBe(1);

    leave(traffic);
    expect(live.size).toBe(0);
  });

  test('is tried again when it fails, but not by a card that was left', async () => {
    const [stays, goes] = [card(), card()];
    stays._onConnected();
    goes._onConnected();
    leave(goes);
    for (const { no } of answers) no();
    await jest.advanceTimersByTimeAsync(3100);
    expect(answers.length).toBe(3);
    leave(stays);
  });
});

describe('The packet log', () => {
  test('goes on by itself when it is opened again, as it was picked', async () => {
    const packets = place('ramses-packet-log-explorer');
    packets._onConnected();
    await settle();
    expect(packets._pollInterval).toBeNull();

    packets._loadMode = 'auto';
    packets._startPolling();
    expect(packets._pollInterval).not.toBeNull();
    leave(packets);
    expect(packets._pollInterval).toBeNull();

    packets.isConnected = true;
    packets._onConnected();
    expect(packets._pollInterval).not.toBeNull();
    leave(packets);
  });

  test('is not read by a card that is gone already', () => {
    const packets = place('ramses-packet-log-explorer');
    packets._loadMode = 'auto';
    leave(packets);
    packets._onConnected();
    expect(packets._pollInterval).toBeNull();
  });
});
