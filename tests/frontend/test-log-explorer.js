/**
 * Tests for the Log tab of the debugger when there is no log file, as on
 * Home Assistant OS.
 */

import { afterEach, beforeEach, describe, expect, jest, test } from '@jest/globals';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import '../../custom_components/ramses_extras/features/ramses_debugger/www/ramses_debugger/ramses-log-explorer.js';

const LOG = 'ramses_extras/ramses_debugger/log';
const FEATURE =
  '../../custom_components/ramses_extras/features/ramses_debugger/www/ramses_debugger';
const TEXTS = JSON.parse(
  readFileSync(
    fileURLToPath(new URL(`${FEATURE}/translations/en.json`, import.meta.url).href),
    'utf8'
  )
);
const SUPERVISOR = { file_id: 'supervisor', max_lines: 10000 };
const FILE = { file_id: 'home-assistant.log', size: 5 };
const OLD_FILE = { file_id: 'home-assistant.log.old', size: 3 };

/** What the backend answers, by command. */
let answers;
let card;
let asked;

beforeEach(() => {
  jest.useFakeTimers();
  // The answers that all cards share
  delete window.ramsesExtras?._sharedWs;
  asked = [];
  answers = {
    list_files: { base: '/config/home-assistant.log', files: [SUPERVISOR, OLD_FILE] },
    get_tail: { text: 'one\ntwo', start_line: 1, end_line: 2 },
    search: { matches: 1, plain: 'one', blocks: [{ start_line: 1, end_line: 1, lines: ['one'] }] },
    get_lines: { lines: ['two'] },
  };
});

afterEach(() => {
  jest.useRealTimers();
});

const el = (id) => card.shadowRoot.getElementById(id);
const settle = () => jest.advanceTimersByTimeAsync(1100);
const askedFor = (command) =>
  asked.filter(({ type }) => type === `${LOG}/${command}`).map(({ type: _, ...msg }) => msg);

/** Open the tab, with its real page and texts. */
const open = async ({ components = ['hassio'] } = {}) => {
  card = new (customElements.get('ramses-log-explorer'))();
  const page = document.createElement('div');
  page.getElementById = (id) => page.querySelector(`#${id}`);
  card.shadowRoot = page;
  card._config = card.getDefaultConfig();
  card.t = (key, params = {}) =>
    String(key.split('.').reduce((value, part) => value?.[part], TEXTS) ?? '').replace(
      /\{(\w+)\}/g,
      (_, name) => params[name]
    );
  card._hass = {
    config: { components },
    callWS: jest.fn(async (msg) => {
      asked.push(msg);
      const answer = answers[msg.type.split('/').pop()];
      if (answer instanceof Error) {
        throw answer;
      }
      return answer;
    }),
  };
  card.render = () => card._renderContent();
  card._onConnected();
  await settle();
};
const choose = async (fileId) => {
  el('fileSelect').value = fileId;
  el('fileSelect').dispatchEvent(new Event('change'));
  await settle();
};
const showRestarts = async (on) => {
  el('restartsToggle').checked = on;
  el('restartsToggle').dispatchEvent(new Event('change'));
  await settle();
};

describe('Without a log file, on Home Assistant OS', () => {
  test('the log of the Supervisor is shown, and what it is', async () => {
    await open();
    expect(askedFor('get_tail').at(-1).file_id).toBe('supervisor');
    expect(el('fileSelect').selectedOptions[0].textContent).toBe('Supervisor log');
    expect(el('basePathDiv').textContent).toBe(
      'Home Assistant writes no log file here. From the last 10000 lines of the Supervisor log, these are of Ramses RF and Ramses Extras.'
    );
    expect(el('searchNote').textContent).toContain('these lines');
    expect(el('howToDiv').style.display).toBe('none');
  });

  test('an older file can still be read, and is not called the Supervisor log', async () => {
    await open();
    await choose('home-assistant.log.old');
    expect(askedFor('get_tail').at(-1).file_id).toBe('home-assistant.log.old');
    expect(el('basePathDiv').textContent).toBe('base: /config/home-assistant.log');
    expect(el('searchNote').textContent).toContain('full file');
    expect(el('restartsLabel').style.display).toBe('none');
  });

  test('it says how to turn the file on when the Supervisor does not answer', async () => {
    answers.get_tail = new Error('The Supervisor did not give the log in time');
    await open();
    expect(el('errorMsg').textContent).toContain('The Supervisor did not give the log in time');
    expect(el('basePathDiv').textContent).toBe(
      'There is no log file at /config/home-assistant.log.'
    );
    expect(el('howToDiv').style.display).toBe('');
    expect(el('howToDiv').textContent).toContain('ha core options --duplicate-log-file=true');

    answers.get_tail = { text: 'one', start_line: 1, end_line: 1 };
    el('refreshTail').click();
    await settle();
    expect(el('errorMsg').style.display).toBe('none');
    expect(el('howToDiv').style.display).toBe('none');
  });

  test('it says how to turn the file on when there is nothing to read', async () => {
    answers.list_files.files = [];
    await open();
    expect(el('basePathDiv').textContent).toBe(
      'There is no log file at /config/home-assistant.log.'
    );
    expect(el('howToDiv').style.display).toBe('');
    expect(askedFor('get_tail')).toEqual([]);
  });
});

describe('The restarts of Home Assistant', () => {
  test('are only there when asked for, and then in all that is read', async () => {
    await open();
    expect(el('restartsLabel').style.display).toBe('flex');
    expect(el('restartsToggle').checked).toBe(false);

    await showRestarts(true);
    expect(askedFor('get_tail').at(-1)).toMatchObject({
      file_id: 'supervisor_restarts',
      held: true,
    });
    el('searchQuery').value = 'one';
    el('runSearch').click();
    await settle();
    expect(askedFor('search').at(-1).file_id).toBe('supervisor_restarts');
    el('searchResults').querySelector('.r-xtrs-log-xp-expand-after').click();
    await settle();
    expect(askedFor('get_lines').at(-1).file_id).toBe('supervisor_restarts');

    // The lines have other numbers without them, so the result is made again
    await showRestarts(false);
    expect(askedFor('get_tail').at(-1).file_id).toBe('supervisor');
    expect(askedFor('search').at(-1).file_id).toBe('supervisor');
  });

  test('are not asked for from a file', async () => {
    await open();
    await showRestarts(true);
    await choose('home-assistant.log.old');
    expect(askedFor('get_tail').at(-1).file_id).toBe('home-assistant.log.old');
  });

  test('stand out', async () => {
    answers.get_tail.text = 'one\n===== Home Assistant started =====';
    await open();
    const marked = [...el('tailPre').querySelectorAll('.r-xtrs-log-xp-hl-restart')];
    expect(marked.map((line) => line.textContent)).toEqual(['===== Home Assistant started =====']);
  });
});

describe('With a log file', () => {
  test('all is as it was', async () => {
    answers.list_files.files = [FILE];
    await open();
    expect(askedFor('get_tail').at(-1).file_id).toBe('home-assistant.log');
    expect(el('basePathDiv').textContent).toBe('base: /config/home-assistant.log');
    expect(el('searchNote').textContent).toContain('full file');
    expect(el('restartsLabel').style.display).toBe('none');
    expect(el('howToDiv').style.display).toBe('none');
  });
});

test('Without the Supervisor only its commands are left out', async () => {
  answers.list_files.files = [];
  await open({ components: [] });
  expect(el('basePathDiv').textContent).toBe(
    'There is no log file at /config/home-assistant.log. Its path can be changed in the settings of the Ramses Debugger.'
  );
  expect(el('howToDiv').style.display).toBe('none');
});

test('Lines before a result keep their numbers when the oldest are gone', async () => {
  const block = { start_line: 15, end_line: 15, lines: ['match'] };
  answers.search = { matches: 1, plain: 'match', blocks: [block] };
  answers.get_lines = { lines: ['thirteen', 'fourteen'] };
  await open();
  el('searchQuery').value = 'match';
  el('runSearch').click();
  await settle();
  el('searchResults').querySelector('.r-xtrs-log-xp-expand-before').click();
  await settle();
  expect(askedFor('get_lines')).toEqual([{ file_id: 'supervisor', start_line: 5, end_line: 14 }]);
  const lines = [...el('searchResults').querySelectorAll('[data-line]')];
  expect(lines.slice(0, 2).map((line) => [line.dataset.line, line.textContent.trim()])).toEqual([
    ['13', 'thirteen'],
    ['14', 'fourteen'],
  ]);
});

test('Only moving over the tail keeps to the lines that were read', async () => {
  await open();
  for (const [button, held] of [
    ['tailUp', true],
    ['tailDown', true],
    ['refreshTail', false],
  ]) {
    el(button).click();
    await settle();
    expect(askedFor('get_tail').at(-1).held).toBe(held);
  }
});
