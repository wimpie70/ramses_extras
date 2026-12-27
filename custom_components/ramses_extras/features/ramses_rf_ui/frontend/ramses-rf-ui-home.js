/* global history, alert, CSSStyleSheet */
/**
 * RAMSES RF UI home view: controller -> zones -> devices, with live values.
 *
 * Shared by the panel (Home tab) and the dashboard card
 * (custom:ramses-rf-ui-home-card), so both look the same. The structure
 * comes from the websocket command <domain>/systems/tree; the values
 * from the entity states in `hass`.
 */

export const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );

/**
 * HA may set properties on the element before this module has defined
 * it (the module awaits an import). Those land as plain own properties
 * that hide the setters: take them over so the setters run.
 */
export const adoptEarlyProps = (el, names) => {
  for (const name of names) {
    if (Object.prototype.hasOwnProperty.call(el, name)) {
      const value = el[name];
      delete el[name];
      el[name] = value;
    }
  }
};

// How long a press of the mouse or a finger holds back a redraw.
const PRESS_MS = 1000;

/**
 * Draws the panel or the card in its shadow root. A draw replaces every
 * element: the focus, an open list and a click half made are lost. So a
 * draw for new data, not for something the user did, is left out when it
 * would look the same, and the caller waits while `pressed`.
 */
export class Drawer {
  constructor(css) {
    this._css = css;
    // For a browser without shared style sheets: drawn along each time.
    this._style = null;
    this._html = null;
    this._pressedAt = 0;
  }

  /** Whether the user pressed something just now: the click is coming. */
  get pressed() {
    return Date.now() - this._pressedAt < PRESS_MS;
  }

  /** The styles once for all draws, or as text to draw along. */
  _addStyle(root) {
    try {
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(this._css);
      root.adoptedStyleSheets = [sheet];
      return "";
    } catch {
      return `<style>${this._css}</style>`;
    }
  }

  /**
   * @param {ShadowRoot} root Where to draw.
   * @param {string} html What to draw.
   * @param {boolean} [onlyIfNew] Leave it when it is drawn already.
   * @returns {boolean} Whether it was drawn: then bind its events.
   */
  draw(root, html, onlyIfNew = false) {
    if (onlyIfNew && html === this._html) return false;
    this._style ??= this._addStyle(root);
    root.innerHTML = this._style + html;
    this._html = html;
    for (const el of root.children) this.watch(el);
    return true;
  }

  /** Know what the user does in it: also for a part that is drawn alone. */
  watch(el) {
    // What the user picked or typed is not in `html`: draw the next time.
    for (const type of ["input", "change"])
      el.addEventListener(type, () => (this._html = null), true);
    el.addEventListener("pointerdown", () => (this._pressedAt = Date.now()), true);
    el.addEventListener("click", () => (this._pressedAt = 0), true);
  }
}

/** Whether the user asked their device for less movement. */
const lessMotion = () =>
  Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);

/**
 * The refresh icon turns while the data is loaded. Always whole turns, so
 * that a quick load shows too, and also when the view is drawn meanwhile.
 */
export class RefreshTurn {
  constructor() {
    // The loads going on.
    this._loads = 0;
    // Since when it turns, and how often it will in all.
    this._since = null;
    this._turns = 0;
    // The icon it was started on: another one after a draw.
    this._icon = null;
    this._turning = null;
  }

  /** A load started. */
  start(root) {
    this._loads += 1;
    if (lessMotion()) return;
    if (this._over) {
      this._since = Date.now();
      this._icon = null;
    }
    this._turns = Infinity;
    this.show(root);
  }

  /** A load is done: finish the turn, unless another load goes on. */
  stop(root) {
    this._loads -= 1;
    if (this._loads || this._since === null) return;
    const turns = Math.ceil((Date.now() - this._since) / TURN_MS);
    this._turns = Math.max(1, turns);
    this.show(root);
  }

  get _over() {
    return (
      this._since === null || Date.now() - this._since >= this._turns * TURN_MS
    );
  }

  /** Call after each draw: go on with it on the icon that is there now. */
  show(root) {
    const icon = this._over ? null : root.querySelector("#refresh svg");
    if (!icon) return;
    if (icon === this._icon) {
      this._turning?.effect.updateTiming({ iterations: this._turns });
      return;
    }
    this._icon = icon;
    this._turning = icon.animate?.(
      { transform: ["rotate(0deg)", "rotate(360deg)"] },
      { duration: TURN_MS, iterations: this._turns },
    );
    if (this._turning) this._turning.currentTime = Date.now() - this._since;
  }
}

const TURN_MS = 800;

/**
 * The "OK" of a gateway beats like a heart when it receives a packet.
 * Asks for the packets only while such a badge shows.
 */
export class PacketLights {
  constructor(root) {
    this._root = root;
    this._sub = null;
    this._connection = null;
    // Not before this time: the last ask failed.
    this._askAt = 0;
    this._lost = () => this.stop();
    // The beats going on, by gateway: since when, and on which badge.
    this._beats = new Map();
  }

  /** Call after each draw: start or stop, by what is shown. */
  update(hass) {
    if (
      document.hidden ||
      !this._root.isConnected ||
      !this._root.querySelector("[data-packets]")
    ) {
      this.stop();
    } else if (!this._sub && hass?.connection && Date.now() >= this._askAt) {
      this._ask(hass.connection);
    }
    this._show();
  }

  /**
   * Without `resubscribe`: after a restart of Home Assistant that would
   * come too early, and fail unseen. The next draw asks again instead.
   */
  _ask(connection) {
    const sub = connection
      .subscribeMessage(
        ({ gateways }) => this._beat(gateways),
        { type: "ramses_extras/ramses_rf_ui/gateways/packets" },
        { resubscribe: false },
      )
      // Not available (yet): no lights, the rest works without.
      .catch(() => {
        if (this._sub !== sub) return;
        this.stop();
        this._askAt = Date.now() + ASK_AGAIN_MS;
      });
    this._sub = sub;
    this._connection = connection;
    connection.addEventListener?.("disconnected", this._lost);
  }

  stop() {
    this._connection?.removeEventListener?.("disconnected", this._lost);
    this._connection = null;
    this._sub?.then((unsubscribe) => unsubscribe?.()).catch(() => {});
    this._sub = null;
  }

  _beat(gateways) {
    if (lessMotion()) return;
    for (const id of gateways) this._beats.set(id, { at: Date.now() });
    this._show();
  }

  /** Start the beats, or go on with them on the badges of a redraw. */
  _show() {
    for (const [id, beating] of this._beats) {
      const badge = this._root.querySelector(`[data-packets="${id}"]`);
      const elapsed = Date.now() - beating.at;
      if (!badge || elapsed >= BEAT_MS) this._beats.delete(id);
      else if (badge !== beating.badge) {
        beating.badge = badge;
        badge.animate(HEARTBEAT, { duration: BEAT_MS }).currentTime = elapsed;
      }
    }
  }
}

// How soon to ask for the packets again when that failed.
const ASK_AGAIN_MS = 30000;
// Shorter than the time between two checks, so each packet beats in full.
const BEAT_MS = 900;
const beat = (scale, glow, offset) => ({
  background: "var(--success-color, #43a047)",
  color: "#fff",
  boxShadow: `0 0 ${glow}px var(--success-color, #43a047)`,
  transform: `scale(${scale})`,
  offset,
});
// A strong beat, a softer one, and back to how the badge is.
const HEARTBEAT = [
  {},
  beat(1.25, 10, 0.12),
  beat(1, 0, 0.3),
  beat(1.12, 6, 0.42),
  beat(1, 0, 0.65),
  {},
];

// How long RAMSES RF may take to load before that is shown as an error.
export const RELOAD_MS = 60000;
// How soon to ask again meanwhile.
export const RELOAD_RETRY_MS = 2000;

/** Above what was loaded last, while RAMSES RF reloads. */
export const RELOAD_NOTE = `<div class="reload-note" role="status">RAMSES RF is
  starting or reloading. This updates by itself in a moment.</div>`;

// What Home Assistant's websocket library gives for a lost connection,
// as a code in `error`.
const CONNECTION_LOST = 3;

/** The text of an error of Home Assistant's websocket. */
export const errorText = (err) =>
  err?.message || err?.error?.message || String(err);

/**
 * RAMSES RF answers `not_loaded` while it reloads, which it does after
 * every edit. While Home Assistant restarts, the connection is lost and
 * then our commands are not there yet (`unknown_command`). For a while
 * that is no error: what was loaded last stays, with RELOAD_NOTE above it.
 */
export class ReloadWait {
  constructor() {
    this._since = null;
  }

  /** Whether to wait for RAMSES RF, instead of showing an error. */
  get waiting() {
    return this._since !== null && Date.now() - this._since < RELOAD_MS;
  }

  /** A load that worked. */
  loaded() {
    this._since = null;
  }

  /** A load that failed. Returns the error to show, or null to wait. */
  failed(err) {
    const code = err?.error?.code ?? err?.code;
    // Lost: the time to load starts when the connection is back.
    if (code === CONNECTION_LOST) this._since = Date.now();
    else if (code === "not_loaded" || code === "unknown_command")
      this._since ??= Date.now();
    else this._since = null;
    return this.waiting ? null : errorText(err);
  }
}

// ---- Home: controller -> zones -> devices, with live values ---------

/** The state objects of a node's entities, by entity id. */
export const statesOf = (hass, ids) =>
  (ids ?? []).map((id) => hass.states[id]).filter(Boolean);

const domainOf = (s) => s.entity_id.split(".")[0];
const dclass = (s) => s.attributes?.device_class;
const num = (v) => {
  const n = Number.parseFloat(v);
  return Number.isFinite(n) ? n : null;
};
/** Shown for a value that is missing, unknown or unavailable. */
const NONE = "--";
const isNone = (v) =>
  v === null ||
  v === undefined ||
  v === "" ||
  v === "unavailable" ||
  v === "unknown";
/** A state or attribute as text, "--" when it has no value. */
const shown = (v) => (isNone(v) ? NONE : words(v));
export const fmtTemp = (v) => (isNone(v) ? NONE : `${v.toFixed(1)}°`);

/** Pick the readings a box shows from a node's entity states. */
export const readings = (states) => {
  const out = {
    climate: null,
    waterHeater: null,
    temperature: null,
    setpoint: null,
    heatDemand: null,
    batteryLow: false,
    // "ok", "low" or "unknown", from the battery low binary sensor.
    battery: null,
    batteryLevel: null,
    hasBattery: false,
    windowOpen: false,
    extra: [],
  };
  for (const s of states) {
    const d = domainOf(s);
    const id = s.entity_id;
    if (d === "climate") out.climate = s;
    else if (d === "water_heater") out.waterHeater = s;
    else if (d === "sensor" && dclass(s) === "temperature") {
      if (out.temperature === null) out.temperature = num(s.state);
      else out.extra.push(s);
    } else if (id.includes("heat_demand") || id.includes("heat_request")) {
      const v = num(s.state);
      if (v !== null && out.heatDemand === null) {
        out.heatDemand =
          s.attributes?.unit_of_measurement === "%" ? v : v * 100;
      }
    } else if (dclass(s) === "battery") {
      out.hasBattery = true;
      if (d === "binary_sensor") {
        out.batteryLow = s.state === "on";
        out.battery =
          s.state === "on" ? "low" : s.state === "off" ? "ok" : "unknown";
        // ramses_cc has no battery level sensor: the level (0-1) is an
        // attribute of the battery low binary sensor.
        const level = num(s.attributes?.battery_level);
        if (level !== null && out.batteryLevel === null) {
          out.batteryLevel = level <= 1 ? level * 100 : level;
        }
      } else out.batteryLevel = num(s.state);
    } else if (
      ["window", "opening"].includes(dclass(s)) ||
      id.includes("window")
    ) {
      out.windowOpen = out.windowOpen || s.state === "on";
    } else if (d === "sensor" && num(s.state) !== null) {
      out.extra.push(s);
    }
  }
  const c = out.climate ?? out.waterHeater;
  if (c) {
    const a = c.attributes ?? {};
    if (num(a.current_temperature) !== null) {
      out.temperature = num(a.current_temperature);
    }
    if (num(a.temperature) !== null) out.setpoint = num(a.temperature);
    if (out.heatDemand === null && num(a.heat_demand) !== null) {
      out.heatDemand = num(a.heat_demand) * 100;
    }
  }
  return out;
};

/** "follow_schedule" -> "follow schedule". */
const words = (v) => String(v ?? "").replaceAll("_", " ");

const nameOf = (state, fallback) =>
  state?.attributes?.friendly_name || fallback;

const demandBar = (pct) => {
  if (pct === null) return "";
  const p = Math.max(0, Math.min(100, pct));
  return `<div class="demand" title="Heat demand ${p.toFixed(0)}%">
      <div class="demand-fill" style="width:${p}%"></div>
      <span>${p.toFixed(0)}%</span>
    </div>`;
};

const moreInfo = (state) =>
  state ? `data-more-info="${esc(state.entity_id)}"` : "";

/**
 * Click target of a device: its HA device page, with its main
 * entity (temperature first, never the battery) as the fallback.
 */
const deviceTarget = (hass, states) => {
  const registryId = states
    .map((s) => hass.entities?.[s.entity_id]?.device_id)
    .find(Boolean);
  const main =
    states.find(
      (s) => domainOf(s) === "sensor" && dclass(s) === "temperature",
    ) ??
    states.find((s) => dclass(s) !== "battery") ??
    states[0];
  const device = registryId ? `data-device="${esc(registryId)}"` : "";
  return `${device} ${moreInfo(main)}`;
};

/**
 * Handle a click on an item of the home view: open the device page
 * for a device, else the more-info dialog of the entity.
 *
 * @param {HTMLElement} host The element that fires the HA events.
 * @param {object} hass The Home Assistant object.
 * @param {HTMLElement} el The clicked item.
 */
export const openItem = (host, hass, el) => {
  const device = el.dataset.device;
  if (device && hass?.user?.is_admin) {
    history.pushState(null, "", `/config/devices/device/${device}`);
    window.dispatchEvent(new CustomEvent("location-changed"));
    return;
  }
  if (!el.dataset.moreInfo) return;
  host.dispatchEvent(
    new CustomEvent("hass-more-info", {
      detail: { entityId: el.dataset.moreInfo },
      bubbles: true,
      composed: true,
    }),
  );
};

/** The gear that opens the settings of the panel, in a line of text. */
export const gear = () =>
  `<svg class="gear" viewBox="0 0 24 24" role="img" aria-label="Settings"><path d="${COG_PATH}"/></svg>`;

/** Whether a zone is heating: as the integration reports it. */
export const isHeating = (r) =>
  !isNone(r.climate?.state) && r.climate?.attributes?.hvac_action === "heating";

// mdi:battery
const BATTERY_PATH =
  "M16.67,4H15V2H9V4H7.33A1.33,1.33 0 0,0 6,5.33V20.67C6,21.4 6.6,22 " +
  "7.33,22H16.67A1.33,1.33 0 0,0 18,20.67V5.33C18,4.6 17.4,4 16.67,4Z";

// Material pencil and bin, drawn in the colour of the button.
const EDIT_PATH =
  "M3 17.25V21h3.75L17.81 9.94l-3.75-3.75L3 17.25zM20.71 7.04a1 1 0 0 0 0-1.41l-2.34-2.34a1 1 0 0 0-1.41 0l-1.83 1.83 3.75 3.75 1.83-1.83z";
const DELETE_PATH =
  "M6 19c0 1.1.9 2 2 2h8c1.1 0 2-.9 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z";
// mdi:cog, for the zone's devices and the settings of the panel.
export const COG_PATH =
  "M12,15.5A3.5,3.5 0 0,1 8.5,12A3.5,3.5 0 0,1 12,8.5A3.5,3.5 0 0,1 " +
  "15.5,12A3.5,3.5 0 0,1 12,15.5M19.43,12.97C19.47,12.65 19.5,12.33 " +
  "19.5,12C19.5,11.67 19.47,11.34 19.43,11L21.54,9.37C21.73,9.22 " +
  "21.78,8.95 21.66,8.73L19.66,5.27C19.54,5.05 19.27,4.96 19.05,5.05" +
  "L16.56,6.05C16.04,5.66 15.5,5.32 14.87,5.07L14.5,2.42C14.46,2.18 " +
  "14.25,2 14,2H10C9.75,2 9.54,2.18 9.5,2.42L9.13,5.07C8.5,5.32 " +
  "7.96,5.66 7.44,6.05L4.95,5.05C4.73,4.96 4.46,5.05 4.34,5.27" +
  "L2.34,8.73C2.21,8.95 2.27,9.22 2.46,9.37L4.57,11C4.53,11.34 " +
  "4.5,11.67 4.5,12C4.5,12.33 4.53,12.65 4.57,12.97L2.46,14.63" +
  "C2.27,14.78 2.21,15.05 2.34,15.27L4.34,18.73C4.46,18.95 4.73,19.03 " +
  "4.95,18.95L7.44,17.94C7.96,18.34 8.5,18.68 9.13,18.93L9.5,21.58" +
  "C9.54,21.82 9.75,22 10,22H14C14.25,22 14.46,21.82 14.5,21.58" +
  "L14.87,18.93C15.5,18.67 16.04,18.34 16.56,17.94L19.05,18.95" +
  "C19.27,19.03 19.54,18.95 19.66,18.73L21.66,15.27C21.78,15.05 " +
  "21.73,14.78 21.54,14.63L19.43,12.97Z";
const toolIcon = (path) =>
  `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`;

const BATTERY_TITLE = {
  ok: "Battery normal",
  low: "Battery low",
  unknown: "Battery not reported",
};

/**
 * The battery as the integration reports it: green when normal, red
 * when low, grey when not reported; with the level when it is known.
 */
const batteryIcon = (r) => {
  const state = r.battery ?? (r.hasBattery ? "unknown" : null);
  if (!state) return "";
  const level =
    r.batteryLevel !== null && state !== "unknown"
      ? ` ${r.batteryLevel.toFixed(0)}%`
      : "";
  return `<span class="battery ${state}" title="${BATTERY_TITLE[state]}${level}">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="${BATTERY_PATH}"/></svg>${level}</span>`;
};

/**
 * @param {object} hass The Home Assistant object.
 * @param {object} dev The device node.
 * @param {string|null} edit "unassigned": can be put in a zone;
 *   "zoned": can be moved to another zone or taken out.
 */
// The shown name of each zone by its id, for the hint on the M mark; set
// at every render of the home view.
let zoneNames = new Map();
const zoneNamesOf = (hass, tree) =>
  new Map(
    (tree?.systems ?? []).flatMap((sys) =>
      sys.zones.map((z) => [z.id, zoneNameNow(hass, z)]),
    ),
  );

/** A zone in the hint: `Kitchen (zone 02)`, or `zone 02` without a name. */
const zoneText = (id, withController) => {
  if (!id) return "no zone";
  const [controller, index] = id.split("_");
  const name = zoneNames.get(id);
  const at = withController && controller ? ` of ${controller}` : "";
  return name ? `${name} (zone ${index}${at})` : `zone ${index}${at}`;
};

const CHANGE_LABELS = { type: "Type", name: "Name", owner: "Owner" };

/** One line of the hint: `Zone: Kitchen (zone 02) → Hall (zone 03)`. */
const changeText = ({ field, from, to }) => {
  if (field === "zone") {
    // The controller is named only for a move to another one.
    const other =
      Boolean(from && to) && from.split("_")[0] !== to.split("_")[0];
    return `Zone: ${zoneText(from, other)} → ${zoneText(to, other)}`;
  }
  return `${CHANGE_LABELS[field] ?? field}: ${from ?? "not set"} → ${to ?? "not set"}`;
};

/**
 * The orange M: changed by hand in the panel (moved, assigned, ...). Its
 * hint lists the changes; a mark from before they were kept has none.
 */
const manualMark = (node, what) => {
  if (!node?.manual) return "";
  const lines = (node.changes ?? []).map(changeText);
  const hint = `${what} was changed by hand in this panel${
    lines.length ? `:\n${lines.join("\n")}` : ""
  }`;
  return `<span class="manual" title="${esc(hint)}">M</span>`;
};

/** Learned: ramses_rf knows it, the schema does not (opt-in view). */
const learnedMark = (node, what) =>
  node?.learned
    ? `<span class="learned" title="${what} is known to ramses_rf at runtime, but is not in the schema">learned</span>`
    : "";

// The Home Assistant name of each RAMSES id (the user's own name if
// set), read from the device registry; rebuilt when the registry changes.
let namesFrom;
let namesById = new Map();
const haNames = (hass) => {
  const devices = hass?.devices;
  if (devices === namesFrom) return namesById;
  const names = new Map();
  for (const entry of Object.values(devices || {})) {
    const name = entry.name_by_user || entry.name;
    for (const [, id] of entry.identifiers || []) {
      if (name && name !== id) names.set(id, name);
    }
  }
  namesFrom = devices;
  namesById = names;
  return names;
};

/**
 * The HA name of a device: by its RAMSES id, else through the HA device
 * its entities belong to.
 */
export const haNameOf = (hass, dev) => {
  const byId = haNames(hass).get(dev.id);
  if (byId) return byId;
  for (const eid of dev.entities ?? []) {
    const owner = hass?.devices?.[hass?.entities?.[eid]?.device_id];
    const name = owner?.name_by_user || owner?.name;
    if (name && name !== dev.id) return name;
  }
  return null;
};

/** The name of a climate entity of a node (zone, controller), or "". */
const climateName = (hass, node) =>
  nameOf(
    statesOf(hass, node.entities).find((x) => domainOf(x) === "climate"),
    "",
  );

/**
 * The devices of a zone that can be ordered: the actuators in the schema.
 * The sensor is always first.
 */
export const sortableDevices = (zone) =>
  zone.devices.filter((d) => d.role === "actuator" && !d.learned);

/**
 * The device right below one in its zone, when the two can be swapped:
 * only devices of the same type, so valves stay with valves.
 */
const swapsWith = (zone, dev) => {
  const sortable = sortableDevices(zone);
  const at = sortable.indexOf(dev);
  const below = at < 0 ? null : sortable[at + 1];
  return below && dev.type && below.type === dev.type ? below : null;
};

/** The arrows on the line between two devices of a zone: swaps them. */
const swapButton = (dev, below) =>
  `<button class="swap" data-swap="${esc(dev.id)}|${esc(below.id)}"
      title="Swap these two devices" aria-label="Swap ${esc(dev.id)} and ${esc(
        below.id,
      )}">⇅</button>`;

/** A zone's name to start an edit from: the schema's, else HA's. */
export const zoneNameNow = (hass, zone) =>
  zone.name || climateName(hass, zone);

/**
 * The Home Assistant name of a zone (its climate entity), or "". Shown
 * as the greyed placeholder in the rename dialog, so an HA name is not
 * taken for an editable schema `_name`.
 */
export const zoneHaName = (hass, zone) => climateName(hass, zone);

/** The Home Assistant name of a device, controller or gateway, or "". */
export const deviceHaName = (hass, node) =>
  haNameOf(hass, node) || climateName(hass, node) || "";

/** The node of a controller, gateway or device of the tree, by id. */
export const findDeviceNode = (tree, id) => {
  for (const sys of tree?.systems ?? []) {
    if (sys.id === id) return sys;
    const zoned = sys.zones.flatMap((z) => z.devices);
    const dhw = sys.dhw?.devices ?? [];
    const hit = [...sys.devices, ...dhw, ...zoned].find((d) => d.id === id);
    if (hit) return hit;
  }
  return (
    [...(tree?.gateways ?? []), ...(tree?.other_devices ?? [])].find(
      (d) => d.id === id,
    ) ?? null
  );
};

/** The name of a Home Assistant sensor, else its entity id. */
const sourceName = (hass, entityId) =>
  hass?.states?.[entityId]?.attributes?.friendly_name || entityId;

/** What a faked sensor sends, in lines of text. */
const feedLines = (hass, feed) => {
  const lines = [
    feed.source
      ? `Temperature from: ${sourceName(hass, feed.source)}`
      : "No Home Assistant sensor picked: nothing is sent",
  ];
  if (!feed.zone) lines.push("Not bound yet: nothing is sent");
  else if (feed.source && feed.problem)
    lines.push(`Nothing is sent now: ${feed.problem.replace(/\.$/, "")}`);
  if (feed.sent_at)
    lines.push(
      `Last sent: ${feed.value} °C at ${new Date(feed.sent_at).toLocaleTimeString()}`,
    );
  return lines;
};

/** Whether a faked sensor sends the temperature it should. */
const feedOk = (feed) => Boolean(feed.source && feed.zone && !feed.problem);

/** A faked mark: the word, or just an F where there is no room. */
const FAKED_WORD = '<span class="word">faked</span><span class="letter">F</span>';

/**
 * The mark of a faked device: a virtual one, that RAMSES RF sends for.
 * For a faked sensor it is orange while it sends nothing, and a button
 * that opens it where devices can be edited.
 */
export const fakedMark = (hass, dev, edit) => {
  if (dev.was_faked)
    return `<span class="chip faked idle" title="Was a faked sensor, but is no longer one in the system schema: nothing is sent.\n${
      dev.restorable === false
        ? "It can be restored when the controller reports it."
        : "Restore it in the RAMSES RF panel."
    }" aria-label="Was faked">${FAKED_WORD}</span>`;
  if (!dev.faked) return "";
  const { feed } = dev;
  const hint = [
    feed
      ? "Faked: a virtual sensor, RAMSES RF sends its temperature"
      : "Faked: a virtual device, RAMSES RF sends for it",
    ...(feed ? feedLines(hass, feed) : []),
  ].join("\n");
  const tag = feed && edit ? "button" : "span";
  return `<${tag} class="chip faked ${feed && !feedOk(feed) ? "idle" : ""}" ${
    tag === "button" ? `data-faked="${esc(dev.id)}"` : ""
  } title="${esc(hint)}" aria-label="Faked">${FAKED_WORD}</${tag}>`;
};

/** Material "restore": an arrow back around a clock. */
const RESTORE_PATH =
  "M13 3a9 9 0 0 0-9 9H1l3.89 3.89.07.14L9 12H6a7 7 0 1 1 7 7 6.96 6.96 0 0 1-4.94-2.06l-1.42 1.42A9 9 0 1 0 13 3zm-1 5v5l4.28 2.54.72-1.21-3.5-2.08V8H12z";

/**
 * The button to put back a device that was a faked sensor.
 * @param {object} dev The device; `was_faked` is the zone it was in.
 * @param {string} look The CSS class; "restore-btn" shows an icon only.
 */
export const restoreButton = (dev, look) =>
  `<button class="${look}" data-restore-faked="${esc(dev.id)}" aria-label="Restore faked"
      title="Restore faked: you added it as a faked sensor, but it is no longer one in the system schema, and nothing is sent">${
        look === "restore-btn"
          ? `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${RESTORE_PATH}"/></svg>`
          : "Restore faked"
      }</button>`;

/**
 * A device of a zone or system, or one of Other devices.
 *
 * @param {string|null} editMode "zoned" in a zone, "unassigned" for one to
 *   add to a zone, "rename" for one that only gets a name, "fixed" for one
 *   that cannot move, or null.
 */
const deviceRow = (hass, dev, editMode = null, below = null) => {
  // A learned device is not in the schema: nothing to move or take out.
  const edit = dev.learned ? null : editMode;
  const assignable = edit === "zoned" || edit === "unassigned";
  const states = statesOf(hass, dev.entities);
  const r = readings(states);
  const bits = [];
  if (r.temperature !== null) bits.push(fmtTemp(r.temperature));
  if (r.heatDemand !== null) bits.push(`${r.heatDemand.toFixed(0)}%`);
  const hint = dev.suggested_zone;
  // In the small box of a zone it is an icon.
  const restore =
    dev.was_faked && editMode
      ? restoreButton(dev, editMode === "unassigned" ? "assign-btn" : "restore-btn")
      : "";
  // A device in a zone is edited from the zone's "Edit device" button.
  const assign =
    edit === "zoned"
      ? ""
      : assignable
        ? `${
            hint
              ? `<span class="chip" title="The passive device scan saw it in this zone">seen in zone ${esc(
                  hint.index,
                )}</span>`
              : ""
          }${
            // A faked sensor goes in the zone the controller binds it to.
            restore ||
            (dev.feed
              ? `<button class="assign-btn" data-faked="${esc(dev.id)}">Bind</button>`
              : `<button class="assign-btn" data-assign="${esc(dev.id)}">Add to zone</button>`)
          }`
        : edit === "rename"
          ? `<button class="assign-btn" data-rename-device="${esc(dev.id)}"
              title="Set the name of this device in the schema (_name)">Rename</button>`
          : "";
  return `<li ${deviceTarget(hass, states)} class="${states.length ? "click" : ""}" ${
    assignable
      ? `draggable="true" data-drag-device="${esc(dev.id)}" title="${
          edit === "zoned"
            ? "Drag onto another zone, or onto Other devices to take it out"
            : "Drag onto a zone"
        }"`
      : ""
  }>
      <span class="dtype ${dev.weak_signal ? "weak" : ""}" ${
        dev.weak_signal ? `title="Weak signal: ${esc(dev.weak_signal)}"` : ""
      }>${esc(dev.type || "?")}</span>
      ${nameAndId(hass, dev)}
      ${manualMark(dev, "This device")}${learnedMark(dev, "This device")}
      ${fakedMark(hass, dev, edit !== null)}
      ${dev.role === "sensor" ? '<span class="role">sensor</span>' : ""}
      ${
        dev.bound_command
          ? '<span class="chip on" title="Commands to the fan are sent as this remote">command channel</span>'
          : ""
      }
      <span class="spacer"></span>
      <span class="dev-tail">
        <span class="vals">${bits.join(" · ") || NONE}</span>
        ${batteryIcon(r)}
        ${assign || restore}
      </span>
      ${below ? swapButton(dev, below) : ""}
    </li>`;
};

/**
 * Hint on a zone whose name in the schema is not the controller's, with
 * (when editing) a button that puts the controller's name in the schema.
 * @param {object|null} mismatch `{schema, controller}`, if they differ.
 * @param {string|null} fixId `controller|index` when it can be fixed.
 */
const nameMismatch = (mismatch, fixId) =>
  mismatch
    ? `<div class="name-mismatch" title="Update _name in the schema to match, or use _alias for your own name">
        Name differs: schema “${esc(mismatch.schema)}”, controller “${esc(mismatch.controller)}”
        ${
          fixId
            ? `<button class="icon-btn use-name" data-zone-use-name="${esc(fixId)}"
                title="Put the controller's name in the schema (only the schema changes)">Use controller name</button>`
            : ""
        }</div>`
    : "";

/** Material "label": a tag, for a name set with `_name` in the schema. */
const LABEL_PATH =
  "M21.41 11.41l-8.83-8.83c-.37-.37-.88-.58-1.41-.58H4c-1.1 0-2 .9-2 2v7.17c0 .53.21 1.04.59 1.41l8.83 8.83c.78.78 2.05.78 2.83 0l7.17-7.17c.78-.78.78-2.04-.01-2.83zM6.5 8C5.67 8 5 7.33 5 6.5S5.67 5 6.5 5 8 5.67 8 6.5 7.33 8 6.5 8z";

/**
 * A small coloured tag icon after a name that comes from `_name` in the
 * schema and is not the Home Assistant name, for a zone, controller,
 * gateway or device. The hint gives the Home Assistant name, if any.
 * Nothing when both are the same, as ramses_cc makes them by giving the
 * `_name` to Home Assistant.
 * @param {string|null|undefined} schemaName The schema `_name`.
 * @param {string|null|undefined} haName The Home Assistant name.
 */
const nameMark = (schemaName, haName) => {
  if (!schemaName || schemaName === haName) return "";
  const ha = haName ? ` Home Assistant: “${esc(haName)}”` : "";
  return `<span class="name-mark" title="Name modified: set with _name in the schema.${ha}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${LABEL_PATH}"/></svg></span>`;
};

/**
 * The name and id of a device or gateway. A name in the schema (`_name`)
 * wins over the one from Home Assistant.
 */
const nameAndId = (hass, dev) => {
  const haName = haNameOf(hass, dev);
  const name = dev.schema_name || haName;
  return `<span class="dev-names">${
    name
      ? `<span class="dev-name-line"><span class="dname" title="${esc(name)} (${esc(
          dev.id,
        )})"><bdi>${esc(name)}</bdi></span>${nameMark(dev.schema_name, haName)}</span>`
      : ""
  }<span class="mono ${name ? "dev-id" : ""}">${esc(dev.id)}</span></span>`;
};

/**
 * @param {object} hass The Home Assistant object.
 * @param {object} zone The zone node.
 * @param {object} [opts] {edit: devices can be moved, controller: its
 *   controller id, arrange: the
 *   zone can be dragged or moved with arrows, first/last: its place}
 */
const zoneBox = (hass, zone, opts = {}) => {
  const r = readings(statesOf(hass, zone.entities));
  const c = r.climate;
  const unavailable = isNone(c?.state) && c !== null;
  const action = c?.attributes?.hvac_action;
  const heating = isHeating(r);
  // Shown only when the zone is overridden, not when it follows its
  // schedule: advanced, permanent, countdown or temporary override.
  const mode = c?.attributes?.mode?.mode;
  const overridden = !isNone(mode) && String(mode).endsWith("_override");
  const until = c?.attributes?.mode?.until;
  const arrange = opts.arrange
    ? `<div class="arrange-bar">
        <button class="icon-btn" data-zone-move="${esc(zone.id)}" data-step="-1"
          title="Earlier" ${opts.first ? "disabled" : ""}>◀</button>
        <span class="muted">drag or move</span>
        <button class="icon-btn" data-zone-move="${esc(zone.id)}" data-step="1"
          title="Later" ${opts.last ? "disabled" : ""}>▶</button>
      </div>`
    : "";
  // Only in edit mode, on one row: edit a device of the zone (pick it in
  // the dialog), rename (also an empty zone, its name is the schema
  // `_name`) and delete (its devices become orphans).
  const key = `${esc(opts.controller)}|${esc(zone.index)}`;
  const editDevice = zone.devices.some((d) => !d.learned)
    ? `<button class="tool-btn edit" data-edit-devices="${key}"
          title="Edit a device of this zone" aria-label="Edit device">${toolIcon(
            COG_PATH,
          )}<span class="tool-label">Edit device</span></button>`
    : "";
  const zoneTools = zone.learned
    ? ""
    : `<button class="tool-btn edit" data-rename-zone="${key}"
          title="Rename this zone" aria-label="Rename">${toolIcon(
            EDIT_PATH,
          )}<span class="tool-label">Rename</span></button>
        <button class="tool-btn delete" data-delete-zone="${key}"
          title="Delete this zone" aria-label="Delete">${toolIcon(
            DELETE_PATH,
          )}<span class="tool-label">Delete</span></button>`;
  const tools =
    opts.edit && (editDevice || zoneTools)
      ? `<div class="zone-tools">${editDevice}${zoneTools}</div>`
      : "";
  return `<div class="zone ${zone.learned ? "learned-zone" : ""} ${heating ? "heating" : ""} ${
    unavailable ? "unavailable" : ""
  } ${opts.arrange ? "arranging" : ""} ${
    opts.missing ? "missing-sensor" : ""
  }" data-drop-zone="${esc(zone.id)}" ${
    opts.arrange ? `draggable="true" data-drag-zone="${esc(zone.id)}"` : ""
  }>
      ${arrange}${tools}
      <div class="zone-head ${c && !opts.arrange ? "click" : ""}" ${
        opts.arrange ? "" : moreInfo(c)
      }>
        <div>
          <div class="zone-name">${esc(zone.name || nameOf(c, `Zone ${zone.index}`))}${nameMark(zone.name, nameOf(c, ""))}${learnedMark(zone, "This zone")}</div>
          <div class="muted">Zone ${esc(zone.index)}${
            isNone(c?.attributes?.heating_type)
              ? ""
              : ` · ${esc(words(c.attributes.heating_type))}`
          }</div>
        </div>
        <span class="badge ${heating ? "on" : ""}">${
          heating ? "🔥 heating" : unavailable ? NONE : esc(shown(action))
        }</span>
      </div>
      ${nameMismatch(
        zone.name_mismatch,
        opts.edit && !zone.learned ? `${opts.controller}|${zone.index}` : null,
      )}
      <div class="zone-temps">
        <span class="big">${fmtTemp(r.temperature)}</span>
        <span class="target" title="Setpoint">→ ${fmtTemp(r.setpoint)}</span>
        ${r.windowOpen ? '<span class="chip warn">window open</span>' : ""}
      </div>
      ${demandBar(r.heatDemand)}
      ${
        overridden
          ? `<div class="muted">Mode: ${esc(words(mode))}${
              until ? ` until ${esc(new Date(until).toLocaleString())}` : ""
            }</div>`
          : ""
      }
      <ul class="devs">${
        zone.devices.length
          ? zone.devices
              .map((d) =>
                deviceRow(
                  hass,
                  d,
                  opts.edit ? "zoned" : null,
                  opts.edit && !opts.arrange ? swapsWith(zone, d) : null,
                ),
              )
              .join("")
          : '<li class="muted">No devices</li>'
      }</ul>
    </div>`;
};

const dhwBox = (hass, dhw, edit = false, missing = false) => {
  const r = readings(statesOf(hass, dhw.entities));
  const w = r.waterHeater;
  return `<div class="zone dhw ${missing ? "missing-sensor" : ""}">
      <div class="zone-head ${w ? "click" : ""}" ${moreInfo(w)}>
        <div>
          <div class="zone-name">${esc(nameOf(w, "Hot water"))}</div>
          <div class="muted">DHW</div>
        </div>
        <span class="badge">${esc(shown(w?.state))}</span>
      </div>
      <div class="zone-temps">
        <span class="big">${fmtTemp(r.temperature)}</span>
        <span class="target" title="Setpoint">→ ${fmtTemp(r.setpoint)}</span>
      </div>
      <ul class="devs">${dhw.devices
        .map((d) => deviceRow(hass, d, edit ? "fixed" : null))
        .join("")}</ul>
    </div>`;
};

export const heatingCount = (hass, sys) =>
  sys.zones.filter((z) => {
    return isHeating(readings(statesOf(hass, z.entities)));
  }).length;

/** A controller's name: the schema's, else HA's, else its id. */
export const systemName = (hass, sys) =>
  sys.schema_name ||
  nameOf(
    statesOf(hass, sys.entities).find((x) => domainOf(x) === "climate"),
    sys.id,
  );

/**
 * The count in the corner of a tab or controller button: the faked sensors
 * a heads-up asks to power cycle a controller for. Nothing for none.
 */
export const missingCount = (n) => {
  if (!n) return "";
  const text = `${n} faked sensor${n === 1 ? "" : "s"} not detected: power cycle the controller`;
  return `<span class="missing-count" role="img" title="${text}" aria-label="${text}">${n}</span>`;
};

/**
 * Chips to pick one controller, or all of them.
 * @param {string[]} [missingIn] The zones that miss their faked sensor.
 */
const systemPicker = (hass, systems, selected, missingIn = []) => {
  const chip = (id, label, extra, corner = "") =>
    `<button class="filter ${selected === id ? "on" : ""}" data-system="${esc(
      id,
    )}">${label}${extra ? ` <span>${extra}</span>` : ""}${corner}</button>`;
  return `<div class="filters system-picker">${chip(
    "all",
    "All controllers",
    systems.length,
  )}${systems
    .map((sys) =>
      chip(
        sys.id,
        withId(systemName(hass, sys), sys.id),
        `🔥 ${heatingCount(hass, sys)}/${sys.zones.length}`,
        missingCount(missingIn.filter((z) => z.startsWith(`${sys.id}_`)).length),
      ),
    )
    .join("")}</div>`;
};

/** HA's own (translated) name of a climate state or attribute value. */
export const label = (hass, stateObj, attr, value) => {
  try {
    const out = attr
      ? hass.formatEntityAttributeValue?.(stateObj, attr, value)
      : hass.formatEntityState?.(stateObj, value);
    if (out && out !== String(value)) return out;
  } catch {
    // older frontend: fall through
  }
  return words(value);
};

/**
 * A select for the controller's mode (hvac_mode) or preset
 * (preset_mode); changing it calls the climate action.
 */
const climateSelect = (hass, c, kind) => {
  const hvac = kind === "hvac";
  const current = hvac ? c?.state : c?.attributes?.preset_mode;
  const options =
    (hvac ? c?.attributes?.hvac_modes : c?.attributes?.preset_modes) ?? [];
  const title = hvac ? "Mode" : "Preset";
  if (!c || isNone(c.state) || !options.length) {
    return `<div class="stat"><span>${NONE}</span><small>${title}</small></div>`;
  }
  const opts = options
    .map(
      (o) =>
        `<option value="${esc(o)}" ${o === current ? "selected" : ""}>${esc(
          label(hass, c, hvac ? null : "preset_mode", o),
        )}</option>`,
    )
    .join("");
  const unknown = options.includes(current)
    ? ""
    : `<option selected disabled>${NONE}</option>`;
  return `<label class="stat">
      <select class="mode-select" data-climate="${esc(c.entity_id)}"
        data-kind="${kind}">${unknown}${opts}</select>
      <small>${title}</small></label>`;
};

/**
 * Note when a list is opened, so the view is not drawn while it is open.
 * A list closed without a choice stays focused, so opening it again gives
 * no new focus: every way to open it counts.
 */
export const noteOpening = (sel) =>
  ["focus", "pointerdown", "keydown", "click"].forEach((type) =>
    sel.addEventListener(type, () => {
      sel.dataset.openedAt = String(Date.now());
    }),
  );

/**
 * Wire the mode/preset selects of a rendered home view.
 *
 * @param {ParentNode} root The rendered home view.
 * @param {() => object} getHass Returns the current hass.
 */
export const bindHomeControls = (root, getHass) => {
  root.querySelectorAll("select[data-climate]").forEach((sel) => {
    // Don't open the controller's more-info dialog under the select.
    sel.addEventListener("click", (e) => e.stopPropagation());
    noteOpening(sel);
    sel.addEventListener("change", async () => {
      // Done choosing: let the view update again.
      sel.blur();
      const hvac = sel.dataset.kind === "hvac";
      sel.disabled = true;
      try {
        await getHass().callService(
          "climate",
          hvac ? "set_hvac_mode" : "set_preset_mode",
          {
            entity_id: sel.dataset.climate,
            [hvac ? "hvac_mode" : "preset_mode"]: sel.value,
          },
        );
      } catch (err) {
        alert(
          `Could not change the ${hvac ? "mode" : "preset"}: ${errorText(err)}`,
        );
      } finally {
        sel.disabled = false;
      }
    });
  });
};

/** True while the user has a list open that notes its opening. */
export const homeBusy = (root) => {
  const el = root?.activeElement;
  if (el?.tagName !== "SELECT") return false;
  // A select left focused (not open) must not freeze the view.
  return Date.now() - Number(el.dataset.openedAt || 0) < 15000;
};

/** A name, with the id after it unless the name already contains it. */
const withId = (name, id) =>
  String(name).includes(id)
    ? esc(name)
    : `${esc(name)} <small class="mono">${esc(id)}</small>`;

const systemCard = (hass, sys, opts = {}) => {
  const arranging = opts.arrange === sys.id;
  const edit = Boolean(opts.editable) && !arranging;
  const arrangeBtn =
    opts.editable && sys.zones.length > 1
      ? `<button class="assign-btn" data-arrange="${esc(arranging ? "" : sys.id)}">${
          arranging ? "Done" : "Arrange zones"
        }</button>`
      : "";
  const addBtn =
    edit && freeZoneIndexes(sys).length
      ? `<button class="assign-btn" data-add-zone="${esc(sys.id)}">Add zone</button>`
      : "";
  const fakedBtn = edit
    ? `<button class="assign-btn" data-add-faked="${esc(sys.id)}"
        title="Add a virtual room or hot water sensor, that sends the temperature of a Home Assistant sensor">Add faked sensor</button>`
    : "";
  // ramses_cc puts the devices it accepts under the main controller.
  const mainBtn =
    edit && !sys.main
      ? `<button class="assign-btn" data-main-tcs="${esc(sys.id)}"
          title="New devices that ramses_cc accepts go under the main controller">Make main controller</button>`
      : "";
  const renameBtn = edit
    ? `<button class="assign-btn" data-rename-device="${esc(sys.id)}"
        title="Set the name of this controller in the schema (_name)">Rename</button>`
    : "";
  const r = readings(statesOf(hass, sys.entities));
  const c = r.climate;
  const heatingZones = heatingCount(hass, sys);
  const name = sys.schema_name || nameOf(c, "Controller");
  return `<section class="system">
      ${opts.noteOf?.(sys.id) ?? ""}
      <div class="system-head ${c ? "click" : ""}" ${moreInfo(c)}>
        <span class="dtype big-type">${esc(sys.type || "CTL")}</span>
        <div class="system-title">
          <div class="system-name">${esc(name)}${nameMark(sys.schema_name, nameOf(c, ""))}${
            sys.main && opts.many
              ? ' <span class="chip main" title="Accepted devices go under this controller">main</span>'
              : ""
          }</div>
          ${name.includes(sys.id) ? "" : `<div class="muted mono">${esc(sys.id)}</div>`}
        </div>
        <div class="stats">
          ${climateSelect(hass, c, "hvac")}
          ${climateSelect(hass, c, "preset")}
          <div class="stat"><span>${heatingZones} / ${sys.zones.length}</span><small>Zones heating</small></div>
        </div>
      </div>
      ${
        arranging
          ? `<p class="muted hint">Drag the zones, or use ◀ ▶, to order them as you like.
          Only how they are shown changes, not the zone numbers. ${arrangeBtn}</p>`
          : arrangeBtn || addBtn || mainBtn || renameBtn || fakedBtn
            ? `<div class="arrange-row">${renameBtn}${mainBtn}${fakedBtn}${addBtn}${arrangeBtn}</div>`
            : ""
      }
      ${
        sys.devices.length
          ? `<ul class="devs system-devs">${sys.devices
              .map((d) => deviceRow(hass, d))
              .join("")}</ul>`
          : ""
      }
      ${
        sys.zones.length || sys.dhw
          ? `<div class="zones ${opts.phoneColumns === 1 ? "phone-one" : ""}">
        ${sys.zones
          .map((z, n) =>
            zoneBox(hass, z, {
              edit,
              controller: sys.id,
              arrange: arranging,
              missing: opts.missingIn?.includes(z.id),
              first: n === 0,
              last: n === sys.zones.length - 1,
            }),
          )
          .join("")}
        ${
          sys.dhw
            ? dhwBox(hass, sys.dhw, edit, opts.missingIn?.includes(`${sys.id}_HW`))
            : ""
        }
      </div>`
          : `<p class="muted no-zones">No zones yet.</p>`
      }
    </section>`;
};

/** When a gateway last received a packet, as a local time. */
const lastPacket = (value) => {
  if (isNone(value)) return null;
  const t = new Date(typeof value === "number" ? value * 1000 : value);
  return Number.isNaN(t.getTime()) ? null : t.toLocaleTimeString();
};

/** The link of a gateway: green, red, or orange while ramses_cc reloads. */
const linkChip = (pool, reloading) => {
  const [color, text] =
    reloading
      ? ["warn", "connecting"]
      : pool.connected
        ? ["good", "connected"]
        : ["bad", "not connected"];
  return `<span class="chip ${color}">${text}</span>`;
};

/**
 * A gateway (HGI): how it is connected and its status, as ramses_cc
 * reports it. Its port or address only shows where it can be edited.
 *
 * @param {object} [opts] {edit, reloading, scan: the status that the device
 *   scan has for it}
 */
export const gatewayRow = (hass, gw, { edit, reloading, scan } = {}) => {
  const states = statesOf(hass, gw.entities);
  // The "Gateway status" sensor is a problem sensor: on means a problem.
  const status = states.find((s) => domainOf(s) === "binary_sensor");
  const statusText =
    !status || isNone(status.state)
      ? NONE
      : status.state === "on"
        ? "problem"
        : "OK";
  const p = gw.pool;
  const bits = [];
  if (edit && !isNone(p?.port_name)) bits.push(esc(p.port_name));
  if (!isNone(p?.pkts_received)) bits.push(`${esc(p.pkts_received)} packets`);
  const last = lastPacket(p?.last_pkt_time);
  if (last) bits.push(`last ${esc(last)}`);
  // In the schema and used, or not (yet).
  const outside = ["new", "discarded", "removed"].includes(scan);
  return `<li ${deviceTarget(hass, states)} class="${states.length ? "click" : ""}">
      <span class="dtype">${esc(gw.type || "HGI")}</span>
      ${nameAndId(hass, gw)}
      ${outside ? `<span class="chip ${scan}">${scan}</span>` : ""}
      ${
        isNone(gw.transport)
          ? ""
          : `<span class="chip" title="Connected through">${esc(
              String(gw.transport).toUpperCase(),
            )}</span>`
      }
      ${gw.active ? '<span class="chip on" title="RAMSES RF sends through this gateway">active</span>' : ""}
      ${p ? linkChip(p, reloading) : ""}
      <span class="spacer"></span>
      <span class="gw-tail">
        <span class="vals">${bits.join(" · ")}</span>
        ${
          outside && !status
            ? ""
            : `<span class="badge ${statusText === "problem" ? "bad" : ""}" title="Gateway status" ${
                statusText === "OK" ? `data-packets="${esc(gw.id)}"` : ""
              }>${statusText}</span>`
        }
        ${
          edit && !outside
            ? `<button class="icon-btn" data-rename-device="${esc(gw.id)}" title="Set the name of this gateway in the schema (_name)">✎</button>`
            : ""
        }
      </span>
    </li>`;
};

/**
 * The ramses_cc actions Home Assistant has as buttons on every gateway.
 * They act on the whole system, so the panel shows them once.
 */
export const GATEWAY_ACTIONS = [
  {
    service: "discover_known_devices",
    label: "Discover known devices",
    title:
      "Ask the devices in the schema that have not been heard yet to answer. This sends radio messages.",
    done: "Asked. Devices appear as they answer.",
  },
  {
    service: "force_update",
    label: "Force update",
    title:
      "Update the entities now with what RAMSES RF knows, instead of at the next scheduled update.",
    done: "Updated.",
  },
  {
    service: "sync_topology",
    label: "Sync topology",
    title:
      "Save the zones, hot water and devices RAMSES RF has learned to the ramses_cc settings now, instead of at the next automatic sync.",
    done: "Synced.",
  },
];

/**
 * The buttons that act on the whole system, and how the last one went.
 *
 * @param {object} a {services (the ones ramses_cc has), busy (the one
 *   running, or null), note, error}
 */
export const gatewayActions = (a) => {
  const buttons = GATEWAY_ACTIONS.filter((x) => a?.services.includes(x.service))
    .map(
      (x) => `<button class="assign-btn" data-gateway-action="${x.service}"
          title="${esc(x.title)}" ${a.busy ? "disabled" : ""}>${
            a.busy === x.service ? "Working…" : x.label
          }</button>`,
    )
    .join("");
  if (!buttons) return "";
  return `<div class="arrange-row">${buttons}</div>
        ${a.note ? `<p class="ok-note" role="status">${esc(a.note)}</p>` : ""}
        ${a.error ? `<div class="error">${esc(a.error)}</div>` : ""}`;
};

/**
 * The gateways section: how each HGI is connected and its status, and
 * (when editing) the actions that act on the whole system. Shared by
 * the home view of the dashboard card and the Gateways tab of the panel.
 */
const gatewaySection = (hass, gateways, opts = {}) => `<section class="system">
    <div class="system-head"><div class="system-name">Gateways</div></div>
    ${opts.editable ? gatewayActions(opts.gatewayActions) : ""}
    <ul class="devs system-devs">${gateways
      .map((g) =>
        gatewayRow(hass, g, { edit: opts.editable, reloading: opts.reloading }),
      )
      .join("")}</ul>
  </section>`;

/**
 * The Gateways tab of the panel: every gateway, with the actions that
 * act on the whole system.
 *
 * @param {object} hass The Home Assistant object.
 * @param {object} tree The systems tree.
 * @param {string|null} error An error to show instead.
 * @param {object} [opts] {editable, gatewayActions, reloading}
 */
export const renderGateways = (hass, tree, error, opts = {}) => {
  if (error) return `<div class="error">${esc(error)}</div>`;
  if (!hass || !Array.isArray(tree?.gateways)) {
    return `<p class="empty">Loading…</p>`;
  }
  return tree.gateways.length
    ? `<div class="home">${gatewaySection(hass, tree.gateways, opts)}</div>`
    : `<p class="empty">No gateway found yet. One appears here when
        ramses_cc connects to it.</p>`;
};

/** The state of a fan's entity whose id ends in the suffix, if any. */
const fanState = (hass, fan, suffix) => {
  const id = (fan.entities ?? []).find((eid) => eid.endsWith(suffix));
  return id ? (hass.states[id] ?? null) : null;
};

/** The state of a fan's entity whose id contains the text, if any. */
const fanStateWith = (hass, fan, text) => {
  const id = (fan.entities ?? []).find((eid) => eid.includes(text));
  return id ? (hass.states[id] ?? null) : null;
};

/**
 * The state of a fan's own entity for the suffix, or — when the fan
 * itself does not report it — of the same reading on one of its sensor
 * devices. A ClimaRad/Orcon fan can have no CO2 of its own while its
 * bound CO2 sensor reports it fine.
 */
export const fanAirState = (hass, fan, suffix) => {
  const own = fanState(hass, fan, suffix);
  if (own && !isNone(own.state)) return own;
  for (const dev of [...(fan.sensors ?? []), ...(fan.remotes ?? [])]) {
    const id = (dev.entities ?? []).find((eid) => eid.endsWith(suffix));
    const s = id ? hass.states[id] : null;
    if (s && !isNone(s.state)) return s;
  }
  return own ?? null;
};

/** The entity of a fan ending in the suffix, preferring exact fan-owned ids. */
const fanEntity = (hass, fan, suffix, preferPrefix = null) => {
  const ids = (fan.entities ?? []).filter((eid) => eid.endsWith(suffix));
  if (!ids.length) return null;
  const pick = preferPrefix ? ids.find((eid) => eid.startsWith(preferPrefix)) : null;
  const id = pick ?? ids[0];
  return hass.states[id] ?? null;
};

const FAN_AIR_ROWS = [
  ["Supply", "_supply_temp", "temp"],
  ["Exhaust", "_exhaust_temp", "temp"],
  ["Indoor", "_indoor_temp", "temp"],
  ["Outdoor", "_outdoor_temp", "temp"],
  ["Indoor RH", "_indoor_humidity", "pct"],
  ["Outdoor RH", "_outdoor_humidity", "pct"],
  ["CO2", "_co2_level", "ppm"],
];

export const airValue = (state, kind) => {
  const v = state && !isNone(state.state) ? num(state.state) : null;
  if (v === null) return null;
  if (kind === "temp") return fmtTemp(v);
  if (kind === "ppm") return `${Math.round(v)} ppm`;
  return `${v.toFixed(0)}%`;
};

/**
 * The airflow and comfort readings of a fan: the temperatures, humidity,
 * CO2 and bypass state its entities report. Rows without an entity are
 * left out, and the whole block when there is nothing at all.
 */
const airflowBlock = (hass, fan) => {
  const rows = FAN_AIR_ROWS.map(([labelText, suffix, kind]) => {
    const s = fanAirState(hass, fan, suffix);
    const value = airValue(s, kind);
    if (!s || value === null) return "";
    return `<div class="air-row" data-more-info="${esc(s.entity_id)}">
        <span class="muted">${labelText}</span><span class="air-val">${value}</span>
      </div>`;
  }).join("");
  const comfort = fanEntity(hass, fan, "_param_75", "number.");
  const comfortRow =
    comfort && !isNone(comfort.state) && num(comfort.state) !== null
      ? `<div class="air-row" data-more-info="${esc(comfort.entity_id)}"
          title="Comfort temperature (2411 parameter 0x75)">
        <span class="muted">Comfort temp</span><span class="air-val">${fmtTemp(num(comfort.state))}</span>
      </div>`
      : "";
  // Prefer the fan's own days-remaining entity over the percent variant
  // ramses_cc also exposes as sensor.fan_<id>_filter_remaining.
  const slug = fan.id.replace(":", "_").toLowerCase();
  const filter = fanEntity(hass, fan, "_filter_remaining", `sensor.${slug}_`);
  const filterDirty = fanEntity(hass, fan, "_filter_dirty");
  const dirty = filterDirty && filterDirty.state === "on";
  const filterRow =
    filter && !isNone(filter.state)
      ? `<div class="air-row${dirty ? " air-warn" : ""}" data-more-info="${esc(filter.entity_id)}"
          title="${dirty ? "The filter is dirty — replace or clean it" : "Days left until filter replacement"}">
        <span class="muted">Filter</span><span class="air-val">${esc(
          label(hass, filter, null, filter.state),
        )}${dirty ? " ⚠" : ""}</span>
      </div>`
      : "";
  const override = fanEntity(hass, fan, "_remaining_mins");
  const overrideMins = override && !isNone(override.state) ? num(override.state) : null;
  const overrideRow =
    overrideMins
      ? `<div class="air-row" data-more-info="${esc(override.entity_id)}"
          title="A manual override is active — the fan returns to automatic when this ends">
        <span class="muted">Override</span><span class="air-val">${Math.round(overrideMins)} min left</span>
      </div>`
      : "";
  const bypass = fanState(hass, fan, "_bypass_position");
  const bypassRow =
    bypass && !isNone(bypass.state)
      ? `<div class="air-row" data-more-info="${esc(bypass.entity_id)}">
        <span class="muted">Bypass</span><span class="air-val">${esc(
          label(hass, bypass, null, bypass.state),
        )}</span>
      </div>`
      : "";
  const extra = `${comfortRow}${filterRow}${overrideRow}`;
  if (!rows.trim() && !bypassRow && !extra) return "";
  return `<div class="zone air-block">
      <div class="zone-head"><div>
        <div class="zone-name">Airflow &amp; comfort</div>
      </div></div>
      <div class="air-grid">${rows}${comfortRow}${filterRow}${overrideRow}${bypassRow}</div>
    </div>`;
};

/**
 * One control feature of a fan as an operational row: its toggle, an
 * active badge when it is driving the fan, and its day-to-day knob.
 * The knob opens the entity's more-info dialog, where Home Assistant
 * gives the number input or the speed dropdown — deeper tuning stays
 * in the fan card's settings.
 */
const CONTROL_ROWS = [
  {
    labelText: "Dehumidify",
    switchSuffix: "switch.dehumidify_",
    activeSuffix: "binary_sensor.dehumidifying_active_",
    knobSuffixes: ["number.relative_humidity_minimum_", "number.relative_humidity_maximum_"],
    knobKind: "pct-range",
  },
  {
    labelText: "CO2 control",
    switchSuffix: "switch.co2_control_",
    activeSuffix: "binary_sensor.co2_active_",
    knobSuffixes: ["number.co2_threshold_"],
    knobKind: "ppm",
  },
  {
    labelText: "Temp control",
    switchSuffix: "switch.temp_control_",
    activeSuffix: "binary_sensor.temp_control_active_",
    knobSuffixes: ["select.temp_control_desired_speed_"],
    knobKind: "select",
  },
];

/** The state of the fan entity whose id starts with the prefix. */
const fanPrefixed = (hass, fan, prefix) => {
  const id = (fan.entities ?? []).find((eid) => eid.startsWith(prefix));
  return id ? (hass.states[id] ?? null) : null;
};

/** The knob text of a control row, with the entities it comes from. */
const knobCell = (hass, fan, row) => {
  const states = row.knobSuffixes
    .map((prefix) => fanPrefixed(hass, fan, prefix))
    .filter(Boolean);
  if (!states.length) return "";
  if (row.knobKind === "pct-range" && states.length === 2) {
    const [lo, hi] = states;
    const loV = isNone(lo.state) ? null : num(lo.state);
    const hiV = isNone(hi.state) ? null : num(hi.state);
    if (loV === null || hiV === null) return "";
    return `<span class="ctl-knob" data-more-info="${esc(lo.entity_id)}"
        title="Humidity range — open to adjust (minimum, then maximum)">${loV.toFixed(0)}–${hiV.toFixed(0)}%</span>`;
  }
  const s = states[0];
  if (isNone(s.state)) return "";
  const text =
    row.knobKind === "ppm"
      ? `${Math.round(num(s.state) ?? 0)} ppm`
      : esc(words(s.state));
  return `<span class="ctl-knob" data-more-info="${esc(s.entity_id)}"
      title="${row.knobKind === "ppm" ? "CO2 threshold — open to adjust" : "Desired speed — open to change"}">${text}</span>`;
};

/**
 * The operational control rows of a fan: dehumidify, CO2 and temp
 * control, each with its toggle and state. Only rows whose feature is
 * enabled — its switch exists — appear.
 */
const controlRows = (hass, fan) =>
  CONTROL_ROWS.map((row) => {
    const sw = fanPrefixed(hass, fan, row.switchSuffix);
    if (!sw) return "";
    const on = sw.state === "on";
    const active = fanPrefixed(hass, fan, row.activeSuffix);
    const busy = active && active.state === "on";
    return `<div class="ctl-row">
      <button class="ctl-toggle${on ? " on" : ""}" data-fan-toggle="${esc(sw.entity_id)}"
        title="${on ? "Switch off" : "Switch on"} — the fan stays under this control while it is on">
        ${esc(row.labelText)}</button>
      ${busy ? '<span class="ctl-active" title="This control is driving the fan speed now">active</span>' : ""}
      ${knobCell(hass, fan, row)}
    </div>`;
  }).join("");

/**
 * The keys that mark an area as a trigger of what the fan does now:
 * the sources of the arbiter's active demands — an overrun slot is
 * "humidity_overrun:<area key>" — plus the trigger attributes of the
 * control features' status entities, the same attributes the fan card
 * reads. Boost demands themselves carry no area linkage
 * (source_id is just "humidity_control"), so without these attributes
 * a triggering area would never highlight.
 */
const triggerKeys = (hass, fan) => {
  const keys = new Set();
  const add = (v) => {
    if (typeof v === "string" && v) keys.add(v);
  };
  const addList = (list) => {
    if (Array.isArray(list)) list.forEach(add);
  };
  for (const d of fan.control?.active_demands ?? []) {
    add(d.source_id);
    const m = /^humidity_overrun:(.+)$/.exec(d.source_id ?? "");
    if (m) add(m[1]);
  }
  const attrsOf = (prefix) => fanPrefixed(hass, fan, prefix)?.attributes ?? {};
  const dehum = attrsOf("binary_sensor.dehumidifying_active_");
  add(dehum.active_trigger_area_id);
  add(dehum.active_trigger_source_id);
  addList(dehum.active_trigger_source_ids);
  addList(dehum.active_trigger_entity_ids);
  for (const prefix of ["sensor.co2_zone_status_", "sensor.temp_control_status_"]) {
    const attrs = attrsOf(prefix);
    add(attrs.active_trigger_source_id);
    addList(attrs.active_trigger_source_ids);
    addList(attrs.active_trigger_entity_ids);
    addList(attrs.triggered_zone_ids);
    for (const t of attrs.triggered_sources ?? []) {
      if (typeof t === "string") add(t);
      else if (t && typeof t === "object") {
        add(t.area_id);
        add(t.source_id);
        add(t.zone_id);
        add(t.entity_id);
      }
    }
  }
  keys.delete("indoor");
  return keys;
};

/** Whether an area is one of the fan's current triggers. */
const areaIsTrigger = (area, keys) => {
  const own = [
    area.area_id,
    area.source_id,
    area.zone_id,
    area.temperature_entity,
    area.humidity_entity,
    area.co2_entity,
  ].filter(Boolean);
  return own.some((id) => keys.has(id));
};

/**
 * The areas a fan's sensor_control reads, with their live values, and
 * what the fan speed arbiter is doing. An area that is driving the fan
 * speed right now is highlighted.
 */
const areasBlock = (hass, fan, opts = {}) => {
  // Disabled areas are configuration, not operation: they show greyed
  // in edit mode, where the rest of the management chrome is too.
  const areas = (fan.areas ?? []).filter(
    (a) => a?.enabled !== false || opts.editable,
  );
  const control = fan.control ?? null;
  const keys = triggerKeys(hass, fan);
  const rows = areas
    .map((a) => {
      const off = a?.enabled === false;
      const active = !off && areaIsTrigger(a, keys);
      const cells = [
        airValue(hass.states[a.temperature_entity], "temp"),
        airValue(hass.states[a.humidity_entity], "pct"),
        a.area_co2_enabled ? airValue(hass.states[a.co2_entity], "ppm") : null,
      ].filter(Boolean);
      const areaKey = a.area_id || a.source_id || "";
      const toggle = opts.editable
        ? `<button class="ctl-toggle area-toggle${off ? "" : " on"}"
            data-area-toggle data-area-device="${esc(fan.id)}" data-area-id="${esc(areaKey)}"
            data-area-on="${off ? "0" : "1"}"
            title="${off ? "Enable" : "Disable"} this area in the sensor_control settings">
            ${off ? "off" : "on"}</button>`
        : "";
      return `<div class="air-row${active ? " area-active" : ""}${off ? " area-off" : ""}"
        title="${
          active
            ? "This area is driving the fan speed now"
            : off
              ? "This area is disabled in the sensor_control settings"
              : ""
        }">
        <span class="muted">${esc(
          a.label || a.area_id || a.source_id || "Area",
        )}${off && !opts.editable ? ' <span class="area-off-mark">off</span>' : ""}</span>
        <span class="air-val">${cells.join(" · ") || NONE}</span>
        ${toggle}
      </div>`;
    })
    .join("");
  const winning = control?.winning_demand;
  const note = winning
    ? `<div class="muted area-note">${esc(
        words(winning.reason || winning.feature_id || ""),
      )}${
        control.resolved_command
          ? ` → ${esc(words(control.resolved_command))}`
          : ""
      }</div>`
    : control?.resolved_command
      ? `<div class="muted area-note">${esc(words(control.resolved_command))}</div>`
      : "";
  const ctl = controlRows(hass, fan);
  if (!rows && !note && !ctl) return "";
  return `<div class="zone air-block">
      <div class="zone-head"><div>
        <div class="zone-name">Areas &amp; control</div>
        <div class="muted">sensor_control</div>
      </div></div>
      ${ctl ? `<div class="ctl-rows">${ctl}</div>` : ""}
      ${rows ? `<div class="air-grid">${rows}</div>` : ""}
      ${note}
    </div>`;
};

/** The labels of the control features, for the fan's control chip. */
const CONTROL_FEATURE_LABELS = {
  humidity_control: "Humidity boost",
  co2_control: "CO2 boost",
  temp_control: "Temperature boost",
};

const CONTROL_MODE_LABELS = {
  manual_override: "Manual",
  auto_by_extras: "Extras auto",
  auto_by_fan: "Unit auto",
};

/**
 * What controls the fan now: a manual override, an active boost of a
 * control feature, or its automatic mode. Nothing when nothing is known.
 */
const controlChip = (hass, fan) => {
  const c = fan.control;
  if (c?.manual_override_active) {
    return '<span class="chip warn" title="Controlled manually, automatic control paused">Manual</span>';
  }
  const demand = c?.winning_demand ?? c?.active_demands?.[0];
  if (demand) {
    const text =
      CONTROL_FEATURE_LABELS[demand.feature_id] ?? words(demand.feature_id);
    return `<span class="chip on" title="${esc(
      words(demand.reason || "Driving the fan speed"),
    )}">${esc(text)}</span>`;
  }
  const mode = fanStateWith(hass, fan, "fan_control_mode");
  if (mode && !isNone(mode.state)) {
    const key = String(mode.state).trim();
    const text = CONTROL_MODE_LABELS[key] ?? words(key);
    return `<span class="chip" data-more-info="${esc(mode.entity_id)}">${esc(
      text,
    )}</span>`;
  }
  return "";
};

/** The first fan state that tells its speed or mode, if any. */
export const fanSpeedState = (hass, fan) => {
  for (const suffix of ["_fan_mode", "_fan_rate"]) {
    const s = fanState(hass, fan, suffix);
    if (s && !isNone(s.state)) return s;
  }
  return null;
};

/**
 * A ventilation system: the fan with its scheme, control state and
 * speed, the zoom button of its card, and under it the airflow and
 * areas blocks and its remotes and sensors.
 */
const fanCard = (hass, fan, opts = {}) => {
  const edit = Boolean(opts.editable);
  const haName = haNameOf(hass, fan);
  const name = fan.schema_name || haName || "Fan";
  const states = statesOf(hass, fan.entities);
  const main =
    states.find((s) => s.entity_id.includes("fan_mode")) ?? states[0];
  const speed = fanSpeedState(hass, fan);
  const zoomBtn = opts.zoomEnabled
    ? `<button class="assign-btn" data-zoom-fan="${esc(fan.id)}"
        title="Open the full fan card: speed and timer control, airflow diagram and parameters">Open fan card</button>`
    : "";
  const renameBtn = edit
    ? `<button class="assign-btn" data-rename-device="${esc(fan.id)}"
        title="Set the name of this fan in the schema (_name)">Rename</button>`
    : "";
  const devices = [...(fan.remotes ?? []), ...(fan.sensors ?? [])];
  const rows = devices
    .map((d) => deviceRow(hass, d, edit ? "rename" : null))
    .join("");
  const blocks = `${airflowBlock(hass, fan)}${areasBlock(hass, fan, { editable: edit })}`;
  return `<section class="system fan-system">
      <div class="system-head ${main ? "click" : ""}" ${moreInfo(main)}>
        <span class="dtype big-type">${esc(fan.type || "FAN")}</span>
        <div class="system-title">
          <div class="system-name">${esc(name)}${nameMark(fan.schema_name, haName)}${
            fan.scheme
              ? ` <span class="chip" title="The fan scheme in the schema">${esc(fan.scheme)}</span>`
              : ""
          }</div>
          ${
            controlChip(hass, fan) || !name.includes(fan.id)
              ? `<div class="muted mono fan-ctrl-line">${
                  name.includes(fan.id) ? "" : `${esc(fan.id)} `
                }${controlChip(hass, fan)}</div>`
              : ""
          }
        </div>
        <div class="stats">
          ${
            speed
              ? `<div class="stat" data-more-info="${esc(speed.entity_id)}"><span>${esc(
                  label(hass, speed, null, speed.state),
                )}</span><small>Fan</small></div>`
              : ""
          }
          ${zoomBtn}
        </div>
      </div>
      ${edit ? `<div class="arrange-row">${renameBtn}</div>` : ""}
      ${
        blocks
          ? `<div class="zones ${opts.phoneColumns === 1 ? "phone-one" : ""}">${blocks}</div>`
          : ""
      }
      ${rows ? `<ul class="devs system-devs">${rows}</ul>` : ""}
    </section>`;
};

/** Chips to pick one fan, or all of them. */
const fanPicker = (hass, fans, selected) => {
  const chip = (id, labelHtml) =>
    `<button class="filter ${selected === id ? "on" : ""}" data-fan="${esc(
      id,
    )}">${labelHtml}</button>`;
  return `<div class="filters system-picker">${chip("all", "All fans")}${fans
    .map((f) =>
      chip(f.id, withId(f.schema_name || haNameOf(hass, f) || "Fan", f.id)),
    )
    .join("")}</div>`;
};

/**
 * The Ventilation tab of the panel: the fans as cards with their airflow
 * and areas blocks and their remotes and sensors.
 *
 * @param {object} hass The Home Assistant object.
 * @param {object} tree The systems tree.
 * @param {string|null} error An error to show instead.
 * @param {string} selected The fan shown, or "all".
 * @param {object} [opts] {editable, zoomEnabled, phoneColumns, renameZone}
 */
export const renderVentilation = (
  hass,
  tree,
  error,
  selected = "all",
  opts = {},
) => {
  if (error) return `<div class="error">${esc(error)}</div>`;
  if (!hass || !Array.isArray(tree?.ventilation)) {
    return `<p class="empty">Loading…</p>`;
  }
  const fans = tree.ventilation;
  if (!fans.length) {
    return `<p class="empty">No ventilation system found yet. A fan appears
      here when it is in the system schema.</p>`;
  }
  const many = fans.length > 1;
  const pick =
    many && fans.some((f) => f.id === selected) ? selected : "all";
  const shown = pick === "all" ? fans : fans.filter((f) => f.id === pick);
  // The full fan cards inline instead of the summary blocks: no areas
  // block and no rename in this view; the toggle brings them back. Only
  // when the hvac_fan_card feature is on, as for the zoom.
  const cards = Boolean(opts.cardMode && opts.zoomEnabled);
  const toggle = opts.zoomEnabled
    ? `<div class="filters fan-view-toggle">${["summary", "cards"]
        .map(
          (v) =>
            `<button class="filter ${(v === "cards") === cards ? "on" : ""}"
              data-fan-view="${v}">${
                v === "cards" ? "Fan cards" : "Summary"
              }</button>`,
        )
        .join("")}</div>`
    : "";
  const parts = cards
    ? [
        `<div class="fan-cards-row">${shown
          .map(
            (f) =>
              `<div class="fan-card-slot" data-fan-slot="${esc(f.id)}"><p class="empty">Loading fan card…</p></div>`,
          )
          .join("")}</div>`,
      ]
    : shown.map((f) => fanCard(hass, f, opts));
  if (many) parts.unshift(fanPicker(hass, fans, pick));
  if (toggle) parts.unshift(toggle);
  return `<div class="home">${parts.join("")}</div>`;
};

/**
 * The zoomed view of a fan: an overlay on a wide view, inline in the tab
 * on a narrow one. The panel mounts the live hvac-fan-card element in
 * the slot after drawing, so a redraw for new data moves it instead of
 * replacing it: its open editors and subscriptions survive.
 */
export const fanZoomView = (hass, fan, { narrow = false } = {}) => {
  const name = esc(fan.schema_name || haNameOf(hass, fan) || "Fan");
  const title = `${name} <small class="mono">${esc(fan.id)}</small>`;
  const slot = `<div id="fan-zoom-slot" class="fan-zoom-slot"><p class="empty">Loading fan card…</p></div>`;
  if (narrow) {
    return `<div class="fan-zoom-inline">
        <div><button class="assign-btn" data-close-zoom>← Back to ventilation</button></div>
        <h2 class="zoom-title">${title}</h2>
        ${slot}
      </div>`;
  }
  return `<div class="overlay fan-zoom-overlay" data-zoom-backdrop>
      <div class="dialog fan-zoom-dialog" role="dialog" aria-label="Fan card">
        <div class="zoom-head"><h2>${title}</h2>
          <button class="icon-btn" data-close-zoom title="Close the fan card">✕</button></div>
        ${slot}
      </div>
    </div>`;
};

// The device type a device id prefix usually is, for the type picker.
const TYPE_BY_PREFIX = {
  "00": "TR0",
  "03": "HCW",
  "04": "TRV",
  12: "DTS",
  13: "BDR",
  22: "DT2",
  34: "RND",
};

/**
 * Find a device of the tree that can be put in a zone: an unassigned
 * one, or one in a zone (then `from` is "<controller>|<index>"). Not
 * where ramses_rf has learned it: only the schema can be edited.
 */
export const findZoneDevice = (tree, id) => {
  for (const sys of tree?.systems ?? []) {
    for (const z of sys.zones) {
      const dev = z.devices.find((d) => d.id === id && !d.learned);
      if (dev) return { dev, from: `${sys.id}|${z.index}` };
    }
  }
  const dev = (tree?.other_devices ?? []).find((d) => d.id === id);
  return dev ? { dev, from: null } : null;
};

/** The devices of a zone that can be edited, by "<controller>|<index>". */
export const zoneDeviceIds = (tree, key) => {
  const [ctl, index] = String(key ?? "").split("|");
  const sys = (tree?.systems ?? []).find((s) => s.id === ctl);
  const zone = sys?.zones.find((z) => z.index === index);
  return (zone?.devices ?? []).filter((d) => !d.learned).map((d) => d.id);
};

/** The type to offer first for a device: its own, else by its id. */
export const defaultZoneType = (tree, dev) => {
  const types = (tree?.zone_device_types ?? []).map((t) => t.type);
  if (types.includes(dev?.type)) return dev.type;
  const byPrefix = TYPE_BY_PREFIX[String(dev?.id ?? "").slice(0, 2)];
  return types.includes(byPrefix) ? byPrefix : types[0];
};

/**
 * The controllers a device can be put under: the accepted ones, and the
 * one it is under now (`from`: "<controller>|<index>").
 */
export const zoneControllers = (tree, from = null) => {
  const own = String(from ?? "").split("|")[0];
  return (tree?.systems ?? []).filter(
    (s) => s.accepted !== false || s.id === own,
  );
};

/**
 * The controller to offer first: the one of the zone the device is in or
 * was dropped on, else where the scan saw it, else the main one.
 */
export const defaultController = (tree, dev, from = null, zone = null) => {
  const systems = zoneControllers(tree, from);
  const has = (id) => systems.some((s) => s.id === id);
  const picked = String(zone ?? from ?? "").split("|")[0];
  if (has(picked)) return picked;
  if (has(dev?.suggested_zone?.controller))
    return dev.suggested_zone.controller;
  return (systems.find((s) => s.main) ?? systems[0])?.id ?? "";
};

/**
 * The zone of a controller to offer first: the one the device is in,
 * else where the scan saw it, else the first; "" when it has none.
 */
export const defaultZone = (tree, controller, dev, from = null) => {
  const zones = tree?.systems?.find((s) => s.id === controller)?.zones ?? [];
  const keys = zones.map((z) => `${controller}|${z.index}`);
  const hint = dev?.suggested_zone;
  const seen = hint ? `${hint.controller}|${hint.index}` : null;
  return [from, seen].find((key) => keys.includes(key)) ?? keys[0] ?? "";
};

/**
 * The dialog to put a device in a zone, as a device type; for a device
 * already in a zone, to move it or take it out.
 *
 * @param {object} hass The Home Assistant object.
 * @param {object} tree The systems tree.
 * @param {object} a {device, controller, zone ("<controller>|<index>"), type, from
 *   (its zone, or null), name, nameNow, busy, error}
 */
export const assignDialog = (hass, tree, a) => {
  const dev = findZoneDevice(tree, a?.device)?.dev;
  if (!dev) return "";
  const controllers = zoneControllers(tree, a.from);
  const controllerOptions = controllers
    .map((sys) => {
      const name = systemName(hass, sys);
      return `<option value="${esc(sys.id)}" ${
        sys.id === a.controller ? "selected" : ""
      }>${name === sys.id ? "" : `${esc(name)} · `}${esc(sys.id)}${
        sys.main ? " · main" : ""
      }</option>`;
    })
    .join("");
  // Only the zones of the controller picked.
  const zones = controllers.find((s) => s.id === a.controller)?.zones ?? [];
  const zoneOptions = zones.length
    ? zones
        .map((z) => {
          const value = `${a.controller}|${z.index}`;
          const name = zoneNameNow(hass, z);
          const hasSensor = z.devices.some((d) => d.role === "sensor");
          return `<option value="${esc(value)}" ${
            value === a.zone ? "selected" : ""
          }>${name ? `${esc(name)} (zone ${esc(z.index)})` : `Zone ${esc(z.index)}`}${
            value === a.from
              ? " · its zone now"
              : hasSensor
                ? " · has a sensor"
                : ""
          }</option>`;
        })
        .join("")
    : `<option value="" ${a.zone ? "" : "selected"}>No zones: use Add zone on this controller first</option>`;
  const types = tree.zone_device_types ?? [];
  const group = (role, label) =>
    `<optgroup label="${label}">${types
      .filter((t) => t.role === role)
      .map(
        (t) =>
          `<option value="${esc(t.type)}" ${t.type === a.type ? "selected" : ""}>${esc(
            t.type,
          )} · ${esc(t.name)}</option>`,
      )
      .join("")}</optgroup>`;
  const role = types.find((t) => t.type === a.type)?.role;
  // Opened from a zone's "Edit device": pick the device; every field
  // below follows the device picked.
  const pick = (a.pick ?? [])
    .map((id) => findZoneDevice(tree, id)?.dev)
    .filter(Boolean);
  const picker = pick.length
    ? `<label>Device
          <select id="assign-device" ${a.busy ? "disabled" : ""}>${pick
            .map((d) => {
              const name = d.schema_name || deviceHaName(hass, d);
              return `<option value="${esc(d.id)}" ${
                d.id === dev.id ? "selected" : ""
              }>${esc(d.type || "?")} · ${name ? `${esc(name)} · ` : ""}${esc(
                d.id,
              )}${d.role === "sensor" ? " · sensor" : ""}</option>`;
            })
            .join("")}</select>
        </label>`
    : "";
  const title = pick.length
    ? "Edit device"
    : a.from
      ? "Move or take out"
      : "Add to zone";
  return `<div class="overlay" data-assign-cancel>
      <div class="dialog" role="dialog" aria-label="${title}">
        <h2>${
          pick.length
            ? "Edit device"
            : `${a.from ? "Move" : "Add"} <span class="mono">${esc(dev.id)}</span>${
                a.from ? "" : " to a zone"
              }`
        }</h2>
        ${picker}
        <label>Name
          <span class="name-row">
            <input id="assign-name" type="text" maxlength="40" value="${esc(a.name ?? "")}"
              placeholder="${esc(a.haName ?? "")}" ${a.busy ? "disabled" : ""}>
            <button data-assign-name ${a.busy ? "disabled" : ""}>Save name</button>
          </span>
        </label>
        ${a.note ? `<p class="ok-note" role="status">${esc(a.note)}</p>` : ""}
        <p class="warn-note">This overwrites the Home Assistant entity name,
          through <span class="mono">_name</span> in the schema. It is better
          to rename it in Home Assistant, and regenerate the entity ids there.</p>
        <p class="muted">RAMSES RF uses <span class="mono">_name</span> as the
          name, and this panel shows it instead of the Home Assistant name. The
          greyed name is the Home Assistant one, used when the schema has none;
          clear the box to remove the schema name and go back to it. Saving the
          name reloads RAMSES RF.</p>
        <label>Controller
          <select id="assign-controller" ${a.busy ? "disabled" : ""}>${controllerOptions}</select>
        </label>
        <label>Zone
          <select id="assign-zone" ${a.busy ? "disabled" : ""}>${zoneOptions}</select>
        </label>
        <label>Device type
          <select id="assign-type" ${a.busy ? "disabled" : ""}>
            ${group("sensor", "Zone sensor (measures the room)")}
            ${group("actuator", "Actuator (heats the zone)")}
          </select>
        </label>
        <p class="muted">${
          role === "sensor"
            ? "It becomes the zone's sensor. "
            : "It is added to the zone's actuators. "
        }The type is saved as its <span class="mono">_class</span>.${
          a.from
            ? " <b>Take out of zone</b> moves it to the orphans (orphans_heat), out of every zone."
            : ""
        } This changes the system schema, as ${gear()} → System schema does,
          and RAMSES RF reloads to apply it.${" Only the schema changes: nothing is sent to the controller or the device."}</p>
        ${dialogError(a)}
        <div class="dialog-actions">
          ${
            a.from
              ? `<button class="danger" data-assign-remove ${a.busy ? "disabled" : ""}>Take out of zone</button>
          <span class="spacer"></span>`
              : ""
          }
          <button data-assign-cancel ${a.busy ? "disabled" : ""}>Cancel</button>
          <button class="primary" data-assign-save ${a.busy || !a.zone ? "disabled" : ""}>${
            a.busy ? "Saving…" : "Save"
          }</button>
        </div>
      </div>
    </div>`;
};

/** The heating zone numbers (00-0B) a controller has no zone for. */
export const freeZoneIndexes = (sys) => {
  const used = new Set((sys?.zones ?? []).map((z) => z.index));
  return Array.from({ length: 12 }, (_, n) =>
    n.toString(16).toUpperCase().padStart(2, "0"),
  ).filter((idx) => !used.has(idx));
};

/** The error line of a dialog, when there is one. */
const dialogError = (a) =>
  a.error ? `<div class="error">${esc(a.error)}</div>` : "";

/**
 * The Cancel and save buttons of a dialog.
 *
 * @param {string} key The `data-` prefix: "addzone" or "renamezone".
 * @param {object} a The dialog state; `busy` disables the buttons.
 * @param {string} label The text of the save button.
 */
const dialogActions = (key, a, label) => {
  const dis = a.busy ? "disabled" : "";
  return `<div class="dialog-actions">
          <span class="spacer"></span>
          <button data-${key}-cancel ${dis}>Cancel</button>
          <button class="primary" data-${key}-save ${dis}>${
            a.busy ? "Saving…" : label
          }</button>
        </div>`;
};

/** The name box of the rename dialogs, with the warning under it. */
const renameBox = (title, a) => `<label>${title}
          <input id="renamezone-name" type="text" maxlength="40" value="${esc(a.name)}"
            placeholder="${esc(a.haName ?? "")}" ${a.busy ? "disabled" : ""}>
        </label>
        <p class="warn-note">This overwrites the Home Assistant entity name,
          through <span class="mono">_name</span> in the schema. It is better
          to rename it in Home Assistant, and regenerate the entity ids there.</p>`;

/**
 * The dialog to add an empty zone to a controller, for a zone that was
 * not detected automatically.
 *
 * @param {object} hass The Home Assistant object.
 * @param {object} tree The systems tree.
 * @param {object} a {controller, index, name, class, busy, error}
 */
export const addZoneDialog = (hass, tree, a) => {
  const sys = tree.systems.find((s) => s.id === a?.controller);
  if (!sys) return "";
  const dis = a.busy ? "disabled" : "";
  const indexes = freeZoneIndexes(sys)
    .map(
      (idx) =>
        `<option value="${esc(idx)}" ${idx === a.index ? "selected" : ""}>Zone ${esc(idx)}</option>`,
    )
    .join("");
  const classes = (tree.zone_classes ?? [])
    .map(
      (c) =>
        `<option value="${esc(c.class)}" ${c.class === a.class ? "selected" : ""}>${esc(c.name)}</option>`,
    )
    .join("");
  return `<div class="overlay" data-addzone-cancel>
      <div class="dialog" role="dialog" aria-label="Add zone">
        <h2>Add a zone to <span class="mono">${esc(sys.id)}</span></h2>
        <label>Zone number
          <select id="addzone-index" ${dis}>${indexes}</select>
        </label>
        <label>Zone name (optional)
          <input id="addzone-name" type="text" maxlength="40" value="${esc(a.name ?? "")}" ${dis}>
        </label>
        <label>Zone type
          <select id="addzone-class" ${dis}>
            <option value="" ${a.class ? "" : "selected"}>Not set (RAMSES RF decides)</option>
            ${classes}
          </select>
        </label>
        <p class="muted">For a zone that was not detected automatically.
          The zone starts empty; put its sensor and valves in it
          afterwards. This changes the system schema, as ${gear()} →
          System schema does, and RAMSES RF reloads to apply it.${" Only the schema changes: nothing is sent to the controller or the device. The controller does not get this zone."}</p>
        ${dialogError(a)}
        ${dialogActions("addzone", a, "Add zone")}
      </div>
    </div>`;
};

/**
 * Where a faked sensor can go: the zones, and the hot water.
 *
 * @param {object} hass The Home Assistant object.
 * @param {object} tree The systems tree.
 * @param {object} a The dialog state: {device, kind} of a faked sensor,
 *   or {controller} to add one to
 * @returns {object[]} {id, kind, label, sensor (the real one there, if any)}
 */
export const fakedPlaces = (hass, tree, a) => {
  const systems = a.device
    ? zoneControllers(tree)
    : (tree?.systems ?? []).filter((s) => s.id === a.controller);
  const actuators = (tree?.zone_device_types ?? [])
    .filter((t) => t.role === "actuator")
    .map((t) => t.type);
  // A radiator valve that stands in as the sensor makes way for one.
  const sensorIn = (devices) =>
    (devices ?? []).find(
      (d) =>
        d.role === "sensor" &&
        !d.learned &&
        d.id !== a.device &&
        !actuators.includes(d.type),
    )?.id ?? null;
  return systems
    .flatMap((sys) => {
      const of = systems.length > 1 ? ` · ${systemName(hass, sys)}` : "";
      return [
        ...sys.zones
          .filter((z) => !z.learned)
          .map((z) => {
            const name = zoneNameNow(hass, z);
            return {
              id: z.id,
              kind: "room",
              label: `${name ? `${name} (zone ${z.index})` : `Zone ${z.index}`}${of}`,
              sensor: sensorIn(z.devices),
            };
          }),
        {
          id: `${sys.id}_HW`,
          kind: "dhw",
          label: `Hot water${of}`,
          sensor: sensorIn(sys.dhw?.devices),
        },
      ];
    })
    .filter((p) => !a.device || p.kind === a.kind);
};

/** The Home Assistant temperature sensors a faked sensor can repeat. */
const temperatureSources = (hass, tree) => {
  const own = new Set();
  const was = (tree?.faked_restorable ?? []).map((s) => s.id);
  const collect = (node) => {
    if (Array.isArray(node)) node.forEach(collect);
    else if (node && typeof node === "object") {
      if (node.feed || was.includes(node.id))
        (node.entities ?? []).forEach((e) => own.add(e));
      Object.values(node).forEach(collect);
    }
  };
  collect([tree?.systems, tree?.other_devices]);
  return Object.values(hass?.states ?? {})
    .filter(
      (s) =>
        domainOf(s) === "sensor" &&
        dclass(s) === "temperature" &&
        !own.has(s.entity_id),
    )
    .map((s) => ({ id: s.entity_id, name: sourceName(hass, s.entity_id), state: s }))
    .sort((a, b) => a.name.localeCompare(b.name));
};

const NO_SOURCE = "None: nothing is sent";

/** For a search: no capitals or accents. */
const plain = (text) =>
  text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

/**
 * The field to search the Home Assistant sensor of a faked sensor with, and
 * the list to pick it from, which `bindSourcePicker` opens.
 */
const sourcePicker = (hass, tree, a) => {
  const sources = temperatureSources(hass, tree).map(({ id, name, state }) => ({
    id,
    name,
    reading: isNone(state.state)
      ? NONE
      : `${state.state} ${state.attributes.unit_of_measurement ?? ""}`.trim(),
  }));
  if (a.source && !sources.some((s) => s.id === a.source))
    sources.unshift({ id: a.source, name: a.source, reading: "not found" });
  const label = (s) => `${s.name} · ${s.reading}`;
  const picked = sources.find((s) => s.id === a.source);
  const item = (i, id, text, find, html) =>
    `<li role="option" id="faked-source-${i}" data-source="${esc(id)}"
          data-label="${esc(text)}" data-find="${esc(plain(find))}"
          aria-selected="${id === (a.source || "")}">${html}</li>`;
  return `<div class="search-pick"><label>Temperature from
          <input id="faked-source" type="text" role="combobox" autocomplete="off"
            spellcheck="false" aria-autocomplete="list" aria-expanded="false"
            aria-controls="faked-sources" placeholder="Search a name or entity id"
            value="${esc(picked ? label(picked) : NO_SOURCE)}" ${a.busy ? "disabled" : ""}>
        </label>
        <ul id="faked-sources" class="picker" role="listbox"
          aria-label="Home Assistant temperature sensors" hidden>
          ${item(0, "", NO_SOURCE, NO_SOURCE, NO_SOURCE)}
          ${sources
            .map((s, i) =>
              item(
                i + 1,
                s.id,
                label(s),
                `${s.name} ${s.id}`,
                `<span>${esc(s.name)}${
                  s.name === s.id ? "" : `<small>${esc(s.id)}</small>`
                }</span><span>${esc(s.reading)}</span>`,
              ),
            )
            .join("")}
          <li class="no-match" hidden>No temperature sensor found</li>
        </ul></div>`;
};

/**
 * Let the user search in a `sourcePicker`, with the mouse, by touch or with
 * the keyboard. Nothing is drawn again while they do.
 * @param {ShadowRoot} root Where it is.
 * @param {Function} pick Called with the entity id picked, "" for none.
 */
export const bindSourcePicker = (root, pick) => {
  const input = root.querySelector("#faked-source");
  const list = root.querySelector("#faked-sources");
  if (!input) return;
  const items = [...list.querySelectorAll("[data-source]")];
  // What the field says while it is not searched in.
  let label = input.value;
  let active = null;

  const mark = (item) => {
    active?.classList.remove("active");
    active = item ?? null;
    active?.classList.add("active");
    active?.scrollIntoView?.({ block: "nearest" });
    input.setAttribute("aria-activedescendant", active?.id ?? "");
  };
  const matches = () => items.filter((item) => !item.hidden);
  const search = () => {
    const words = plain(input.value).split(/\s+/).filter(Boolean);
    for (const item of items)
      item.hidden = !words.every((word) => item.dataset.find.includes(word));
    const found = matches();
    list.querySelector(".no-match").hidden = found.length > 0;
    mark(words.length ? found[0] : items.find((i) => i.matches("[aria-selected=true]")));
  };
  const show = (on) => {
    const dialog = list.closest(".dialog");
    // Past the edge of the dialog where there is room for that. If not, the
    // dialog scrolls to show all of the list.
    const scrolls = dialog.scrollHeight > dialog.clientHeight;
    list.hidden = !on;
    input.setAttribute("aria-expanded", String(on));
    dialog.classList.toggle(
      "list-out",
      on && !scrolls && list.getBoundingClientRect().bottom <= window.innerHeight,
    );
  };
  const open = (typed = "") => {
    if (!list.hidden) return;
    input.value = typed;
    show(true);
    list.scrollIntoView?.({ block: "nearest" });
    search();
  };
  const close = () => {
    if (list.hidden) return;
    show(false);
    mark(null);
    input.value = label;
  };
  const choose = (item) => {
    items.forEach((i) => i.setAttribute("aria-selected", String(i === item)));
    label = item.dataset.label;
    close();
    pick(item.dataset.source);
  };

  input.addEventListener("focus", () => open());
  input.addEventListener("click", () => open());
  input.addEventListener("blur", close);
  input.addEventListener("input", (e) => {
    // Typed in the closed field: a new search, with only that.
    if (list.hidden) open(e.data ?? "");
    else search();
  });
  input.addEventListener("keydown", (e) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step) {
      e.preventDefault();
      if (list.hidden) return open();
      const found = matches();
      const at = found.indexOf(active) + step;
      if (found.length) mark(found[(at + found.length) % found.length]);
    } else if (!list.hidden && e.key === "Enter") {
      e.preventDefault();
      if (active) choose(active);
    } else if (!list.hidden && e.key === "Escape") {
      // Only the list, not the dialog.
      e.stopPropagation();
      close();
    }
  });
  // Keeps the focus in the field, so that a click arrives before it closes.
  list.addEventListener("mousedown", (e) => e.preventDefault());
  list.addEventListener("click", (e) => {
    const item = e.target.closest("[data-source]");
    if (!item) return;
    choose(item);
    // Also puts the keyboard of a phone away.
    input.blur();
  });
};

/** The list to pick the zone (or hot water) of a faked sensor from. */
const placeSelect = (places, a) =>
  `<select id="faked-zone" ${a.busy ? "disabled" : ""}>${
    a.zone ? "" : '<option value="" selected disabled>Pick one…</option>'
  }${places
    .map(
      (p) =>
        `<option value="${esc(p.id)}" ${p.id === a.zone ? "selected" : ""} ${
          p.sensor ? "disabled" : ""
        }>${esc(p.label)}${p.sensor ? ` · has a sensor, ${esc(p.sensor)}` : ""}</option>`,
    )
    .join("")}</select>`;

/** The device types a faked sensor can be, for the zone or hot water picked. */
export const fakedTypes = (hass, tree, a) => {
  const kind = fakedPlaces(hass, tree, a).find((p) => p.id === a.zone)?.kind;
  return (tree?.faked_types ?? []).filter((t) => t.kind === kind);
};

/** The list to pick the device type of a new faked sensor from. */
const fakedTypeSelect = (types, a) =>
  `<select id="faked-type" ${a.busy || !types.length ? "disabled" : ""}>${
    types.length
      ? ""
      : '<option value="">Pick a zone or the hot water first</option>'
  }${types
    .map(
      (t) =>
        `<option value="${esc(t.type)}" ${t.type === a.type ? "selected" : ""}>${esc(
          `${t.name} · ${t.type}, ${t.prefix}:`,
        )}</option>`,
    )
    .join("")}</select>`;

/** What the faked sensor of the open dialog sends now. */
export const fakedStatus = (hass, tree, a) => {
  const feed = findDeviceNode(tree, a?.device)?.feed;
  return feed ? feedLines(hass, feed).join(". ") : "";
};

/** The dialog to put a faked sensor back; see `fakedDialog`. */
const restoreDialog = (hass, tree, a, places, notes) => {
  const dis = a.busy ? "disabled" : "";
  const type = (tree?.faked_types ?? []).find((t) => t.type === a.type);
  return `<div class="overlay" data-faked-cancel>
      <div class="dialog" role="dialog" aria-label="Restore faked sensor">
        <h2>Restore faked sensor <span class="mono">${esc(a.device)}</span></h2>
        <p class="muted">You added this faked sensor before, but it is no longer
          in the system schema as one, for example because that was cleared.</p>
        <p class="muted">${a.name ? `Name: ${esc(a.name)} · ` : ""}Device type: ${esc(
          type ? `${type.name}, ${type.type}` : a.type,
        )}</p>
        <label>For
          ${placeSelect(places, a)}
        </label>
        ${
          a.zone
            ? ""
            : `<p class="warn-note">It was in ${esc(a.was)}. That is not in the
                system schema now, or has another sensor.</p>`
        }
        ${sourcePicker(hass, tree, a)}
        <p class="muted">Restore puts it back in the system schema with the same
          id, and RAMSES RF reloads. A controller that still has it knows it: no
          need to bind it again.</p>
        ${notes}
        <div class="dialog-actions">
          <button class="danger" data-faked-forget title="Do not offer to restore it any more" ${dis}>Forget</button>
          <span class="spacer"></span>
          <button data-faked-cancel ${dis}>Cancel</button>
          <button class="primary" data-faked-restore ${a.busy || !a.zone ? "disabled" : ""}>${
            a.busy ? "Restoring…" : "Restore"
          }</button>
        </div>
      </div>
    </div>`;
};

/**
 * The dialog to add a faked sensor and, once it is there, to bind it and
 * to pick the Home Assistant sensor it takes its temperature from.
 *
 * @param {object} hass The Home Assistant object.
 * @param {object} tree The systems tree.
 * @param {object} a {controller, zone, type, name, source, busy, note, error} to
 *   add one; with {device, kind, bound, canRemove} for one that is there;
 *   with {restore, was} for one to put back, that `was` in a zone
 */
export const fakedDialog = (hass, tree, a) => {
  const places = fakedPlaces(hass, tree, a);
  const dis = a.busy ? "disabled" : "";
  const free = places.some((p) => p.id === a.zone && !p.sensor);
  const full = places.some((p) => !p.sensor)
    ? ""
    : `<p class="warn-note">There is a sensor everywhere. Take the old one
          out of its zone first (Edit device).</p>`;
  const notes = `${a.note ? `<p class="ok-note" role="status">${esc(a.note)}</p>` : ""}${dialogError(a)}`;
  if (a.restore) return restoreDialog(hass, tree, a, places, notes);
  if (!a.device)
    return `<div class="overlay" data-faked-cancel>
      <div class="dialog" role="dialog" aria-label="Add faked sensor">
        <h2>Add a faked sensor to <span class="mono">${esc(a.controller)}</span></h2>
        <p class="muted">A faked sensor is virtual: RAMSES RF sends the
          temperature of a Home Assistant sensor to the controller, as a real
          room sensor or hot water sensor does.</p>
        <label>For
          ${placeSelect(places, a)}
        </label>
        ${full}
        <label>Device type
          ${fakedTypeSelect(fakedTypes(hass, tree, a), a)}
        </label>
        ${sourcePicker(hass, tree, a)}
        <label>Name (optional)
          <input id="faked-name" type="text" maxlength="40" value="${esc(a.name ?? "")}" ${dis}>
        </label>
        <p class="muted">This adds a virtual device to the system schema, and
          RAMSES RF reloads. The controller does not know it yet: you bind it
          in the next step.</p>
        ${notes}
        <div class="dialog-actions">
          <span class="spacer"></span>
          <button data-faked-cancel ${dis}>Cancel</button>
          <button class="primary" data-faked-add ${a.busy || !free ? "disabled" : ""}>${
            a.busy ? "Adding…" : "Add sensor"
          }</button>
        </div>
      </div>
    </div>`;
  const node = findDeviceNode(tree, a.device);
  const name = node?.schema_name || (node && deviceHaName(hass, node));
  const bound = Boolean(a.bound ?? node?.feed?.zone);
  return `<div class="overlay" data-faked-cancel>
      <div class="dialog" role="dialog" aria-label="Faked sensor">
        <h2>Faked sensor ${name && name !== a.device ? `${esc(name)} ` : ""}<span class="mono">${esc(a.device)}</span></h2>
        <p class="muted" id="faked-status">${esc(fakedStatus(hass, tree, a))}</p>
        ${sourcePicker(hass, tree, a)}
        <label>${a.kind === "dhw" ? "Bind to the hot water of" : "Bind to zone"}
          ${placeSelect(places, a)}
        </label>
        ${full}
        <p class="muted">${
          bound ? "A controller answered for it before: bind it again only when the controller does not show it. " : ""
        }First start binding on the controller: in its installer menu, let it
          look for ${
            a.kind === "dhw" ? "the hot water sensor" : "the sensor of this zone"
          }. Then press <b>Bind</b>. Every controller in range hears this, the
          one that is binding answers. The sensor is put ${
            a.kind === "dhw" ? "under its hot water" : "in the zone it answers for"
          }, and RAMSES RF reloads.</p>
        ${notes}
        <div class="dialog-actions">
          ${
            a.canRemove
              ? `<button class="danger" data-faked-remove ${dis}>Remove</button>`
              : ""
          }
          <span class="spacer"></span>
          <button data-faked-cancel ${dis}>Close</button>
          <button class="primary" data-faked-bind ${a.busy || !free ? "disabled" : ""}>${
            a.busy === "bind" ? "Binding…" : bound ? "Bind again" : "Bind"
          }</button>
        </div>
      </div>
    </div>`;
};

/**
 * The dialog to set the name of a controller or gateway.
 *
 * @param {object} a {device, name, busy, error}
 */
const renameDeviceDialog = (a) => {
  return `<div class="overlay" data-renamezone-cancel>
      <div class="dialog" role="dialog" aria-label="Rename device">
        <h2>Name of <span class="mono">${esc(a.device)}</span></h2>
        ${renameBox("Name", a)}
        <p class="muted">RAMSES RF uses <span class="mono">_name</span> as the
          name, and this panel shows it instead of the Home Assistant name. The
          greyed name is the Home Assistant one, used when the schema has none;
          clear the box to remove the schema name and go back to it. RAMSES RF
          reloads to apply it.</p>
        ${dialogError(a)}
        ${dialogActions("renamezone", a, "Save name")}
      </div>
    </div>`;
};

/**
 * The dialog to set the name of a zone, with or without devices.
 *
 * @param {object} tree The systems tree.
 * @param {object} a {controller, index, name, busy, error}
 */
export const renameZoneDialog = (tree, a) => {
  if (a?.device) return renameDeviceDialog(a);
  const sys = tree.systems.find((s) => s.id === a?.controller);
  if (!sys) return "";
  return `<div class="overlay" data-renamezone-cancel>
      <div class="dialog" role="dialog" aria-label="Rename zone">
        <h2>Zone ${esc(a.index)} of <span class="mono">${esc(sys.id)}</span></h2>
        ${renameBox("Zone name", a)}
        <p class="muted">The greyed name is the Home Assistant one, used when
          the schema has none. Clear the box to remove the schema name and go
          back to it. Also for a zone without devices. RAMSES RF reloads to
          apply it. Only the schema changes: nothing is sent to the
          controller.</p>
        ${dialogError(a)}
        ${dialogActions("renamezone", a, "Save name")}
      </div>
    </div>`;
};

/**
 * @param {object} hass The Home Assistant object.
 * @param {object} tree The systems tree.
 * @param {string|null} error An error to show instead.
 * @param {string} selected The controller shown, or "all".
 * @param {object} [opts] {editable: let devices be put in zones,
 *   move them and order the zones; assign: the open add-to-zone
 *   dialog; addZone: the open add-zone dialog; arrange: the
 *   controller whose zones are being ordered; reloading: ramses_cc
 *   reloads, the tree is the one from before; controllerButtons: false
 *   leaves the buttons to pick a controller out}
 */
/**
 * The 1 or 2 zones per row switch. Shown only on a phone-width view
 * (CSS), where it applies; wider views keep their own number.
 */
const phoneColumnsToggle = (opts) => {
  const cols = opts.phoneColumns === 1 ? 1 : 2;
  const btn = (n) =>
    `<button class="filter ${cols === n ? "on" : ""}" data-phone-cols="${n}"
      aria-pressed="${cols === n}">${n}</button>`;
  return `<div class="phone-cols" role="group"
      aria-label="Zones per row on a phone">Zones per row ${btn(1)}${btn(2)}</div>`;
};

/**
 * A compact ventilation line for the dashboard card: the fan with its
 * speed and scheme, and under it its remotes and sensors as plain
 * device rows.  Deliberately passive — the card has no zoom, toggle
 * or edit bindings, so it must not render the panel's fanCard.
 */
const fanLine = (hass, fan) => {
  const states = statesOf(hass, fan.entities);
  const speed = fanSpeedState(hass, fan);
  const bits = [];
  if (speed) bits.push(esc(speed.state));
  if (fan.scheme)
    bits.push(`<span class="chip" title="Ventilation scheme">${esc(fan.scheme)}</span>`);
  return `<li ${deviceTarget(hass, states)} class="${states.length ? "click" : ""}">
      <span class="dtype ${fan.weak_signal ? "weak" : ""}" ${
        fan.weak_signal ? `title="Weak signal: ${esc(fan.weak_signal)}"` : ""
      }>${esc(fan.type || "FAN")}</span>
      ${nameAndId(hass, fan)}
      <span class="spacer"></span>
      <span class="dev-tail"><span class="vals">${bits.join(" · ") || NONE}</span></span>
    </li>${
      (fan.remotes ?? []).map((r) => deviceRow(hass, r)).join("") +
      (fan.sensors ?? []).map((s) => deviceRow(hass, s)).join("")
    }`;
};

const ventilationSection = (hass, fans) => `<section class="system">
    <div class="system-head"><div class="system-name">Ventilation</div></div>
    <ul class="devs system-devs">${fans.map((f) => fanLine(hass, f)).join("")}</ul>
  </section>`;

export const renderHome = (hass, tree, error, selected = "all", opts = {}) => {
  if (error) return `<div class="error">${esc(error)}</div>`;
  if (!hass || !Array.isArray(tree?.systems)) {
    return `<p class="empty">Loading…</p>`;
  }
  zoneNames = zoneNamesOf(hass, tree);
  const others = tree.other_devices ?? [];
  const many = tree.systems.length > 1;
  const pick =
    many && tree.systems.some((s) => s.id === selected) ? selected : "all";
  const shown =
    pick === "all" ? tree.systems : tree.systems.filter((s) => s.id === pick);
  const parts = shown.map((s) => systemCard(hass, s, { ...opts, many }));
  if (many && opts.controllerButtons !== false)
    parts.unshift(systemPicker(hass, tree.systems, pick, opts.missingIn));
  // Only where the caller offers them (the panel, not the dashboard card).
  const tools = [];
  if (typeof opts.learned === "boolean")
    tools.push(`<label class="learned-toggle"
      title="Also show the zones and devices ramses_rf has learned, that are not in the schema">
      <input type="checkbox" data-learned ${opts.learned ? "checked" : ""}>
      Show learned (not in schema)</label>`);
  if (opts.phoneColumnsToggle) tools.push(phoneColumnsToggle(opts));
  if (tools.length)
    parts.unshift(`<div class="home-tools">${tools.join("")}</div>`);
  const canAssign =
    Boolean(opts.editable) && tree.systems.some((s) => s.zones.length);
  const canGoInZone = (d) => canAssign && !d.ventilation;
  const editModeOf = (d) =>
    canGoInZone(d) ? "unassigned" : opts.editable ? "rename" : null;
  // Also empty when editable: a zone device dropped here is taken out.
  if ((others.length || canAssign) && pick === "all") {
    parts.push(`<section class="system" ${canAssign ? "data-drop-other" : ""}>
        <div class="system-head"><div class="system-name">Other devices</div></div>
        ${
          canAssign
            ? `<p class="muted hint">${
                others.length && !others.some(canGoInZone)
                  ? ""
                  : "Drag a device onto its zone, or use Add to zone. "
              }Drop a zone's device here to take it out of its zone.</p>`
            : ""
        }
        <ul class="devs system-devs">${
          others.length
            ? others
                .map((d) => deviceRow(hass, d, editModeOf(d)))
                .join("")
            : '<li class="muted">None</li>'
        }</ul>
      </section>`);
  }
  const fans = tree.ventilation ?? [];
  if (fans.length && pick === "all" && opts.ventilation !== false) {
    parts.push(ventilationSection(hass, fans));
  }
  const gateways = tree.gateways ?? [];
  if (gateways.length && pick === "all" && opts.gateways !== false) {
    parts.push(gatewaySection(hass, gateways, opts));
  }
  // Outside .home: its container query would hold a fixed overlay.
  const dialog = opts.assign
    ? assignDialog(hass, tree, opts.assign)
    : opts.addZone
      ? addZoneDialog(hass, tree, opts.addZone)
      : opts.faked
        ? fakedDialog(hass, tree, opts.faked)
        : "";
  return parts.length
    ? `<div class="home">${parts.join("")}</div>${dialog}`
    : `<p class="empty">No heating system found yet. Configure one in
        ${opts.editable ? "" : "RAMSES RF UI → "}${gear()} → System schema, or wait for the controller to be seen.</p>`;
};

/** Styles of the home view, also for use outside the panel. */
export const HOME_STYLE = `
  .spacer { flex: 1; }
  .mono { font-family: var(--ha-font-family-code, monospace); }
  .muted { color: var(--secondary-text-color); font-size: 12px; }
  .gear {
    width: 1.25em; height: 1.25em; vertical-align: -.27em; fill: currentColor;
  }
  .name-mismatch { color: var(--warning-color, #ffa600); font-size: 12px; margin-top: 4px; }
  .name-mark {
    display: inline-flex; vertical-align: middle; margin-left: 5px; flex: none;
    color: var(--purple-color, #8e24aa);
  }
  .name-mark svg { width: 14px; height: 14px; fill: currentColor; }
  .empty { color: var(--secondary-text-color); padding: 24px 0; }
  .reload-note {
    margin-bottom: 12px; padding: 8px 12px; font-size: 13px;
    border-left: 4px solid var(--info-color, #039be5); border-radius: 4px;
    background: var(--secondary-background-color);
  }
  .error {
    margin-bottom: 12px; padding: 10px 12px; border-radius: 6px;
    background: var(--error-color, #db4437); color: #fff;
  }
  .chip {
    display: inline-block; font-size: 12px; padding: 1px 8px;
    margin: 1px 2px 1px 0; border-radius: 10px;
    background: var(--secondary-background-color);
  }
  .learned {
    display: inline-block;
    margin-left: 6px;
    padding: 0 5px;
    border-radius: 4px;
    font-size: 11px;
    border: 1px dashed var(--info-color, #039be5);
    color: var(--info-color, #039be5);
    flex: none;
  }
  .learned-zone { border-style: dashed; opacity: 0.85; }
  .learned-toggle {
    display: flex; align-items: center; gap: 6px;
    font-size: 13px; color: var(--secondary-text-color);
  }
  .home-tools {
    display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px;
    justify-content: space-between; margin-bottom: 8px;
  }
  .phone-cols {
    display: none; align-items: center; gap: 6px;
    font-size: 13px; color: var(--secondary-text-color);
  }
  .phone-cols .filter { padding: 2px 10px; }
  .manual {
    display: inline-block;
    margin-left: 6px;
    padding: 0 5px;
    border-radius: 4px;
    font-size: 11px;
    font-weight: 700;
    background: #ff9800;
    color: #000;
    flex: none;
  }
  .chip.warn { background: var(--warning-color, #ffa600); color: #000; }
  .filters { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 12px; }
  .filter {
    font: inherit; cursor: pointer; border-radius: 6px; padding: 4px 10px;
    border: 1px solid var(--divider-color);
    background: var(--card-background-color); color: var(--primary-text-color);
  }
  .filter.on { border-color: var(--primary-color); color: var(--primary-color); }
  .filter span {
    font-size: 12px; padding: 0 6px; border-radius: 10px;
    background: var(--secondary-background-color);
  }
  .click { cursor: pointer; }
  /* The view sizes itself from its own width (container queries), so it
     fits the panel, a dashboard column, a phone, a tablet or a big
     monitor alike. */
  .home { container: home / inline-size; }
  .system-picker { max-width: 2200px; margin: 0 auto 14px; }
  .system-picker .filter { text-transform: none; }
  .system-picker small { color: var(--secondary-text-color); }
  .system {
    margin: 0 auto 20px; max-width: 2200px; padding: 16px;
    background: var(--card-background-color);
    border-radius: var(--ha-card-border-radius, 12px);
    border: 1px solid var(--divider-color);
  }
  .system-head {
    display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
  }
  .system-title { flex: 1 1 160px; min-width: 0; }
  /* Mode, preset and count: beside the name, or on their own row when
     the card is narrow (phones). */
  .stats {
    display: flex; align-items: center; gap: 12px; flex-wrap: nowrap;
    margin-left: auto;
  }
  .stats .assign-btn { flex: none; }
  .system-name { font-size: 20px; }
  .stat {
    display: flex; flex-direction: column; align-items: flex-end;
    padding-left: 16px; border-left: 1px solid var(--divider-color);
  }
  .stat span { font-size: 18px; text-transform: capitalize; }
  .stat small { color: var(--secondary-text-color); font-size: 11px; }
  .mode-select {
    font: inherit; font-size: 15px; cursor: pointer; max-width: 160px;
    padding: 2px 4px; border-radius: 6px;
    border: 1px solid var(--divider-color);
    background: var(--card-background-color); color: var(--primary-text-color);
  }
  .mode-select:disabled { cursor: progress; }
  .dtype {
    font: 600 11px var(--ha-font-family-code, monospace);
    padding: 2px 6px; border-radius: 4px;
    background: var(--secondary-background-color);
    color: var(--secondary-text-color);
  }
  .big-type { font-size: 14px; padding: 8px 10px; }
  .zones {
    display: grid; gap: 12px; margin-top: 14px;
    grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  }

  .zone {
    display: flex; flex-direction: column; gap: 8px; padding: 12px;
    min-width: 0; container: zone / inline-size;
    border-radius: 10px; border: 1px solid var(--divider-color);
    background: var(--primary-background-color);
    border-top: 4px solid var(--disabled-text-color, #bdbdbd);
  }
  .zone.heating { border-top-color: var(--state-climate-heat-color, #ff8100); }
  .zone.dhw { border-top-color: var(--info-color, #039be5); }
  .zone.missing-sensor { border-color: var(--error-color, #db4437); }
  .tab, .filter { position: relative; }
  .tab .missing-count, .filter .missing-count {
    position: absolute; top: -4px; right: 0; box-sizing: border-box;
    min-width: 16px; height: 16px; padding: 0 4px; border-radius: 8px;
    font-size: 11px; font-weight: 600; line-height: 16px; text-align: center;
    background: var(--error-color, #db4437); color: #fff;
  }
  .filter .missing-count { top: -7px; right: -6px; }
  .zone-tools {
    display: flex; justify-content: flex-end; flex-wrap: wrap; gap: 6px;
  }
  .tool-btn {
    display: inline-flex; align-items: center; gap: 4px; cursor: pointer;
    font: inherit; font-size: 12px; line-height: 1; padding: 4px 10px;
    border-radius: 14px; border: 1px solid currentColor; background: none;
  }
  .tool-btn svg { width: 14px; height: 14px; fill: currentColor; }
  .tool-btn.edit { color: var(--primary-color); }
  .tool-btn.delete { color: var(--error-color, #db4437); }
  .tool-btn:hover { background: color-mix(in srgb, currentColor 14%, transparent); }
  .zone-head {
    display: flex; justify-content: space-between; align-items: flex-start;
    gap: 8px;
  }
  .zone-name { font-size: 16px; font-weight: 500; }
  .badge {
    font-size: 12px; padding: 2px 8px; border-radius: 10px;
    white-space: nowrap; text-transform: capitalize;
    background: var(--secondary-background-color);
  }
  .badge.on {
    background: var(--state-climate-heat-color, #ff8100); color: #fff;
  }
  .zone-temps { display: flex; align-items: baseline; gap: 10px; }
  .zone-temps .big { font-size: 30px; font-weight: 300; }
  .zone-temps .target { color: var(--secondary-text-color); }
  .demand {
    position: relative; height: 16px; border-radius: 8px; overflow: hidden;
    background: var(--secondary-background-color);
  }
  .demand-fill {
    height: 100%; background: var(--state-climate-heat-color, #ff8100);
  }
  .demand span {
    position: absolute; inset: 0; font-size: 11px; line-height: 16px;
    text-align: center;
  }
  .devs {
    list-style: none; margin: 4px 0 0; padding: 0;
    border-top: 1px solid var(--divider-color);
  }
  .devs li {
    display: flex; align-items: center; flex-wrap: wrap; gap: 2px 6px;
    padding: 5px 0;
    font-size: 13px; border-bottom: 1px dashed var(--divider-color);
  }
  /* A device row stays on one line: the name is cut short with "…" so
     the id, reading and battery always fit in the box. */
  .devs li:has(> .dev-tail) { flex-wrap: nowrap; }
  .devs li:last-child { border-bottom: none; }
  .devs li.click:hover { background: var(--secondary-background-color); }
  /* The swap arrows sit on the thin line between two rows; the area to
     click or tap is larger than the arrows. */
  .devs li:has(> .swap) {
    position: relative; padding-bottom: 7px; border-bottom-color: transparent;
  }
  /* The line itself, with a gap for the arrows. */
  .devs li:has(> .swap)::after {
    content: ""; position: absolute; left: 0; right: 0; bottom: -1px;
    border-bottom: 1px dashed var(--divider-color); pointer-events: none;
    mask: linear-gradient(90deg, #000 calc(50% - 11px), transparent 0 calc(50% + 11px), #000 0);
  }
  /* Not in the picture of the row under the mouse while it is dragged. */
  .devs li.dragged > .swap { display: none; }
  .devs li:has(> .swap) + li { padding-top: 7px; }
  .swap {
    position: absolute; left: 50%; bottom: -7px; transform: translateX(-50%);
    z-index: 1; padding: 0 5px; border: none; font: inherit; font-size: 12px;
    line-height: 13px; cursor: pointer; color: var(--secondary-text-color);
    background: none;
  }
  .swap::after { content: ""; position: absolute; inset: -5px -16px; }
  .swap:hover { color: var(--primary-color); }
  .devs .role { font-size: 11px; color: var(--secondary-text-color); }
  .devs .vals {
    color: var(--primary-text-color); white-space: nowrap; flex: none;
    margin-left: auto;
  }
  .devs .dev-tail {
    display: flex; align-items: center; gap: 6px; flex: none;
    margin-left: auto;
  }
  /* The end of a gateway row stays at the right, also on its own lines. */
  .devs .gw-tail {
    display: flex; align-items: center; justify-content: flex-end;
    flex-wrap: wrap; gap: 2px 6px; margin-left: auto;
  }
  .devs li > .mono, .devs .dev-names > .mono {
    min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .devs .dtype, .devs .role { flex: none; }
  .devs .dname {
    min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .devs li > .mono.dev-id, .devs .dev-names > .mono.dev-id {
    flex: none; color: var(--secondary-text-color); font-size: 12px;
  }
  /* Name and id of a device: both shown, the name cut short first. */
  .devs .dev-names {
    display: flex; align-items: center; gap: 6px; min-width: 0;
    flex: 0 1 auto;
  }
  .devs .dev-name-line {
    display: flex; align-items: center; gap: 4px; min-width: 0;
  }
  .battery {
    flex: none; display: inline-flex; align-items: center; gap: 1px;
    font-size: 12px;
  }
  .battery svg { width: 15px; height: 15px; fill: currentColor; }
  .battery.ok { color: var(--success-color, #43a047); }
  .battery.low { color: var(--error-color, #db4437); }
  .battery.unknown { color: var(--disabled-text-color, #9e9e9e); }
  .system-devs { margin-top: 12px; }
  .no-zones { margin: 12px 0 0; }
  .hint { margin: 8px 0 0; }
  .chip.on { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .badge.bad, .chip.bad { background: var(--error-color, #db4437); color: #fff; }
  .chip.good { background: var(--success-color, #43a047); color: #fff; }
  .devs li .chip { flex: none; }
  /* A faked (virtual) device; orange while a faked sensor sends nothing. */
  .chip.faked {
    font: inherit; font-size: 11px; padding: 0 6px; background: none;
    border: 1px dashed currentColor; color: var(--info-color, #039be5);
  }
  button.chip.faked { cursor: pointer; }
  button.chip.faked:hover { background: color-mix(in srgb, currentColor 14%, transparent); }
  .chip.faked.idle { color: var(--warning-color, #ffa600); }
  .chip.faked .letter { display: none; }
  [draggable="true"] { cursor: grab; }
  /* What is being dragged stays in its place, faded, until it is dropped. */
  .lifted { opacity: 0.35; }
  .assign-btn {
    flex: none; font: inherit; font-size: 12px; cursor: pointer;
    padding: 2px 8px; border-radius: 12px; border: 1px solid var(--primary-color);
    color: var(--primary-color); background: none;
  }
  .icon-btn {
    flex: none; font: inherit; font-size: 13px; line-height: 1; cursor: pointer;
    padding: 3px 6px; border-radius: 6px; border: 1px solid var(--divider-color);
    background: none; color: var(--secondary-text-color);
  }
  .icon-btn:hover { color: var(--primary-color); border-color: var(--primary-color); }
  .icon-btn:disabled { opacity: 0.35; cursor: default; }
  /* The colour of the mark of what it restores. */
  .restore-btn {
    flex: none; display: inline-flex; padding: 3px; cursor: pointer;
    border: 1px solid currentColor; border-radius: 50%; background: none;
    color: var(--warning-color, #ffa600);
  }
  .restore-btn svg { width: 16px; height: 16px; fill: currentColor; }
  .restore-btn:hover { background: color-mix(in srgb, currentColor 14%, transparent); }
  .chip.main { background: var(--primary-color); color: #fff; }
  .use-name { margin-left: 8px; font-size: 12px; padding: 2px 8px; }
  .arrange-row {
    display: flex; justify-content: flex-end; flex-wrap: wrap; gap: 8px;
    margin-top: 8px;
  }
  .zone.arranging { cursor: grab; }
  .arrange-bar {
    display: flex; align-items: center; justify-content: space-between; gap: 6px;
  }
  .system.drop-target, .zone.drop-target {
    outline: 2px dashed var(--primary-color); outline-offset: 2px;
  }
  .overlay {
    position: fixed; inset: 0; z-index: 10; display: flex;
    align-items: center; justify-content: center; padding: 16px;
    background: rgba(0, 0, 0, 0.5);
  }
  .fan-zoom-dialog { width: min(620px, 100%); }
  .fan-zoom-overlay { align-items: flex-start; overflow: auto; }
  .zoom-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; }
  .zoom-head h2, .zoom-title { margin: 0; font-size: 18px; font-weight: 500; }
  .zoom-title small, .zoom-head small { font-size: 12px; color: var(--secondary-text-color); }
  .fan-zoom-inline { display: flex; flex-direction: column; gap: 12px; }
  .fan-zoom-slot { min-height: 100px; }
  .fan-cards-row { display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-start; }
  .fan-card-slot { flex: 0 1 620px; min-width: min(620px, 100%); }
  .fan-view-toggle { margin-bottom: 4px; }
  .air-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 2px 12px; padding: 4px 0; }
  .air-row {
    display: flex; justify-content: space-between; align-items: baseline;
    gap: 8px; font-size: 13px; padding: 2px 0;
  }
  .air-row[data-more-info] { cursor: pointer; }
  .ctl-rows { padding: 6px 10px; display: flex; flex-direction: column; gap: 6px;
    border-bottom: 1px solid var(--divider-color, #333); }
  .ctl-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .ctl-toggle { border: 1px solid var(--divider-color, #555); background: none;
    color: var(--primary-text-color); border-radius: 12px; padding: 2px 10px;
    font-size: 0.85em; cursor: pointer; opacity: 0.75; }
  .ctl-toggle.on { border-color: var(--primary-color); color: var(--primary-color);
    opacity: 1; font-weight: 500; }
  .ctl-toggle:active { transform: scale(0.96); }
  .ctl-active { font-size: 0.72em; color: var(--primary-color); text-transform: uppercase;
    letter-spacing: 0.04em; }
  .ctl-knob { font-size: 0.85em; color: var(--secondary-text-color); cursor: pointer;
    border-bottom: 1px dashed var(--divider-color, #555); }
  .air-warn .air-val { color: var(--error-color, #db4437); }
  .air-row.area-off { opacity: 0.45; }
  .area-off-mark { font-size: 0.75em; text-transform: uppercase; letter-spacing: 0.04em;
    color: var(--secondary-text-color); }
  .area-toggle { margin-left: auto; font-size: 0.75em; padding: 1px 8px; }
  .air-val { font-weight: 500; }
  .air-row.area-active .air-val, .air-row.area-active .muted { color: var(--primary-color); }
  .area-note { padding-top: 4px; }
  @container zone (max-width: 380px) {
    .air-grid { grid-template-columns: 1fr; }
  }
  .dialog {
    width: min(460px, 100%); max-height: 100%; overflow: auto;
    background: var(--card-background-color, #fff); color: var(--primary-text-color);
    border-radius: var(--ha-card-border-radius, 12px); padding: 20px;
    display: flex; flex-direction: column; gap: 12px;
  }
  .dialog h2 { margin: 0; font-size: 18px; font-weight: 500; }
  .dialog label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
  .dialog select, .dialog input {
    font: inherit; padding: 8px; border-radius: 6px;
    border: 1px solid var(--divider-color);
    background: var(--secondary-background-color); color: var(--primary-text-color);
  }
  /* The sensors to pick from, under the field to search them with. Over the
     rest of the dialog: when that moves as the list closes, a click ends
     somewhere else than it began. */
  .search-pick { position: relative; }
  .dialog.list-out { overflow: visible; min-width: 0; }
  .picker {
    position: absolute; z-index: 1; top: 100%; left: 0; right: 0;
    list-style: none; margin: 4px 0 0; padding: 4px;
    max-height: 220px; overflow: auto; overscroll-behavior: contain;
    background: var(--card-background-color, #fff); box-shadow: 0 4px 12px rgba(0, 0, 0, 0.4);
    border: 1px solid var(--divider-color); border-radius: 6px; font-size: 13px;
  }
  .picker li {
    display: flex; justify-content: space-between; align-items: center; gap: 8px;
    padding: 6px 8px; border-radius: 4px; cursor: pointer;
  }
  .picker[hidden], .picker li[hidden] { display: none; }
  .picker li.active, .picker [data-source]:hover { background: var(--secondary-background-color); }
  .picker [aria-selected="true"] { color: var(--primary-color); }
  .picker .no-match { color: var(--secondary-text-color); cursor: default; }
  .picker span:first-child { min-width: 0; overflow-wrap: anywhere; }
  .picker span + span { flex: none; }
  .picker small { display: block; font-size: 11px; color: var(--secondary-text-color); }
  .warn-note { margin: 0; font-size: 12px; color: var(--warning-color, #ffa600); }
  .ok-note { margin: 0; font-size: 12px; color: var(--success-color, #43a047); }
  .name-row { display: flex; gap: 8px; }
  .name-row input { flex: 1; min-width: 0; }
  .dialog-actions { display: flex; justify-content: flex-end; gap: 8px; }
  .dialog-actions button {
    font: inherit; padding: 6px 16px; border-radius: 18px; cursor: pointer;
    border: 1px solid var(--divider-color); background: none;
    color: var(--primary-text-color);
  }
  .dialog-actions .danger { border-color: var(--error-color, #db4437); color: var(--error-color, #db4437); }
  .dialog-actions .primary {
    background: var(--primary-color); border-color: var(--primary-color);
    color: var(--text-primary-color, #fff);
  }
  .dialog-actions button:disabled { opacity: 0.6; cursor: progress; }
  /* Weak signal: the device's type badge turns orange. */
  .dtype.weak { background: var(--warning-color, #ffa600); color: #000; }

  /* ---- Sizes: last, so they override the rules above. ---- */
  /* Phone (portrait) or a narrow dashboard column: two compact zones
     per row (or one, when set so), and mode/preset/count on their own
     row under the controller name. */
  @container home (max-width: 560px) {
    .system { padding: 10px; margin-bottom: 12px; }
    .system-name { font-size: 18px; }
    .stats { width: 100%; justify-content: space-between; margin-left: 0; }
    .stats .stat:first-child { padding-left: 0; border-left: none; }
    .zones { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
    /* Set to one zone per row (panel switch, card phone_columns: 1). */
    .zones.phone-one { grid-template-columns: minmax(0, 1fr); }
    .phone-cols { display: flex; }
    .zone { padding: 8px; gap: 6px; }
    .zone-head > div { min-width: 0; }
    .zone-name { font-size: 14px; overflow-wrap: anywhere; }
    .zone-head .muted { font-size: 11px; }
    .zone-temps { flex-wrap: wrap; gap: 2px 8px; }
    .zone-temps .big { font-size: 24px; }
    .devs li { font-size: 12px; }
    /* A device in no zone also has the "seen in zone" chip and Add to
       zone: these go on a second line with the reading, so the name
       and id keep the first one. */
    .devs li:has(.assign-btn) { flex-wrap: wrap; row-gap: 6px; }
    .devs li:has(.assign-btn) > .dev-names { flex: 1 1 0; }
    .devs li:has(.assign-btn) > .spacer { display: none; }
    .devs li:has(.assign-btn) > .dev-tail {
      flex: 1 1 100%; flex-wrap: wrap; justify-content: flex-end;
    }
  }
  /* Edit device, Rename and Delete as icons only when the box is too
     narrow for their names (title and aria-label keep them). */
  @container zone (max-width: 340px) {
    .tool-btn { padding: 5px 8px; }
    .tool-btn .tool-label { display: none; }
  }
  /* A narrow zone box (phone, either way up): the name goes above the
     id, so both show in full width, and no "sensor" label. The type
     badge always shows, smaller. */
  @container zone (max-width: 300px) {
    .devs li { gap: 4px; }
    .devs .dev-names { flex-direction: column; align-items: stretch; gap: 0; }
    .devs .dev-names .dev-id { font-size: 11px; }
    .devs .role { display: none; }
    .devs .chip.faked { padding: 0 4px; margin: 0; font-size: 10px; }
    .devs .dtype { padding: 1px 3px; font-size: 10px; }
    .devs .dev-tail { gap: 4px; }
    .devs .icon-btn { padding: 2px 4px; }
  }
  @container zone (max-width: 200px) {
    .devs .vals { font-size: 11px; }
    /* No room for the word: the mark is an F. */
    .chip.faked .word { display: none; }
    .chip.faked .letter { display: inline; }
  }
  /* Small tablet, or a half-width dashboard column: two zones per row. */
  @container home (min-width: 561px) and (max-width: 900px) {
    .zones { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  /* Big monitors: larger text and wider zone boxes. */
  @container home (min-width: 1800px) {
    .zones { grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); }
    .zone-temps .big { font-size: 36px; }
    .zone-name { font-size: 18px; }
    .devs li { font-size: 14px; }
  }
  /* Phone in landscape (wide but short): compact boxes, more per row,
     so more zones fit on the screen without scrolling. */
  @media (orientation: landscape) and (max-height: 500px) {
    .system { padding: 8px 10px; margin-bottom: 10px; }
    .system-name { font-size: 16px; }
    .big-type { padding: 4px 6px; }
    .zones {
      grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
      gap: 8px; margin-top: 8px;
    }
    .zone { padding: 8px; gap: 4px; border-top-width: 3px; }
    .zone-name { font-size: 14px; }
    .zone-temps .big { font-size: 22px; }
    .demand { height: 10px; }
    .demand span { font-size: 9px; line-height: 10px; }
    .devs li { padding: 3px 0; font-size: 12px; }
  }
`;
