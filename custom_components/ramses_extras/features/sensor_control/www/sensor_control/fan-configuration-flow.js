/**
 * Navigation driver for the FAN Configuration options flow.
 *
 * The backend options flow remains the owner of schemas, validation and all
 * writes. This module only interprets the steps it returns and automates the
 * navigation-only submissions (choosing a fan and choosing a task), so the
 * workspace can present them as local UI state instead of as settings.
 */

export const OPEN_SETTINGS_EVENT = "ramses-extras-open-settings";
export const FAN_CONFIGURATION_SECTION = "feature_sensor_control";
export const DEFAULT_GROUP = "internal_fan_sensors";

const DOMAIN = "ramses_extras";
const FLOW_PATH = "config/config_entries/options/flow";

/** The field of a step, by name. */
export const fieldOf = (step, name) =>
  step?.data_schema?.find((field) => field.name === name) ?? null;

/** The normalized options of a selector field. */
export const optionsOf = (field) => {
  const options = field?.selector?.select?.options ?? [];
  if (Array.isArray(options))
    return options.map((option) => ({
      value: String(option.value ?? ""),
      label: String(option.label ?? option.value ?? ""),
    }));
  return Object.entries(options).map(([value, label]) => ({
    value,
    label: String(label),
  }));
};

/** Whether this is the navigation-only fan chooser. */
export const isDeviceStep = (step) => Boolean(fieldOf(step, "device_id"));

/** Whether this is the navigation-only FAN Configuration task chooser. */
export const isGroupStep = (step) => {
  const values = optionsOf(fieldOf(step, "action")).map(({ value }) => value);
  return values.includes(DEFAULT_GROUP) && values.includes("done");
};

/** The task tabs the backend flow offers, without its Finish action. */
export const groupsOf = (step) =>
  optionsOf(fieldOf(step, "action")).filter(({ value }) => value !== "done");

/** Whether this is the confirmation step of a structured zone edit. */
export const isConfirmationStep = (step) =>
  Boolean(fieldOf(step, "confirm")) && !fieldOf(step, "action");

/**
 * The structured collection menu a step represents, if any. The menus are
 * still options-flow forms for backwards compatibility; their schema shape is
 * the backend-owned contract used here.
 */
export const collectionOf = (step) => {
  const action = fieldOf(step, "action");
  if (!action) return null;
  if (fieldOf(step, "area_id"))
    return { id: "area_sensors", objectField: "area_id" };
  if (fieldOf(step, "zone_id"))
    return { id: "zones", objectField: "zone_id" };
  if (fieldOf(step, "rem_id")) return { id: "rems", objectField: "rem_id" };
  const values = optionsOf(action).map(({ value }) => value);
  if (
    values.some((value) => value.startsWith("edit:")) ||
    values.some((value) => value.startsWith("delete:"))
  )
    return { id: "rems", objectField: null };
  return null;
};

/** The objects a structured collection menu offers for edit/delete. */
export const objectsOf = (step, collection) => {
  if (!collection) return [];
  if (collection.objectField) {
    return optionsOf(fieldOf(step, collection.objectField))
      .filter(({ value }) => value)
      .map(({ value, label }) => ({ id: value, label: label || value }));
  }
  const byId = new Map();
  for (const { value, label } of optionsOf(fieldOf(step, "action"))) {
    const [action, id] = value.split(/:(.*)/s, 2);
    if ((action !== "edit" && action !== "delete") || !id) continue;
    const row = byId.get(id) ?? { id, label: id };
    if (action === "edit") row.label = label.replace(/^[✓✗]\s*/, "") || id;
    byId.set(id, row);
  }
  return [...byId.values()];
};

/**
 * Drive one options-flow instance. Restarting the flow is intentional when
 * another fan or top-level task is chosen: the dynamic backend flow does not
 * support arbitrary jumps, while the navigation steps are side-effect free.
 */
export class FanConfigurationFlow {
  constructor(hass) {
    this.hass = hass;
    this.flowId = null;
    this.step = null;
    this.fans = [];
    this.groups = [];
    this.selectedFan = null;
    this.group = DEFAULT_GROUP;
  }

  async _entryId() {
    const entries = await this.hass.callWS({
      type: "config_entries/get",
      domain: DOMAIN,
    });
    const entry =
      entries?.find((item) => item.state === "loaded") ?? entries?.[0];
    if (!entry?.entry_id) throw new Error("No Ramses Extras config entry found.");
    return entry.entry_id;
  }

  async close() {
    if (!this.flowId) return;
    const flowId = this.flowId;
    this.flowId = null;
    try {
      await this.hass.callApi("DELETE", `${FLOW_PATH}/${flowId}`);
    } catch {
      // The flow may already be gone.
    }
  }

  async _post(payload) {
    if (!this.flowId) throw new Error("The FAN Configuration flow is not open.");
    return this.hass.callApi("POST", `${FLOW_PATH}/${this.flowId}`, payload);
  }

  /**
   * Open the FAN Configuration flow for a fan and enter a task. Fan and task
   * choices are not saved; only later explicit form submissions can write.
   */
  async open({ fanId = null, group = DEFAULT_GROUP } = {}) {
    await this.close();
    await this.hass.loadBackendTranslation?.("options", DOMAIN);
    await this.hass.loadBackendTranslation?.("selector", DOMAIN);
    const entryId = await this._entryId();
    const root = await this.hass.callApi("POST", FLOW_PATH, {
      handler: entryId,
      show_advanced_options: true,
    });
    this.flowId = root.flow_id;
    try {
      let step = await this._post({ next_step_id: FAN_CONFIGURATION_SECTION });
      if (!isDeviceStep(step))
        throw new Error("FAN Configuration did not offer a fan selector.");
      this.fans = optionsOf(fieldOf(step, "device_id"));
      if (!this.fans.length)
        throw new Error("No compatible fan was found for FAN Configuration.");
      const wanted =
        fanId && this.fans.some(({ value }) => value === fanId)
          ? fanId
          : (this.fans[0].value ?? null);
      this.selectedFan = wanted;
      step = await this._post({ device_id: wanted });
      if (!isGroupStep(step))
        throw new Error("FAN Configuration did not offer its task list.");
      this.groups = groupsOf(step);
      if (!this.groups.some(({ value }) => value === group))
        group = this.groups[0]?.value ?? DEFAULT_GROUP;
      this.group = group;
      this.step = await this._post({ action: group });
      return this.state();
    } catch (err) {
      await this.close();
      throw err;
    }
  }

  /** Change the fan while keeping the same top-level task. */
  selectFan(fanId) {
    return this.open({ fanId, group: this.group });
  }

  /** Change the top-level task while keeping the selected fan. */
  openGroup(group) {
    return this.open({ fanId: this.selectedFan, group });
  }

  _stateOf(step) {
    const collection = collectionOf(step);
    return {
      step,
      fans: this.fans,
      selectedFan: this.selectedFan,
      groups: this.groups,
      group: this.group,
      collection,
      objects: objectsOf(step, collection),
      confirmation: isConfirmationStep(step),
    };
  }

  state() {
    return this._stateOf(this.step);
  }

  /** Submit the current form or one of its structured actions. */
  async submit(payload) {
    let step;
    try {
      step = await this._post(payload);
    } catch (err) {
      // Some HA versions answer input-validation failure as a 400 with the
      // field errors in the response body rather than as a repeated form.
      if (!err?.body?.errors || !this.step) throw err;
      step = { ...this.step, errors: err.body.errors };
    }
    // Successful saves of this flow return to its task chooser. Keep the user
    // in the same workspace task instead of presenting that navigation form.
    if (isGroupStep(step)) step = await this._post({ action: this.group });
    this.step = step;
    return this.state();
  }

  /** Submit an add/edit/delete action of a structured collection menu. */
  collectionAction(action, objectId = null) {
    const collection = collectionOf(this.step);
    if (!collection) return this.submit({ action });
    if (collection.id === "rems" && objectId && !collection.objectField)
      return this.submit({ action: `${action}:${objectId}` });
    const payload = { action };
    if (objectId && collection.objectField)
      payload[collection.objectField] = objectId;
    return this.submit(payload);
  }
}
