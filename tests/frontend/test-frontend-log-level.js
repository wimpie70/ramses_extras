/** Tests for applying backend-provided frontend log levels. */

import { afterEach, describe, expect, jest, test } from '@jest/globals';

import {
  applyFrontendLogLevel,
  debug,
} from '../../custom_components/ramses_extras/framework/www/logger.js';

afterEach(() => {
  delete window.ramsesExtras;
  jest.restoreAllMocks();
});

describe('applyFrontendLogLevel', () => {
  test('applies the websocket-provided debug level', () => {
    window.ramsesExtras = {};

    applyFrontendLogLevel({ frontend_log_level: 'debug', debug_mode: true });

    expect(window.ramsesExtras.frontendLogLevel).toBe('debug');
    expect(window.ramsesExtras.debug).toBe(true);
  });

  test('applies the websocket-provided info level', () => {
    window.ramsesExtras = { frontendLogLevel: 'debug', debug: true };

    applyFrontendLogLevel({ frontend_log_level: 'info', debug_mode: false });

    expect(window.ramsesExtras.frontendLogLevel).toBe('info');
    expect(window.ramsesExtras.debug).toBe(false);
  });

  test('keeps supporting the legacy debug flag', () => {
    window.ramsesExtras = {};

    applyFrontendLogLevel({ debug_mode: true });

    expect(window.ramsesExtras.frontendLogLevel).toBe('debug');
    expect(window.ramsesExtras.debug).toBe(true);
  });

  test('legacy false clears a previous debug level', () => {
    window.ramsesExtras = { frontendLogLevel: 'debug', debug: true };

    applyFrontendLogLevel({ debug_mode: false });

    expect(window.ramsesExtras.frontendLogLevel).toBe('info');
    expect(window.ramsesExtras.debug).toBe(false);
  });

  test('debug messages are shown only after debug is applied', () => {
    const log = jest.spyOn(console, 'log').mockImplementation(() => {});
    window.ramsesExtras = {};

    debug('before');
    applyFrontendLogLevel({ frontend_log_level: 'debug' });
    debug('after');

    expect(log.mock.calls).toEqual([['after']]);
  });
});
