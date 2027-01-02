/**
 * Jest setup file for frontend tests
 */

// Mock TextEncoder/TextDecoder for jsdom
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { TextEncoder, TextDecoder } from 'node:util';
import { jest, beforeEach, afterEach } from '@jest/globals';

globalThis.TextEncoder = TextEncoder;
globalThis.TextDecoder = TextDecoder;

// Serve feature translation files as the deployed panel does. Tests can
// replace fetch when they need a different response.
const realFetch = globalThis.fetch;
globalThis.fetch = async (url) => {
  const match = String(url).match(/features\/([^/]+)\/translations\/([^?]+)\.json/);
  if (match) {
    const [, feature, language] = match;
    try {
      // Resolve against this file, not the process CWD: jest runs from config/.
      const file = new URL(
        `../../custom_components/ramses_extras/features/${feature}/www/${feature}/translations/${language}.json`,
        import.meta.url
      );
      const text = readFileSync(fileURLToPath(file), 'utf8');
      return {
        ok: true,
        json: async () => JSON.parse(text),
        text: async () => text,
      };
    } catch {
      return { ok: false, status: 404, json: async () => ({}), text: async () => '' };
    }
  }
  if (realFetch) return realFetch(url);
  throw new Error(`Unexpected fetch in test: ${url}`);
};

// Mock Home Assistant WebSocket connection
globalThis.WebSocket = class MockWebSocket {
  constructor() {
    this.readyState = 1; // OPEN
    this.onopen = null;
    this.onclose = null;
    this.onmessage = null;
    this.onerror = null;
  }

  send() {
    // Mock send method
  }

  close() {
    this.readyState = 3; // CLOSED
  }
};

// Mock ResizeObserver
globalThis.ResizeObserver = class MockResizeObserver {
  constructor(callback) {
    this.callback = callback;
  }

  observe() {
    // Mock observe
  }

  unobserve() {
    // Mock unobserve
  }

  disconnect() {
    // Mock disconnect
  }
};

// Mock IntersectionObserver
globalThis.IntersectionObserver = class MockIntersectionObserver {
  constructor(callback) {
    this.callback = callback;
  }

  observe() {
    // Mock observe
  }

  unobserve() {
    // Mock unobserve
  }

  disconnect() {
    // Mock disconnect
  }
};

// Mock HTMLElement for testing
globalThis.HTMLElement = class MockHTMLElement {
  constructor() {
    this.shadowRoot = null;
    this.innerHTML = '';
    this.style = document.createElement('div').style;
  }

  attachShadow() {
    this.shadowRoot = {
      innerHTML: '',
      querySelector: () => null,
      querySelectorAll: () => [],
    };
    return this.shadowRoot;
  }
};

// jsdom has the dialog element, but cannot open one.
window.HTMLDialogElement.prototype.showModal ??= function showModal() {
  this.setAttribute('open', '');
};

// Suppress console warnings in tests unless explicitly testing them
const originalWarn = console.warn;
const originalError = console.error;

beforeEach(() => {
  console.warn = jest.fn();
  console.error = jest.fn();
});

afterEach(() => {
  console.warn = originalWarn;
  console.error = originalError;
});
