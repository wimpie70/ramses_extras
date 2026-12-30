/**
 * Standalone Device Simulator card.
 *
 * The wrapper owns the simulator tab bar and composes the same thin section
 * cards that the unified panel mounts directly. Shared simulator state and
 * backend subscriptions live in the feature-local store.
 */

import { RamsesBaseCard } from "../../helpers/ramses-base-card.js";
import { CARD_STYLE } from "./card/styles.js";
import { getSimulatorStore } from "./card/simulator-store.js";
import "./device-simulator-profiles-card.js";
import "./device-simulator-scenarios-card.js";
import "./device-simulator-options-card.js";
import "./device-simulator-devices-card.js";
import "./device-simulator-events-card.js";

const SECTIONS = {
  profiles: { label: "Profiles", element: "device-simulator-profiles-card" },
  scenarios: { label: "Scenarios", element: "device-simulator-scenarios-card" },
  options: { label: "Options", element: "device-simulator-options-card" },
  devices: { label: "Devices", element: "device-simulator-devices-card" },
  events: { label: "Events", element: "device-simulator-events-card" },
};

class DeviceSimulatorCard extends RamsesBaseCard {
  constructor() {
    super();
    this._store = getSimulatorStore();
    this._tab = "profiles";
  }

  getCardSize() {
    return 6;
  }

  getFeatureName() {
    return "device_simulator";
  }

  hasValidConfig() {
    return true;
  }

  static getCardInfo() {
    return {
      type: "device-simulator-card",
      name: "Device Simulator",
      description: "Control and monitor the Ramses device simulator",
      preview: true,
      documentationURL: "https://github.com/wimpie70/ramses_extras",
    };
  }

  static getStubConfig() {
    return {
      type: `custom:${this.getTagName()}`,
      layout_options: {
        grid_columns: 200,
        rows: 1,
      },
    };
  }

  setConfig(config) {
    super.setConfig(config);
    const tab = this._config?.simulator_tab;
    if (!tab || !SECTIONS[tab] || tab === this._tab) return;
    this._tab = tab;
    if (!this.isConnected) return;
    this._store._setTab(tab);
    this._renderSection();
    this._syncShell();
  }

  set hass(hass) {
    super.hass = hass;
    this._store.setHass(hass);
    const slot = this.shadowRoot?.getElementById("simulator-section-slot");
    if (slot?.firstElementChild) slot.firstElementChild.hass = hass;
  }

  get hass() {
    return this._hass;
  }

  connectedCallback() {
    // Attach immediately so composed section switches do not stop the shared
    // backend layer while the base card finishes its readiness latch.
    this._connectSimulatorStore();
    return super.connectedCallback();
  }

  _connectSimulatorStore() {
    this._storeUnsubscribe ??= this._store.subscribe(() => this._syncShell());
    this._store.attach(this, this._hass);
    this._store._setTab(this._tab);
  }

  _onConnected() {
    // The readiness latch can finish after the standalone card was removed.
    if (!this.isConnected) return;
    this._connectSimulatorStore();
  }

  _onDisconnected() {
    this._store.detach(this);
    if (this._storeUnsubscribe) {
      this._storeUnsubscribe();
      this._storeUnsubscribe = null;
    }
  }

  _setTab(tab) {
    if (!SECTIONS[tab]) return;
    this._tab = tab;
    this._store._setTab(tab);
    this._renderSection();
    this._syncShell();
  }

  _renderContent() {
    this.shadowRoot.innerHTML = `
      <style>${CARD_STYLE}</style>
      <ha-card>
        <div id="simulator-warning" style="display:none; background-color: var(--warning-color); color: var(--warning-color-text); padding: 12px; border-radius: 4px; margin-bottom: 12px; font-size: 0.9em; align-items: center; gap: 8px;">
          <span>⚠️</span>
          <span><strong>System initializing</strong> — Please wait before using discovery or other buttons</span>
        </div>
        <div class="header">
          <div style="display: flex; flex-direction: column; gap: 2px;">
            <div class="title">🔌 ${this._config?.title || "Device Simulator"}</div>
            <div id="simulator-profile" style="font-size: 0.8em; color: var(--secondary-text-color); display:none;"></div>
          </div>
          <div id="simulator-badge" class="badge">Idle</div>
        </div>
        <div class="tabs" ${this._config?.hide_tabs ? "hidden" : ""}>
          ${Object.entries(SECTIONS).map(([id, section]) =>
            `<div class="tab" data-tab="${id}">${section.label}</div>`,
          ).join("")}
        </div>
        <div id="simulator-section-slot"></div>
      </ha-card>
    `;
    this.shadowRoot.querySelectorAll(".tab").forEach((tab) => {
      tab.addEventListener("click", () => this._setTab(tab.dataset.tab));
    });
    this._renderSection();
    this._syncShell();
  }

  /** Mount the section card of the open standalone tab. */
  _renderSection() {
    const slot = this.shadowRoot?.getElementById("simulator-section-slot");
    const section = SECTIONS[this._tab];
    if (!slot || !section) return;
    const child = document.createElement(section.element);
    child.setConfig({ hide_frame: true });
    slot.replaceChildren(child);
    child.hass = this._hass;
  }

  /** Synchronize the small standalone header without re-rendering sections. */
  _syncShell() {
    if (!this.shadowRoot) return;
    const store = this._store;
    const warning = this.shadowRoot.getElementById("simulator-warning");
    if (warning) warning.style.display = store._ready ? "none" : "flex";

    const profile = this.shadowRoot.getElementById("simulator-profile");
    if (profile) {
      profile.style.display = store._activeProfile ? "block" : "none";
      profile.innerHTML = store._activeProfile
        ? `Profile: <strong>${store._activeProfile}</strong>`
        : "";
    }

    const hasRunning = store._runningScenarios.length > 0;
    const emittingNow = store._emissionsActive && store._autoAnswer;
    const enabledCount = store._devices.filter((device) => device.enabled).length;
    const badge = this.shadowRoot.getElementById("simulator-badge");
    if (badge) {
      badge.className = `badge ${hasRunning ? "running" : emittingNow ? "active" : ""}`;
      badge.textContent = hasRunning
        ? "Running"
        : emittingNow
          ? `${enabledCount} emitting`
          : store._devices.length > 0
            ? `${enabledCount} silent`
            : "Idle";
      badge.title = hasRunning
        ? `Running: ${store._runningScenarios.join(", ")}`
        : emittingNow
          ? `${enabledCount} device(s) emitting`
          : store._emissionsActive && !store._autoAnswer
            ? "Devices loaded but auto-answer is off — silent"
            : store._devices.length > 0
              ? "Devices loaded, emissions idle"
              : "No active devices";
    }

    this.shadowRoot.querySelectorAll(".tab").forEach((tab) => {
      tab.classList.toggle("active", tab.dataset.tab === this._tab);
    });
  }
}

DeviceSimulatorCard.register();
