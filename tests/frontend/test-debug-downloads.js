/**
 * Tests for the debugger's downloads page: availability checks, windowed log
 * extraction requests, browser downloads and ramses_cc diagnostics.
 */

import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import '../../custom_components/ramses_extras/features/ramses_debugger/www/ramses_debugger/ramses-debug-downloads.js';

const FEATURE =
  '../../custom_components/ramses_extras/features/ramses_debugger/www/ramses_debugger';
const TEXTS = JSON.parse(
  readFileSync(
    fileURLToPath(new URL(`${FEATURE}/translations/en.json`, import.meta.url).href),
    'utf8'
  )
);

const HA_FILES = 'ramses_extras/ramses_debugger/log/list_files';
const PACKET_FILES = 'ramses_extras/ramses_debugger/packet_log/list_files';
const PREPARE = 'ramses_extras/ramses_debugger/log/prepare_download';

let asked;
let answers;
let apiAnswers;
let card;
let hass;
let originalCreateObjectURL;
let originalRevokeObjectURL;

beforeEach(() => {
  jest.useFakeTimers();
  delete window.ramsesExtras?._sharedWs;
  asked = [];
  apiAnswers = [];
  answers = {
    [HA_FILES]: { files: [{ file_id: 'home-assistant.log' }] },
    [PACKET_FILES]: { files: [{ file_id: 'packet_log.log' }] },
    'config_entries/get': [{ entry_id: 'cc-entry', title: 'Ramses CC' }],
    'diagnostics/get': { handlers: { config_entry: true } },
    [PREPARE]: {
      filename: 'home-assistant-last-2h.log',
      content_type: 'text/plain;charset=utf-8',
      text: 'prepared log\n',
      line_count: 1,
      truncated: false,
    },
  };

  originalCreateObjectURL = URL.createObjectURL;
  originalRevokeObjectURL = URL.revokeObjectURL;
  URL.createObjectURL = jest.fn(() => 'blob:download');
  URL.revokeObjectURL = jest.fn();
});

afterEach(() => {
  if (originalCreateObjectURL) URL.createObjectURL = originalCreateObjectURL;
  else delete URL.createObjectURL;
  if (originalRevokeObjectURL) URL.revokeObjectURL = originalRevokeObjectURL;
  else delete URL.revokeObjectURL;
  jest.useRealTimers();
});

const el = (id) => card.shadowRoot.getElementById(id);
const settle = async () => {
  for (let n = 0; n < 10; n += 1) {
    await Promise.resolve();
  }
  await jest.advanceTimersByTimeAsync(0);
};
const askedFor = (type) => asked.filter((msg) => msg.type === type);

const blobText = (blob) =>
  new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsText(blob);
  });

const open = async () => {
  card = new (customElements.get('ramses-debug-downloads'))();
  const page = document.createElement('div');
  page.getElementById = (id) => page.querySelector(`#${id}`);
  card.shadowRoot = page;
  card._config = card.getDefaultConfig();
  card.t = (key, params = {}) =>
    String(key.split('.').reduce((value, part) => value?.[part], TEXTS) ?? '').replace(
      /\{(\w+)\}/g,
      (_, name) => params[name]
    );
  hass = {
    connected: true,
    user: { is_admin: true },
    config: { state: 'RUNNING' },
    callWS: jest.fn(async (msg) => {
      asked.push(msg);
      const answer = answers[msg.type];
      if (answer instanceof Error) throw answer;
      return answer ?? {};
    }),
    callApi: jest.fn(async (method, path) => {
      apiAnswers.push([method, path]);
      return { diagnostics: { nested: true } };
    }),
  };
  card._hass = hass;
  card.render = () => card._renderContent();
  card.render();
  card._onConnected();
  await settle();
};

describe('availability', () => {
  test('checks both log kinds and the redacted ramses_cc diagnostics', async () => {
    await open();

    expect(askedFor(HA_FILES)).toHaveLength(1);
    expect(askedFor(PACKET_FILES)).toHaveLength(1);
    expect(askedFor('config_entries/get')).toEqual([
      { type: 'config_entries/get', domain: 'ramses_cc' },
    ]);
    expect(askedFor('diagnostics/get')).toEqual([{ type: 'diagnostics/get', domain: 'ramses_cc' }]);
    expect(el('downloadHa').disabled).toBe(false);
    expect(el('downloadPacket').disabled).toBe(false);
    expect(el('downloadDiagnostics').disabled).toBe(false);
    expect(el('diagnosticsMeta').textContent).toBe('Ramses CC');
  });

  test('disables downloads for files or diagnostics that are not there', async () => {
    answers[PACKET_FILES] = { files: [] };
    answers['diagnostics/get'] = { handlers: { config_entry: false } };
    await open();

    expect(el('downloadHa').disabled).toBe(false);
    expect(el('downloadPacket').disabled).toBe(true);
    expect(el('downloadDiagnostics').disabled).toBe(true);
    expect(el('packetMeta').textContent).toBe('No log file found.');
    expect(el('diagnosticsMeta').textContent).toBe('No ramses_cc diagnostics are available.');
  });

  test('does not ask for or offer downloads to a non-administrator', async () => {
    await open();
    hass.user.is_admin = false;
    asked.length = 0;
    await card._refreshAvailability();

    expect(asked).toEqual([]);
    expect(el('downloadHa').disabled).toBe(true);
    expect(el('downloadPacket').disabled).toBe(true);
    expect(el('downloadDiagnostics').disabled).toBe(true);
    expect(el('haMeta').textContent).toBe(
      'Downloads require a Home Assistant administrator account.'
    );
  });
});

describe('windowed log downloads', () => {
  test('prepares and downloads a raw Home Assistant log extract', async () => {
    await open();
    el('downloadHa').click();
    await settle();

    expect(askedFor(PREPARE)).toEqual([
      {
        type: PREPARE,
        source: 'ha_log',
        window_minutes: 120,
        scrub_secrets: true,
      },
    ]);
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1);
    const blob = URL.createObjectURL.mock.calls[0][0];
    expect(blob.type).toBe('text/plain;charset=utf-8');
    await expect(blobText(blob)).resolves.toBe('prepared log\n');
    expect(el('status').textContent).toContain('home-assistant-last-2h.log');
  });

  test('uses the picked window for packet-log extraction', async () => {
    await open();
    el('windowSelect').value = '360';
    el('windowSelect').dispatchEvent(new Event('change'));
    el('scrubSecrets').checked = false;
    el('scrubSecrets').dispatchEvent(new Event('change'));
    el('downloadPacket').click();
    await settle();

    expect(askedFor(PREPARE).at(-1)).toEqual({
      type: PREPARE,
      source: 'packet_log',
      window_minutes: 360,
      scrub_secrets: false,
    });
  });

  test('shows extraction failure instead of downloading', async () => {
    answers[PREPARE] = new Error('backend exploded');
    await open();
    el('downloadHa').click();
    await settle();

    expect(URL.createObjectURL).not.toHaveBeenCalled();
    expect(el('status').textContent).toBe('Download failed: backend exploded');
  });
});

describe('ramses_cc diagnostics', () => {
  test('downloads the standard redacted config-entry diagnostics', async () => {
    await open();
    el('downloadDiagnostics').click();
    await settle();

    expect(apiAnswers).toEqual([['GET', 'diagnostics/config_entry/cc-entry']]);
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1);
    const blob = URL.createObjectURL.mock.calls[0][0];
    expect(blob.type).toBe('application/json;charset=utf-8');
    await expect(blobText(blob)).resolves.toContain('"nested": true');
    expect(el('status').textContent).toContain('config_entry-ramses_cc-cc-entry.json');
  });
});
