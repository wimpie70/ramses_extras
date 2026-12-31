/* global AbortController, URL, localStorage */
/**
 * The schedules of the Heating Control feature. The heating card and dashboard
 * of the RAMSES RF UI load this module when the systems tree names it, and call
 * what `createSchedules` returns.
 *
 * Setpoints and schedules on the heating card and dashboard: the day of the
 * house, the day of each zone, the setpoint, and the window to change the 7
 * days of a zone. Everything goes through the services of ramses_cc, and the
 * controller keeps the schedules: a change is a draft until it is sent.
 */

const load = (name) =>
  import(
    new URL(`./${name}${new URL(import.meta.url).search}`, import.meta.url)
      .href
  );
/** From the card that shows this, see `createSchedules`. */
let esc, errorText, fmtTemp, readings, statesOf, systemName;
const {
  DAY,
  DAYS,
  EXAMPLES,
  MAX_CHANGES,
  STEP,
  WATER_EXAMPLES,
  alike,
  carried,
  clock,
  copyOf,
  daysText,
  houseNow,
  nextChange,
  partsOf,
  readSchedule,
  readWords,
  sameWeek,
  valueAt,
  writeSchedule,
} = await load("schedule-data.js");

const CC = "ramses_cc";
/** The temperatures at the bottom and the top of the chart. */
const [LOW, HIGH] = [8, 27];
const FOLLOW = "follow_schedule";
/** How often schedules are read again by themselves, while they are shown. */
const READ_AGAIN_MS = 60 * 60 * 1000;
/** So many failed reads in a row is no bad reception anymore. */
const FAILED_TOO_OFTEN = 30;
/** The controllers with their schedules folded, kept in this browser. */
const FOLDED_KEY = "ramses_extras.schedules_folded";
/** The failed reads of each controller, kept in this browser. */
const FAILED_KEY = "ramses_extras.schedules_failed";

const readKept = (key) => {
  try {
    return JSON.parse(localStorage.getItem(key));
  } catch {
    return null;
  }
};
const keep = (key, value) => {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Then only until the page is loaded again.
  }
};

const text = (value) =>
  typeof value === "boolean" ? (value ? "On" : "Off") : fmtTemp(value);
const percent = (minute) => Number(((minute / DAY) * 100).toFixed(3));
const clamp = (v, low, high) => Math.max(low, Math.min(high, v));

/** From cold to warm; each is `[temperature, red, green, blue]`. */
const SCALE = [
  [5, 36, 62, 84],
  [15, 42, 85, 110],
  [17, 58, 110, 130],
  [19, 201, 162, 74],
  [21, 240, 138, 36],
  [24, 224, 73, 47],
];
export const colorOf = (value) => {
  if (typeof value === "boolean") return value ? "#0277bd" : "#455a64";
  const v = clamp(value, SCALE[0][0], SCALE.at(-1)[0]);
  const i = Math.max(1, SCALE.findIndex(([t]) => v <= t));
  const [a, b] = [SCALE[i - 1], SCALE[i]];
  const part = (v - a[0]) / (b[0] - a[0]);
  const mix = [1, 2, 3].map((n) => Math.round(a[n] + (b[n] - a[n]) * part));
  return `rgb(${mix.join(",")})`;
};
const inkOf = (value) =>
  typeof value === "boolean" || value < 18 ? "#fff" : "#111";

/** One day as a coloured band. */
const band = (week, day, labels = false) =>
  partsOf(week, day)
    .map(({ from, to, value }) => {
      // On a phone there is room for less: the style hides `.short`.
      const size = to - from < 60 ? null : to - from < 170 ? "short" : "";
      const label = labels && size !== null ? text(value).replace(".0°", "°") : "";
      return `<span class="${size ?? ""}" style="left:${percent(from)}%;width:${percent(
        to - from,
      )}%;background:${colorOf(value)};color:${inkOf(value)}">${label}</span>`;
    })
    .join("");

const button = (action, label, { arg, on, title, cls = "sch-chip", off, check } = {}) =>
  `<button type="button" class="${cls} ${on ? "on" : ""}" data-sch="${action}" ${
    arg === undefined ? "" : `data-arg="${esc(arg)}"`
  } ${title ? `title="${esc(title)}" aria-label="${esc(title)}"` : ""} ${
    check === undefined ? "" : `role="checkbox" aria-checked="${check}"`
  } ${
    off ? "disabled" : ""
  }>${label}</button>`;

/** Where a program can be copied to: ticked when it is there. */
const target = (action, arg, label, { on, off, same }) =>
  button(action, `<i>${on ? "✓" : ""}</i>${label}${same ? " (the same)" : ""}`, {
    arg,
    on,
    check: on,
    // It has this program in the controller too: nothing to take back.
    off: off || same,
    cls: "sch-chip sch-check",
  });

/** What only changes the window, not the card behind it. */
const WINDOW_ONLY = new Set(
  "open close zone look tick copy help example".split(" "),
);

/** How long a setpoint can be held: the zone modes of ramses_cc. */
const HOLDS = [
  ["advanced_override", "Until next change"],
  ["temporary_override", "1 hour", 1],
  ["temporary_override", "3 hours", 3],
  ["permanent_override", "For good"],
];

/**
 * What all cards on the page have in common: a dashboard has a card for each
 * of its tabs, and there is one controller to ask.
 */
export const shared = {
  cards: new Set(),
  places: new Map(), // The zones of all cards, by entity.
  drafts: {}, // The weeks not sent yet, by entity.
  basis: {}, // What each draft was made from.
  past: [],
  got: {}, // Read or sent weeks the entity does not show yet.
  folded: new Set(readKept(FOLDED_KEY) ?? []),
  // {count, dismissed}, by controller, since a schedule of it was read.
  failed: readKept(FAILED_KEY) ?? {},
  busy: "",
  message: null, // {text, bad}
  readAt: {}, // When each was read last, or tried to, by entity.
  reading: null, // A read that nobody asked for: a promise, while it goes on.
};

export class Schedules {
  /**
   * @param {(quiet: boolean) => void} redraw Draw the card again; quiet when
   *   it is not for something the user just did on it.
   */
  constructor(redraw) {
    this._redrawCard = redraw;
    this._hass = null;
    this._places = new Map();
    this._times = {}; // Another time than now, by controller: {day, minute}.
    this._setting = null; // {id, value}: the setpoint being picked.
    this._editor = null; // The open window: {id, days, pick, ...}.
    this._host = null;
    /** Whether something on the card is dragged: do not draw it anew. */
    this.dragging = false;
  }

  // ---- What there is -----------------------------------------------------

  /** Take the newest states, before the card is drawn. */
  update(hass, tree) {
    this._hass = hass;
    this._places = new Map();
    for (const sys of tree?.systems ?? []) {
      const add = (node, name, onOff) => {
        const r = readings(statesOf(hass, node.entities));
        const state = onOff ? r.waterHeater : r.climate;
        if (!state) return;
        this._places.set(state.entity_id, {
          id: state.entity_id,
          system: sys.id,
          systemName: systemName(hass, sys),
          name: name || state.attributes?.friendly_name || state.entity_id,
          temperature: r.temperature,
          setpoint: r.setpoint,
          mode: state.attributes?.mode,
          raw: state.attributes?.schedule ?? null,
          min: Number(state.attributes?.min_temp ?? 5),
          max: Number(state.attributes?.max_temp ?? 35),
          onOff,
          // ramses_cc does not read the schedule of a zone without a TRV.
          readable:
            onOff || (node.devices ?? []).some((d) => d.id.startsWith("04:")),
          gone: state.state === "unavailable",
        });
      };
      for (const zone of sys.zones) add(zone, zone.name, false);
      if (sys.dhw) add(sys.dhw, "", true);
    }
    for (const place of this._places.values())
      shared.places.set(place.id, place);
    if (this._editor) this._drawEditor();
    this._readByItself();
  }

  /** The week in the controller, as far as known. */
  _base(id) {
    const { raw } = shared.places.get(id) ?? {};
    const got = shared.got[id];
    // Empty is not newer: ramses_cc drops a schedule while it reads it again.
    if (got && (!raw || got.was === JSON.stringify(raw))) return got.week;
    return readSchedule(raw);
  }

  _week(id) {
    return shared.drafts[id] ?? this._base(id);
  }

  _now() {
    return houseNow(this._hass?.config?.time_zone);
  }

  /** The time that is looked at of a controller: `{day, minute, live}`. */
  _at(system) {
    const now = this._now();
    const other = this._times[system];
    // Folded, there is no other time to look at.
    if (!other || shared.folded.has(system)) return { ...now, live: true };
    return { day: other.day, minute: other.minute ?? now.minute, live: false };
  }

  // ---- On the card -------------------------------------------------------

  _headLeft(system) {
    // In steps, so the card is not drawn anew every minute.
    return percent(Math.floor(this._at(system).minute / STEP) * STEP);
  }

  _clockText(system) {
    const { day, minute, live } = this._at(system);
    return live ? "Now" : `${DAYS[day].slice(0, 3)} ${clock(minute)}`;
  }

  /** Once reading went wrong so often that it will not work by itself. */
  _notice(sys) {
    const { count = 0, dismissed } = shared.failed[sys.id] ?? {};
    if (count < FAILED_TOO_OFTEN || dismissed) return "";
    return `<div class="sch-notice" role="status"><span>The schedules of <b>${esc(
      systemName(this._hass, sys),
    )}</b> could not be read ${FAILED_TOO_OFTEN} times in a row. This controller may not
      support it. If it keeps failing, please turn them off: RAMSES RF UI → Settings →
      Heating Configuration, <b>Schedules and setpoints on the card and
      dashboard</b>.</span>${button("dismiss", "Dismiss", { arg: sys.id })}</div>`;
  }

  /** The schedules of a controller, with what is wrong above them. */
  house(sys) {
    const body = this._house(sys);
    return body && `${this._notice(sys)}${body}`;
  }

  /** The day of all zones of a controller under each other, or folded. */
  _house(sys) {
    const places = [...this._places.values()].filter((p) => p.system === sys.id);
    if (!places.length) return "";
    const { day, live } = this._at(sys.id);
    const shown = !shared.folded.has(sys.id);
    const known = places.filter((p) => this._week(p.id));
    const reading = Boolean(shared.reading);
    const read = button(
      "read",
      reading ? "Reading…" : known.length ? "Read again" : "Read the schedules",
      {
        arg: sys.id,
        off: shared.busy || reading,
        title: "Ask the controller for the schedules over the radio, which takes a while",
      },
    );
    const title = `<button type="button" class="sch-chip sch-fold ${shown ? "on" : ""}"
        data-sch="show" aria-expanded="${shown}">Schedules</button>`;
    if (!shown)
      return `<div class="house folded" data-house="${esc(sys.id)}"><div class="house-head">
          ${title}<span class="spacer"></span>${read}
        </div></div>`;
    if (!known.length)
      return `<div class="house" data-house="${esc(sys.id)}"><div class="house-head">
          ${title}
          <span class="muted">${
            reading
              ? "Reading the schedules from the controller…"
              : "Not read from the controller yet."
          }</span>${read}
        </div></div>`;
    return `<div class="house" data-house="${esc(sys.id)}">
        <div class="house-head">
          ${title}
          ${button("now", live ? "Now" : "Back to now", { on: live })}
          <span class="spacer"></span>
          <span class="house-days">${DAYS.map((name, d) =>
            button("day", `${name[0]}<i>${name.slice(1, 3)}</i>`, {
              arg: d,
              on: d === day,
              title: name,
              cls: "sch-day",
            }),
          ).join("")}</span>${read}
        </div>
        <div class="house-rows" data-scrub title="Drag to see another time">
          ${places
            .map((p) => {
              const week = this._week(p.id);
              return `<div class="house-row"><span class="house-name">${esc(p.name)}</span>
                <span class="band">${
                  week
                    ? band(week, day, true)
                    : `<em>${p.readable ? "not read" : "not read: no TRV"}</em>`
                }</span></div>`;
            })
            .join("")}
          <div class="house-row"><span></span><span class="hours">${[0, 6, 12, 18, 24]
            .map((h) => `<i>${h}</i>`)
            .join("")}</span></div>
          <div class="house-head-line" style="--at:${this._headLeft(sys.id)}%"><b></b><span
            class="house-clock ${live ? "live" : ""}">${this._clockText(sys.id)}</span></div>
        </div>
      </div>`;
  }

  /** The setpoint of a zone or the hot water, as a button to change it. */
  target(state, setpoint) {
    const what = this._places.get(state.entity_id)?.onOff
      ? "Turn the hot water on or off"
      : "Change the setpoint";
    return `<button type="button" class="target sch-target" data-sch="set"
        data-arg="${esc(state.entity_id)}" title="${what}"
        aria-expanded="${this._setting?.id === state.entity_id}">→ ${fmtTemp(setpoint)}</button>`;
  }

  _nextText(place, week) {
    const { day, minute, live } = this._at(place.system);
    if (!live)
      return `${DAYS[day].slice(0, 3)} ${clock(minute)}: ${text(valueAt(week, day, minute))}`;
    const next = nextChange(week, day, minute);
    const when = `${next.day === day ? "" : `${DAYS[next.day].slice(0, 3)} `}${clock(next.minute)}`;
    const mode = place.mode?.mode;
    return `${
      !mode || mode === FOLLOW ? "Next" : "In the schedule:"
    } ${when} → ${text(next.value)}`;
  }

  _settingBox(place) {
    const { value, busy } = this._setting;
    const step = (by, sign, name) =>
      button("step", sign, {
        arg: by,
        cls: "sch-round",
        title: name,
        off: busy || value + by < place.min || value + by > place.max,
      });
    const pick = place.onOff
      ? [true, false]
          .map((v) => button("switch", text(v), { arg: v, on: v === value, off: busy }))
          .join("")
      : `${step(-0.5, "−", "Lower")}<b>${text(value)}</b>${step(0.5, "+", "Higher")}`;
    const mode = place.mode?.mode;
    return `<div class="sch-setting" role="group" aria-label="${
      place.onOff ? "Hot water on or off" : `Setpoint of ${esc(place.name)}`
    }">
        <div class="sch-pick">${pick}</div>
        <div class="muted">${
          busy
            ? "Sending…"
            : place.onOff
              ? "Hot water on or off. Its temperature stays the same."
              : "Set it:"
        }</div>
        <div class="sch-holds">${HOLDS.map(([, label], i) =>
          button("hold", label, { arg: i, off: busy }),
        ).join("")}</div>
        ${
          mode && mode !== FOLLOW
            ? button("follow", "Follow the schedule", { off: busy })
            : ""
        }
      </div>`;
  }

  /** Under the setpoint of a zone: the box to change it, when it is open. */
  setting(state) {
    const place = this._places.get(state?.entity_id);
    return place && this._setting?.id === place.id ? this._settingBox(place) : "";
  }

  /** Under the name of a zone: its day, and what comes next, once it is read. */
  zone(state) {
    const place = this._places.get(state?.entity_id);
    const week = place && this._week(place.id);
    if (!week) return "";
    const { day } = this._at(place.system);
    return `<button type="button" class="sch-zone" data-sch="open"
        data-arg="${esc(place.id)}" title="Change the schedule"
        aria-label="Schedule of ${esc(place.name)}"><span class="band">${band(week, day)}<b
          class="sch-now" style="left:${this._headLeft(place.system)}%"></b></span>
        <span class="sch-next">${this._nextText(place, week)}</span></button>`;
  }

  /**
   * What is not sent yet, what goes on, and what went wrong.
   *
   * @param {boolean} [stay] Keep the buttons when there is nothing to send:
   *   in the window, that must not jump while it is used.
   */
  bar(stay = false) {
    const drafts = Object.keys(shared.drafts);
    const nameOf = (id) => shared.places.get(id)?.name ?? id;
    const names = drafts.filter((id) => !this._clash(id)).map(nameOf);
    if (!stay && !shared.busy && !drafts.length && !shared.message) return "";
    // Which one is right is for the user to say.
    const questions = shared.busy
      ? ""
      : drafts
          .filter((id) => this._clash(id))
          .map(
            (id) => `<div class="sch-ask" role="alert">
              <div><b>${esc(nameOf(id))}</b>: somebody else changed this schedule while you were
                editing it. Which one do you want in the controller?</div>
              <div class="sch-actions">${button("mine", "Send mine", {
                arg: id,
                cls: "sch-chip sch-send",
              })}${button("theirs", "Keep the other one", { arg: id })}</div></div>`,
          )
          .join("");
    const message =
      shared.message && !shared.busy
        ? `<div class="${shared.message.bad ? "sch-bad" : ""}">${esc(shared.message.text)}</div>`
        : "";
    const off = Boolean(shared.busy) || !names.length;
    const actions =
      !off || (stay && !questions)
        ? `<div class="sch-actions">${button("undo", "Undo", {
            off: shared.busy || !shared.past.length,
          })}${button("discard", "Discard", { off })}${button("send", "Send to controller", {
            cls: "sch-chip sch-send",
            off,
          })}</div>`
        : "";
    const line = shared.busy
      ? esc(shared.busy)
      : names.length
        ? `Not sent yet: ${esc(names.join(", "))}`
        : stay && !message && !questions
          ? "Nothing to send."
          : "";
    return `<div class="sch-bar" role="status">${message}${questions}${
      line ? `<div>${line}</div>` : ""
    }${actions}</div>`;
  }

  /** Listen to a card, once: it draws its content anew each time. */
  bind(root) {
    if (this._root === root) return;
    this._root = root;
    root.addEventListener("click", (e) => {
      const el = e.target.closest?.("[data-sch]");
      if (el) this._press(el, root);
    });
    root.addEventListener("pointerdown", (e) => {
      const rows = e.target.closest?.("[data-scrub]");
      if (rows) this._scrub(rows, e);
    });
  }

  _press(el, root) {
    if (el.disabled) return;
    const { sch, arg } = el.dataset;
    const systemOf = (b) => b.closest("[data-house]")?.dataset.house;
    const system = systemOf(el);
    this._act(sch, arg, system);
    // The button was drawn anew: keep the keyboard on it.
    const again = [...root.querySelectorAll(`[data-sch="${sch}"]`)];
    again
      .find((b) => b.dataset.arg === arg && systemOf(b) === system)
      ?.focus?.({ preventScroll: true });
  }

  /** Draw what changed, on the other cards too. */
  _refresh(quiet = false) {
    // Not once its tab is gone: it has old values then.
    if (shared.cards.has(this)) this._redrawCard(quiet);
    if (this._editor) this._drawEditor();
    for (const card of shared.cards)
      if (card !== this) card._redrawCard(true);
  }

  /** Drag the time over the day: only the line and the texts move along. */
  _scrub(rows, e) {
    if (e.button) return;
    const line = rows.querySelector(".house-head-line");
    const { house: system } = rows.closest("[data-house]").dataset;
    this.dragging = true;
    this._follow(rows, e, (at) => {
      const box = line.getBoundingClientRect();
      const part = (at.clientX - box.left) / box.width;
      // Not from the names of the rows.
      if (!(part > -0.03)) return;
      this._times[system] = {
        day: this._at(system).day,
        minute: clamp(Math.round((part * DAY) / STEP) * STEP, 0, DAY - STEP),
      };
      this._showTime(rows, system);
    }, () => {
      this.dragging = false;
      this._redrawCard();
    });
  }

  /** Show the time of a controller: on its line, and in its zones. */
  _showTime(rows, system) {
    const left = `${this._headLeft(system)}%`;
    rows.querySelector(".house-head-line").style.setProperty("--at", left);
    const label = rows.querySelector(".house-clock");
    label.textContent = this._clockText(system);
    label.classList.remove("live");
    for (const el of this._root.querySelectorAll(".sch-zone")) {
      const place = this._places.get(el.dataset.arg);
      const week = place?.system === system && this._week(place.id);
      if (!week) continue;
      el.querySelector(".sch-now").style.left = left;
      el.querySelector(".sch-next").textContent = this._nextText(place, week);
    }
  }

  /** Follow the pointer from a press until it is let go. */
  _follow(el, e, move, done) {
    if (e.button) return;
    e.preventDefault();
    try {
      // The element stays while its content is drawn anew.
      el.setPointerCapture(e.pointerId);
    } catch {
      // Without it, a drag ends at the edge of the element.
    }
    const events = new AbortController();
    const on = (type, act) =>
      el.addEventListener(type, act, { signal: events.signal });
    const end = () => {
      events.abort();
      done?.();
    };
    on("pointermove", move);
    on("pointerup", end);
    on("pointercancel", end);
    move(e);
  }

  // ---- What the user does ------------------------------------------------

  _act(action, arg, system) {
    // While something is sent, only look around.
    if (shared.busy && !["day", "now", "show", "dismiss", "close", "look", "help", "example"].includes(action)) return;
    const act = {
      day: () => {
        const { minute = null } = this._times[system] ?? {};
        if (Number(arg) === this._now().day && minute === null)
          delete this._times[system];
        else this._times[system] = { day: Number(arg), minute };
      },
      now: () => delete this._times[system],
      show: () => this._fold(system),
      dismiss: () => this._dismiss(arg),
      read: () => this._readAll(arg),
      set: () => this._openSetting(arg),
      step: () => (this._setting.value += Number(arg)),
      switch: () => (this._setting.value = arg === "true"),
      hold: () => this._hold(HOLDS[Number(arg)]),
      follow: () => this._hold([FOLLOW]),
      open: () => this._openEditor(arg),
      undo: () => this._undo(),
      discard: () => this._discard(),
      send: () => this._send(),
      mine: () => this._replace(arg),
      theirs: () => this._change({ [arg]: null }),
      close: () => this._closeEditor(),
      zone: () => this._otherZone(Number(arg)),
      look: () => this._look(Number(arg)),
      tick: () => this._tick(Number(arg)),
      time: () => this._nudge(0, Number(arg)),
      warm: () => this._nudge(1, Number(arg)),
      flip: () => this._nudge(1, null),
      add: () => this._add(),
      remove: () => this._remove(),
      copy: () => this._toggleCopy(arg),
      "to-day": () => this._copyDay(Number(arg)),
      "to-zone": () => this._copyWeek(arg),
      words: () => this._words(),
      help: () => (this._editor.help = !this._editor.help),
      example: () => this._example(Number(arg)),
    }[action];
    act?.();
    // For the window the card is only drawn if it looks different.
    this._refresh(WINDOW_ONLY.has(action));
  }

  /** Fold the schedules of a controller, or open them again. */
  _fold(system) {
    if (!shared.folded.delete(system)) {
      shared.folded.add(system);
      delete this._times[system];
    }
    keep(FOLDED_KEY, [...shared.folded]);
  }

  _openSetting(id) {
    const place = this._places.get(id);
    if (this._setting?.id === id || !place) {
      this._setting = null;
      return;
    }
    const half = Math.round((place.setpoint ?? 20) * 2) / 2;
    this._setting = {
      id,
      value: place.onOff ? !place.mode?.active : clamp(half, place.min, place.max),
    };
  }

  /** Send the setpoint, or follow the schedule again. */
  async _hold([mode, , hours]) {
    const setting = this._setting;
    const place = this._places.get(setting.id);
    setting.busy = true;
    shared.message = null;
    const data = { entity_id: setting.id, mode };
    if (mode !== FOLLOW)
      data[place.onOff ? "active" : "setpoint"] = setting.value;
    if (hours) data.duration = { hours };
    try {
      await this._hass.callService(
        CC,
        place.onOff ? "set_dhw_mode" : "set_zone_mode",
        data,
      );
      if (this._setting === setting) this._setting = null;
    } catch (err) {
      setting.busy = false;
      this._fail(`${place.name}: could not be set. ${errorText(err)}`);
    }
    this._refresh();
  }

  _fail(message) {
    shared.message = { text: message, bad: true };
  }

  /** Say what could not be read, for a while: nothing is lost by it. */
  _notRead(message) {
    this._fail(message);
    const said = shared.message;
    setTimeout(() => {
      if (shared.message !== said) return;
      shared.message = null;
      this._refresh(true);
    }, 10000);
  }

  // ---- The controller ----------------------------------------------------

  /** The schedules on this card that are due to be read by themselves. */
  _due() {
    // Not in a tab that is gone or not seen, or while the user is at it.
    if (
      document.hidden ||
      shared.busy ||
      !shared.cards.has(this) ||
      [...shared.cards].some((card) => card._editor)
    )
      return [];
    const before = Date.now() - READ_AGAIN_MS;
    return [...this._places.values()].filter(
      (p) => p.readable && !p.gone && !(shared.readAt[p.id] > before),
    );
  }

  /**
   * Read the schedules when they are first shown, and again each hour: only
   * what was changed, ramses_cc finds that out. One at a time for all cards.
   */
  async _readByItself() {
    if (shared.reading || !this._due().length) return;
    let place;
    while (!shared.reading && ([place] = this._due()) && place) {
      const { id } = place;
      shared.readAt[id] = Date.now();
      // What could not be read says so on the card, and is tried next hour.
      shared.reading = Promise.resolve()
        .then(() => {
          this._refresh(true);
          return this._ask(id, false);
        })
        .catch(() => {});
      await shared.reading;
      shared.reading = null;
    }
    this._refresh(true);
  }

  /** Read a schedule; every part of it from the controller when `anew`. */
  async _read(id, anew) {
    // Not at the same time as one that is read by itself.
    await shared.reading;
    return this._ask(id, anew);
  }

  /** Read a schedule, and count what fails for its controller. */
  async _ask(id, anew) {
    const { system } = shared.places.get(id);
    try {
      const week = await this._get(id, anew);
      if (shared.failed[system]) {
        delete shared.failed[system];
        keep(FAILED_KEY, shared.failed);
      }
      return week;
    } catch (err) {
      const { count = 0, dismissed = false } = shared.failed[system] ?? {};
      shared.failed[system] = { count: count + 1, dismissed };
      keep(FAILED_KEY, shared.failed);
      throw err;
    }
  }

  /** Not again, until a schedule could be read. */
  _dismiss(system) {
    if (shared.failed[system]) shared.failed[system].dismissed = true;
    keep(FAILED_KEY, shared.failed);
  }

  async _get(id, anew) {
    const place = shared.places.get(id);
    const was = JSON.stringify(place.raw);
    const known = this._base(id);
    if (known) this._keep(id, known, was);
    const answer = await this._hass.callService(
      CC,
      `get_${place.onOff ? "dhw" : "zone"}_schedule`,
      { entity_id: id, force_io: anew },
      undefined,
      false,
      true,
    );
    const week = readSchedule(answer?.response?.[id]);
    if (!week) throw new Error("The controller gave no schedule of 7 days.");
    this._keep(id, week, was);
    shared.readAt[id] = Date.now();
    return week;
  }

  /** Remember a week until the entity shows a newer one. */
  _keep(id, week, was) {
    const now = JSON.stringify(shared.places.get(id)?.raw ?? null);
    shared.got[id] = { week, was: now === was ? was : now };
  }

  async _readAll(system) {
    const places = [...this._places.values()].filter(
      (p) => p.system === system && p.readable,
    );
    if (!places.length) {
      this._notRead("Nothing to read: no zone has a TRV.");
      return;
    }
    const house = places[0].systemName;
    const failed = [];
    shared.message = null;
    for (const [i, { id, name }] of places.entries()) {
      shared.busy = `${house}: reading ${name} (${i + 1} of ${places.length})…`;
      this._refresh(true);
      try {
        await this._read(id, false);
      } catch (err) {
        failed.push(`${name} (${errorText(err)})`);
      }
    }
    shared.busy = "";
    if (failed.length) this._notRead(`Could not read: ${failed.join(", ")}`);
    this._refresh(true);
  }

  /** Send the drafts. The controller takes a zone's whole week at a time. */
  async _send(ids = Object.keys(shared.drafts).filter((id) => !this._clash(id))) {
    const failed = [];
    const stored = [];
    let sent = 0;
    shared.message = null;
    for (const id of ids) {
      const name = shared.places.get(id)?.name ?? id;
      const week = shared.drafts[id];
      const say = (what) => {
        shared.busy = `${what} ${name}${ids.length > 1 ? ` (${ids.indexOf(id) + 1} of ${ids.length})` : ""}…`;
        this._refresh(true);
      };
      try {
        // Somebody can have changed it on the controller meanwhile.
        say("Checking");
        const there = await this._read(id, true);
        if (!sameWeek(there, week)) {
          // Then the user is asked, see `bar`.
          if (this._clash(id)) continue;
          say("Sending");
          const onOff = shared.places.get(id)?.onOff;
          const was = JSON.stringify(shared.places.get(id)?.raw ?? null);
          await this._hass.callService(
            CC,
            `set_${onOff ? "dhw" : "zone"}_schedule`,
            { entity_id: id, schedule: writeSchedule(week) },
            undefined,
            false,
          );
          this._keep(id, week, was);
          stored.push(id);
        }
        delete shared.drafts[id];
        delete shared.basis[id];
        sent += 1;
      } catch (err) {
        failed.push(`${name}: not sent. ${errorText(err)}`);
      }
    }
    // Show what the controller made of it, not what was sent.
    for (const id of stored) {
      shared.busy = `Reading ${shared.places.get(id)?.name ?? id} back…`;
      this._refresh(true);
      try {
        await this._read(id, true);
      } catch {
        // It was stored: read it by itself later.
        delete shared.readAt[id];
      }
    }
    shared.busy = "";
    // Undo is for what was not sent.
    shared.past = [];
    if (failed.length) this._fail(failed.join(" "));
    else if (sent) shared.message = { text: "Stored in the controller." };
    this._refresh(true);
  }

  /** Send a draft in place of what somebody else made of it. */
  _replace(id) {
    shared.basis[id] = this._base(id);
    this._send([id]);
  }

  /** Whether a draft was made from another week than there is now. */
  _clash(id) {
    const [draft, now] = [shared.drafts[id], this._base(id)];
    return Boolean(
      draft && now && !sameWeek(now, shared.basis[id]) && !sameWeek(now, draft),
    );
  }

  // ---- Drafts ------------------------------------------------------------

  /** Change weeks: `{entity: week}`. */
  _change(weeks) {
    shared.past = [...shared.past, copyOf(shared.drafts)].slice(-50);
    shared.message = null;
    for (const [id, week] of Object.entries(weeks)) this._setDraft(id, week);
  }

  _setDraft(id, week) {
    if (!week || sameWeek(week, this._base(id))) {
      delete shared.drafts[id];
      delete shared.basis[id];
      return;
    }
    shared.basis[id] ??= this._base(id);
    shared.drafts[id] = copyOf(week);
  }

  _undo() {
    const last = shared.past.pop();
    if (!last) return;
    for (const id of new Set([
      ...Object.keys(shared.drafts),
      ...Object.keys(last),
    ]))
      this._setDraft(id, last[id]);
    if (this._editor) this._editor.before = {};
    this._sameDays();
  }

  _discard() {
    shared.drafts = {};
    shared.basis = {};
    shared.past = [];
    shared.message = null;
    if (!this._editor) return;
    // Nothing in the window is left of it either.
    Object.assign(this._editor, { pick: 0, note: "", before: {} });
    this._host.shadowRoot.querySelector("input").value = "";
    this._sameDays();
  }

  /** Only days with the same program can be edited together. */
  _sameDays() {
    const editor = this._editor;
    const week = editor && this._week(editor.id);
    if (!week) return;
    const [first] = editor.days;
    editor.days = editor.days.filter((d) => sameWeek(week[d], week[first]));
  }

  // ---- The window to change a week ---------------------------------------

  _openEditor(id) {
    const place = this._places.get(id);
    if (!place) return;
    this._setting = null;
    const week = this._week(id);
    const { day } = this._at(place.system);
    this._editor = {
      id,
      days: week ? alike(week, day) : [day],
      pick: 0,
      note: "",
      copying: null,
      before: {}, // What a day or a room had before it got a copy.
    };
    this._showDialog();
    if (!week) this._readForEditor(id);
    else this._check(id);
  }

  /**
   * See whether somebody else changed a schedule that is opened: ramses_cc
   * asks for its version, and reads it if that is another one.
   */
  async _check(id) {
    const editor = this._editor;
    const before = this._base(id);
    editor.checking = true;
    try {
      const now = await this._read(id, false);
      if (!shared.drafts[id] && !sameWeek(now, before)) {
        // Days that were the same can differ now.
        editor.days = alike(now, editor.days[0]);
        editor.pick = 0;
        editor.note = "Somebody else changed this schedule. This is how it is now.";
      }
    } catch {
      // It is read again before anything is sent.
    }
    editor.checking = false;
    this._refresh(true);
  }

  /** The first look at a zone reads its schedule. */
  async _readForEditor(id) {
    const { name } = this._places.get(id);
    shared.busy = `Reading ${name}…`;
    shared.message = null;
    try {
      await this._read(id, false);
      if (this._editor?.id === id)
        this._editor.days = alike(this._week(id), this._at(shared.places.get(id)?.system).day);
    } catch (err) {
      this._notRead(`Could not read ${name}. ${errorText(err)}`);
    }
    shared.busy = "";
    this._refresh(true);
  }

  _showDialog() {
    if (this._host) return;
    // Outside the card, that is drawn anew and can be cut off.
    this._host = document.createElement("div");
    const root = this._host.attachShadow({ mode: "open" });
    root.innerHTML = `<style>${SCHEDULE_STYLE}${EDITOR_STYLE}</style>
      <dialog aria-label="Schedule"><div class="ed">
        <div data-part="head"></div><div data-part="title"></div>
        <div class="chart" data-chart></div>
        <div data-part="tools"></div><div data-part="days"></div>
        <form class="ed-words"><input type="text" aria-label="Say it in words">
          ${button("help", "?", { title: "Examples", cls: "sch-round" })}
          <button type="submit" class="sch-chip">Draw it</button>
          ${button("copy", "Copy this to other rooms", { arg: "zone" })}</form>
        <div data-part="help"></div><div data-part="note"></div><div data-part="bar"></div>
      </div></dialog>`;
    document.body.append(this._host);
    const dialog = root.querySelector("dialog");
    root.addEventListener("click", (e) => {
      const el = e.target.closest?.("[data-sch]");
      if (el) this._press(el, root);
      else if (e.target === dialog) this._act("close");
    });
    root.querySelector("form").addEventListener("submit", (e) => {
      e.preventDefault();
      this._act("words");
    });
    const chart = root.querySelector("[data-chart]");
    chart.addEventListener("pointerdown", (e) => this._drag(chart, e));
    chart.addEventListener("dblclick", (e) => this._addAt(chart, e));
    // Also with the Escape key.
    dialog.addEventListener("close", () => this._closeEditor());
    dialog.showModal();
  }

  _closeEditor() {
    this._editor = null;
    this._host?.remove();
    this._host = null;
  }

  /** The card is on the page. */
  start() {
    shared.cards.add(this);
  }

  /** The card is gone: so is its window. */
  stop() {
    shared.cards.delete(this);
    this._closeEditor();
  }

  _otherZone(step) {
    const ids = [...this._places.values()]
      .filter((p) => p.system === this._places.get(this._editor.id)?.system)
      .map((p) => p.id);
    const at = ids.indexOf(this._editor.id);
    this._host.shadowRoot.querySelector("input").value = "";
    this._openEditor(ids[(at + step + ids.length) % ids.length]);
  }

  _look(day) {
    Object.assign(this._editor, { days: [day], pick: 0, note: "" });
    if (this._editor.copying === "zone") this._editor.copying = null;
  }

  /** The changes of the day that is edited. */
  _points() {
    return this._week(this._editor.id)[this._editor.days[0]];
  }

  /**
   * Change the days that are edited.
   *
   * @param {Function} change Gets the changes of the day; what it returns is
   *   the change to pick, or false to leave all as it is.
   * @param {Array} [days] Other days than the ticked ones.
   */
  _edit(change, days = this._editor.days) {
    const { id } = this._editor;
    const week = copyOf(this._week(id));
    const points = copyOf(this._points());
    const pick = change(points);
    if (pick === false) return;
    this._editor.pick = pick ?? this._editor.pick;
    this._editor.note = "";
    for (const day of days) {
      week[day] = copyOf(points);
      delete this._editor.before[day];
    }
    if (!sameWeek(week, this._week(id))) this._change({ [id]: week });
  }

  /** Tick a day to edit it along: it gets this program. */
  _tick(day) {
    const { days } = this._editor;
    if (!days.includes(day)) {
      this._edit(() => null, [...days, day]);
      this._editor.days = [...days, day];
    } else if (days.length > 1)
      this._editor.days = days.filter((d) => d !== day);
  }

  /** Between which times a change can be: after the last, before the next. */
  _room(points, i) {
    return [
      i ? points[i - 1][0] + STEP : 0,
      (points[i + 1]?.[0] ?? DAY) - STEP,
    ];
  }

  _nudge(what, by) {
    const { id, pick } = this._editor;
    const { min, max } = this._places.get(id);
    this._edit((points) => {
      const point = points[pick];
      if (by === null) point[1] = !point[1];
      else {
        const [low, high] = what ? [min, max] : this._room(points, pick);
        const value = point[what] + by;
        if (value < low || value > high) return false;
        point[what] = value;
      }
      return pick;
    });
  }

  _full() {
    if (this._points().length < MAX_CHANGES) return false;
    this._editor.note = `The controller takes at most ${MAX_CHANGES} changes a day. Remove one first.`;
    return true;
  }

  _split(part, minute) {
    if (this._full()) return;
    if (minute - part.from < STEP || part.to - minute < STEP) return;
    const { max } = this._places.get(this._editor.id);
    const { value } = part;
    const other =
      typeof value === "boolean" ? !value : value + 1 > max ? value - 1 : value + 1;
    this._edit((points) => {
      points.push([minute, other]);
      points.sort((a, b) => a[0] - b[0]);
      return points.findIndex(([m]) => m === minute);
    });
  }

  /** Add a change in the middle of the longest part. */
  _add() {
    const { id, days } = this._editor;
    const parts = partsOf(this._week(id), days[0]);
    const long = parts.reduce((a, b) => (b.to - b.from > a.to - a.from ? b : a));
    this._split(long, Math.round((long.from + long.to) / 2 / STEP) * STEP);
  }

  _remove() {
    if (this._points().length < 2) {
      this._editor.note = "A day needs at least one change.";
      return;
    }
    const { pick } = this._editor;
    this._edit((points) => {
      points.splice(pick, 1);
      return Math.max(0, pick - 1);
    });
  }

  _toggleCopy(what) {
    const { copying } = this._editor;
    Object.assign(this._editor, {
      copying: copying === what ? null : what,
      note: "",
    });
  }

  /** Copy the program to another day, or take that back. */
  _copyDay(day) {
    const { id, before } = this._editor;
    const week = copyOf(this._week(id));
    const points = this._points();
    this._editor.note = "";
    if (sameWeek(week[day], points)) {
      week[day] = before[day] ?? this._base(id)[day];
      delete before[day];
    } else {
      before[day] ??= week[day];
      week[day] = copyOf(points);
    }
    this._change({ [id]: week });
  }

  /** Copy the week to another room, or take that back. */
  _copyWeek(id) {
    const place = this._places.get(id);
    const week = this._week(this._editor.id);
    const { before } = this._editor;
    const own = shared.drafts[id];
    if (own && sameWeek(own, week)) {
      this._editor.note = "";
      this._change({ [id]: before[id] });
      delete before[id];
      return;
    }
    const values = week.flat().map(([, value]) => value);
    if (values.some((v) => v < place.min || v > place.max)) {
      this._editor.note = `${place.name} only takes ${place.min} to ${place.max}°.`;
      return;
    }
    // Without its own schedule, nothing says what would be replaced.
    if (!this._week(id)) {
      this._editor.note = `The schedule of ${place.name} is not read yet. Read the schedules first.`;
      return;
    }
    this._editor.note = "";
    if (!(id in before)) before[id] = own;
    this._change({ [id]: week });
  }

  _examples() {
    const { onOff } = this._places.get(this._editor.id);
    return onOff ? WATER_EXAMPLES : EXAMPLES;
  }

  /** Put an example in the box: to change it, and then draw it. */
  _example(n) {
    this._host.shadowRoot.querySelector("input").value = this._examples()[n][0];
  }

  _words() {
    const { id, days } = this._editor;
    const { onOff, min, max } = this._places.get(id);
    const lowest = Math.min(...this._points().map(([, value]) => Number(value)));
    const said = readWords(this._host.shadowRoot.querySelector("input").value, {
      onOff,
      min,
      max,
      rest: lowest,
    });
    if (said.error) {
      this._editor.note = said.error;
      return;
    }
    this._editor.days = said.days.length ? said.days : days;
    this._edit((points) => {
      points.splice(0, points.length, ...said.points);
      return 0;
    });
  }

  // ---- Its chart ---------------------------------------------------------

  /** Where a value is in the chart, in percent of its height. */
  _height(value) {
    if (typeof value === "boolean") return value ? 74 : 18;
    return clamp(((value - LOW) / (HIGH - LOW)) * 100, 6, 92);
  }

  /** Drag a part up and down, or the line of a change sideways. */
  _drag(chart, e) {
    if (shared.busy || !this._week(this._editor.id)) return;
    const grip = e.target.closest?.("[data-grip]")?.dataset.grip;
    const index = Number(grip ?? e.target.closest?.("[data-index]")?.dataset.index);
    if (e.button || Number.isNaN(index)) return;
    if (index < 0) {
      this._editor.note = "This part is the last change of the day before.";
      this._drawEditor();
      return;
    }
    const { id } = this._editor;
    const { min, max } = this._places.get(id);
    const box = chart.getBoundingClientRect();
    const before = copyOf(this._points()[index]);
    const past = [...shared.past, copyOf(shared.drafts)];
    this._editor.pick = index;
    this._editor.note = "";
    const move = (at) => {
      const point = copyOf(before);
      if (grip !== undefined) {
        const minute =
          Math.round((((at.clientX - e.clientX) / box.width) * DAY) / STEP) * STEP;
        if (minute) {
          const [low, high] = this._room(this._points(), index);
          const there = Math.round((before[0] + minute) / STEP) * STEP;
          point[0] = clamp(there, low, high);
        }
      } else {
        const up = (e.clientY - at.clientY) / box.height;
        if (typeof before[1] === "boolean") {
          if (Math.abs(up) > 0.12) point[1] = up > 0;
        } else {
          const degrees = Math.round(up * (HIGH - LOW) * 2) / 2;
          point[1] = clamp(before[1] + degrees, min, max);
        }
      }
      const last = shared.past;
      this._edit((points) => {
        points[index] = point;
        return index;
      });
      // One drag is one step to undo.
      if (shared.past !== last) shared.past = past;
      this._drawEditor();
    };
    this._follow(chart, e, move, () => this._refresh());
  }

  _addAt(chart, e) {
    if (shared.busy || !this._week(this._editor.id)) return;
    const box = chart.getBoundingClientRect();
    const minute =
      Math.round((((e.clientX - box.left) / box.width) * DAY) / STEP) * STEP;
    const { id, days } = this._editor;
    const part = partsOf(this._week(id), days[0]).findLast(
      (p) => p.from <= minute,
    );
    if (!part) return;
    this._split(part, minute);
    this._refresh();
  }

  _chart(week, base) {
    const { days, pick } = this._editor;
    const points = week[days[0]];
    const place = (from, to) =>
      `left:${percent(from)}%;width:${percent(to - from)}%`;
    const parts = partsOf(week, days[0]);
    const lines = typeof points[0][1] === "boolean" ? [] : [16, 20, 24];
    const old = base && !sameWeek(base[days[0]], points);
    return [
      ...lines.map(
        (t) => `<i class="grid" style="bottom:${this._height(t)}%">${t}°</i>`,
      ),
      ...parts.map(
        ({ from, to, value, index }) =>
          `<div class="part ${index === pick ? "on" : ""} ${index < 0 ? "early" : ""}"
            data-index="${index}" style="${place(from, to)};height:${this._height(value)}%;background:${colorOf(value)}"></div>`,
      ),
      ...parts.map(({ from, to, value }) =>
        to - from < 60
          ? ""
          : `<span class="value ${
              to - from < 130 && (!from || to === DAY) ? "short" : ""
            }" style="${place(from, to)};bottom:${this._height(value)}%">${text(value)}</span>`,
      ),
      ...(old
        ? partsOf(base, days[0]).map(
            ({ from, to, value }) =>
              `<i class="old" style="${place(from, to)};bottom:${this._height(value)}%"></i>`,
          )
        : []),
      ...points.map(([minute, value], i) => {
        const before = i ? points[i - 1][1] : carried(week, days[0]);
        const top = Math.max(this._height(value), this._height(before));
        // Close to the one before: its time goes above that one.
        const near = i % 2 && minute - points[i - 1][0] < 210 ? "near" : "";
        const edge = minute < 100 ? "first" : minute > DAY - 100 ? "last" : "";
        return `<div class="grip ${near} ${edge}" data-grip="${i}" style="left:${percent(minute)}%">
            <i style="height:${top}%"></i><b></b><span>${clock(minute)}</span></div>`;
      }),
    ].join("");
  }

  _drawEditor() {
    const root = this._host?.shadowRoot;
    const { id, days, pick, note, copying, help, checking } = this._editor;
    const place = this._places.get(id);
    if (!root) return;
    if (!place) {
      // The zone is gone, or its entity.
      this._closeEditor();
      return;
    }
    const fill = (part, html) => {
      const el = root.querySelector(`[data-part="${part}"]`);
      if (el.shown === html) return;
      el.innerHTML = html;
      el.shown = html;
    };
    const week = this._week(id);
    const off = Boolean(shared.busy);
    const round = (action, arg, sign, title) =>
      button(action, sign, { arg, title, cls: "sch-round", off });
    fill(
      "head",
      `<div class="ed-head">${round("zone", -1, "‹", "Zone before")}
        <div><h2>${esc(place.name)}</h2><small>${
          place.temperature === null ? "" : `now ${fmtTemp(place.temperature)}`
        }${checking ? " · checking the controller for changes…" : ""}</small></div>
        ${round("zone", 1, "›", "Next zone")}
        ${button("close", "✕", { title: "Close", cls: "sch-round plain" })}</div>`,
    );
    fill("bar", this.bar(Boolean(this._week(id))));
    root.querySelector(".ed").classList.toggle("unread", !week);
    if (!week) {
      const chart = root.querySelector("[data-chart]");
      chart.innerHTML = `<p>${off ? "Reading the schedule from the controller…" : "No schedule read."}</p>`;
      return;
    }
    const base = this._base(id);
    const points = week[days[0]];
    const old = base && !sameWeek(base[days[0]], points);
    fill(
      "title",
      `<div class="ed-title"><b>${daysText(days)}</b> <small>${points.length} of ${MAX_CHANGES} changes a day${
        old ? " · dashed: what the controller has now" : ""
      }</small></div>`,
    );
    root.querySelector("[data-chart]").innerHTML = this._chart(week, base);
    const point = points[Math.min(pick, points.length - 1)];
    fill(
      "tools",
      `<div class="ed-tools">
        <span class="ed-step">${round("time", -STEP, "−", "Earlier")}<b>${clock(point[0])}</b>${round("time", STEP, "+", "Later")}</span>
        <span class="ed-step">${
          place.onOff
            ? button("flip", `Turn ${point[1] ? "off" : "on"}`, { off })
            : `${round("warm", -0.5, "−", "Colder")}<b>${text(point[1])}</b>${round("warm", 0.5, "+", "Warmer")}`
        }</span>
        ${button("remove", "Remove", { off })}${button("add", "Add a change", { off })}
        ${button("copy", "Copy this day to…", { arg: "day", on: copying === "day", off })}
      </div>${
        copying === "day"
          ? `<div class="ed-copy"><small>Copy ${daysText(days)} to:</small>${DAYS.map(
              (name, d) =>
                days.includes(d)
                  ? ""
                  : target("to-day", d, name, {
                      on: sameWeek(week[d], points),
                      same: sameWeek(week[d], points) && sameWeek(base?.[d], points),
                      off,
                    }),
            ).join("")}</div>`
          : ""
      }`,
    );
    const today = this._now().day;
    fill(
      "days",
      `<div class="ed-days">${DAYS.map((name, d) => {
        const on = days.includes(d);
        return `<div class="ed-day ${on ? "on" : ""} ${d === today ? "today" : ""}">
            <button type="button" class="ed-tick" role="checkbox" aria-checked="${on}"
              data-sch="tick" data-arg="${d}" title="${
                on ? "Edited now" : "Edit this day along: it gets this program"
              }" ${off ? "disabled" : ""}><i>${on ? "✓" : ""}</i>${name.slice(0, 3)}</button>
            <button type="button" class="band" data-sch="look" data-arg="${d}"
              title="Edit only ${name}" aria-label="Edit only ${name}">${band(week, d)}</button>
          </div>`;
      }).join("")}</div>`,
    );
    root.querySelector("input").placeholder = place.onOff
      ? "Or say it: weekdays on from 5:30 to 7:30, on from 16:30 to 21"
      : "Or say it: weekdays 21 from 6:30 to 8, 22 from 17 to 22:30, else 17";
    root.querySelector('form [data-arg="zone"]').hidden = place.onOff;
    root
      .querySelector('[data-sch="help"]')
      .setAttribute("aria-expanded", Boolean(help));
    fill(
      "help",
      help
        ? `<div class="ed-help"><small>Tap an example to put it in the box, change it if you
            like, and press <b>Draw it</b>.</small>${this._examples()
              .map(
                ([said, meaning], i) =>
                  `<div>${button("example", said, { arg: i })}<small>${meaning}</small></div>`,
              )
              .join("")}<small>Times go in steps of ${STEP} minutes, with up to ${MAX_CHANGES}
            changes a day. Nothing is sent before you press <b>Send to controller</b>.</small></div>`
        : "",
    );
    const others = [...this._places.values()].filter(
      (p) => !p.onOff && p.id !== id,
    );
    fill(
      "note",
      `${
        copying === "zone" && !place.onOff
          ? `<div class="ed-copy"><small>Give the 7 days of ${esc(place.name)} to:</small>${others
              .map((p) =>
                target(
                  "to-zone",
                  p.id,
                  `${esc(p.name)}${
                    p.system === place.system ? "" : ` (${esc(p.systemName)})`
                  }`,
                  {
                    on: sameWeek(this._week(p.id), week),
                    same: sameWeek(this._week(p.id), week) && sameWeek(this._base(p.id), week),
                    off,
                  },
                ),
              )
              .join("")}</div>`
          : ""
      }${note ? `<div class="sch-bad" role="status">${esc(note)}</div>` : ""}`,
    );
  }
}

/** Shared by the card and the window. */
/**
 * What a card gets: `style`, and an object with
 * - `start()` and `stop()`: the card is on the page, or gone;
 * - `update(hass, tree)` before each time it is drawn, and `bind(root)` after;
 * - `bar()`, `house(sys)`, `zone(state)`, `target(state, setpoint)` and
 *   `setting(state)`: html, for the places of the card with those names;
 * - `dragging`: do not draw the card now.
 *
 * @param {(quiet: boolean) => void} redraw Draw the card again.
 * @param {object} ui The helpers of the RAMSES RF UI: `esc`, `errorText`,
 *   `fmtTemp`, `readings`, `statesOf` and `systemName`.
 */
export const createSchedules = (redraw, ui) => {
  ({ esc, errorText, fmtTemp, readings, statesOf, systemName } = ui);
  return new Schedules(redraw);
};

export const SCHEDULE_STYLE = `
  .sch-notice {
    display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
    margin: 8px 0; padding: 8px 12px; border-radius: 8px; font-size: 14px;
    border: 1px solid var(--warning-color, #ffa600);
  }
  .sch-notice span { flex: 1 1 240px; }
  .sch-chip, .sch-round, .sch-day, .sch-target {
    font: inherit; font-size: 13px; cursor: pointer; background: none;
    color: var(--primary-text-color); border: 1px solid var(--divider-color);
  }
  .sch-chip { min-height: 36px; padding: 0 12px; border-radius: 18px; }
  .sch-round {
    width: 44px; height: 44px; flex: none; padding: 0; border-radius: 50%;
    font-size: 20px; line-height: 1;
  }
  .sch-round.plain { border-color: transparent; }
  .sch-chip.on, .sch-day.on {
    border-color: var(--primary-color); color: var(--primary-color);
  }
  .sch-chip:disabled, .sch-round:disabled { opacity: .45; cursor: default; }
  .sch-send {
    border-color: var(--primary-color); background: var(--primary-color);
    color: var(--text-primary-color, #fff); font-weight: 500;
  }
  .band {
    position: relative; display: block; overflow: hidden; height: 22px;
    border-radius: 5px; background: var(--secondary-background-color);
  }
  .band > span {
    position: absolute; top: 0; bottom: 0; box-sizing: border-box;
    overflow: hidden; border-right: 1px solid var(--card-background-color);
    font-size: 12px; font-weight: 500; line-height: 22px; text-align: center;
    white-space: nowrap;
  }
  .band em {
    padding-left: 8px; font-size: 12px; line-height: 22px;
    color: var(--secondary-text-color);
  }
  .sch-bar {
    display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px;
    justify-content: center; padding: 8px 12px; margin-bottom: 12px;
    border: 1px solid var(--primary-color); border-radius: 10px;
    background: var(--card-background-color); font-size: 14px;
  }
  .sch-ask {
    display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px;
    justify-content: center; flex: 1 1 100%;
  }
  .sch-actions { display: flex; gap: 8px; }
  .sch-bad { color: var(--error-color, #db4437); font-size: 13px; }

  .house {
    margin-top: 12px; padding-top: 12px;
    border-top: 1px solid var(--divider-color);
  }
  .house-head { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; }
  .folded .house-head {
    padding: 6px 8px; border: 1px solid var(--divider-color); border-radius: 10px;
  }
  .sch-fold { font-size: 15px; font-weight: 500; }
  .sch-fold::before {
    content: ""; display: inline-block; width: 6px; height: 6px; margin: 0 10px 1px 2px;
    border: solid currentColor; border-width: 0 2px 2px 0; transform: rotate(-45deg);
  }
  .sch-fold.on::before { margin-bottom: 4px; transform: rotate(45deg); }
  .house-days { display: flex; gap: 4px; }
  .sch-day { width: 42px; height: 36px; padding: 0; border-radius: 6px; }
  .sch-day i { font-style: normal; }
  .house-rows {
    position: relative; margin-top: 8px; padding: 30px 16px 0 0; cursor: ew-resize;
    touch-action: pan-y; user-select: none; --names: 110px;
  }
  .house-row { display: flex; align-items: center; height: 30px; }
  .house-row > :first-child { width: var(--names); flex: none; }
  .house-row > :last-child { flex: 1; min-width: 0; }
  .house-name {
    box-sizing: border-box; padding-right: 8px; font-size: 13px;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .hours {
    display: flex; justify-content: space-between; font-size: 12px;
    color: var(--secondary-text-color);
  }
  .hours i { font-style: normal; }
  .house-head-line {
    position: absolute; inset: 0 16px 26px var(--names); pointer-events: none;
  }
  .house-head-line b, .sch-now {
    position: absolute; top: 0; bottom: 0; width: 2px; margin-left: -1px;
    background: var(--primary-text-color);
  }
  .house-head-line b { left: var(--at); }
  /* In the middle of the line, but for the end of the day: it stays in the card. */
  .house-clock {
    position: absolute; top: 0; left: min(var(--at), 100% - 18px);
    transform: translateX(-50%); padding: 0 10px; border-radius: 12px;
    background: var(--primary-text-color); color: var(--card-background-color);
    font-size: 13px; font-weight: 600; line-height: 24px; white-space: nowrap;
  }
  .house-clock.live { left: min(var(--at), 100% - 4px); }
  .zone-temps .sch-target {
    min-height: 36px; padding: 0 10px; border-radius: 18px; font-size: 15px;
    color: var(--secondary-text-color);
  }
  .sch-zone {
    display: block; box-sizing: border-box; width: 100%; min-height: 44px;
    margin: 8px 0; padding: 8px; border-radius: 8px;
    border: 1px solid var(--secondary-text-color);
    background: var(--card-background-color); font: inherit; font-size: 13px;
    text-align: left; color: var(--primary-text-color); cursor: pointer;
  }
  .sch-zone:hover { border-color: var(--primary-color); }
  .sch-zone .band { height: 20px; margin-bottom: 6px; }
  .sch-setting {
    display: flex; flex-direction: column; gap: 8px; padding: 8px;
    border-radius: 8px; background: var(--card-background-color);
  }
  .sch-pick { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .sch-pick b { font-size: 22px; font-weight: 400; }
  .sch-pick .sch-chip { flex: 1; }
  .sch-holds { display: flex; flex-wrap: wrap; gap: 4px; }
  .sch-holds .sch-chip { padding: 0 8px; }
  @container home (max-width: 600px) {
    .house-rows { --names: 84px; }
    .house-days { flex: 1 1 100%; order: 5; }
    .sch-day { flex: 1; }
    .sch-day i { display: none; }
    .band > .short { font-size: 0; }
  }
`;

const EDITOR_STYLE = `
  * { box-sizing: border-box; }
  dialog {
    width: min(1000px, calc(100vw - 32px)); max-height: calc(100dvh - 32px);
    padding: 0; border: none; border-radius: var(--ha-card-border-radius, 12px);
    background: var(--card-background-color, #fff);
    color: var(--primary-text-color, #212121);
    font-family: var(--ha-font-family-body, Roboto, sans-serif); font-size: 14px;
  }
  dialog::backdrop { background: rgba(0, 0, 0, .6); }
  .ed { display: flex; flex-direction: column; gap: 14px; padding: 16px; }
  .ed.unread > :is([data-part="title"], [data-part="tools"], [data-part="days"], [data-part="help"], [data-part="note"], form) { display: none; }
  .ed > :empty { display: none; }
  .ed small { font-size: 13px; color: var(--secondary-text-color); }
  .ed-head { display: flex; align-items: center; gap: 8px; }
  .ed-head > div { flex: 1; min-width: 0; text-align: center; }
  .ed-head h2 {
    margin: 0; font-size: 20px; font-weight: 400;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .ed-title { margin-bottom: -8px; }
  .ed-title b { font-size: 16px; font-weight: 500; }
  .chart {
    position: relative; height: 260px; overflow: hidden; border-radius: 10px;
    background: var(--primary-background-color, #fafafa);
    touch-action: none; user-select: none;
  }
  .chart p { text-align: center; padding-top: 80px; color: var(--secondary-text-color); }
  .chart > * { position: absolute; }
  .chart > p { inset: 0; margin: 0; }
  .grid {
    left: 0; right: 0; padding-left: 4px; font-size: 11px; font-style: normal;
    border-top: 1px dashed var(--divider-color);
    color: var(--secondary-text-color); pointer-events: none;
  }
  .part {
    bottom: 0; border: 2px solid transparent; border-bottom: none;
    border-radius: 6px 6px 0 0; background-clip: padding-box; cursor: ns-resize;
  }
  .part.on { border-color: var(--primary-text-color); }
  .part.early { opacity: .45; cursor: default; }
  .value {
    padding-bottom: 2px; font-size: 15px; font-weight: 500; text-align: center;
    white-space: nowrap; pointer-events: none;
  }
  .old {
    border-top: 2px dashed var(--secondary-text-color); pointer-events: none;
  }
  .grip { top: 0; bottom: 0; width: 28px; margin-left: -14px; cursor: ew-resize; }
  .grip > * { position: absolute; }
  .grip > i { left: 13px; bottom: 0; width: 2px; background: var(--primary-text-color); }
  .grip > b {
    left: 7px; bottom: 34px; width: 14px; height: 28px; border-radius: 7px;
    background: var(--primary-text-color);
  }
  .grip > span {
    left: 14px; bottom: 8px; transform: translateX(-50%); padding: 1px 4px;
    border-radius: 4px; font-size: 12px; font-weight: 600;
    background: var(--primary-text-color); color: var(--card-background-color, #fff);
  }
  .grip.first > span { transform: translateX(-10%); }
  .grip.last > span { transform: translateX(-90%); }
  .ed-tools, .ed-copy, .ed-words { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .ed-copy { margin-top: 10px; }
  [data-part="note"] .ed-copy { margin-top: 0; }
  .ed-step { display: flex; align-items: center; gap: 6px; margin-right: 6px; }
  .ed-step b { width: 54px; text-align: center; font-size: 17px; font-weight: 400; }
  .ed-days { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px 14px; }
  .ed-day { display: flex; align-items: center; gap: 8px; }
  .ed-tick {
    display: flex; align-items: center; gap: 8px; flex: none; width: 66px;
    min-height: 36px; padding: 0; border: none; background: none; font: inherit;
    color: inherit; cursor: pointer;
  }
  .sch-check { display: inline-flex; align-items: center; gap: 8px; }
  .ed-tick i, .sch-check i {
    width: 18px; height: 18px; flex: none; border-radius: 3px; font-style: normal;
    font-size: 13px; line-height: 16px; text-align: center;
    border: 1px solid var(--secondary-text-color);
  }
  .on > .ed-tick i, .sch-check.on i {
    border-color: var(--primary-color); background: var(--primary-color);
    color: var(--text-primary-color, #fff);
  }
  .today > .ed-tick { font-weight: 700; }
  .ed-day .band {
    flex: 1; min-width: 0; height: 28px; padding: 0; cursor: pointer;
    border: 2px solid transparent;
  }
  .ed-day.on .band { border-color: var(--primary-color); }
  .ed-words input {
    flex: 1 1 260px; min-width: 0; height: 44px; padding: 0 12px; font: inherit;
    border: 1px solid var(--secondary-text-color); border-radius: 8px;
    background: var(--primary-background-color, #fafafa); color: inherit;
  }
  .ed-help {
    display: flex; flex-direction: column; gap: 8px; padding: 12px;
    border: 1px solid var(--divider-color); border-radius: 8px;
  }
  .ed-help > div { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px; }
  .ed-help .sch-chip { padding: 6px 12px; text-align: left; }
  [data-sch="help"][aria-expanded="true"] {
    border-color: var(--primary-color); color: var(--primary-color);
  }
  [hidden] { display: none !important; }
  [data-part="bar"] { position: sticky; bottom: 0; }
  [data-part="bar"] .sch-bar { margin: 0; }
  button:focus-visible, input:focus-visible {
    outline: 2px solid var(--primary-color); outline-offset: 2px;
  }
  @media (max-width: 600px) {
    dialog {
      width: 100%; max-width: 100%; height: 100dvh; max-height: 100dvh;
      margin: 0; border-radius: 0;
    }
    .ed { gap: 10px; padding: 10px; }
    .chart { height: 220px; }
    .chart > .short { display: none; }
    .grip.near > span { bottom: 68px; }
    .ed-days { gap: 2px 10px; }
    .ed-tick { width: 56px; }
  }
`;
