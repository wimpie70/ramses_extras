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
  ["feature_temp_control", "Temperature Control"],
  ["feature_humidity_control", "Humidity Control"],
  ["feature_co2_control", "CO2 Control"],
];

const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"]/g,
    (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[char],
  );

const humanize = (value) =>
  String(value ?? "")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());

const sameData = (one, other) => JSON.stringify(one) === JSON.stringify(other);

const STYLE = `
  :host { display: block; width: 100%; min-width: 0; }
  ha-card { display: block; height: auto; }
  .content {
    box-sizing: border-box; max-width: 1100px; padding: 16px;
    display: flex; flex-direction: column; gap: 14px;
  }
  .content.embedded { max-width: none; padding: 0; }
  .head { display: flex; align-items: end; gap: 16px; flex-wrap: wrap; }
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
  .controls span { color: var(--secondary-text-color); font-size: 14px; }
  .controls button, .object-actions button, .form-actions button {
    border: 1px solid var(--divider-color); border-radius: 6px;
    background: var(--secondary-background-color, rgba(0,0,0,.04));
    padding: 7px 10px; cursor: pointer;
  }
  .controls button { padding: 5px 8px; font-size: 13px; }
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
  .confirm-actions button:first-child, .form-actions .save {
    background: var(--primary-color); border-color: var(--primary-color);
    color: var(--text-primary-color, white);
  }
  .field-errors { color: var(--error-color, #db4437); margin: 8px 0 0; }
  .field-errors ul { margin: 4px 0 0; padding-inline-start: 20px; }
  .dirty-note { align-self: center; color: var(--warning-color, #c77f00); font-size: 14px; }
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
  }

  setConfig(config) {
    this._config = config ?? {};
  }

  set hass(hass) {
    if (!hass) return;
    this._hass = hass;
    if (!this._started) this._start();
  }

  get hass() {
    return this._hass;
  }

  /** Whether the open form has a change that is not saved yet. */
  get dirty() {
    return this._dirty;
  }

  /** What is not saved yet, in the words of the settings shell. */
  changes() {
    if (!this._dirty) return [];
    const group = this._state?.groups?.find(({ value }) => value === this._state?.group);
    return [`FAN Configuration: unsaved changes in ${group?.label ?? "this task"}`];
  }

  /** Save the open form; false means the user still has something to correct. */
  async save() {
    if (!this._dirty) return true;
    return this._submit();
  }

  /** Put back the values of the open form, without leaving its task. */
  discard() {
    if (!this._dirty) return;
    this._data = { ...this._initial };
    this._dirty = false;
    this._error = null;
    this._render();
  }

  connectedCallback() {
    if (this._hass && !this._started) this._start(this._resume ?? {});
  }

  disconnectedCallback() {
    if (this._state?.selectedFan)
      this._resume = {
        fanId: this._state.selectedFan,
        group: this._state.group ?? DEFAULT_GROUP,
      };
    this._sequence += 1;
    this._busy = false;
    this._started = false;
    this._flow?.close();
  }

  _start(options = {}) {
    this._started = true;
    this._open(options);
  }

  async _open({ fanId = null, group = DEFAULT_GROUP } = {}) {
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
    if (!this._dirty) return false;
    this._error = "Save or discard the current edit before changing fan or task.";
    this._render();
    return true;
  }

  _openControl(section) {
    if (this._guardDirty()) return;
    this.dispatchEvent(
      new CustomEvent(OPEN_SETTINGS_EVENT, {
        bubbles: true,
        composed: true,
        detail: {
          domain: "ramses_extras",
          section,
          deviceId: this._state?.selectedFan ?? null,
        },
      }),
    );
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

  _renderHead() {
    const state = this._state;
    const fans = state?.fans ?? [];
    const title = this._config?.embedded
      ? '<span class="space" aria-hidden="true"></span>'
      : "<h2>FAN Configuration</h2>";
    return `<div class="head">
      ${title}
      <label class="fan"><span>Fan</span>
        <select id="fanSelect" ${this._busy || !fans.length ? "disabled" : ""}>
          ${fans
            .map(
              ({ value, label }) =>
                `<option value="${esc(value)}" ${
                  value === state?.selectedFan ? "selected" : ""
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
    return `<nav class="tabs" aria-label="FAN Configuration tasks">
      ${state.groups
        .map(
          ({ value, label }) =>
            `<button data-group="${esc(value)}" class="${
              value === state.group ? "on" : ""
            }" ${this._busy ? "disabled" : ""}>${esc(label || humanize(value))}</button>`,
        )
        .join("")}
    </nav>`;
  }

  _renderControlLinks() {
    if (!this._state?.selectedFan) return "";
    return `<div class="controls">
      <span>Control settings for this fan:</span>
      ${CONTROL_FEATURES.map(
        ([section, label]) =>
          `<button data-control="${section}" ${this._busy ? "disabled" : ""}>${label}</button>`,
      ).join("")}
    </div>`;
  }

  _renderMessages() {
    return `${this._error ? `<p class="error">${esc(this._error)}</p>` : ""}${
      this._notice ? `<p class="notice">${esc(this._notice)}</p>` : ""
    }`;
  }

  _renderDescription() {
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

  _renderBody() {
    if (this._busy && !this._state) return '<p class="empty">Loading…</p>';
    if (!this._state) return "";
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
  }

  _bind() {
    const root = this.shadowRoot;
    root.querySelector("#fanSelect")?.addEventListener("change", (event) => {
      if (this._guardDirty()) return;
      this._open({
        fanId: event.target.value,
        group: this._state?.group ?? DEFAULT_GROUP,
      });
    });
    root.querySelectorAll("[data-group]").forEach((button) =>
      button.addEventListener("click", () => {
        if (this._guardDirty()) return;
        this._open({
          fanId: this._state?.selectedFan,
          group: button.dataset.group,
        });
      }),
    );
    root.querySelectorAll("[data-control]").forEach((button) =>
      button.addEventListener("click", () =>
        this._openControl(button.dataset.control),
      ),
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
    root.querySelector(".save")?.addEventListener("click", () => this._submit());
    root.querySelector(".discard")?.addEventListener("click", () => this.discard());
    root.querySelector(".cancel")?.addEventListener("click", () => {
      this._dirty = false;
      this._open({
        fanId: this._state?.selectedFan,
        group: this._state?.group ?? DEFAULT_GROUP,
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
}

if (!customElements.get("ramses-fan-configuration"))
  customElements.define("ramses-fan-configuration", RamsesFanConfiguration);

export { FAN_CONFIGURATION_SECTION, OPEN_SETTINGS_EVENT };
