/**
 * The settings of Ramses Extras that are described by their features: see
 * framework/helpers/config/settings.py. SettingsView shows them in place of the
 * form of the options flow.
 *
 * Each setting is a row, as in those forms. The ones that are used less are in
 * groups, closed, that say what they are set to. The features themselves are a
 * list of checkboxes.
 *
 * What is changed is kept while another of these sections is opened, and is in
 * the bar at the bottom, by section, until it is saved or discarded in one go.
 * After saving it can be undone from there.
 */

const WS = "ramses_extras/ramses_rf_ui/settings";

const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((child) => child !== null));
  return node;
};

/** A warning has bold words, and a line for each thing to know. */
const linesOf = (text) =>
  text
    .split("\n")
    .filter(Boolean)
    .map((line) =>
      el(
        "p",
        {},
        ...line
          .split("**")
          .map((part, i) => (i % 2 ? el("b", { textContent: part }) : part)),
      ),
    );

const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;

/** The id of a device setting, as the backend uses it in errors. */
const deviceItemId = (feature, device, key) => `device:${feature}:${device}:${key}`;

export class DescribedSettings {
  /**
   * @param {object} on What to do when something is `changed`, or `saved`,
   *   `field` to draw the row of one, and `name` for that of a section.
   */
  constructor(on) {
    this._on = on;
    this._editors = on.editors ?? new Map();
    this._ensureEditor = on.ensure;
    this._editorElement = null;
    this._editorStep = null;
    this._editorHolder = null;
    this._editorHolderStep = null;
    this._editorLoading = 0;
    this._editorTarget = null;
    this._hass = null;
    /** The steps of the options flow to pick from: `{name, steps}` a group. */
    this.groups = [];
    this.busy = false;
    this._sections = {};
    // What can be changed, by id: a setting by its key, a feature by "on:id".
    this._items = new Map();
    // What is filled in, and what is wrong with it according to the backend.
    this._draft = new Map();
    this._refused = new Map();
    // The features whose warning was read.
    this._understood = new Set();
    // What was there before the last save, to put back.
    this._former = null;
    this._message = null;
    // The groups that are open, and what keeps all that is drawn as it is now.
    this._opened = new Set();
    // A device fold another part of the panel asked to open once.
    this._focusDevice = null;
    this._syncs = [];
    // What was said last stays the same element, so that it is read out.
    this._said = el("p");
    this._said.setAttribute("role", "status");
    this._list = el("div", { className: "scopes" });
    this._left = el("p", { className: "muted" });
    this._buttons = el("div", { className: "bar-actions" });
    this.bar = el(
      "div",
      { className: "unsaved", hidden: true, tabIndex: -1 },
      this._said,
      this._list,
      this._left,
      this._buttons,
    );
    this.bar.setAttribute("role", "region");
    this.bar.setAttribute("aria-label", "Changes");
  }

  set hass(hass) {
    this._hass = hass;
    if (this._editorElement) this._editorElement.hass = hass;
  }

  get hass() {
    return this._hass;
  }

  async load() {
    this._take(await this.hass.callWS({ type: WS }));
  }

  /** What is drawn keeps its items: they only get other values. */
  _take({ groups, features, sections }) {
    this._sections = sections;
    const keep = (item) =>
      this._items.set(
        item.id,
        Object.assign(this._items.get(item.id) ?? {}, item),
      );
    for (const { id, on, ...feature } of features)
      keep({
        ...feature,
        id: `on:${id}`,
        feature: id,
        value: on,
        steps: ["features"],
      });
    const currentDeviceItems = new Set();
    for (const [step, section] of Object.entries(sections)) {
      const featureId = step.replace(/^feature_/, "");
      const owner = this._items.get(`on:${featureId}`);
      for (const { key, ...setting } of section.settings ?? [])
        keep({
          ...setting,
          id: key,
          owner,
          steps: owner?.parts.includes(key) ? [step, "features"] : [step],
        });
      for (const device of section.devices ?? [])
        for (const { key, ...setting } of section.device_settings ?? []) {
          const id = deviceItemId(featureId, device.id, key);
          currentDeviceItems.add(id);
          keep({
            ...setting,
            id,
            key,
            owner,
            steps: [step],
            deviceFeature: featureId,
            deviceId: device.id,
            deviceName: device.name,
            value: device.settings?.[key] ?? setting.default,
          });
        }
    }
    for (const [id, item] of this._items)
      if (item.deviceFeature && !currentDeviceItems.has(id)) this._items.delete(id);
    this.groups = groups;
  }

  /** Settings sections a feature-owned editor absorbs into its own UI. */
  _hiddenSteps() {
    const hidden = new Set();
    for (const editor of this._editors.values())
      for (const step of editor.absorbsSections ?? []) hidden.add(step);
    return hidden;
  }

  /** The settings editor step that absorbed this section, if one did. */
  absorbingStep(step) {
    for (const [stepId, editor] of this._editors)
      if (editor.absorbsSections?.includes(step)) return stepId;
    return null;
  }

  /** The groups without sections absorbed by a feature-owned editor. */
  visibleGroups() {
    const hidden = this._hiddenSteps();
    const groups = this.groups
      .map((group) => ({
        ...group,
        steps: group.steps.filter((step) => !hidden.has(step)),
      }))
      .filter(({ steps }) => steps.length);
    const listed = new Set(groups.flatMap(({ steps }) => steps));
    for (const [step, editor] of this._editors) {
      const nav = editor.navigation;
      if (!nav || hidden.has(step) || listed.has(step)) continue;
      const groupId = nav.group ?? groups[0]?.id ?? groups[0]?.name;
      if (!groupId) continue;
      let group = groups.find(({ id, name }) => id === groupId || name === groupId);
      if (!group) {
        group = { id: groupId, name: groupId, steps: [] };
        groups.push(group);
      }
      const after = nav.after ? group.steps.indexOf(nav.after) : -1;
      if (after === -1) group.steps.push(step);
      else group.steps.splice(after + 1, 0, step);
      listed.add(step);
    }
    return groups;
  }

  /** Labels of editor-owned sections that are not steps of the backend flow. */
  menuOptionLabels() {
    return Object.fromEntries(
      [...this._editors]
        .map(([step, editor]) => [step, editor.navigation?.label])
        .filter(([, label]) => label),
    );
  }

  /** Whether a section is one of these. */
  has(step) {
    if (this._hiddenSteps().has(step)) return false;
    return (
      step === "features" || step in this._sections || this._editors.has(step)
    );
  }

  /** Whether it is drawn with the form element of Home Assistant. */
  hasFields(step) {
    return step !== "features" && !this._editors.has(step);
  }

  /**
   * Open the fold of one device the next time its section is drawn.
   * Returns whether the section can have device folds at all.
   */
  openDevice(step, deviceId) {
    if (!this.has(step) || !deviceId) return false;
    const section = this._sections[step];
    if (!section?.devices?.some((device) => device.id === deviceId)) return false;
    const id = `device:${step}:${deviceId}`;
    this._opened.add(id);
    this._focusDevice = id;
    return true;
  }

  /**
   * Open the target of a deep link inside a feature-owned editor. The target
   * is kept while the editor module and element are still loading.
   */
  openEditorTarget(step, target = {}) {
    if (!this._editors.has(step)) return false;
    this._editorTarget = { step, ...target };
    this._applyEditorTarget();
    return true;
  }

  /** Give the target to its editor once that editor is really there. */
  _applyEditorTarget() {
    const target = this._editorTarget;
    if (!target || target.step !== this._editorStep || !this._editorElement)
      return false;
    const detail = { ...target };
    delete detail.step;
    const handled = this._editorElement.openTarget?.(detail);
    this._editorTarget = null;
    return handled !== false;
  }

  // ---- what is filled in ------------------------------------------------

  _now({ id, value }) {
    return this._draft.has(id) ? this._draft.get(id) : value;
  }

  /** What is changed. Not of a feature that is off: that is not shown. */
  get _changed() {
    return [...this._items.values()].filter(
      (item) =>
        this._now(item) !== item.value && (!item.owner || this._now(item.owner)),
    );
  }

  /** What is changed of features that are being turned off: not saved then. */
  get _leftOut() {
    return [...this._items.values()].filter(
      (item) =>
        this._now(item) !== item.value &&
        item.owner?.value &&
        !this._now(item.owner),
    );
  }

  /** These by section, under its name. */
  _bySection(items) {
    return Map.groupBy(
      items,
      ({ owner, steps }) => owner?.name ?? this._on.name(steps[0]),
    );
  }

  /** That some of it is left out, and why; empty when nothing is. */
  _leftOutWords() {
    return [...this._bySection(this._leftOut)]
      .map(
        ([section, items]) =>
          `Will not be saved, because ${section} is turned off: ${items
            .map((item) => this._label(item))
            .join(", ")}.`,
      )
      .join(" ");
  }

  get dirty() {
    return this._changed.length > 0 || Boolean(this._editorElement?.dirty);
  }

  /** Whether the dirty state is of a custom editor that cannot move sections. */
  get customDirty() {
    return Boolean(this._editorElement?.dirty);
  }

  /** The sections with something that is not saved yet. */
  get unsaved() {
    const steps = new Set(this._changed.flatMap(({ steps }) => steps));
    if (this._editorElement?.dirty && this._editorStep) steps.add(this._editorStep);
    return steps;
  }

  /** The name of a setting, with its device when it has one. */
  _label(item) {
    return item.deviceName ? `${item.deviceName}: ${item.name}` : item.name;
  }

  /** What is changed, a line for each. */
  changes() {
    const left = this._leftOutWords();
    const editor = this._editorElement?.dirty
      ? (this._editorElement.changes?.() ?? ["FAN Configuration: unsaved changes"])
      : [];
    return [
      ...editor,
      ...this._changed.map(
        (item) =>
          `${this._label(item)}: ${this._words(item, item.value)} → ${this._words(
            item,
            this._now(item),
          )}`,
      ),
      ...(left ? [left] : []),
    ];
  }

  _set(item, value) {
    this._draft.set(item.id, value);
    this._refused.delete(item.id);
    this._message = null;
    this._former = null;
    this._sync();
    this._on.changed();
  }

  /** Why something that is changed cannot be saved like this, or null. */
  _wrong(item) {
    const now = this._now(item);
    if (this._refused.has(item.id)) return this._refused.get(item.id);
    if (item.warning && now && !this._understood.has(item.id))
      return "Read the warning first.";
    if (typeof item.value !== "number") return null;
    const { minimum, maximum, factor = 1, integer = true } = item;
    const valid =
      typeof now === "number" &&
      Number.isFinite(now) &&
      (!integer || Number.isInteger(now)) &&
      now >= minimum &&
      now <= maximum;
    if (valid) return null;
    return `${integer && factor === 1 ? "A whole number between" : "Between"} ${this._number(
      item,
      minimum,
    )} and ${this._words(item, maximum)}.`;
  }

  _number({ factor = 1 }, value) {
    return (value / factor).toLocaleString(this.hass.locale?.language);
  }

  /** A value in words. */
  _words(item, value) {
    if (item.choices) return item.choices.find(([v]) => v === value)?.[1] ?? value;
    if (typeof value === "boolean") return value ? "on" : "off";
    if (typeof value === "number")
      return `${this._number(item, value)}${item.unit && ` ${item.unit}`}`;
    // A number that is still being typed.
    return value || item.empty || "…";
  }

  // ---- saving -------------------------------------------------------------

  /** Save all of it; false when that was not possible. */
  async save() {
    let editorWasDirty = false;
    if (this._editorElement?.dirty) {
      editorWasDirty = true;
      const editorSaved = await this._editorElement.save?.();
      if (!editorSaved) return false;
    }
    const changed = this._changed;
    if (changed.some((item) => this._wrong(item))) return false;
    if (!changed.length) {
      if (editorWasDirty) this._on.saved();
      return true;
    }
    const former = new Map(changed.map(({ id, value }) => [id, value]));
    const saved = await this._send(
      new Map(changed.map((item) => [item.id, this._now(item)])),
      this._understood,
    );
    if (saved) {
      this._former = former;
      this._message = { text: "Saved." };
      this._sync();
    }
    return saved;
  }

  async undo() {
    // A warning was read before, for what is turned on again.
    if (!(await this._send(this._former, new Set(this._former.keys())))) return;
    this._former = null;
    this._message = { text: "Undone: as it was before." };
    this._sync();
  }

  /** Save these values; `understood` are the features whose warning was read. */
  async _send(values, understood) {
    if (this.busy) return false;
    const features = {};
    const options = {};
    const deviceOptions = {};
    for (const [id, value] of values) {
      const item = this._items.get(id);
      if (item.feature) features[item.feature] = value;
      else if (item.deviceFeature) {
        deviceOptions[item.deviceFeature] ??= {};
        deviceOptions[item.deviceFeature][item.deviceId] ??= {};
        deviceOptions[item.deviceFeature][item.deviceId][item.key] = value;
      } else options[id] = value;
    }
    this.busy = true;
    this._message = null;
    this._sync();
    try {
      const answer = await this.hass.callWS({
        type: `${WS}/save`,
        features,
        options,
        device_options: deviceOptions,
        understood: Object.fromEntries(
          [...understood]
            .map((id) => this._items.get(id))
            .filter((item) => item.warning && features[item.feature])
            .map((item) => [item.feature, true]),
        ),
      });
      if (answer.errors) {
        for (const [key, why] of Object.entries(answer.errors)) {
          const id = this._items.has(key) ? key : `on:${key}`;
          this._refused.set(id, why);
        }
        this._message = { error: true, text: "Not saved: see what is red." };
        return false;
      }
      this._take(answer);
      this._forget();
      this._on.saved();
      return true;
    } catch (err) {
      this._message = { error: true, text: `Not saved: ${err?.message || err}` };
      return false;
    } finally {
      this.busy = false;
      this._sync();
    }
  }

  _forget() {
    this._draft.clear();
    this._refused.clear();
    this._understood.clear();
  }

  discard() {
    this._editorElement?.discard?.();
    this._forget();
    this._message = null;
    this._sync();
    this._on.changed();
  }

  /** Another page is opened: what was saved can not be undone any more. */
  rest() {
    this._former = null;
    this._message = null;
    this._sync();
  }

  // ---- drawing --------------------------------------------------------------

  /** A section, by its step. It keeps itself up to date from then on. */
  render(step) {
    this._syncs = [];
    const editor = this._editors.get(step);
    if (!editor) {
      this._editorElement = null;
      this._editorStep = null;
      this._editorHolder = null;
      this._editorHolderStep = null;
    }
    const body =
      step === "features"
        ? this._renderFeatures()
        : editor
          ? this._renderEditor(step, editor)
          : this._renderFields(step);
    this._sync();
    return body;
  }

  /**
   * The feature-owned editor of a settings section. It is loaded lazily and
   * remains responsible for its own options-flow steps, validation and saves.
   */
  _renderEditor(step, editor) {
    // Settings pages are drawn again while navigation work finishes. A
    // feature-owned editor is stateful, so the same step keeps the same
    // holder and element instead of losing the edit that is in progress.
    if (this._editorHolderStep === step && this._editorHolder)
      return this._editorHolder;
    this._editorElement = null;
    this._editorStep = null;
    const holder = el(
      "div",
      { className: "feature-settings-editor" },
      el("p", { className: "muted", textContent: "Loading…" }),
    );
    this._editorHolder = holder;
    this._editorHolderStep = step;
    const loading = ++this._editorLoading;
    (async () => {
      const loaded = editor.create
        ? await Promise.resolve(true)
        : this._ensureEditor
          ? await this._ensureEditor(editor.featureId, editor)
          : false;
      if (!holder.isConnected || loading !== this._editorLoading) return;
      if (!loaded) {
        holder.replaceChildren(
          el("p", {
            className: "error",
            textContent: "This settings editor could not be loaded.",
          }),
        );
        return;
      }
      const element = editor.create?.() ?? document.createElement(editor.element);
      element.setConfig?.(editor.config ?? {});
      this._editorElement = element;
      this._editorStep = step;
      holder.replaceChildren(element);
      if (this._hass) element.hass = this._hass;
      element.editorConnected?.();
      this._applyEditorTarget();
    })();
    return holder;
  }

  /** Show it as it is now, without drawing it again: something can be typed. */
  _sync() {
    for (const sync of this._syncs) sync();
    this._drawBar();
  }

  _renderFeatures() {
    const list = el("div", { className: "features" });
    list.setAttribute("role", "group");
    list.setAttribute("aria-label", "Features");
    for (const item of this._items.values()) {
      if (!item.feature) continue;
      list.append(this._renderTick(item, item.description));
      const { parts, warning } = item;
      if (parts.length)
        list.append(
          this._below(
            item,
            `What to show of ${item.name}`,
            () => this._now(item),
            parts.map((key) => this._renderTick(this._items.get(key))),
          ),
        );
      if (warning)
        list.append(
          this._below(
            item,
            `About the ${item.name}`,
            () => this._now(item) && !item.value,
            [...linesOf(warning), this._renderUnderstood(item)],
          ),
        );
    }
    return list;
  }

  /** What belongs to a checkbox, below it while `shown` says so. */
  _below(item, label, shown, children) {
    const box = el("div", { className: "tick-more", hidden: !shown() }, ...children);
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", label);
    this._syncs.push(() => {
      const opens = box.hidden && shown();
      box.hidden = !shown();
      // Not behind the bar with the changes.
      if (opens) box.scrollIntoView({ block: "nearest" });
    });
    return box;
  }

  _tick(text, more, get, set) {
    const input = el("input", { type: "checkbox" });
    input.addEventListener("change", () => set(input.checked));
    const row = el(
      "label",
      { className: "setting-tick" },
      input,
      el(
        "span",
        {},
        text,
        more ? el("small", { className: "muted", textContent: more }) : null,
      ),
    );
    this._syncs.push(() => {
      input.checked = get();
      input.disabled = this.busy;
    });
    return { row, input };
  }

  _renderTick(item, more) {
    const { row, input } = this._tick(
      item.name,
      more,
      () => this._now(item),
      (on) => this._set(item, on),
    );
    input.dataset.setting = item.id;
    this._syncs.push(() =>
      row.classList.toggle("changed", this._now(item) !== item.value),
    );
    return row;
  }

  _renderUnderstood(item) {
    return this._tick(
      "I understand",
      null,
      () => this._understood.has(item.id),
      (on) => {
        if (on) this._understood.add(item.id);
        else this._understood.delete(item.id);
        this._refused.delete(item.id);
        this._sync();
      },
    ).row;
  }

  /** The settings of a section, those of its groups below the others. */
  _renderFields(step) {
    const {
      settings = [],
      groups = [],
      device_settings: deviceSettings = [],
      devices = [],
    } = this._sections[step];
    const rows = new Map(
      settings.map(({ key }) => [key, this._renderField(this._items.get(key))]),
    );
    const folds = groups.map((group) =>
      this._renderGroup(
        group,
        group.keys.map((key) => {
          const row = rows.get(key);
          rows.delete(key);
          return row;
        }),
      ),
    );
    const deviceFolds = devices.map((device) =>
      this._renderDevice(step, device, deviceSettings),
    );
    return el("div", {}, ...rows.values(), ...folds, ...deviceFolds);
  }

  /** The settings of one compatible device, closed until it is opened. */
  _renderDevice(step, device, deviceSettings) {
    const featureId = step.replace(/^feature_/, "");
    const items = deviceSettings.map(({ key }) =>
      this._items.get(deviceItemId(featureId, device.id, key)),
    );
    const rows = items.map((item) => this._renderField(item));
    const state = el("small", { className: "muted" });
    const dot = el("span", { className: "nav-dot", title: "Not saved yet" });
    const id = `device:${step}:${device.id}`;
    const fold = el(
      "details",
      { className: "fold device-fold", open: this._opened.has(id) },
      el("summary", {}, el("span", {}, device.name, state), dot),
      el("div", {}, ...rows),
    );
    fold.addEventListener("toggle", () =>
      this._opened[fold.open ? "add" : "delete"](id),
    );
    if (this._focusDevice === id) {
      this._focusDevice = null;
      setTimeout(() => fold.scrollIntoView?.({ block: "nearest" }), 0);
    }
    this._syncs.push(() => {
      const enabled = items.find(({ key }) => key === "enabled");
      state.textContent = enabled && this._now(enabled) ? "enabled" : "disabled";
      dot.hidden = items.every((item) => this._now(item) === item.value);
    });
    return fold;
  }

  _renderGroup({ name, summary, keys }, rows) {
    const now = el("small", { className: "muted" });
    const dot = el("span", { className: "nav-dot", title: "Not saved yet" });
    const fold = el(
      "details",
      { className: "fold", open: this._opened.has(name) },
      el("summary", {}, el("span", {}, name, now), dot),
      el("div", {}, ...rows),
    );
    fold.addEventListener("toggle", () =>
      this._opened[fold.open ? "add" : "delete"](name),
    );
    const items = keys.map((key) => this._items.get(key));
    this._syncs.push(() => {
      now.textContent = summary.replace(/\{(\w+)\}/g, (_all, key) => {
        const item = this._items.get(key);
        return this._words(item, this._now(item));
      });
      dot.hidden = items.every((item) => this._now(item) === item.value);
    });
    return fold;
  }

  /** A setting, in the form element of Home Assistant. */
  _renderField(item) {
    const { id, name, help, choices, factor = 1, integer = true, unit } = item;
    const number = typeof item.value === "number";
    const field = { name: id };
    if (choices)
      Object.assign(field, {
        // Else it can be emptied.
        required: true,
        selector: {
          select: {
            mode: "dropdown",
            options: choices.map(([value, label]) => ({ value, label })),
          },
        },
      });
    else if (number)
      field.selector = {
        number: {
          min: item.minimum / factor,
          max: item.maximum / factor,
          step: item.step ?? (factor === 1 && integer ? 1 : "any"),
          mode: "box",
          unit_of_measurement: unit,
        },
      };
    else if (typeof item.value === "boolean") field.selector = { boolean: {} };
    // What is used when it is empty is in the field then.
    else
      Object.assign(field, {
        default: item.default || item.empty,
        selector: { text: {} },
      });

    const { row, form } = this._on.field(
      field,
      name,
      typeof item.value === "boolean" || !item.default
        ? help
        : `${help} Default: ${this._words(item, item.default)}.`.trim(),
    );
    row.dataset.setting = id;
    const wrong = el("p", { className: "wrong" });
    wrong.setAttribute("role", "alert");
    row.append(wrong);

    // What is in the field, and the value that stands for.
    const shown = (value) => {
      if (!number) return value;
      return typeof value === "number" ? value / factor : undefined;
    };
    const read = (typed) => {
      if (typeof typed === "boolean") return typed;
      if (!number) return typed?.trim() || item.default;
      return typeof typed === "number"
        ? Number((typed * factor).toFixed(6))
        : "";
    };
    let typed = shown(this._now(item));
    form.addEventListener("value-changed", (e) => {
      typed = e.detail.value[id];
      this._set(item, read(typed));
    });
    this._syncs.push(() => {
      const now = this._now(item);
      // Else it stays as it is typed.
      if (read(typed) !== now) typed = shown(now);
      form.data = { [id]: typed };
      form.disabled = this.busy;
      const why = this._wrong(item);
      wrong.textContent = why ?? "";
      row.classList.toggle("wrong", Boolean(why));
      row.classList.toggle("changed", now !== item.value);
    });
    this._syncs.at(-1)();
    form.schema = [field];
    return row;
  }

  /** All that is changed, and what to do with it. */
  _drawBar() {
    const changed = this._changed;
    const busy = this.busy;
    this.bar.hidden = !changed.length && !this._message;
    // The same as it was: do not take away the button that has the focus.
    const text = JSON.stringify([
      this.changes(),
      changed.map((item) => this._wrong(item)),
      this._message,
      busy,
      Boolean(this._former),
    ]);
    if (text === this._drawn) return;
    this._drawn = text;

    const act = (label, className, run, disabled = busy) => {
      const button = el("button", {
        className: `act ${className}`,
        textContent: label,
        disabled,
      });
      button.addEventListener("click", run);
      return button;
    };
    this._said.className = this._message?.error ? "wrong" : "";
    this._said.textContent = this._message?.text ?? "";
    const buttons = [];
    if (changed.length)
      buttons.push(
        act("Discard", "discard", () => this.discard()),
        act(
          busy ? "Saving…" : `Save ${plural(changed.length, "change")}`,
          "accept",
          () => this.save(),
          busy || changed.some((item) => this._wrong(item)),
        ),
      );
    else if (this._former) buttons.push(act("Undo", "", () => this.undo()));
    // The button that was used is another one now, or gone: go on from here.
    const { activeElement } = this.bar.getRootNode();
    const used = this.bar.contains(activeElement);
    this._list.replaceChildren(
      ...[...this._bySection(changed)].map((scope) => this._renderScope(...scope)),
    );
    this._left.textContent = this._leftOutWords();
    this._buttons.replaceChildren(...buttons);
    if (used) this.bar.focus({ preventScroll: true });
  }

  /** A button that puts back some of what is changed. */
  _renderBack(name, items) {
    const back = el("button", {
      className: "undo-one",
      title: "Leave it as it was",
      textContent: "×",
      disabled: this.busy,
    });
    back.setAttribute("aria-label", `Leave it as it was: ${name}`);
    back.addEventListener("click", () => {
      for (const { id } of items) {
        this._draft.delete(id);
        this._refused.delete(id);
      }
      this._sync();
      this._on.changed();
    });
    return back;
  }

  /** What is changed in a section. */
  _renderScope(section, items) {
    const scope = el(
      "div",
      { className: "scope" },
      el("b", { textContent: section }),
      items.length > 1 ? this._renderBack(`all of ${section}`, items) : null,
      el("ul", {}, ...items.map((item) => this._renderChange(item))),
    );
    scope.setAttribute("role", "group");
    scope.setAttribute("aria-label", section);
    return scope;
  }

  _renderChange(item) {
    const wrong = this._wrong(item);
    return el(
      "li",
      { className: wrong ? "wrong" : "" },
      el(
        "span",
        {},
        `${this._label(item)}: `,
        el("s", { textContent: this._words(item, item.value) }),
        ` ${this._words(item, this._now(item))}`,
        wrong ? el("small", { textContent: wrong }) : null,
      ),
      this._renderBack(this._label(item), [item]),
    );
  }
}

export const DESCRIBED_STYLE = `
  .field.changed ha-form { box-shadow: 0 2px var(--warning-color, #ffa600); }
  .field.wrong ha-form { box-shadow: 0 2px var(--error-color, #db4437); }
  .field.wrong { flex-wrap: wrap; row-gap: 6px; }
  .field > .wrong { flex-basis: 100%; margin: 0; font-size: 14px; }
  .field > .wrong:empty { display: none; }
  .settings p.wrong { color: var(--error-color, #db4437); }
  .fold { border-top: 1px solid var(--divider-color); }
  .fold summary {
    display: flex; align-items: center; gap: 12px; min-height: 56px;
    padding: 6px 0; box-sizing: border-box; cursor: pointer; list-style: none;
  }
  .fold summary::-webkit-details-marker { display: none; }
  .fold summary > span:first-child { flex: 1; min-width: 0; }
  .fold summary small { display: block; margin-top: 2px; font-size: 13px; }
  .fold summary::after {
    content: ""; flex: none; width: 8px; height: 8px; margin: 0 6px;
    border: solid var(--secondary-text-color); border-width: 0 2px 2px 0;
    transform: translateY(-2px) rotate(45deg);
  }
  .fold[open] summary::after { transform: translateY(2px) rotate(-135deg); }
  .fold > div {
    margin-bottom: 10px; padding-inline-start: 14px;
    border-inline-start: 2px solid var(--primary-color);
  }
  .fold .field:first-child { border-top: none; }
  .setting-tick {
    display: flex; align-items: flex-start; gap: 14px; padding: 10px 0;
    cursor: pointer; line-height: 1.35;
  }
  .setting-tick input {
    flex: none; width: 20px; height: 20px; margin: 0;
    accent-color: var(--primary-color);
  }
  .setting-tick small { display: block; margin-top: 2px; font-size: 13px; }
  .setting-tick.changed input {
    outline: 2px solid var(--warning-color, #ffa600); outline-offset: 2px;
  }
  .tick-more { padding-inline-start: 34px; scroll-margin-bottom: 150px; }
  .tick-more p { margin: 0 0 8px; font-size: 14px; }
  .nav-dot {
    flex: none; width: 10px; height: 10px; border-radius: 50%;
    background: var(--warning-color, #ffa600);
  }
  .section-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 20px; }
  .section-actions .act { min-height: 44px; padding: 8px 16px; margin: 0; }
  .unsaved {
    grid-column: 1 / -1; position: sticky; bottom: 8px; z-index: 2;
    display: flex; flex-wrap: wrap; align-items: center; gap: 10px 12px;
    padding: 10px 16px; border-radius: 12px;
    background: var(--card-background-color);
    border: 1px solid var(--divider-color);
    box-shadow: 0 0 16px 4px rgba(0, 0, 0, .3);
  }
  .unsaved[hidden] { display: none; }
  .unsaved:focus { outline: none; }
  .unsaved p { margin: 0; }
  .unsaved p:empty, .scopes:empty { display: none; }
  .unsaved p.muted { flex-basis: 100%; order: -1; font-size: 13px; }
  .scopes {
    display: grid; gap: 8px; flex: 1 1 380px; min-width: 0;
    max-height: 132px; overflow-y: auto;
  }
  .scope { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; }
  .scope b { font-size: 13px; }
  .scope ul {
    display: flex; flex-wrap: wrap; gap: 6px 8px; min-width: 0;
    margin: 0; padding: 0; list-style: none;
  }
  .unsaved li {
    display: flex; align-items: center; min-width: 0; font-size: 14px;
    padding-inline-start: 12px; border-radius: 18px;
    border: 1px solid var(--divider-color);
  }
  .unsaved li.wrong { border-color: var(--error-color, #db4437); }
  .unsaved li span { min-width: 0; overflow-wrap: anywhere; }
  .unsaved li small { display: block; color: var(--error-color, #db4437); }
  .unsaved li s { color: var(--secondary-text-color); }
  .undo-one { flex: none; width: 40px; height: 36px; font-size: 18px; }
  .bar-actions { display: flex; gap: 8px; margin-inline-start: auto; }
  .bar-actions .act { min-height: 44px; padding: 8px 16px; margin: 0; }
  @media (max-width: 760px) {
    .unsaved { padding: 10px; margin: 0 -4px; }
    .scopes { flex-basis: 100%; max-height: 104px; }
    .scopes:not(:empty) ~ .bar-actions { width: 100%; }
    .scopes:not(:empty) ~ .bar-actions .act { flex: 1; }
  }
`;
