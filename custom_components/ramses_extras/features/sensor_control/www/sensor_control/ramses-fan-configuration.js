/**
 * Fan-centric FAN Configuration workspace.
 *
 * The workspace presents fan and task selection as local UI state. It drives
 * the feature-owned Home Assistant options flow underneath, so schemas,
 * validation and writes remain backend-owned and the existing options flow
 * remains available as fallback.
 *
 * @module ramses-fan-configuration
 */

import {
  refreshFanParameters,
  setFanParameter,
} from "../../helpers/card-services.js";
import {
  DEVICE_SETTINGS_STYLE,
  mountDescribedDeviceSettings,
} from "../../helpers/described-device-settings.js";
import { ensureHaForm, initialData } from "../../helpers/ha-forms.js";
import {
  DEFAULT_GROUP,
  FAN_CONFIGURATION_SECTION,
  FanConfigurationFlow,
  fieldOf,
  OPEN_SETTINGS_EVENT,
  optionsOf,
} from "./fan-configuration-flow.js";

const CONTROL_FEATURES = [
  {
    featureId: "temp_control",
    section: "feature_temp_control",
    label: "Temperature Control",
    shortLabel: "Temperature",
  },
  {
    featureId: "humidity_control",
    section: "feature_humidity_control",
    label: "Humidity Control",
    shortLabel: "Humidity",
  },
  {
    featureId: "co2_control",
    section: "feature_co2_control",
    label: "CO2 Control",
    shortLabel: "CO2",
  },
];
const LOCAL_TABS = [
  { value: "controls", label: "Controls" },
  { value: "parameters", label: "Device parameters" },
];
const LOCAL_TAB_IDS = new Set(LOCAL_TABS.map(({ value }) => value));
const SETTINGS_WS = "ramses_extras/ramses_rf_ui/settings";

const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"]/g,
    (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[char],
  );

const humanize = (value) =>
  String(value ?? "")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());

const stable = (value) => {
  if (Array.isArray(value)) return value.map(stable);
  if (!value || typeof value !== "object") return value;
  return Object.fromEntries(
    Object.keys(value)
      .sort()
      .map((key) => [key, stable(value[key])]),
  );
};
const sameData = (one, other) =>
  JSON.stringify(stable(one)) === JSON.stringify(stable(other));
const clone = (value) => JSON.parse(JSON.stringify(value ?? {}));

const STYLE = `
  :host { display: block; width: 100%; min-width: 0; }
  ha-card { display: block; height: auto; }
  .content {
    box-sizing: border-box; max-width: 1100px; padding: 16px;
    display: flex; flex-direction: column; gap: 14px;
  }
  .content.embedded { max-width: none; padding: 0; }
  .head {
    display: flex; align-items: end; gap: 16px; flex-wrap: wrap;
    scroll-margin-top: calc(var(--gateway-bar, 0px) + 8px);
  }
  .head h2, .head .space { flex: 1 1 260px; margin: 0; font-size: 22px; font-weight: 400; }
  label.fan { display: flex; flex-direction: column; gap: 4px; min-width: 240px; }
  label.fan span, .group-title { color: var(--secondary-text-color); font-size: 13px; }
  select, button {
    font: inherit; color: var(--primary-text-color);
  }
  select {
    min-height: 38px; border: 1px solid var(--divider-color); border-radius: 6px;
    background: var(--card-background-color); padding: 0 8px;
  }
  .tabs { display: flex; gap: 4px; flex-wrap: wrap; border-bottom: 1px solid var(--divider-color); }
  .tabs button {
    border: 0; border-bottom: 2px solid transparent; border-radius: 0;
    background: none; padding: 10px 12px; cursor: pointer;
    color: var(--secondary-text-color);
  }
  .tabs button.on { color: var(--primary-color); border-bottom-color: var(--primary-color); }
  .controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .control-links {
    position: sticky; top: var(--gateway-bar, 0px); z-index: 4;
    margin: -2px 0 0; padding: 8px 0; row-gap: 6px;
    background: var(--card-background-color, var(--primary-background-color));
    border-bottom: 1px solid var(--divider-color);
    box-shadow: 0 10px 10px -10px rgba(0, 0, 0, .5);
  }
  .controls span { color: var(--secondary-text-color); font-size: 14px; }
  .controls button, .object-actions button, .form-actions button {
    border: 1px solid var(--divider-color); border-radius: 6px;
    background: var(--secondary-background-color, rgba(0,0,0,.04));
    padding: 7px 10px; cursor: pointer;
  }
  .controls button { padding: 5px 8px; font-size: 13px; }
  .scroll-top { margin-left: auto; display: inline-flex; align-items: center; justify-content: center; }
  .scroll-top svg { display: block; width: 16px; height: 16px; fill: currentColor; }
  button:disabled { opacity: .45; cursor: default; }
  .description {
    color: var(--secondary-text-color); line-height: 1.45;
    white-space: pre-wrap;
  }
  .error, .notice, .empty {
    margin: 0; padding: 10px 12px; border-radius: 6px;
  }
  .error { color: var(--error-color, #db4437); background: rgba(219, 68, 55, .08); }
  .notice { color: var(--success-color, #2d7d32); background: rgba(45, 125, 50, .08); }
  .empty { color: var(--secondary-text-color); }
  .collection { display: flex; flex-direction: column; gap: 8px; }
  .collection-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
  .collection-head h3 { margin: 0; font-size: 17px; font-weight: 500; }
  .object-row {
    display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 10px;
    align-items: center; padding: 9px 0;
    border-top: 1px solid var(--divider-color);
  }
  .object-row .id { overflow-wrap: anywhere; font-weight: 500; }
  .object-actions { display: flex; gap: 6px; }
  .confirm-actions, .form-actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 14px; }
  .form-actions[hidden] { display: none; }
  .confirm-actions button:first-child, .form-actions .save {
    background: var(--primary-color); border-color: var(--primary-color);
    color: var(--text-primary-color, white);
  }
  .field-errors { color: var(--error-color, #db4437); margin: 8px 0 0; }
  .field-errors ul { margin: 4px 0 0; padding-inline-start: 20px; }
  .dirty-note { align-self: center; color: var(--warning-color, #c77f00); font-size: 14px; }
  .device-setting-feature { scroll-margin-top: calc(var(--gateway-bar, 0px) + 60px); }
  .device-setting-feature.deep-target { box-shadow: inset 3px 0 var(--primary-color); padding-left: 8px; }
  .parameter-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
  .parameter-head h3 { margin: 0; font-size: 17px; font-weight: 500; }
  .parameter-head p { flex-basis: 100%; margin: 0; color: var(--secondary-text-color); }
  .parameter-list { display: flex; flex-direction: column; }
  .parameter-row {
    display: grid; grid-template-columns: minmax(180px, 1fr) minmax(180px, auto); gap: 10px;
    align-items: center; padding: 9px 0; border-top: 1px solid var(--divider-color);
  }
  .parameter-row .name { font-weight: 500; overflow-wrap: anywhere; }
  .parameter-row .unit { display: block; color: var(--secondary-text-color); font-size: 13px; }
  .parameter-input { display: flex; align-items: center; gap: 6px; justify-content: end; }
  .parameter-input input {
    box-sizing: border-box; width: 110px; min-height: 36px; font: inherit;
    color: var(--primary-text-color); background: var(--card-background-color);
    border: 1px solid var(--divider-color); border-radius: 6px; padding: 0 8px;
  }
  .parameter-row.loading input, .parameter-row.loading button { opacity: .55; }
  .parameter-row.success { box-shadow: inset 3px 0 var(--success-color, #2d7d32); }
  .parameter-row.failed { box-shadow: inset 3px 0 var(--error-color, #db4437); }
  .parameter-status { min-width: 32px; color: var(--secondary-text-color); font-size: 12px; }
  .parameter-row.failed .parameter-status { color: var(--error-color, #db4437); }
  ${DEVICE_SETTINGS_STYLE}
  @media (max-width: 640px) {
    .content { padding: 12px; }
    .head { align-items: stretch; flex-direction: column; }
    label.fan { min-width: 0; }
    .object-row { grid-template-columns: minmax(0, 1fr); }
  }
`;

/** The custom element the unified panel mounts for the workspace. */
export class RamsesFanConfiguration extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
    this._flow = null;
    this._state = null;
    this._data = {};
    this._initial = {};
    this._dirty = false;
    this._busy = false;
    this._error = null;
    this._notice = null;
    this._started = false;
    this._sequence = 0;
    this._resume = null;
    this._fanId = null;
    this._group = null;
    this._pendingLocalTab = null;
    this._controlSettings = null;
    this._controlData = {};
    this._controlInitial = {};
    this._controlErrors = {};
    this._controlDirty = false;
    this._controlBusy = false;
    this._controlLoading = false;
    this._controlLoadError = null;
    this._controlFan = null;
    this._controlSequence = 0;
    this._controlFocus = null;
    this._pendingTargetFan = null;
    this._parameterSchema = null;
    this._parameterFan = null;
    this._parameterLoading = false;
    this._parameterLoadError = null;
    this._parameterSequence = 0;
    this._disconnectTimer = null;
  }

  setConfig(config) {
    this._config = config ?? {};
  }

  set hass(hass) {
    if (!hass) return;
    const previous = this._hass;
    this._hass = hass;
    if (!this._started) this._start();
    else if (
      this._activeGroup() === "parameters" &&
      previous?.states !== hass.states
    )
      this._syncParameterStates(previous?.states ?? {});
  }

  get hass() {
    return this._hass;
  }

  /** Whether the open form has a change that is not saved yet. */
  get dirty() {
    return this._dirty || this._controlDirty;
  }

  /** What is not saved yet, in the words of the settings shell. */
  changes() {
    if (this._controlDirty)
      return ["FAN Configuration: unsaved control settings"];
    if (!this._dirty) return [];
    const group = this._state?.groups?.find(({ value }) => value === this._state?.group);
    return [`FAN Configuration: unsaved changes in ${group?.label ?? "this task"}`];
  }

  /**
   * Open a deep-linked control target in this fan-centric workspace. The fan
   * choice is local UI state; the original settings section is represented by
   * its feature block on the Controls tab.
   */
  openTarget({ section, deviceId } = {}) {
    const control = CONTROL_FEATURES.find(({ section: id }) => id === section);
    if (!control || this.dirty) return false;
    const fans = this._state?.fans ?? [];
    if (deviceId) {
      if (fans.length && !fans.some(({ value }) => value === deviceId))
        return false;
      if (fans.length) this._fanId = deviceId;
      else this._pendingTargetFan = deviceId;
    }
    this._group = "controls";
    this._controlFocus = control.featureId;
    this._error = null;
    this._notice = null;
    if (this._controlSettings && this._controlFan !== this._selectedFan())
      this._resetControlDrafts();
    this._render();
    this._loadControlSettings();
    return true;
  }

  /** Open one control feature in the workspace without leaving the fan context. */
  _openControl(section) {
    if (this._guardDirty()) return;
    const control = CONTROL_FEATURES.find(({ section: id }) => id === section);
    if (!control) return;
    this._group = "controls";
    this._controlFocus = control.featureId;
    this._error = null;
    this._notice = null;
    this._render();
    this._loadControlSettings();
  }

  /** Save the open form; false means the user still has something to correct. */
  async save() {
    if (this._controlDirty) return this._saveControls();
    if (!this._dirty) return true;
    return this._submit();
  }

  /** Put back the values of the open form, without leaving its task. */
  discard() {
    if (this._controlDirty) {
      this._controlData = JSON.parse(JSON.stringify(this._controlInitial));
      this._controlErrors = {};
      this._controlDirty = false;
      this._error = null;
      this._render();
      return;
    }
    if (!this._dirty) return;
    this._data = { ...this._initial };
    this._dirty = false;
    this._error = null;
    this._render();
  }

  connectedCallback() {
    if (this._disconnectTimer) {
      clearTimeout(this._disconnectTimer);
      this._disconnectTimer = null;
    }
    if (this._hass && !this._started) this._start(this._resume ?? {});
  }

  disconnectedCallback() {
    // The settings shell can move this element while it draws its page again.
    // That reconnects it in the same turn; only a move that remains detached
    // really leaves the workspace and closes its options flow.
    if (this._disconnectTimer) clearTimeout(this._disconnectTimer);
    this._disconnectTimer = setTimeout(() => this._teardown(), 0);
  }

  _teardown() {
    this._disconnectTimer = null;
    if (this.isConnected) return;
    if (this._selectedFan())
      this._resume = {
        fanId: this._selectedFan(),
        group: this._activeGroup(),
      };
    this._sequence += 1;
    this._controlSequence += 1;
    this._parameterSequence += 1;
    this._controlBusy = false;
    this._controlLoading = false;
    this._parameterLoading = false;
    this._busy = false;
    this._started = false;
    this._flow?.close();
  }

  _start(options = {}) {
    this._started = true;
    const local = LOCAL_TAB_IDS.has(options.group);
    this._pendingLocalTab = local ? options.group : null;
    this._open({
      fanId: options.fanId,
      group: local ? DEFAULT_GROUP : (options.group ?? DEFAULT_GROUP),
    });
  }

  _selectedFan() {
    return this._fanId ?? this._state?.selectedFan ?? null;
  }

  _activeGroup() {
    return this._group ?? this._state?.group ?? DEFAULT_GROUP;
  }

  async _open({ fanId = null, group = DEFAULT_GROUP } = {}) {
    if (fanId) this._fanId = fanId;
    const sequence = ++this._sequence;
    this._busy = true;
    this._error = null;
    this._notice = null;
    this._render();
    try {
      if (!(await ensureHaForm()))
        throw new Error("Home Assistant's form element could not be loaded.");
      this._flow ??= new FanConfigurationFlow(this._hass);
      const state = await this._flow.open({ fanId, group });
      if (sequence !== this._sequence) return;
      this._acceptState(state);
      // A fan that disappeared while reopening falls back to the first one.
      if (fanId) this._fanId = state.selectedFan;
      const localTab = this._pendingLocalTab;
      this._pendingLocalTab = null;
      this._group =
        localTab ?? (LOCAL_TAB_IDS.has(this._group) ? this._group : state.group);
      if (this._group === "controls") this._loadControlSettings();
      if (this._group === "parameters") this._loadParameters();
    } catch (err) {
      if (sequence !== this._sequence) return;
      this._state = null;
      this._error = err?.message || String(err);
    } finally {
      if (sequence === this._sequence) {
        this._busy = false;
        this._render();
      }
    }
  }

  _acceptState(state, { preserveData = false } = {}) {
    this._state = state;
    if (this._pendingTargetFan) {
      const wanted = this._pendingTargetFan;
      this._fanId = state.fans?.some(({ value }) => value === wanted)
        ? wanted
        : state.selectedFan;
      this._pendingTargetFan = null;
    } else this._fanId ??= state.selectedFan;
    if (!preserveData) {
      this._data = initialData(state.step?.data_schema);
      this._initial = { ...this._data };
      this._dirty = false;
    } else {
      this._dirty = !sameData(this._data, this._initial);
    }
  }

  _t(step, key, fallback = "") {
    return (
      this._hass?.localize(
        `component.ramses_extras.options.step.${step?.step_id ?? "feature_config"}.${key}`,
        step?.description_placeholders ?? {},
      ) || fallback
    );
  }

  _fieldLabel(step, field) {
    return (
      this._t(step, `data.${field.name}`) ||
      field.description?.label ||
      humanize(field.name)
    );
  }

  _fieldHelp(step, field) {
    return this._t(step, `data_description.${field.name}`);
  }

  _description() {
    const step = this._state?.step;
    if (!step) return "";
    return this._t(
      step,
      "description",
      step.description_placeholders?.info ?? step.description ?? "",
    );
  }

  _guardDirty() {
    if (!this.dirty) return false;
    this._error = "Save or discard the current edit before changing fan or task.";
    this._render();
    return true;
  }

  async _submit(payload = this._data) {
    if (!this._flow || this._busy) return false;
    const sequence = ++this._sequence;
    this._busy = true;
    this._error = null;
    this._notice = null;
    this._render();
    let saved = false;
    try {
      const state = await this._flow.submit(payload);
      if (sequence !== this._sequence) return false;
      const errors = state.step?.errors ?? {};
      const preserveData = Object.keys(errors).length > 0;
      this._acceptState(state, { preserveData });
      if (preserveData) this._error = "Not saved: correct the highlighted fields.";
      else if (!state.confirmation) {
        this._notice = "Settings saved.";
        saved = true;
      }
    } catch (err) {
      if (sequence !== this._sequence) return false;
      this._error = err?.body?.message || err?.message || String(err);
    } finally {
      if (sequence === this._sequence) {
        this._busy = false;
        this._render();
      }
    }
    return saved;
  }

  async _collectionAction(action, objectId = null) {
    if (!this._flow || this._busy || this._guardDirty()) return;
    if (
      action === "delete" &&
      !window.confirm(`Delete ${objectId ?? "this item"}?`)
    )
      return;
    const sequence = ++this._sequence;
    this._busy = true;
    this._error = null;
    this._notice = null;
    this._render();
    try {
      const state = await this._flow.collectionAction(action, objectId);
      if (sequence !== this._sequence) return;
      this._acceptState(state);
      if (action === "delete") this._notice = "Deleted.";
    } catch (err) {
      if (sequence !== this._sequence) return;
      this._error = err?.body?.message || err?.message || String(err);
    } finally {
      if (sequence === this._sequence) {
        this._busy = false;
        this._render();
      }
    }
  }

  _resetControlDrafts() {
    const fan = this._selectedFan();
    const data = {};
    for (const { featureId, section: stepId } of CONTROL_FEATURES) {
      const section = this._controlSettings?.sections?.[stepId];
      const device = section?.devices?.find(({ id }) => id === fan);
      if (device?.settings) data[featureId] = clone(device.settings);
    }
    this._controlData = clone(data);
    this._controlInitial = clone(data);
    this._controlErrors = {};
    this._controlDirty = false;
    this._controlFan = fan;
  }

  /** The control-feature sections of the selected fan for the editor. */
  _controlSections() {
    const fan = this._selectedFan();
    const globallyEnabled = new Set(
      (this._controlSettings?.features ?? [])
        .filter(({ on }) => on)
        .map(({ id }) => id),
    );
    return CONTROL_FEATURES.filter(({ featureId }) => globallyEnabled.has(featureId))
      .map(({ featureId, section: stepId, label }) => {
        const section = this._controlSettings?.sections?.[stepId];
        const device = section?.devices?.find(({ id }) => id === fan);
        if (!section?.device_settings?.length || !device) return null;
        const feature = this._controlSettings?.features?.find(
          ({ id }) => id === featureId,
        );
        return {
          id: featureId,
          title: feature?.name ?? label,
          description: feature?.description ?? "",
          settings: section.device_settings,
          values: this._controlData[featureId] ?? device.settings,
          errors: this._controlErrors[featureId] ?? {},
        };
      })
      .filter(Boolean);
  }

  async _loadControlSettings(force = false) {
    if (!this._hass || this._controlLoading) return;
    if (this._controlSettings && !force) {
      if (this._controlFan !== this._selectedFan()) this._resetControlDrafts();
      return;
    }
    const sequence = ++this._controlSequence;
    this._controlLoading = true;
    this._controlLoadError = null;
    if (this._activeGroup() === "controls") this._render();
    try {
      const settings = await this._hass.callWS({ type: SETTINGS_WS });
      if (sequence !== this._controlSequence) return;
      this._controlSettings = settings;
      this._resetControlDrafts();
    } catch (err) {
      if (sequence !== this._controlSequence) return;
      this._controlLoadError = err?.message || String(err);
    } finally {
      if (sequence === this._controlSequence) {
        this._controlLoading = false;
        if (this._activeGroup() === "controls") this._render();
      }
    }
  }

  /** Only the control values that differ, nested as the save API expects. */
  _controlChanges() {
    const fan = this._selectedFan();
    const changes = {};
    for (const [featureId, values] of Object.entries(this._controlData)) {
      const before = this._controlInitial[featureId] ?? {};
      const changed = Object.fromEntries(
        Object.entries(values).filter(([key, value]) => before[key] !== value),
      );
      if (Object.keys(changed).length) changes[featureId] = { [fan]: changed };
    }
    return changes;
  }

  _parseControlError(id) {
    if (!id.startsWith("device:")) return null;
    const parts = id.split(":");
    const featureId = parts[1];
    const key = parts.at(-1);
    const deviceId = parts.slice(2, -1).join(":");
    return { featureId, deviceId, key };
  }

  _refuseControls(errors) {
    const fan = this._selectedFan();
    const mapped = {};
    const other = [];
    for (const [id, message] of Object.entries(errors)) {
      const parsed = this._parseControlError(id);
      if (
        parsed &&
        parsed.deviceId === fan &&
        CONTROL_FEATURES.some(({ featureId }) => featureId === parsed.featureId)
      ) {
        mapped[parsed.featureId] ??= {};
        mapped[parsed.featureId][parsed.key] = message;
      } else other.push(message);
    }
    this._controlErrors = mapped;
    this._error = other.length
      ? `Not saved: ${other.join(" ")}`
      : "Not saved: correct the highlighted control settings.";
  }

  async _saveControls() {
    if (!this._controlDirty) return true;
    if (this._controlBusy) return false;
    const sequence = ++this._controlSequence;
    this._controlBusy = true;
    this._error = null;
    this._notice = null;
    this._render();
    let saved = false;
    try {
      const answer = await this._hass.callWS({
        type: `${SETTINGS_WS}/save`,
        features: {},
        options: {},
        device_options: this._controlChanges(),
        understood: {},
      });
      if (sequence !== this._controlSequence) return false;
      if (answer?.errors && Object.keys(answer.errors).length) {
        this._refuseControls(answer.errors);
        return false;
      }
      this._controlSettings = answer;
      this._resetControlDrafts();
      this._notice = "Settings saved.";
      saved = true;
    } catch (err) {
      if (sequence !== this._controlSequence) return false;
      this._error = err?.message || String(err);
    } finally {
      if (sequence === this._controlSequence) {
        this._controlBusy = false;
        this._render();
      }
    }
    return saved;
  }

  /** The 2411 parameter rows that exist as number entities for the fan. */
  _parameterItems() {
    const fan = this._selectedFan();
    if (!fan) return [];
    const device = fan.replace(/:/g, "_").toLowerCase();
    const prefixes = [`number.${device}_param_`, `number.fan_${device}_param_`];
    const items = [];
    for (const entityId of Object.keys(this._hass?.states ?? {}).sort()) {
      const prefix = prefixes.find((candidate) => entityId.startsWith(candidate));
      if (!prefix) continue;
      const paramId = entityId.slice(prefix.length).toUpperCase();
      const state = this._hass.states[entityId];
      const attributes = state?.attributes ?? {};
      const schema = this._parameterSchema?.[paramId] ?? {};
      items.push({
        entityId,
        paramId,
        description:
          schema.description ||
          schema.name ||
          attributes.friendly_name ||
          `Parameter ${paramId}`,
        unit: schema.unit || schema.data_unit || attributes.unit_of_measurement || "",
        min: schema.min_value ?? attributes.min ?? 0,
        max: schema.max_value ?? attributes.max ?? 100,
        step: schema.precision ?? attributes.step ?? "any",
        value: state?.state ?? "",
      });
    }
    return items;
  }

  async _loadParameters(force = false) {
    const fan = this._selectedFan();
    if (!this._hass || !fan || this._parameterLoading) return;
    if (this._parameterSchema && this._parameterFan === fan && !force) return;
    const sequence = ++this._parameterSequence;
    this._parameterLoading = true;
    this._parameterLoadError = null;
    if (this._activeGroup() === "parameters") this._render();
    try {
      const schema = await this._hass.callWS({
        type: "ramses_extras/get_2411_schema",
        device_id: fan,
      });
      if (sequence !== this._parameterSequence) return;
      this._parameterSchema = schema ?? {};
      this._parameterFan = fan;
    } catch (err) {
      if (sequence !== this._parameterSequence) return;
      this._parameterSchema = {};
      this._parameterFan = fan;
      this._parameterLoadError = err?.message || String(err);
    } finally {
      if (sequence === this._parameterSequence) {
        this._parameterLoading = false;
        if (this._activeGroup() === "parameters") this._render();
      }
    }
  }

  /** Live parameter values, without overwriting a value that is typed. */
  _syncParameterStates(beforeStates) {
    const items = new Map(this._parameterItems().map((item) => [item.entityId, item]));
    const rows = [
      ...(this.shadowRoot?.querySelectorAll(".parameter-row") ?? []),
    ];
    const mounted = new Set(
      rows
        .map((row) => row.querySelector("input")?.dataset.entity)
        .filter(Boolean),
    );
    if (
      items.size !== mounted.size ||
      [...items.keys()].some((entityId) => !mounted.has(entityId))
    ) {
      this._render();
      return;
    }
    for (const row of rows) {
      const input = row.querySelector("input");
      const entityId = input?.dataset.entity;
      if (!input || !entityId) continue;
      const before = beforeStates[entityId]?.state;
      const now = this._hass?.states?.[entityId]?.state;
      if (now !== undefined && input.value === String(before ?? ""))
        input.value = String(now);
    }
  }

  async _updateParameter(button) {
    const row = button.closest(".parameter-row");
    const input = row?.querySelector("input");
    const status = row?.querySelector(".parameter-status");
    const fan = this._selectedFan();
    if (!row || !input || !fan || button.disabled) return;
    row.classList.remove("success", "failed");
    const value = Number(input.value);
    const minimum = Number(input.min);
    const maximum = Number(input.max);
    if (
      input.value.trim() === "" ||
      !Number.isFinite(value) ||
      value < minimum ||
      value > maximum
    ) {
      row.classList.add("failed");
      if (status) status.textContent = "Invalid";
      row.title = `Enter a number from ${input.min} to ${input.max}.`;
      return;
    }
    row.classList.add("loading");
    if (status) status.textContent = "";
    row.title = "";
    button.disabled = true;
    try {
      await setFanParameter(this._hass, fan, button.dataset.param, input.value);
      row.classList.remove("loading");
      row.classList.add("success");
      if (status) status.textContent = "Sent";
    } catch (err) {
      row.classList.remove("loading");
      row.classList.add("failed");
      if (status) status.textContent = "Failed";
      row.title = err?.message || String(err);
    } finally {
      button.disabled = false;
    }
  }

  async _refreshParameters(button) {
    const fan = this._selectedFan();
    if (!fan || button.disabled) return;
    button.disabled = true;
    this._error = null;
    try {
      await refreshFanParameters(this._hass, fan);
      this._notice = "Parameter refresh requested.";
    } catch (err) {
      this._error = err?.message || String(err);
    } finally {
      this._render();
    }
  }

  _syncControlDirty() {
    this._controlDirty = !sameData(this._controlData, this._controlInitial);
    const actions = this.shadowRoot?.querySelector(".control-actions");
    const note = this.shadowRoot?.querySelector(".control-actions .dirty-note");
    const save = this.shadowRoot?.querySelector(".control-actions .save");
    const discard = this.shadowRoot?.querySelector(".control-actions .discard");
    if (actions) actions.hidden = !this._controlDirty;
    if (note) note.textContent = this._controlDirty ? "Not saved yet" : "";
    if (save) save.disabled = this._controlBusy || !this._controlDirty;
    if (discard) discard.disabled = this._controlBusy || !this._controlDirty;
  }

  _renderHead() {
    const state = this._state;
    const fans = state?.fans ?? [];
    const title = this._config?.embedded
      ? '<span class="space" aria-hidden="true"></span>'
      : "<h2>FAN Configuration</h2>";
    return `<div class="head">
      ${title}
      <label class="fan"><span>Fan</span>
        <select id="fanSelect" ${this._busy || this._controlBusy || !fans.length ? "disabled" : ""}>
          ${fans
            .map(
              ({ value, label }) =>
                `<option value="${esc(value)}" ${
                  value === this._selectedFan() ? "selected" : ""
                }>${esc(label || value)}</option>`,
            )
            .join("")}
        </select>
      </label>
    </div>`;
  }

  _renderTabs() {
    const state = this._state;
    if (!state?.groups?.length) return "";
    const active = this._activeGroup();
    const tabs = [...state.groups, ...LOCAL_TABS];
    return `<nav class="tabs" aria-label="FAN Configuration tasks">
      ${tabs
        .map(
          ({ value, label }) =>
            `<button data-group="${esc(value)}" class="${
              value === active ? "on" : ""
            }" ${this._busy || this._controlBusy ? "disabled" : ""}>${esc(label || humanize(value))}</button>`,
        )
        .join("")}
    </nav>`;
  }

  _renderMessages() {
    return `${this._error ? `<p class="error">${esc(this._error)}</p>` : ""}${
      this._notice ? `<p class="notice">${esc(this._notice)}</p>` : ""
    }`;
  }

  _renderDescription() {
    if (LOCAL_TAB_IDS.has(this._activeGroup())) return "";
    const text = this._description();
    return text ? `<div class="description">${esc(text)}</div>` : "";
  }

  _collectionTitle() {
    const state = this._state;
    const group = state?.groups?.find(({ value }) => value === state.group);
    return group?.label || humanize(state?.group ?? "");
  }

  _renderCollection() {
    const { collection, objects } = this._state;
    const rows = objects
      .map(
        ({ id, label }) => `<div class="object-row">
          <span class="id">${esc(label || id)}</span>
          <span class="object-actions">
            <button data-edit="${esc(id)}" ${this._busy ? "disabled" : ""}>Edit</button>
            <button data-delete="${esc(id)}" ${this._busy ? "disabled" : ""}>Delete</button>
          </span>
        </div>`,
      )
      .join("");
    return `<div class="collection" data-collection="${collection.id}">
      <div class="collection-head">
        <h3>${esc(this._collectionTitle())}</h3>
        <button data-add ${this._busy ? "disabled" : ""}>Add</button>
      </div>
      ${rows || '<p class="empty">Nothing configured for this fan yet.</p>'}
    </div>`;
  }

  _renderConfirmation() {
    const confirm = fieldOf(this._state.step, "confirm");
    return `<div class="confirm-actions">
      ${optionsOf(confirm)
        .map(
          ({ value, label }) =>
            `<button data-confirm="${esc(value)}" ${this._busy ? "disabled" : ""}>${esc(
              label || humanize(value),
            )}</button>`,
        )
        .join("")}
    </div>`;
  }

  _renderFormActions() {
    return `<div class="form-actions" ${this._dirty ? "" : "hidden"}>
      <span class="dirty-note">${this._dirty ? "Not saved yet" : ""}</span>
      <button class="discard" ${this._busy || !this._dirty ? "disabled" : ""}>Discard</button>
      <button class="cancel" ${this._busy ? "disabled" : ""}>Back without saving</button>
      <button class="save" ${this._busy || !this._dirty ? "disabled" : ""}>Save</button>
    </div>`;
  }

  _renderControlLinks() {
    if (this._activeGroup() !== "controls") return "";
    if (!this._selectedFan()) return "";
    return `<div class="controls control-links">
      <span>Controls:</span>
      ${CONTROL_FEATURES.map(
        ({ section, label, shortLabel }) =>
          `<button data-control="${esc(section)}" title="${esc(label)} settings" ${
            this._busy || this._controlBusy ? "disabled" : ""
          }>${esc(shortLabel)}</button>`,
      ).join("")}
      <button class="scroll-top" data-scroll-top title="Back to the top of FAN Configuration"
        aria-label="Back to the top of FAN Configuration">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5l-7 7 1.4 1.4L11 8.8V19h2V8.8l4.6 4.6L19 12z"/></svg>
      </button>
    </div>`;
  }

  _renderControlActions() {
    return `<div class="form-actions control-actions" ${this._controlDirty ? "" : "hidden"}>
      <span class="dirty-note">${this._controlDirty ? "Not saved yet" : ""}</span>
      <button class="discard" ${this._controlBusy || !this._controlDirty ? "disabled" : ""}>Discard</button>
      <button class="save" ${this._controlBusy || !this._controlDirty ? "disabled" : ""}>Save</button>
    </div>`;
  }

  _renderControls() {
    if (this._controlLoading && !this._controlSettings)
      return '<p class="empty">Loading control settings…</p>';
    if (this._controlLoadError)
      return `<p class="error">${esc(this._controlLoadError)}</p>`;
    if (!this._controlSettings) return '<p class="empty">Loading control settings…</p>';
    if (!this._controlSections().length)
      return '<p class="empty">No compatible control settings were found for this fan.</p>';
    return `<div id="control-settings-slot"></div>${this._renderControlActions()}`;
  }

  _renderParameters() {
    if (this._parameterLoading && !this._parameterSchema)
      return '<p class="empty">Loading device parameters…</p>';
    if (this._parameterLoadError)
      return `<p class="error">${esc(this._parameterLoadError)}</p>`;
    const rows = this._parameterItems()
      .map(
        (item) => `<div class="parameter-row" data-param-row="${esc(item.paramId)}">
          <span><span class="name">${esc(item.description)}</span>
            <small class="unit">${esc(item.unit)} ${esc(item.entityId)}</small></span>
          <span class="parameter-input">
            <input type="number" min="${esc(item.min)}" max="${esc(item.max)}" step="${esc(
              item.step,
            )}" value="${esc(item.value)}" data-entity="${esc(item.entityId)}">
            <button data-param="${esc(item.paramId)}">Update</button>
            <small class="parameter-status" role="status"></small>
          </span>
        </div>`,
      )
      .join("");
    return `<div class="parameters">
      <div class="parameter-head">
        <h3>Device parameters (2411)</h3>
        <button data-refresh-parameters ${this._parameterLoading ? "disabled" : ""}>Refresh</button>
        <p>Changes are sent to the fan when Update is pressed.</p>
      </div>
      <div class="parameter-list">
        ${rows || '<p class="empty">No 2411 parameter entities were found for this fan.</p>'}
      </div>
    </div>`;
  }

  _renderBody() {
    if (this._busy && !this._state) return '<p class="empty">Loading…</p>';
    if (!this._state) return "";
    if (this._activeGroup() === "controls") return this._renderControls();
    if (this._activeGroup() === "parameters") return this._renderParameters();
    if (this._state.collection) return this._renderCollection();
    if (this._state.confirmation) return this._renderConfirmation();
    return `<div id="form-slot"></div>${this._renderFormActions()}`;
  }

  _render() {
    if (!this.shadowRoot) return;
    const embedded = this._config?.embedded === true;
    const content = `<div class="content${embedded ? " embedded" : ""}">
      ${this._renderHead()}
      ${this._renderTabs()}
      ${this._renderControlLinks()}
      ${this._renderMessages()}
      ${this._busy && this._state ? '<p class="empty">Loading…</p>' : ""}
      ${this._renderDescription()}
      ${this._renderBody()}
    </div>`;
    this.shadowRoot.innerHTML = `<style>${STYLE}</style>${
      embedded ? content : `<ha-card>${content}</ha-card>`
    }`;
    this._bind();
    this._mountForm();
    this._mountControlSettings();
  }

  _bind() {
    const root = this.shadowRoot;
    root.querySelector("#fanSelect")?.addEventListener("change", (event) => {
      if (this._guardDirty()) return;
      const fanId = event.target.value;
      if (LOCAL_TAB_IDS.has(this._activeGroup())) {
        this._fanId = fanId;
        this._error = null;
        this._notice = null;
        if (this._activeGroup() === "controls") this._resetControlDrafts();
        if (this._activeGroup() === "parameters") {
          this._parameterSequence += 1;
          this._parameterLoading = false;
          this._parameterSchema = null;
          this._parameterFan = null;
          this._loadParameters();
          return;
        }
        this._render();
        return;
      }
      this._open({
        fanId,
        group: this._activeGroup(),
      });
    });
    root.querySelectorAll("[data-group]").forEach((button) =>
      button.addEventListener("click", () => {
        const target = button.dataset.group;
        if (target === this._activeGroup() || this._guardDirty()) return;
        if (LOCAL_TAB_IDS.has(target)) {
          this._group = target;
          this._error = null;
          this._notice = null;
          this._render();
          if (target === "controls") this._loadControlSettings();
          if (target === "parameters") this._loadParameters();
          return;
        }
        this._group = null;
        this._open({
          fanId: this._selectedFan(),
          group: target,
        });
      }),
    );
    root.querySelectorAll("[data-control]").forEach((button) =>
      button.addEventListener("click", () => this._openControl(button.dataset.control)),
    );
    root.querySelector("[data-scroll-top]")?.addEventListener("click", () =>
      this._scrollToWorkspaceTop(),
    );
    root.querySelector("[data-add]")?.addEventListener("click", () =>
      this._collectionAction("add"),
    );
    root.querySelectorAll("[data-edit]").forEach((button) =>
      button.addEventListener("click", () =>
        this._collectionAction("edit", button.dataset.edit),
      ),
    );
    root.querySelectorAll("[data-delete]").forEach((button) =>
      button.addEventListener("click", () =>
        this._collectionAction("delete", button.dataset.delete),
      ),
    );
    root.querySelectorAll("[data-confirm]").forEach((button) =>
      button.addEventListener("click", () =>
        this._submit({ confirm: button.dataset.confirm }),
      ),
    );
    root.querySelectorAll("[data-param]").forEach((button) =>
      button.addEventListener("click", () => this._updateParameter(button)),
    );
    root
      .querySelector("[data-refresh-parameters]")
      ?.addEventListener("click", () => this._refreshParameters(root.querySelector("[data-refresh-parameters]")));
    root.querySelector(".save")?.addEventListener("click", () => this.save());
    root.querySelector(".discard")?.addEventListener("click", () => this.discard());
    root.querySelector(".cancel")?.addEventListener("click", () => {
      this._dirty = false;
      this._open({
        fanId: this._selectedFan(),
        group: this._activeGroup(),
      });
    });
  }

  _mountForm() {
    const slot = this.shadowRoot?.querySelector("#form-slot");
    const step = this._state?.step;
    if (!slot || !step?.data_schema?.length || !customElements.get("ha-form"))
      return;
    const form = document.createElement("ha-form");
    form.hass = this._hass;
    form.schema = step.data_schema;
    form.data = { ...this._data };
    form.disabled = this._busy;
    form.computeLabel = (field) => this._fieldLabel(step, field);
    form.computeHelper = (field) => this._fieldHelp(step, field);
    form.localizeValue = (key) =>
      this._hass.localize(`component.ramses_extras.selector.${key}`);
    const errors = step.errors ?? {};
    form.error = Object.fromEntries(
      Object.entries(errors).map(([name, code]) => [
        name,
        this._t(step, `error.${code}`, code),
      ]),
    );
    form.addEventListener("value-changed", (event) => {
      this._data = { ...this._data, ...event.detail.value };
      this._dirty = !sameData(this._data, this._initial);
      const actions = this.shadowRoot.querySelector(".form-actions");
      const note = this.shadowRoot.querySelector(".dirty-note");
      const save = this.shadowRoot.querySelector(".save");
      const discard = this.shadowRoot.querySelector(".discard");
      if (actions) actions.hidden = !this._dirty;
      if (note) note.textContent = this._dirty ? "Not saved yet" : "";
      if (save) save.disabled = this._busy || !this._dirty;
      if (discard) discard.disabled = this._busy || !this._dirty;
    });
    slot.append(form);
    if (Object.keys(errors).length) {
      const list = document.createElement("div");
      list.className = "field-errors";
      list.innerHTML = `Some values were not accepted:<ul>${Object.entries(errors)
        .map(([name, code]) => {
          const field = step.data_schema.find((item) => item.name === name);
          return `<li>${esc(this._fieldLabel(step, field ?? { name }))}: ${esc(
            this._t(step, `error.${code}`, code),
          )}</li>`;
        })
        .join("")}</ul>`;
      slot.append(list);
    }
  }

  /** Scroll back to the fan selector and workspace tabs, below the gateway bar. */
  _scrollToWorkspaceTop() {
    this.shadowRoot?.querySelector(".head")?.scrollIntoView?.({
      block: "start",
      behavior: "smooth",
    });
  }

  /**
   * Align a control section after the lazy ha-form content has expanded. The
   * first pass puts it near the right place; the delayed passes correct the
   * position as the sections above it receive their real height.
   */
  _alignControlTarget(target) {
    const align = () => {
      if (!target.isConnected) return;
      target.scrollIntoView?.({ block: "start" });
      const links = this.shadowRoot?.querySelector(".control-links");
      if (!links) return;
      const clearance = 12;
      const delta =
        links.getBoundingClientRect().bottom +
        clearance -
        target.getBoundingClientRect().top;
      if (delta > 0) window.scrollBy?.({ top: -delta });
    };
    align();
    for (const delay of [80, 240, 500, 900]) setTimeout(align, delay);
  }

  _mountControlSettings() {
    const slot = this.shadowRoot?.querySelector("#control-settings-slot");
    if (!slot) return;
    if (this._controlFan !== this._selectedFan()) this._resetControlDrafts();
    mountDescribedDeviceSettings(slot, {
      hass: this._hass,
      sections: this._controlSections(),
      disabled: this._controlBusy,
      onChange: (sectionId, values) => {
        this._controlData[sectionId] = values;
        if (this._controlErrors[sectionId]) this._controlErrors[sectionId] = {};
        this._syncControlDirty();
      },
    });
    if (this._controlFocus) {
      const target = slot.querySelector(
        `[data-section="${this._controlFocus}"]`,
      );
      if (target) {
        target.classList.add("deep-target");
        this._alignControlTarget(target);
        setTimeout(() => target.classList.remove("deep-target"), 5000);
      }
      if (this._controlSections().length) this._controlFocus = null;
    }
  }
}

if (!customElements.get("ramses-fan-configuration"))
  customElements.define("ramses-fan-configuration", RamsesFanConfiguration);

export { FAN_CONFIGURATION_SECTION, OPEN_SETTINGS_EVENT };
