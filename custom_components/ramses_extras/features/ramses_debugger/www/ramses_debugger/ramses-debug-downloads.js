/**
 * Ramses Debug Downloads - portable diagnostics and raw log extracts.
 *
 * This is a panel contribution of the Ramses Debugger feature. It prepares
 * bug-report artifacts without requiring terminal access to the host:
 * windowed extracts of the Home Assistant and packet logs, and the standard
 * redacted diagnostics of the ramses_cc config entry.
 *
 * @module ramses-debug-downloads
 */

import * as logger from '../../helpers/logger.js';
import { RamsesBaseCard } from '../../helpers/ramses-base-card.js';
import { callWebSocketShared } from '../../helpers/card-services.js';

const PREPARE_DOWNLOAD = 'ramses_extras/ramses_debugger/log/prepare_download';
const LIST_HA_FILES = 'ramses_extras/ramses_debugger/log/list_files';
const LIST_PACKET_FILES = 'ramses_extras/ramses_debugger/packet_log/list_files';

const WINDOWS = [
  [5, 'card.downloads.windows.5m', 'last 5 minutes'],
  [15, 'card.downloads.windows.15m', 'last 15 minutes'],
  [30, 'card.downloads.windows.30m', 'last 30 minutes'],
  [60, 'card.downloads.windows.1h', 'last hour'],
  [120, 'card.downloads.windows.2h', 'last 2 hours'],
  [360, 'card.downloads.windows.6h', 'last 6 hours'],
  [720, 'card.downloads.windows.12h', 'last 12 hours'],
  [1440, 'card.downloads.windows.24h', 'last 24 hours'],
];

/** Download text as a file in the browser. */
export const downloadTextFile = (filename, text, contentType) => {
  const blob = new window.Blob([text], { type: contentType });
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => window.URL.revokeObjectURL(url), 0);
};

const formatBytes = (bytes) => {
  const n = Number(bytes);
  if (!Number.isFinite(n)) return '0 B';
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KiB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MiB`;
};

const errorMessage = (error) =>
  error?.message ||
  error?.error?.message ||
  error?.code ||
  error?.toString?.() ||
  'unknown error';

const STYLE = `
  :host { display: block; width: 100%; min-width: 0; }
  ha-card { display: block; height: auto; }
  .content {
    padding: 16px;
    display: flex;
    flex-direction: column;
    gap: 16px;
    max-width: 980px;
  }
  .privacy {
    padding: 10px 12px;
    border-left: 3px solid var(--warning-color, #c77f00);
    background: var(--secondary-background-color, rgba(0, 0, 0, 0.04));
    border-radius: 4px;
    line-height: 1.4;
  }
  .section {
    border: 1px solid var(--divider-color);
    border-radius: 8px;
    padding: 14px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .section h3 { margin: 0; font-size: var(--ha-font-size-l, 16px); }
  .picker { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .picker select { min-width: 170px; }
  .picker .check { display: inline-flex; align-items: center; gap: 6px; }
  .download-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding-top: 10px;
    border-top: 1px solid var(--divider-color);
  }
  .download-row:first-of-type { border-top: 0; padding-top: 0; }
  .download-row .copy { min-width: 0; flex: 1; }
  .download-row strong { display: block; margin-bottom: 3px; }
  .muted {
    color: var(--secondary-text-color);
    font-size: var(--ha-font-size-s, 13px);
    line-height: 1.35;
  }
  button {
    cursor: pointer;
    border: 1px solid var(--divider-color);
    border-radius: 6px;
    padding: 8px 12px;
    background: var(--primary-background-color);
    color: var(--primary-text-color);
    white-space: nowrap;
  }
  button.primary {
    border-color: var(--primary-color);
    color: var(--primary-color);
    font-weight: 600;
  }
  button:disabled { cursor: default; opacity: 0.45; }
  .status { min-height: 20px; line-height: 1.4; }
  .status.success { color: var(--success-color, #2e7d32); }
  .status.error { color: var(--error-color, #db4437); }
  .status.info { color: var(--secondary-text-color); }
  @media (max-width: 650px) {
    .download-row { align-items: stretch; flex-direction: column; }
    .download-row button { align-self: flex-start; }
  }
`;

/**
 * Feature-owned downloads page for the debugger panel contribution.
 */
class RamsesDebugDownloadsCard extends RamsesBaseCard {
  constructor() {
    super();
    this._windowMinutes = 120;
    this._scrubSecrets = true;
    this._haFiles = null;
    this._packetFiles = null;
    this._diagnosticsEntry = null;
    this._availabilityLoading = false;
    this._busy = null;
    this._status = null;
    this._domInitialized = false;
  }

  getCardSize() {
    return 5;
  }

  static getTagName() {
    return 'ramses-debug-downloads';
  }

  getFeatureName() {
    return 'ramses_debugger';
  }

  getRequiredEntities() {
    return {};
  }

  hasValidConfig() {
    return true;
  }

  validateConfig() {
    return { valid: true, errors: [] };
  }

  _onConnected() {
    void this._refreshAvailability();
  }

  _text(key, fallback, params = {}) {
    const translated = this.t(key, params);
    if (translated) return translated;
    return fallback.replace(/\{(\w+)\}/g, (match, paramKey) =>
      params[paramKey] !== undefined ? params[paramKey] : match,
    );
  }

  _isAdmin() {
    return Boolean(this._hass?.user?.is_admin);
  }

  async _refreshAvailability() {
    if (!this._hass) return;
    if (!this._isAdmin()) {
      this._availabilityLoading = false;
      this._haFiles = [];
      this._packetFiles = [];
      this._diagnosticsEntry = null;
      this._updateDOM();
      return;
    }
    this._availabilityLoading = true;
    this._updateDOM();

    const [haFiles, packetFiles, entries, diagnostics] = await Promise.allSettled([
      callWebSocketShared(
        this._hass,
        { type: LIST_HA_FILES },
        { cacheMs: 1000 },
      ),
      callWebSocketShared(
        this._hass,
        { type: LIST_PACKET_FILES },
        { cacheMs: 1000 },
      ),
      callWebSocketShared(
        this._hass,
        { type: 'config_entries/get', domain: 'ramses_cc' },
        { cacheMs: 1000 },
      ),
      callWebSocketShared(
        this._hass,
        { type: 'diagnostics/get', domain: 'ramses_cc' },
        { cacheMs: 1000 },
      ),
    ]);

    if (haFiles.status === 'fulfilled') {
      this._haFiles = Array.isArray(haFiles.value?.files) ? haFiles.value.files : [];
    } else {
      this._haFiles = [];
      logger.warn('Could not list Home Assistant log files:', haFiles.reason);
    }

    if (packetFiles.status === 'fulfilled') {
      this._packetFiles = Array.isArray(packetFiles.value?.files)
        ? packetFiles.value.files
        : [];
    } else {
      this._packetFiles = [];
      logger.warn('Could not list packet log files:', packetFiles.reason);
    }

    const entryList =
      entries.status === 'fulfilled' && Array.isArray(entries.value) ? entries.value : [];
    const entry = entryList.find((item) => item?.state === 'loaded') || entryList[0] || null;
    const supportsEntryDiagnostics =
      diagnostics.status === 'fulfilled' &&
      diagnostics.value?.handlers?.config_entry === true;
    this._diagnosticsEntry = entry?.entry_id && supportsEntryDiagnostics ? entry : null;
    if (entries.status === 'rejected') {
      logger.warn('Could not list ramses_cc config entries:', entries.reason);
    }
    if (diagnostics.status === 'rejected') {
      logger.warn('Could not query ramses_cc diagnostics:', diagnostics.reason);
    }

    this._availabilityLoading = false;
    this._updateDOM();
  }

  async _downloadLog(source) {
    if (!this._hass || this._busy || !this._isAdmin()) return;
    this._busy = source;
    this._status = {
      kind: 'info',
      text: this._text('card.downloads.preparing', 'Preparing the extract…'),
    };
    this._updateDOM();

    try {
      const result = await callWebSocketShared(
        this._hass,
        {
          type: PREPARE_DOWNLOAD,
          source,
          window_minutes: this._windowMinutes,
          scrub_secrets: this._scrubSecrets,
        },
        { cacheMs: 0 },
      );
      const filename = result?.filename || `${source}-extract.log`;
      const text = String(result?.text ?? '');
      downloadTextFile(
        filename,
        text,
        result?.content_type || 'text/plain;charset=utf-8',
      );

      const size = formatBytes(new window.Blob([text]).size);
      const prepared = this._text(
        'card.downloads.prepared',
        'Downloaded {filename} ({size}).',
        { filename, size },
      );
      const truncated = result?.truncated
        ? ` ${this._text(
            'card.downloads.truncated',
            'The extract was capped; only the newest complete entries are included.',
          )}`
        : '';
      const empty = result?.line_count
        ? ''
        : ` ${this._text(
            'card.downloads.empty',
            'No timestamped lines were found in this window.',
          )}`;
      this._status = { kind: 'success', text: `${prepared}${truncated}${empty}` };
    } catch (error) {
      this._status = {
        kind: 'error',
        text: this._text('card.downloads.failed', 'Download failed: {message}', {
          message: errorMessage(error),
        }),
      };
    } finally {
      this._busy = null;
      this._updateDOM();
    }
  }

  async _downloadDiagnostics() {
    if (!this._hass || this._busy || !this._diagnosticsEntry?.entry_id || !this._isAdmin())
      return;
    const entryId = this._diagnosticsEntry.entry_id;
    this._busy = 'diagnostics';
    this._status = {
      kind: 'info',
      text: this._text('card.downloads.preparing', 'Preparing the extract…'),
    };
    this._updateDOM();

    try {
      const data = await this._hass.callApi(
        'GET',
        `diagnostics/config_entry/${entryId}`,
      );
      const text = typeof data === 'string' ? data : JSON.stringify(data, null, 2);
      const downloadText = `${text}\n`;
      const filename = `config_entry-ramses_cc-${entryId}.json`;
      downloadTextFile(filename, downloadText, 'application/json;charset=utf-8');
      this._status = {
        kind: 'success',
        text: this._text(
          'card.downloads.prepared',
          'Downloaded {filename} ({size}).',
          { filename, size: formatBytes(new window.Blob([downloadText]).size) },
        ),
      };
    } catch (error) {
      this._status = {
        kind: 'error',
        text: this._text('card.downloads.failed', 'Download failed: {message}', {
          message: errorMessage(error),
        }),
      };
    } finally {
      this._busy = null;
      this._updateDOM();
    }
  }

  _filesMeta(files) {
    if (!this._isAdmin()) {
      return this._text(
        'card.downloads.admin_only',
        'Downloads require a Home Assistant administrator account.',
      );
    }
    if (this._availabilityLoading || files === null) {
      return this._text('card.downloads.loading', 'Checking availability…');
    }
    if (!files.length) {
      return this._text('card.downloads.no_file', 'No log file found.');
    }
    return this._text('card.downloads.files_found', '{count} log files found.', {
      count: files.length,
    });
  }

  _diagnosticsMeta() {
    if (!this._isAdmin()) {
      return this._text(
        'card.downloads.admin_only',
        'Downloads require a Home Assistant administrator account.',
      );
    }
    if (this._availabilityLoading) {
      return this._text('card.downloads.loading', 'Checking availability…');
    }
    if (!this._diagnosticsEntry) {
      return this._text(
        'card.downloads.diagnostics_unavailable',
        'No ramses_cc diagnostics are available.',
      );
    }
    return this._diagnosticsEntry.title || 'ramses_cc';
  }

  _renderContent() {
    if (!this._domInitialized) {
      this._initializeDOM();
      this._domInitialized = true;
    }
    this._updateDOM();
  }

  _windowOptions() {
    return WINDOWS.map(
      ([minutes, key, fallback]) =>
        `<option value="${minutes}" ${
          minutes === this._windowMinutes ? 'selected' : ''
        }>${this._text(key, fallback)}</option>`,
    ).join('');
  }

  _initializeDOM() {
    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <ha-card header="${this._config?.name || this._text(
        'card.downloads.title',
        'Diagnostics and downloads',
      )}">
        <div class="content">
          <div class="privacy">
            ${this._text(
              'card.downloads.privacy',
              'Review these files before uploading them publicly. Packet logs contain device IDs; Home Assistant logs can contain entity names, paths and local network details. When enabled, obvious key/value secrets are redacted from log extracts, but the files are not anonymised.',
            )}
          </div>

          <section class="section">
            <h3>${this._text('card.downloads.logs_title', 'Raw log extracts')}</h3>
            <div class="picker">
              <label for="windowSelect">
                ${this._text('card.downloads.window', 'Time window')}
              </label>
              <select id="windowSelect">${this._windowOptions()}</select>
              <label class="check">
                <input id="scrubSecrets" type="checkbox" checked />
                ${this._text(
                  'card.downloads.scrub_secrets',
                  'Redact obvious secrets',
                )}
              </label>
            </div>

            <div class="download-row">
              <div class="copy">
                <strong>${this._text('card.downloads.ha_title', 'Home Assistant log')}</strong>
                <div class="muted">${this._text(
                  'card.downloads.ha_description',
                  'Best for ramses_cc, ramses_extras and integration-level errors.',
                )}</div>
                <div class="muted" id="haMeta"></div>
              </div>
              <button class="primary" id="downloadHa">
                ${this._text('card.downloads.download', 'Download')}
              </button>
            </div>

            <div class="download-row">
              <div class="copy">
                <strong>${this._text('card.downloads.packet_title', 'Ramses packet log')}</strong>
                <div class="muted">${this._text(
                  'card.downloads.packet_description',
                  'Best for upstream ramses_rf protocol, decoding and message-flow reports.',
                )}</div>
                <div class="muted" id="packetMeta"></div>
              </div>
              <button class="primary" id="downloadPacket">
                ${this._text('card.downloads.download', 'Download')}
              </button>
            </div>
          </section>

          <section class="section">
            <h3>${this._text('card.downloads.diagnostics_title', 'Integration diagnostics')}</h3>
            <div class="download-row">
              <div class="copy">
                <strong>${this._text('card.downloads.cc_title', 'ramses_cc diagnostics')}</strong>
                <div class="muted">${this._text(
                  'card.downloads.cc_description',
                  'The standard redacted Home Assistant diagnostics for the ramses_cc config entry.',
                )}</div>
                <div class="muted" id="diagnosticsMeta"></div>
              </div>
              <button class="primary" id="downloadDiagnostics">
                ${this._text('card.downloads.download', 'Download')}
              </button>
            </div>
          </section>

          <div id="status" class="status" role="status" aria-live="polite"></div>
        </div>
      </ha-card>
    `;

    this.shadowRoot.getElementById('windowSelect')?.addEventListener('change', (event) => {
      const minutes = Number(event?.target?.value);
      if (Number.isFinite(minutes) && minutes > 0) {
        this._windowMinutes = minutes;
      }
    });
    this.shadowRoot.getElementById('scrubSecrets')?.addEventListener('change', (event) => {
      this._scrubSecrets = Boolean(event?.target?.checked);
    });
    this.shadowRoot.getElementById('downloadHa')?.addEventListener('click', () => {
      void this._downloadLog('ha_log');
    });
    this.shadowRoot.getElementById('downloadPacket')?.addEventListener('click', () => {
      void this._downloadLog('packet_log');
    });
    this.shadowRoot
      .getElementById('downloadDiagnostics')
      ?.addEventListener('click', () => {
        void this._downloadDiagnostics();
      });
  }

  _updateDOM() {
    if (!this._domInitialized || !this.shadowRoot) return;

    const select = this.shadowRoot.getElementById('windowSelect');
    if (select && select.value !== String(this._windowMinutes)) {
      select.value = String(this._windowMinutes);
    }

    const scrub = this.shadowRoot.getElementById('scrubSecrets');
    if (scrub) {
      scrub.checked = this._scrubSecrets;
    }

    const haMeta = this.shadowRoot.getElementById('haMeta');
    if (haMeta) haMeta.textContent = this._filesMeta(this._haFiles);
    const packetMeta = this.shadowRoot.getElementById('packetMeta');
    if (packetMeta) packetMeta.textContent = this._filesMeta(this._packetFiles);
    const diagnosticsMeta = this.shadowRoot.getElementById('diagnosticsMeta');
    if (diagnosticsMeta) diagnosticsMeta.textContent = this._diagnosticsMeta();

    const downloadHa = this.shadowRoot.getElementById('downloadHa');
    if (downloadHa) {
      downloadHa.disabled = Boolean(this._busy) || !this._isAdmin() || !this._haFiles?.length;
    }
    const downloadPacket = this.shadowRoot.getElementById('downloadPacket');
    if (downloadPacket) {
      downloadPacket.disabled = Boolean(this._busy) || !this._isAdmin() || !this._packetFiles?.length;
    }
    const downloadDiagnostics = this.shadowRoot.getElementById('downloadDiagnostics');
    if (downloadDiagnostics) {
      downloadDiagnostics.disabled = Boolean(this._busy) || !this._isAdmin() || !this._diagnosticsEntry;
    }

    const status = this.shadowRoot.getElementById('status');
    if (status) {
      status.className = `status ${this._status?.kind || ''}`;
      status.textContent = this._status?.text || '';
    }
  }
}

RamsesDebugDownloadsCard.registerElement();
