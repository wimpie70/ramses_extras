/**
 * Thin Device Simulator section card.
 *
 * A section owns only rendering and DOM binding. Shared state, websocket
 * commands and backend subscriptions live in the feature-local store.
 */

import { RamsesBaseCard } from "../../../helpers/ramses-base-card.js";
import { bindSimulatorEvents } from "./bindings.js";
import { getSimulatorStore } from "./simulator-store.js";
import { CARD_STYLE } from "./styles.js";
import { SCENARIO_LOAD_PROFILE } from "./constants.js";

export class DeviceSimulatorSectionCard extends RamsesBaseCard {
  constructor(section, builder) {
    super();
    this._section = section;
    this._builder = builder;
    this._store = getSimulatorStore();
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

  getDefaultConfig() {
    return { hide_frame: false };
  }

  set hass(hass) {
    super.hass = hass;
    this._store.setHass(hass);
  }

  get hass() {
    return this._hass;
  }

  connectedCallback() {
    // Attach before the base card finishes its backend-readiness latch. The
    // next simulator section can then take over the shared subscriptions
    // without a stop/start cycle during panel navigation.
    this._connectSimulatorStore();
    return super.connectedCallback();
  }

  _connectSimulatorStore() {
    this._storeUnsubscribe ??= this._store.subscribe(() => {
      if (this.isConnected) this._scheduleRender();
    });
    this._store.attach(this, this._hass);
    this._store._setTab(this._section);
  }

  _onConnected() {
    // The base card resolves its readiness latch asynchronously. A section
    // may already have been replaced by the next simulator page by then.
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

  _renderContent() {
    const body = `<div class="content active" data-content="${this._section}">
      ${this._builder(this._store)}
    </div>`;
    this.shadowRoot.innerHTML = `
      <style>${CARD_STYLE}</style>
      ${this._config?.hide_frame ? body : `<ha-card>${body}</ha-card>`}
    `;
    bindSimulatorEvents(this.shadowRoot, this._store, {
      updateLoaderStatus: () => this._updateLoaderStatusUI(),
    });
    this._updateLoaderStatusUI();
  }

  /** Keep loader buttons responsive without re-rendering the YAML textarea. */
  _updateLoaderStatusUI() {
    if (!this.shadowRoot || this._section !== "profiles") return;
    const card = this.shadowRoot.querySelector('[data-card="profile-loader"]');
    if (!card) return;
    const params = this._store._scenarioParams[SCENARIO_LOAD_PROFILE] || {};
    const hasYaml = Boolean((params.profile_yaml || "").trim());
    const conflicts = this._store._scenarioConflicts(SCENARIO_LOAD_PROFILE);

    const importBtn = card.querySelector(
      `[data-action='start-scenario'][data-scenario-id='${SCENARIO_LOAD_PROFILE}']`,
    );
    if (importBtn) {
      importBtn.disabled = !hasYaml || conflicts.length > 0;
    }

    const resetBtn = card.querySelector("[data-action='reset-loader']");
    if (resetBtn) {
      resetBtn.disabled = !hasYaml;
    }

    const chip = card.querySelector("[data-loader-chip]");
    if (chip) {
      chip.textContent = hasYaml ? "Ready" : "Awaiting YAML";
      chip.classList.remove("profile", "muted");
      chip.classList.add(hasYaml ? "profile" : "muted");
    }
  }
}
