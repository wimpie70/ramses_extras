/**
 * The settings of Ramses Extras that are described by their features: see
 * framework/helpers/config/settings.py. SettingsView shows them in place of the
 * form of the options flow.
 *
 * They are sentences. A value in one is a button: it opens below its sentence,
 * with what it can be. The features themselves are a list of checkboxes.
 *
 * What is changed is kept while another of these sections is opened, and is in
 * the bar at the bottom, all of it, until it is saved or discarded in one go.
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

export class DescribedSettings {
  /** @param {object} on What to do when something is `changed`, or `saved`. */
  constructor(on) {
    this._on = on;
    this.hass = null;
    /** The steps of the options flow to pick from: also those not in here. */
    this.menu = [];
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
    // The section that is drawn, the value that is open in it, and what
    // keeps all of it as it should be.
    this._step = null;
    this._open = null;
    this._syncs = [];
    // What was said last stays the same element, so that it is read out.
    this._said = el("p");
    this._said.setAttribute("role", "status");
    this._list = el("ul");
    this._buttons = el("div", { className: "bar-actions" });
    this.bar = el(
      "div",
      { className: "unsaved", hidden: true, tabIndex: -1 },
      this._said,
      this._list,
      this._buttons,
    );
    this.bar.setAttribute("role", "region");
    this.bar.setAttribute("aria-label", "Changes");
  }

  async load() {
    this._take(await this.hass.callWS({ type: WS }));
  }

  /** What is drawn keeps its items: they only get other values. */
  _take({ menu, features, sections }) {
    this.menu = menu;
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
    for (const [step, { settings }] of Object.entries(sections)) {
      const owner = this._items.get(`on:${step.replace(/^feature_/, "")}`);
      for (const { key, ...setting } of settings)
        keep({
          ...setting,
          id: key,
          owner,
          steps: owner?.parts.includes(key) ? [step, "features"] : [step],
        });
    }
  }

  /** Whether a section is one of these. */
  has(step) {
    return step === "features" || step in this._sections;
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

  get dirty() {
    return this._changed.length > 0;
  }

  /** The sections with something that is not saved yet. */
  get unsaved() {
    return new Set(this._changed.flatMap(({ steps }) => steps));
  }

  /** What is changed, a line for each. */
  changes() {
    return this._changed.map(
      (item) =>
        `${item.name}: ${this._short(item, item.value)} → ${this._short(
          item,
          this._now(item),
        )}`,
    );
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
    const { minimum, maximum, factor } = item;
    if (Number.isInteger(now) && now >= minimum && now <= maximum) return null;
    return `${factor === 1 ? "A whole number between" : "Between"} ${this._number(
      item,
      minimum,
    )} and ${this._words(item, maximum)}.`;
  }

  _number({ factor }, value) {
    return (value / factor).toLocaleString(this.hass.locale?.language);
  }

  /** A value as it is in its sentence. */
  _words(item, value) {
    if (item.choices) return item.choices.find(([v]) => v === value)?.[1] ?? value;
    if (typeof value === "boolean") return item.words[value ? 0 : 1];
    if (typeof value === "number")
      return `${this._number(item, value)}${item.unit && ` ${item.unit}`}`;
    // A number that is still being typed.
    return value || item.empty || "…";
  }

  /** A value where its name is next to it. */
  _short(item, value) {
    if (typeof value === "boolean") return value ? "on" : "off";
    return this._words(item, value);
  }

  // ---- saving -------------------------------------------------------------

  /** Save all of it; false when that was not possible. */
  async save() {
    const changed = this._changed;
    if (changed.some((item) => this._wrong(item))) return false;
    const former = new Map(changed.map(({ id, value }) => [id, value]));
    const saved = await this._send(
      new Map(changed.map((item) => [item.id, this._now(item)])),
    );
    if (saved) {
      this._former = former;
      this._message = { text: "Saved." };
      this._closeEditor();
    }
    return saved;
  }

  async undo() {
    if (!(await this._send(this._former))) return;
    this._former = null;
    this._message = { text: "Undone: as it was before." };
    this._sync();
  }

  async _send(values) {
    if (this.busy) return false;
    const features = {};
    const options = {};
    for (const [id, value] of values) {
      const { feature } = this._items.get(id);
      if (feature) features[feature] = value;
      else options[id] = value;
    }
    this.busy = true;
    this._message = null;
    this._sync();
    try {
      const answer = await this.hass.callWS({
        type: `${WS}/save`,
        features,
        options,
        // It was read, or it was on already.
        understood: Object.fromEntries(
          Object.entries(features).filter(([, on]) => on),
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
    // The same one again: what was open in it still is.
    const open = step === this._step ? this._open?.item.id : null;
    this._step = step;
    this._syncs = [];
    this._open = null;
    const body =
      step === "features" ? this._renderFeatures() : this._renderSentences(step);
    if (open)
      for (const button of body.querySelectorAll("[data-setting]"))
        if (button.dataset.setting === open) button.click();
    this._sync();
    return body;
  }

  /** Show it as it is now, without drawing it again: something can be typed. */
  _sync() {
    for (const sync of this._syncs) sync();
    this._open?.sync();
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

  _renderSentences(step) {
    const body = el("div", { className: "sentences" });
    for (const text of this._sections[step].sentences) {
      const below = el("div");
      const parts = text
        .split(/\{(\w+)\}/)
        .map((part, i) =>
          i % 2 ? this._renderValue(this._items.get(part), below) : part,
        );
      body.append(el("p", { className: "sentence" }, ...parts), below);
    }
    return body;
  }

  /** The value in a sentence; `below` is where it is opened. */
  _renderValue(item, below) {
    const button = el("button", { className: "value", title: item.name });
    button.dataset.setting = item.id;
    button.addEventListener("click", () => {
      const open = this._open?.item !== item;
      this._closeEditor();
      if (open) this._openEditor(item, button, below);
    });
    this._syncs.push(() => {
      const now = this._now(item);
      button.textContent = this._words(item, now);
      button.classList.toggle("changed", now !== item.value);
      button.classList.toggle("wrong", Boolean(this._wrong(item)));
      button.setAttribute("aria-expanded", String(this._open?.item === item));
    });
    return button;
  }

  _closeEditor() {
    this._open?.box.remove();
    this._open = null;
    this._sync();
  }

  _openEditor(item, button, below) {
    const syncs = [];
    const box = el("div", { className: "editor" });
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", item.name);
    box.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      this._closeEditor();
      button.focus();
    });
    box.append(el("h3", { textContent: item.name }));

    const picks =
      item.choices ??
      (typeof item.value === "boolean"
        ? [true, false].map((value) => [value, this._words(item, value)])
        : item.common?.map((value) => [value, this._words(item, value)]));
    if (picks)
      box.append(
        el(
          "div",
          { className: "picks" },
          ...picks.map(([value, text]) => {
            const pick = el("button", { className: "pick", textContent: text });
            pick.addEventListener("click", () => this._set(item, value));
            syncs.push(() => {
              pick.setAttribute("aria-pressed", String(this._now(item) === value));
              pick.disabled = this.busy;
            });
            return pick;
          }),
        ),
      );
    if (!item.choices && typeof item.value !== "boolean")
      box.append(this._renderInput(item, syncs));

    const wrong = el("p", { className: "wrong" });
    wrong.setAttribute("role", "alert");
    const back = el("button", {
      className: "back-to-default",
      textContent: `Back to the default: ${this._words(item, item.default)}`,
    });
    back.addEventListener("click", () => this._set(item, item.default));
    syncs.push(() => {
      wrong.textContent = this._wrong(item) ?? "";
      back.hidden = this._now(item) === item.default;
      back.disabled = this.busy;
    });
    box.append(wrong);
    if (item.help) box.append(el("p", { className: "muted", textContent: item.help }));
    box.append(back);

    this._open = { item, box, sync: () => syncs.forEach((sync) => sync()) };
    below.append(box);
    this._sync();
    box.scrollIntoView({ block: "nearest" });
    (
      box.querySelector('[aria-pressed="true"]') ??
      box.querySelector("button, input")
    ).focus({ preventScroll: true });
  }

  /** To type it: a number is typed in its unit. */
  _renderInput(item, syncs) {
    const { factor, unit } = item;
    const number = typeof item.value === "number";
    const input = el("input", {
      type: number ? "number" : "text",
      placeholder: number ? "" : item.default || item.empty,
    });
    if (number) {
      input.min = item.minimum / factor;
      input.max = item.maximum / factor;
      input.step = "any";
      input.inputMode = factor > 1 ? "decimal" : "numeric";
    } else input.spellcheck = false;
    input.setAttribute("aria-label", item.name);
    const read = () => {
      const typed = input.value.trim();
      if (!number) return typed || item.default;
      // Not a number yet: shown as it is, and said to be wrong.
      const value = Number((Number(typed) * factor).toFixed(6));
      return typed === "" || Number.isNaN(value) ? typed : value;
    };
    const show = () => {
      const now = this._now(item);
      input.value = typeof now === "number" ? now / factor : now;
    };
    show();
    input.addEventListener("input", () => this._set(item, read()));
    syncs.push(() => {
      input.disabled = this.busy;
      input.setAttribute("aria-invalid", String(Boolean(this._wrong(item))));
      // Not what is typed right now: that would move the cursor.
      if (read() !== this._now(item)) show();
    });
    return el(
      "div",
      { className: number ? "typed number" : "typed" },
      input,
      unit ? el("span", { textContent: unit }) : null,
    );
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
    this._list.replaceChildren(...changed.map((item) => this._renderChange(item)));
    this._buttons.replaceChildren(...buttons);
    if (used) this.bar.focus({ preventScroll: true });
  }

  _renderChange(item) {
    const undo = el("button", {
      className: "undo-one",
      title: "Leave it as it was",
      textContent: "×",
      disabled: this.busy,
    });
    undo.setAttribute("aria-label", `Leave it as it was: ${item.name}`);
    undo.addEventListener("click", () => {
      this._draft.delete(item.id);
      this._refused.delete(item.id);
      this._sync();
      this._on.changed();
    });
    const wrong = this._wrong(item);
    return el(
      "li",
      { className: wrong ? "wrong" : "" },
      el(
        "span",
        {},
        `${item.name}: `,
        el("s", { textContent: this._short(item, item.value) }),
        ` ${this._short(item, this._now(item))}`,
        wrong ? el("small", { textContent: wrong }) : null,
      ),
      undo,
    );
  }
}

export const DESCRIBED_STYLE = `
  .sentences { padding-bottom: 4px; }
  .sentence { margin: 10px 0 0; font-size: 18px; line-height: 2.1; }
  .value {
    padding: 2px 8px; font-size: inherit; line-height: 1.4;
    text-align: start; overflow-wrap: anywhere;
    border-radius: 6px 6px 0 0; color: var(--primary-text-color);
    background: rgba(var(--rgb-primary-color, 3, 169, 244), .16);
    border-bottom: 2px solid var(--primary-color);
  }
  .value.changed { border-color: var(--warning-color, #ffa600); }
  .value.wrong { border-color: var(--error-color, #db4437); }
  .value[aria-expanded="true"] {
    background: var(--primary-color); color: var(--text-primary-color, #fff);
  }
  .editor {
    margin: 10px 0 6px; padding: 14px; scroll-margin-bottom: 150px;
    border: 1px solid var(--divider-color); border-radius: 10px;
  }
  .editor h3 { margin: 0 0 10px; font-size: 15px; font-weight: 500; }
  .editor p { margin: 10px 0 0; font-size: 14px; }
  .editor .wrong:empty { display: none; }
  .settings p.wrong { color: var(--error-color, #db4437); }
  .picks { display: flex; flex-wrap: wrap; gap: 8px; }
  .pick {
    min-height: 44px; padding: 8px 16px; border-radius: 8px;
    border: 1px solid var(--divider-color); text-align: start;
  }
  .pick[aria-pressed="true"] {
    background: var(--primary-color); border-color: var(--primary-color);
    color: var(--text-primary-color, #fff);
  }
  .typed { display: flex; align-items: center; gap: 8px; margin-top: 10px; }
  .editor h3 + .typed { margin-top: 0; }
  .typed input {
    box-sizing: border-box; flex: 1; min-width: 0; height: 44px;
    /* Smaller, and an iPhone zooms in on it. */
    font: inherit; font-size: 16px; padding: 0 10px; border-radius: 8px;
    border: 1px solid var(--divider-color);
    background: var(--primary-background-color); color: var(--primary-text-color);
  }
  .typed.number input { flex: 0 1 140px; }
  .typed input[aria-invalid="true"] { border-color: var(--error-color, #db4437); }
  .back-to-default {
    margin-top: 6px; padding: 8px 0; min-height: 40px; text-align: start;
    color: var(--primary-color); overflow-wrap: anywhere;
  }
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
  .unsaved[hidden], .back-to-default[hidden] { display: none; }
  .unsaved:focus { outline: none; }
  .unsaved p { margin: 0; }
  .unsaved p:empty, .unsaved ul:empty { display: none; }
  .unsaved ul {
    display: flex; flex-wrap: wrap; gap: 6px 8px; flex: 1 1 380px; min-width: 0;
    max-height: 132px; overflow-y: auto; margin: 0; padding: 0; list-style: none;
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
    .unsaved ul { flex-basis: 100%; max-height: 84px; }
    .unsaved ul:not(:empty) + .bar-actions { width: 100%; }
    .unsaved ul:not(:empty) + .bar-actions .act { flex: 1; }
  }
`;
