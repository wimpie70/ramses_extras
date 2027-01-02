/* global URL, ResizeObserver, localStorage, confirm, Event, history, location */
/**
 * RAMSES RF UI panel for Home Assistant (Ramses Extras feature ramses_rf_ui):
 * what is in its components, the heating, the ventilation, the devices and the
 * settings.
 *
 * No page by itself: ramses-extras-panel.js makes one of it, with the overview,
 * the tabs of the components, the gateways and feature contributions. No build
 * step.
 *
 * Data:    the Ramses Extras commands `ramses_extras/ramses_rf_ui/...`
 *          (systems/tree, discovery/devices, health/weak_signal,
 *          health/keep, zones/assign, zones/remove, zones/delete,
 *          zones/device_order, zones/order, faked/add, faked/bind,
 *          faked/source)
 * Actions: the existing ramses_cc services (accept_discovered_device, ...)
 * Settings: the ramses_cc options flow.
 */

// The home view, shared with the dashboard card. Same ?v= as this file,
// so the browser never mixes versions.
const {
  renderHome,
  renameZoneDialog,
  renderVentilation,
  fanZoomView,
  HOME_STYLE,
  adoptEarlyProps,
  esc,
  openItem,
  homeBusy,
  noteOpening,
  defaultController,
  defaultZone,
  defaultZoneType,
  deviceHaName,
  findDeviceNode,
  findZoneDevice,
  zoneDeviceIds,
  sortableDevices,
  freeZoneIndexes,
  zoneHaName,
  fakedDialog,
  fakedMark,
  fakedPlaces,
  restoreButton,
  fakedStatus,
  fakedTypes,
  bindSourcePicker,
  GATEWAY_ACTIONS,
  Drawer,
  PacketLights,
  RefreshTurn,
  ReloadWait,
  RELOAD_NOTE,
  RELOAD_MS,
  RELOAD_RETRY_MS,
  errorText,
  COG_PATH,
  gear,
} = await import(
  new URL(
    `./ramses-rf-ui-home.js${new URL(import.meta.url).search}`,
    import.meta.url,
  ).href
);

const { ensureCustomElement } = await import(
  new URL(
    `./feature-contributions.js${new URL(import.meta.url).search}`,
    import.meta.url,
  ).href
);

// The ramses_cc integration this talks to: set by Ramses Extras in this
// file's URL (default ramses_cc).
const DOMAIN = new URL(import.meta.url).searchParams.get("cc") || "ramses_cc";
// How often the page refreshes by itself, in seconds.
const REFRESH_KEY = `${DOMAIN}.refresh`;
const REFRESH_EVERY = [
  [5, "5 s"],
  [10, "10 s"],
  [15, "15 s"],
  [20, "20 s"],
  [25, "25 s"],
  [30, "30 s"],
  [60, "1 min"],
  [600, "10 min"],
];
const REFRESH_DEFAULT = 30;
// How long a save waits for RAMSES RF to finish reloading.
const WRITE_WAIT_MS = 30000;
const WRITE_RETRY_MS = 1500;

const ACCEPT_NOTE = `<div class="note"><strong>Before you accept a device:</strong>
  check that it is detected as bound to the right controller (the Bound
  to column). If it is not, you will have to change it by hand in
  ${gear()} → System schema. It is better to wait until the schema is
  detected automatically.</div>`;
// Material "notifications": the bell of the badge on Devices.
const BELL_PATH =
  "M12 22c1.1 0 2-.9 2-2h-4c0 1.1.89 2 2 2zm6-6v-5c0-3.07-1.64-5.64-4.5-6.32" +
  "V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.63 5.36 6 7.92 6 11v5l-2 " +
  "2v1h16v-1l-2-2z";

// Material "refresh".
const REFRESH_PATH =
  "M17.65 6.35A7.96 7.96 0 0 0 12 4a8 8 0 1 0 7.73 10h-2.08A6 6 0 1 1 12 6c1.66 " +
  "0 3.14.69 4.22 1.78L13 11h7V4l-2.35 2.35z";

// The sections of the ramses_cc options, each with its outline icon. One that
// is not here goes to the last group.
const SETTINGS_GROUPS = [
  [
    "Connection",
    {
      choose_serial_port: "M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4",
      manage_pool:
        "M4 14h16v6H4zM8 17h.01M12 17h.01M12 14v-4M8.5 7a5 5 0 0 1 7 0M6 4.5a8.5 " +
        "8.5 0 0 1 12 0",
      config: "M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4",
    },
  ],
  [
    "System",
    {
      schema: "M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4M6 16v-4h12v4",
      review_discovered:
        "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l5 5M11 8v6M8 11h6",
      review_device_health: "M3 12h4l3-7 4 14 3-7h4",
    },
  ],
  [
    "Tools",
    {
      advanced_features:
        "M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3M7.5 15h9",
      packet_log: "M6 3h8l5 5v13H6zM14 3v5h5M9 13h7M9 17h7",
      clear_cache:
        "M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14M10 11v6M14 11v6",
    },
  ],
];
const OTHER_SECTION_PATH = "M12 5v.01M12 12v.01M12 19v.01";
const BACK_PATH = "M20 12H4M11 5l-7 7 7 7";
const NEXT_PATH = "M9 5l7 7-7 7";
const INFO_PATH = "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 11v5M12 8v.01";
const outline = (path) =>
  `<svg class="outline" viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`;

// Saving these as they are does nothing. The other steps can be sent without
// a change: to go on to the next one, or to put off a decision.
const NEEDS_A_CHANGE = new Set([
  "config",
  "schema",
  "advanced_features",
  "packet_log",
  "clear_cache",
]);

/**
 * The options of ramses_cc, as SettingsView shows them. `endsInMenu` is for
 * an integration that goes back to its menu after a save, `drop` for what
 * its menu says before the name of each section, `page` for what makes the
 * sections that are not a form, and `actions` for the buttons below those:
 * what they send to the step of that section, and their text.
 */
const CC_SETTINGS = {
  domain: DOMAIN,
  name: "RAMSES RF",
  groups: SETTINGS_GROUPS,
  icon: OTHER_SECTION_PATH,
  needsAChange: NEEDS_A_CHANGE,
};

// On a screen this narrow the list and the section are one at a time.
const ONE_AT_A_TIME = "(max-width: 760px)";

// The devices to look at: by their status, or those with a health problem.
const FILTERS = [
  "all",
  "new",
  "problems",
  "accepted",
  "lost",
  "discarded",
  "removed",
];

const ACTIONS = {
  accept: {
    label: "Accept",
    service: "accept_discovered_device",
    confirm: null,
  },
  discard: {
    label: "Discard",
    service: "discard_discovered_device",
    confirm: "Discard %s? It is removed from the schema.",
  },
  enable: {
    label: "Enable",
    service: "enable_discovered_device",
    confirm: null,
  },
  disable: {
    label: "Disable",
    service: "disable_discovered_device",
    confirm: null,
  },
  remove: {
    label: "Remove",
    service: "remove_discovered_device",
    confirm:
      "Remove %s from the schema? RAMSES RF stops using it. Its device and " +
      "entities stay in Home Assistant: delete the device there if you do " +
      "not need it any more.",
  },
  // Of a lost or missing faked sensor: not a device of ramses_cc.
  forget: {
    label: "Forget",
    confirm:
      "Forget the faked sensor %s? It is then not shown any more, and you " +
      "cannot restore it.\n\nIt is kept for one month: if the controller " +
      "reports it again in that time, you can restore it with its zone and " +
      "Home Assistant sensor. After that it is gone for good, and shows as " +
      "a new, real device.\n\nIf the controller still has it, unbind it there.",
  },
};

/** A faked sensor that is gone, and its zone, as `<li>` text. */
const goneFaked = (s, words) => {
  const index = s.zone.split("_")[1];
  const place = index === "HW" ? "the hot water" : `zone ${index}`;
  return `${s.name ? `${esc(s.name)} ` : ""}<span class="mono">${esc(
    s.id,
  )}</span>, ${words} ${esc(place)}`;
};

const ago = (iso) => {
  if (!iso) return "–";
  const secs = Math.max(0, (Date.now() - Date.parse(iso)) / 1000);
  if (Number.isNaN(secs)) return esc(iso);
  if (secs < 90) return `${Math.round(secs)} s ago`;
  if (secs < 5400) return `${Math.round(secs / 60)} min ago`;
  if (secs < 129600) return `${Math.round(secs / 3600)} h ago`;
  return `${Math.round(secs / 86400)} d ago`;
};

// The signal limits of ramses_rf (in dBm, models/state_signal.py), so the
// colours agree with its weak-signal warning.
const RSSI_LEVELS = [
  [-60, "good", "Strong signal"],
  [-75, "good", "Normal signal"],
  [-95, "weak", "Weak signal"],
  [-Infinity, "bad", "Very weak signal: packets may be missed"],
];

/** The RSSI cell: green for a good signal, orange for weak, red below. */
const rssiCell = (d) => {
  if (typeof d.rssi !== "number") return '<td class="num">–</td>';
  // The number as it is shown, so equal numbers have the same colour.
  const dbm = Math.round(d.rssi);
  const [, level, text] = RSSI_LEVELS.find(([from]) => dbm >= from);
  return `<td class="num"><span class="rssi ${level}" title="${text} (${dbm} dBm)">${dbm}</span></td>`;
};

// "TRV 2" before "TRV 10", capitals make no difference.
const byText = new Intl.Collator(undefined, {
  numeric: true,
  sensitivity: "base",
}).compare;

/** The health problems of a device, as short labels. */
export const problems = (d) => {
  const out = [];
  if (d.status === "lost") out.push(["Lost", "not seen for a long time"]);
  if (d.orphaned) out.push(["Orphaned", d.orphaned]);
  if (d.weak_signal && !d.weak_signal_dismissed)
    out.push(["Weak signal", d.weak_signal]);
  if (d.class_mismatch && !d.class_mismatch_dismissed)
    out.push(["Class mismatch", d.class_mismatch]);
  if (d.missing_class && !d.missing_class_dismissed)
    out.push(["Missing class", d.missing_class]);
  if (d.bound_mismatch) out.push(["Bound mismatch", d.bound_mismatch]);
  if (d.name_mismatch) out.push(["Name mismatch", d.name_mismatch]);
  return out;
};

const LINKS = { mqtt: "MQTT", usb: "USB", zigbee: "Zigbee", network: "Network" };

const plural = (n, one) => `${n} ${one}${n === 1 ? "" : "s"}`;

/**
 * What the settings list says of each section, `{text, badge, warn}`: only
 * what is known.
 * @param {object|null} tree The systems tree.
 * @param {object|null} data The scan result, with `settings`.
 */
const settingsFacts = (tree, data) => {
  const facts = { clear_cache: { text: "Reloads RAMSES RF" } };
  const pool = (tree?.gateways ?? []).filter((g) => g.pool);
  const main = pool.find((g) => g.active) ?? pool[0];
  if (main) {
    const link = main.pool.connected ? "connected" : "not connected";
    const by = LINKS[main.transport];
    facts.choose_serial_port = { text: `${by ?? "Gateway"}, ${link}` };
    facts.manage_pool = { text: plural(pool.length, "gateway") };
  }
  if (tree?.systems) {
    const zones = tree.systems.flatMap((s) => s.zones).filter((z) => !z.learned);
    facts.schema = {
      text: `${plural(tree.systems.length, "controller")}, ${plural(zones.length, "zone")}`,
    };
  }
  if (!data) return facts;
  facts.advanced_features = {
    text: `Device scan ${data.scan_enabled ? "on" : "off"}`,
  };
  const { scan_interval: every, packet_log: log, packet_log_days: days } =
    data.settings ?? {};
  if (every) facts.config = { text: `Scan every ${every} s` };
  if (log !== undefined)
    facts.packet_log = {
      text: log ? `On${days ? `, kept for ${plural(days, "day")}` : ""}` : "Off",
    };
  if (!data.scan_enabled) return facts;
  // As in ramses_cc: these are in its health review, the others in the first.
  const count = (labels) =>
    data.devices.filter((d) => problems(d).some(([l]) => labels.includes(l)))
      .length;
  const fresh = data.devices.filter((d) => d.status === "new").length;
  const differ = count(["Class mismatch", "Missing class", "Name mismatch"]);
  const ill = count(["Lost", "Orphaned", "Weak signal"]);
  facts.review_discovered = {
    text: differ
      ? `${differ} with another type or name`
      : fresh
        ? "Accept or decline"
        : "Nothing to review",
    badge: fresh ? `${fresh} new` : null,
  };
  facts.review_device_health = {
    text: ill ? "Lost, orphaned or weak signal" : "No problems",
    badge: ill ? String(ill) : null,
    warn: true,
  };
  return facts;
};

/** A weak-signal warning that is showing (not dismissed). */
const weakSignal = (d) => Boolean(d.weak_signal && !d.weak_signal_dismissed);

/** Choices for a weak-signal warning, as in Settings -> Device health. */
const WEAK_ACTIONS = {
  suppress: {
    label: "Suppress",
    title: "No future weak-signal warnings for this device",
    confirm: "Suppress all future weak-signal warnings for %s?",
  },
  dismiss: {
    label: "Dismiss",
    title: "Hide this warning; warn again if the signal degrades again",
    confirm: null,
  },
};

/** A device of ours that was not heard for too long. */
const isSilent = (d) =>
  d.status === "lost" || (d.status === "accepted" && Boolean(d.orphaned));

/**
 * A silent device that can be kept: not a lost faked sensor, and
 * ramses_cc has a record and a schema entry of it.
 */
const canBeKept = (d) =>
  isSilent(d) && d.in_schema && d.recorded !== false && !d.was_faked;

/**
 * A discarded device that never sent anything, such as what is left of a
 * faked sensor: Accept would add it as a real one. It can have a last seen
 * time: of the controller that answered it. Not a gateway: ramses_cc does
 * not count what its own gateway sends.
 */
const neverSent = (d) =>
  d.status === "discarded" &&
  d.source_count === 0 &&
  !String(d.device_id).startsWith("18:");

/** Can be accepted: not in use, a discarded one if you change your mind. */
const canAccept = (d) =>
  d.status === "new" || (d.status === "discarded" && !neverSent(d));

/** Which actions make sense for a device in its current state. */
const actionsFor = (d) => {
  // A zone id (<controller>_<index>) is not a device: no actions.
  if (String(d.device_id).includes("_")) return [];
  if (d.was_faked && d.status === "lost") return ["forget"];
  switch (d.status) {
    case "new":
      return ["accept", "discard"];
    case "discarded":
      return canAccept(d) ? ["accept"] : [];
    case "accepted":
    case "lost":
      // ramses_cc can only disable a device it keeps a record of.
      if (d.recorded === false) return ["remove"];
      return [d.enabled ? "disable" : "enable", "remove"];
    default:
      return [];
  }
};

// Heat devices go under a controller; ventilation devices (fans, remotes)
// do not: the scan entry says which those are.
const HEAT_TYPES = new Set([
  "TRV", "TR0", "THM", "DTS", "DT2", "RND", "HCW", "BDR", "OTB", "DHW",
  "UFC", "RFG", "JIM", "JST",
]);
const HEAT_PREFIXES = [
  "00:", "02:", "03:", "04:", "07:", "08:", "10:", "12:", "13:", "17:",
  "22:", "30:", "34:",
];

const isControllerId = (id) => /^(01|23):/.test(id);

const isController = (d) =>
  isControllerId(d.device_id) || d.likely_type === "CTL";

/** The parent of its remotes and sensors, as a controller is of its own. */
const isFan = (d) => d.likely_type === "FAN";

/** Accepted, and in the schema since: also when it is lost by now. */
const isAccepted = (d) => d.in_schema && d.status !== "new";

/**
 * The controller and zone of a device, or its fan: of an accepted one
 * where the schema has it, else where the scan saw it (`seen`). Nothing
 * for a controller or fan: it is not bound to anything, the scan can have
 * one of its own devices there.
 */
const boundTo = (d) => {
  if (isController(d)) return {};
  // Before the type: the scan can take a remote for a fan, by its id.
  if (isAccepted(d) && d.schema_bound_to)
    return { id: d.schema_bound_to, zone: d.schema_zone_index };
  if (isFan(d)) return {};
  return { id: d.bound_to, zone: d.zone_index, seen: true };
};

/**
 * The new devices the scan heard with a controller. Not those that can be
 * ours: one that is in the schema, or a faked sensor of before.
 */
const newDevicesOf = (devices, ctlId) =>
  devices.filter(
    (d) =>
      d.status === "new" &&
      !d.in_schema &&
      !d.faked &&
      !d.was_faked &&
      !d.device_id.startsWith("18:") &&
      boundTo(d).id === ctlId,
  );

const placeText = (id, zone) =>
  [id, zone && `zone ${zone}`].filter(Boolean).join(" · ");

/**
 * The Bound to cell. A new device shows where the scan saw it; one in
 * the schema where the schema has it, or what was "seen" when it has no
 * controller or fan there yet.
 */
const boundCell = (d) => {
  const { id, zone, seen } = boundTo(d);
  const place = placeText(id, zone);
  // Where a faked sensor was, until the controller says where it is.
  if (d.was_faked && !zone) {
    const [ctl, index] = d.was_faked.split("_");
    return `<td class="mono muted" title="The place it had as a faked sensor">last seen in: ${esc(
      index === "HW" ? `${ctl} · hot water` : placeText(ctl, index),
    )}</td>`;
  }
  if (!place) return '<td class="mono">–</td>';
  if (seen && isAccepted(d))
    return `<td class="mono muted" title="Seen in its packets. The schema has no controller or fan for it.">seen: ${esc(place)}</td>`;
  const packets = placeText(d.bound_to, d.zone_index);
  const hint = seen
    ? "Seen in its packets"
    : `From the schema${packets ? `. Seen in its packets: ${packets}` : ""}`;
  return `<td class="mono" title="${esc(hint)}">${esc(id || "–")}${
    zone ? ` <span class="muted">· zone ${esc(zone)}</span>` : ""
  }</td>`;
};

/**
 * Why a device cannot be accepted yet, or null. ramses_cc does not
 * check the order, so the panel does: the gateway (HGI), then a
 * controller, then the heating devices of that controller.
 * @param {object} d A scan entry.
 * @param {object|null} data The scan result: `accepted` has `{hgi,
 *   controller}`, `controllers` the ids of those in the schema, and
 *   `main_controller` the one ramses_cc takes when in doubt.
 * @param {string} gatewayFirst What to say when it waits for the gateway.
 */
const acceptBlock = (d, data, gatewayFirst) => {
  const accepted = data?.accepted;
  if (!accepted || !canAccept(d)) return null;
  const id = String(d.device_id);
  if (id.startsWith("18:")) return null;
  if (isController(d))
    return accepted.hgi ? null : gatewayFirst;
  // By its type first: a fan can have an id that starts as a heat device's.
  if (d.ventilation) return null;
  const heat =
    HEAT_TYPES.has(d.likely_type) ||
    HEAT_PREFIXES.some((p) => id.startsWith(p));
  if (!heat) return null;
  // The controller it was heard with, not just any: when that one is not
  // in the schema, ramses_cc puts the device under the main controller.
  const own = [d.bound_to, d.scan_bound_to].find(isControllerId);
  if (own && !(data.controllers ?? []).includes(own))
    return `Accept controller ${own} first.`;
  // ramses_cc only goes by the controller it hears the device with now, not
  // by the one it had before a restart. It cannot be told which one either:
  // its service refuses the documented ctl_id.
  if (own && own !== d.bound_to && own !== data.main_controller)
    return `Wait until RAMSES RF hears it with controller ${own} again.`;
  return accepted.controller ? null : "Accept a controller first.";
};

/** Make sure Home Assistant's <ha-form> and <ha-markdown> are defined. */
const ensureHaElements = async () => {
  if (customElements.get("ha-form")) return true;
  try {
    // Loading a card editor pulls ha-form into the page.
    const helpers = await window.loadCardHelpers?.();
    const card = await helpers?.createCardElement({
      type: "entities",
      entities: [],
    });
    await card?.constructor?.getConfigElement?.();
  } catch {
    // fall through to the check below
  }
  return Boolean(customElements.get("ha-form"));
};

const reasonOf = (err) => err?.body?.message || err?.message || String(err);

/** Initial form data: suggested values first, then defaults. */
const initialData = (schema) => {
  const data = {};
  for (const field of schema ?? []) {
    const suggested = field.description?.suggested_value;
    if (suggested !== undefined && suggested !== null) {
      data[field.name] = suggested;
    } else if (field.default !== undefined) {
      data[field.name] = field.default;
    } else if (field.type === "expandable") {
      data[field.name] = initialData(field.schema);
    }
  }
  return data;
};

/** Whether what is filled in fits next to its name; else it goes below. */
const fitsBeside = ({ selector, type }) => {
  if (!selector) return ["boolean", "string", "integer", "float"].includes(type);
  const { select, text } = selector;
  // Home Assistant shows fewer than 6 options as a list.
  if (select)
    return (
      !select.multiple &&
      (select.mode ?? (select.options?.length > 5 ? "dropdown" : "list")) ===
        "dropdown"
    );
  if (text) return !text.multiline && !text.multiple;
  return "boolean" in selector || "number" in selector;
};

/**
 * Several to pick from are checkboxes: Home Assistant shows 6 or more as chips
 * with an Add button, without those that are off. Only in the chips can you
 * type one that is not in the list.
 */
const asCheckboxes = (field) => {
  const select = field.selector?.select;
  if (!select?.multiple || select.custom_value) return field;
  return { ...field, selector: { select: { ...select, mode: "list" } } };
};

/**
 * The options flow of one or more integrations, run inside the panel.
 *
 * Layout: the sections of the options menu on the left, in groups; the
 * chosen section in the main area; above it a bar with the section's own
 * sub-options (when it is a menu) or the sub-steps taken so far. On a
 * phone the list and the section are shown one at a time.
 *
 * Uses the same REST endpoints as the Options dialog of Home Assistant
 * (config/config_entries/options/flow) and renders forms with HA's own
 * <ha-form>, so every option of an integration is available here.
 * An options flow runs one step after another, so opening another
 * section starts a fresh flow and goes straight to that section.
 */
export class SettingsView {
  /**
   * @param {object} on What the panel does: `opened` a section from the list,
   *   `back` to the list, `saved` a section or cleared the cache.
   * @param {object[]} sources The integrations, as CC_SETTINGS.
   * @param {string|null} only The one section to show, without the list.
   *
   * A source can have sections with a page of their own: `page` makes what
   * loads, draws and saves those. The others are forms of its options flow.
   * The fields look the same in both.
   */
  constructor(on, sources, only = null) {
    this._on = on;
    this._sources = sources;
    this._only = only;
    this.el = document.createElement("div");
    this.el.className = "settings";
    // Shown on a phone: the list, else the section.
    this._inSection = false;
    // What the list says of the sections, see settingsFacts.
    this._facts = {};
    this._hass = null;
    this._entryIds = new Map(); // by source
    this._flowId = null;
    // The integration of the open flow, and the first step of that flow.
    this._source = sources[0];
    this._menuId = null;
    // The integration to start with, and whether the sections of another
    // one could not be loaded.
    this._wanted = null;
    this._incomplete = false;
    // When the options were changed last, for one that ends in its menu.
    this._modified = null;
    this._sections = []; // [{ id, label, source }]
    this._section = null; // the open one
    this._step = null;
    this._trail = []; // [{ step_id, title }] within the section
    this._data = {};
    // The data of the step as it was loaded.
    this._loaded = {};
    // One <ha-form> for each field, and the bar to save them.
    this._forms = [];
    this._bar = null;
    this._busy = false;
    this._message = null;
    this._saved = false;
    this._started = false;
    this._waiting = false;
    // Whether the open flow was closed because the panel went away.
    this._closed = false;
    // The sections with a page of their own, and those with unsaved changes.
    this._pageSource = sources.find((s) => s.page);
    this._page = this._pageSource?.page({
      changed: () => this._markUnsaved(),
      saved: () => this._pageSaved(),
      field: (...args) => this._renderRow(...args),
      name: (id) => this._sections.find((s) => s.id === id)?.label ?? "",
      editors: on.editors,
    });
    this._marked = "";
    // How high the open section is, to keep it next to the list: see the styles.
    this._size =
      window.ResizeObserver &&
      new ResizeObserver(([{ target }]) => {
        this.el.style.setProperty("--section", `${target.offsetHeight}px`);
        // The fields of a form come a bit after it.
        if (Date.now() - this._pickedAt < 1000) this._toStart(target);
      });
    // When a section was picked in the list, and is there. Not when something is
    // done in it since: then it is the user who scrolls.
    this._pickedAt = 0;
    for (const type of ["pointerdown", "keydown", "wheel"])
      this.el.addEventListener(type, () => (this._pickedAt = 0), { passive: true });
  }

  set hass(hass) {
    // HA can set an empty hass before the real one: keep the last one.
    if (!hass) return;
    this._hass = hass;
    if (this._page) this._page.hass = hass;
    // Not while another tab is open: show() makes the forms anew.
    for (const form of this._forms) if (form.isConnected) form.hass = hass;
    if (this._waiting) {
      this._waiting = false;
      this.show();
    }
  }

  /** What the list says of the sections; the form is left alone. */
  set facts(facts) {
    if (JSON.stringify(facts) === JSON.stringify(this._facts)) return;
    this._facts = facts;
    this._drawNav();
  }

  _drawNav() {
    this._nav?.replaceWith((this._nav = this._renderNav()));
  }

  /** In the list: the sections with something that is not saved yet. */
  _markUnsaved() {
    const marked = [...this._page.unsaved].join();
    if (marked === this._marked) return;
    this._marked = marked;
    this._drawNav();
  }

  /** What is on can be other sections now. */
  _pageSaved() {
    this._on.saved();
    this._listSections(this._pageMenu, this._pageSource);
    this._marked = "";
    const { id } = this._section;
    if (this._sections.some((s) => s.id === id)) this._drawNav();
    else
      this._selectSection(
        this._sections.find((s) => s.source === this._pageSource),
      );
  }

  get _pageMenu() {
    const groups = this._page.visibleGroups?.() ?? this._page.groups;
    const menu_options = groups.flatMap(({ steps }) => steps);
    return {
      step_id: "main_menu",
      menu_options,
      menu_option_labels: this._page.menuOptionLabels?.() ?? {},
    };
  }

  /** Whether a section, or a step, has a page of its own. */
  _hasPage({ source, id }) {
    return source === this._pageSource && Boolean(this._page?.has(id));
  }

  /** Whether something is changed and not saved. */
  get dirty() {
    return Boolean(
      this._page?.dirty ||
        (this._step?.type === "form" &&
          this._step.data_schema?.some((field) => this._isChanged(field))),
    );
  }

  _isChanged({ name, selector }) {
    // Checkboxes: one turned off and on again is not a change.
    const value = (data) =>
      JSON.stringify(
        selector?.select?.multiple ? [...(data[name] ?? [])].sort() : data[name],
      );
    return value(this._data) !== value(this._loaded);
  }

  /** Whether leaving would lose something: not while it is being saved. */
  get unsaved() {
    return this.dirty && !this._busy && !this._page?.busy;
  }

  /** Whether what is changed is still there when only the list is shown. */
  get keeps() {
    return Boolean(this._page?.dirty);
  }

  /** On a phone: whether the section is shown, not the list. */
  get inSection() {
    return this._inSection;
  }

  /**
   * Do `go`, which leaves what is open. First ask what to do with what is
   * not saved yet: save it, drop it, or stay.
   */
  leave(go) {
    if (!this.unsaved) {
      this._page?.rest();
      go();
      return;
    }
    this.el.querySelector("dialog")?.remove();
    // A page of its own can have changes of more than one section.
    const page = this._page?.dirty ? this._page : null;
    const save = page
      ? { textContent: "Save", className: "act accept" }
      : this._bar.save;
    const answer = (textContent, className, then) => {
      const button = this._el("button", { className, textContent });
      button.addEventListener("click", () => {
        ask.remove();
        then();
      });
      return button;
    };
    const ask = this._el(
      "dialog",
      { className: "ask" },
      this._el("h2", { textContent: "Save the changes?" }),
      this._el("p", {
        textContent: page
          ? "Changed, but not saved yet:"
          : `Changed in ${this._heading}, but not saved yet:`,
      }),
      this._el(
        "ul",
        {},
        ...(page ? page.changes() : this._changes()).map((textContent) =>
          this._el("li", { textContent }),
        ),
      ),
      this._el(
        "div",
        { className: "ask-actions" },
        answer("Keep editing", "act", () => {}),
        answer("Discard", "act discard", () => {
          this._data = this._loaded;
          page?.discard();
          go();
        }),
        answer(save.textContent, save.className, () => this._saveAnd(go)),
      ),
    );
    ask.setAttribute("aria-label", "Save the changes?");
    ask.addEventListener("close", () => ask.remove());
    this.el.append(ask);
    ask.showModal();
  }

  /** The names of what is changed. */
  _changes() {
    const { data_schema, step_id } = this._step;
    return data_schema
      .filter((field) => this._isChanged(field))
      .map((field) => this._nameOf(step_id, field));
  }

  /** Save, then `go`: not when it is refused, or has another step to fill in. */
  async _saveAnd(go) {
    if (this._page?.dirty) {
      if (await this._page.save()) this.leave(go);
      return;
    }
    await this._submit(this._data);
    const done = this._saved || (!this._step && !this._message?.error);
    if (done && !this.dirty) go();
  }

  /** On a phone: show the section, or the list. */
  showSection(show) {
    const other = show !== this._inSection;
    this._inSection = show;
    this._showPart();
    // From its start, also when the other one was scrolled down.
    if (other && this.el.getBoundingClientRect().top < 0)
      this.el.scrollIntoView();
  }

  /**
   * Opened from a page of this integration: start with its settings, and
   * with this section of them when there is one.
   */
  startWith(domain, id = null, deviceId = null) {
    this._wanted = domain ? { domain, id, deviceId } : null;
  }

  /** A section absorbed by a feature editor opens in that editor instead. */
  _resolveWanted(wanted) {
    if (!wanted?.id || wanted.absorbedId || !this._page?.absorbingStep)
      return wanted;
    const absorbing = this._page.absorbingStep(wanted.id);
    return absorbing
      ? { ...wanted, id: absorbing, absorbedId: wanted.id }
      : wanted;
  }

  /** Open the device or editor target a caller asked for. */
  _openWantedDevice(wanted) {
    if (!wanted?.id || !this._page?.has(wanted.id)) return false;
    if (wanted.absorbedId)
      return this._page.openEditorTarget(wanted.id, {
        section: wanted.absorbedId,
        deviceId: wanted.deviceId,
      });
    if (!wanted.deviceId) return false;
    return this._page.openDevice(wanted.id, wanted.deviceId);
  }

  /** The section to go to for that, or null to stay where we are. */
  _elsewhere(wanted) {
    if (!wanted || this.dirty) return null;
    const fits = (s) =>
      s.source.domain === wanted.domain && (!wanted.id || s.id === wanted.id);
    if (this._section && fits(this._section)) return null;
    return this._sections.find(fits) ?? null;
  }

  _showPart() {
    // Nothing to list yet: what is loading, or what went wrong.
    const section = this._only || this._inSection || !this._sections.length;
    this.el.classList.toggle("in-section", Boolean(section));
  }

  /** Called when the tab is shown. Loads the sections the first time. */
  async show() {
    if (!this._hass) {
      // Start once hass arrives.
      this._waiting = true;
      return;
    }
    const requested = this._wanted;
    this._wanted = null;
    if (this._closed && !this._busy) {
      await this._reopen(requested);
      return;
    }
    if (this._started || this.dirty) {
      const wanted = this._resolveWanted(requested);
      const openedDevice = this._openWantedDevice(wanted);
      const section = this._busy ? null : this._elsewhere(wanted);
      if (section) this._selectSection(section);
      else this._render();
      // The fold opens in the section that is already drawn. A feature
      // editor receives its target itself and must not be drawn again for it:
      // that would replace the stateful element it just handled.
      if (!section && openedDevice && !wanted?.absorbedId) this._render();
      return;
    }
    this._started = true;
    await this._init(
      requested?.domain ?? this._sources[0].domain,
      requested,
    );
    // Failed to load: try again the next time the tab is shown.
    if (!this._sections.length || this._incomplete) this._started = false;
  }

  /** Called when the panel goes away: close any open flow. */
  async close() {
    this._closed ||= Boolean(this._flowId);
    await this._deleteFlow();
  }

  /** Something else was changed: load it all when it is opened again. */
  async forget() {
    this._started = false;
    this._closed = false;
    await this._deleteFlow();
  }

  /**
   * The panel is back: Home Assistant takes it off a page that is hidden
   * for some minutes, and puts the same one back. The form still there
   * could not be saved, its flow is closed: open its section again.
   */
  async _reopen(wanted) {
    wanted = this._resolveWanted(wanted);
    this._closed = false;
    const typed = this._step?.type === "form";
    this._message = null;
    this._openWantedDevice(wanted);
    await this._run(async () => {
      await this._openSection(this._elsewhere(wanted) ?? this._section);
      if (typed) {
        this._message = {
          error: false,
          text:
            "This page was hidden for a while, so the settings were loaded " +
            "again. Anything you had not saved is gone.",
        };
      }
    });
  }

  _t(key, placeholders, domain = this._source.domain) {
    const out = this._hass?.localize(
      `component.${domain}.options.${key}`,
      placeholders ?? {},
    );
    return out || "";
  }

  _title(step) {
    return (
      this._t(`step.${step.step_id}.title`, step.description_placeholders) ||
      this._sections.find(
        (s) => s.id === step.step_id && s.source === this._source,
      )?.label ||
      step.step_id
    );
  }

  async _run(task) {
    this._busy = true;
    this._render();
    try {
      await task();
    } catch (err) {
      const errors = err?.body?.errors;
      // A value that is not allowed: said at its field, nothing was saved.
      if (errors && this._step) this._step = { ...this._step, errors };
      else this._message = { error: true, text: reasonOf(err) };
    } finally {
      this._busy = false;
      this._render();
    }
  }

  /** Load the sections, and open the asked or first one of an integration. */
  async _init(domain, wanted = null) {
    await this._run(async () => {
      this._sections = [];
      this._section = null;
      this._incomplete = false;
      this._message = null;
      let failed = null;
      // The one to open comes last: its flow is still open then.
      const last = this._sources.find((s) => s.domain === domain);
      for (const source of this._sources.filter((s) => s !== last)) {
        try {
          await this._loadSections(source);
        } catch (err) {
          this._incomplete = true;
          failed = { error: true, text: `${source.name}: ${reasonOf(err)}` };
        }
      }
      const root = await this._loadSections(last);
      wanted = this._resolveWanted(wanted);
      const section =
        this._sections.find(
          (s) => s.source === last && wanted?.id && s.id === wanted.id,
        ) ?? this._sections.find((s) => s.source === last);
      this._openWantedDevice(wanted);
      if (!root || root.type === "menu") await this._openSection(section, root);
      else {
        this._section = section;
        this._trail = [];
        await this._applyStep(root);
      }
      if (failed) this._message = failed;
    });
  }

  /**
   * List the sections of an integration. Gives the first step of its flow,
   * that is open then; null when it has pages of its own, and is not started.
   */
  async _loadSections(source) {
    const { domain, name } = source;
    await this._hass.loadBackendTranslation?.("options", domain);
    await this._hass.loadBackendTranslation?.("selector", domain);
    const entry = await this._entryOf(source);
    if (!entry) throw new Error(`No ${name} config entry found.`);
    this._entryIds.set(source, entry.entry_id);
    let root = null;
    if (source === this._pageSource) {
      await this._page.load();
      this._listSections(this._pageMenu, source);
    } else root = await this._startFlow(source);
    if (root?.type === "menu") this._listSections(root, source);
    // Not a menu: show the single step as the only section.
    else if (root)
      this._sections.push({ id: root.step_id, label: this._title(root), source });
    if (!this._sections.some((s) => s.source === source))
      throw new Error(`${name} does not have these settings now.`);
    return root;
  }

  /** Apply absorbed-section visibility after feature contributions arrive. */
  refreshPageSections() {
    if (!this._started || !this._page?.groups?.length) return;
    const current = this._section;
    this._listSections(this._pageMenu, this._pageSource);
    const missing =
      current &&
      !this._sections.some(
        (section) => section.id === current.id && section.source === current.source,
      );
    if (missing && !this.dirty) {
      const absorbedBy = this._page.absorbingStep?.(current.id);
      const fallback =
        this._sections.find(
          (section) =>
            section.id === absorbedBy && section.source === this._pageSource,
        ) ??
        this._sections.find((section) => section.source === this._pageSource);
      if (fallback) {
        this._selectSection(fallback);
        return;
      }
    }
    this._drawNav();
  }

  /** The sections of an integration, from the menu of its flow. */
  _listSections(menu, source) {
    this._sections = [
      ...this._sections.filter((s) => s.source !== source),
      ...this._menuOptions(menu, source.domain)
        .filter(({ id }) => !this._only || id === this._only)
        .map(({ id, label }) => ({
          id,
          label: source.drop ? label.replace(source.drop, "") : label,
          source,
        })),
    ];
  }

  async _entryOf({ domain }) {
    const entries = await this._hass.callWS({
      type: "config_entries/get",
      domain,
    });
    return entries?.find((e) => e.state === "loaded") ?? entries?.[0];
  }

  _menuOptions(step, domain) {
    const opts = step.menu_options ?? [];
    const ids = Array.isArray(opts) ? opts : Object.keys(opts);
    return ids.map((id) => ({
      id,
      label:
        this._t(`step.${step.step_id}.menu_options.${id}`, {}, domain) ||
        step.menu_option_labels?.[id] ||
        (Array.isArray(opts) ? id : opts[id]) ||
        id,
    }));
  }

  async _deleteFlow() {
    if (!this._flowId) return;
    const flowId = this._flowId;
    this._flowId = null;
    try {
      await this._hass.callApi(
        "DELETE",
        `config/config_entries/options/flow/${flowId}`,
      );
    } catch {
      // the flow may already be gone
    }
  }

  async _needForms() {
    if (!(await ensureHaElements())) {
      throw new Error(
        "Home Assistant's form element could not be loaded. Open " +
          "Settings → Devices & services once, then come back.",
      );
    }
  }

  async _startFlow(source) {
    await this._deleteFlow();
    await this._needForms();
    this._source = source;
    const step = await this._hass.callApi(
      "POST",
      "config/config_entries/options/flow",
      {
        handler: this._entryIds.get(source),
        show_advanced_options: true,
      },
    );
    this._flowId = step.flow_id;
    this._menuId = step.type === "menu" ? step.step_id : null;
    return step;
  }

  async _post(payload) {
    return this._hass.callApi(
      "POST",
      `config/config_entries/options/flow/${this._flowId}`,
      payload,
    );
  }

  /** Open a section: its page, or a fresh flow straight to that menu option. */
  async _openSection(section, root) {
    if (!section) return;
    const other = section !== this._section;
    this._section = section;
    this._trail = [];
    this._step = null;
    if (this._hasPage(section)) {
      await this._deleteFlow();
      this._source = section.source;
      if (this._page.hasFields(section.id)) await this._needForms();
      this._step = { type: "page", step_id: section.id };
      return;
    }
    // The same one again, as after a save: it stays until the new one is here.
    if (other) this._render();
    if (!root) await this._startFlow(section.source);
    if (section.source.endsInMenu)
      this._modified = (await this._entryOf(section.source))?.modified_at;
    await this._applyStep(await this._post({ next_step_id: section.id }));
  }

  /** A button of a page: it opens another step of the flow. */
  _openAction(action) {
    this.leave(() => {
      this._message = null;
      this._saved = false;
      this._run(async () => {
        const { id, label, source } = this._section;
        await this._startFlow(source);
        this._modified = (await this._entryOf(source))?.modified_at;
        await this._post({ next_step_id: id });
        this._trail = [{ step_id: id, title: label }];
        await this._applyStep(await this._post({ action }));
      });
    });
  }

  /** A section picked in the list. */
  _pickSection(section) {
    if (this._busy) return;
    const open = async () => {
      this.showSection(true);
      this._on.opened();
      // After a save the list is a new one, maybe without this section.
      const now = this._sections.find(
        ({ id, source }) => id === section.id && source === section.source,
      );
      // Back to what is not saved yet.
      if (now && !(now === this._section && this.dirty))
        await this._selectSection(now);
      this._pickedAt = Date.now();
    };
    // What is changed in the central described pages stays there while
    // another one is opened. A dirty custom editor cannot move with its
    // section, so leaving it still asks what to do first.
    const pages = [section, this._section].every((s) => s && this._hasPage(s));
    if (section === this._section || (pages && !this._page?.customDirty)) open();
    else this.leave(open);
  }

  async _selectSection(section) {
    if (this._busy) return;
    this._message = null;
    this._saved = false;
    await this._run(() => this._openSection(section));
  }

  /** Show how a section begins: one that is too long to stay in view. */
  _toStart(main) {
    const { scrollMarginTop } = window.getComputedStyle(this.el);
    if (main.getBoundingClientRect().top + 1 < parseFloat(scrollMarginTop))
      this.el.scrollIntoView();
  }

  /**
   * An integration that does not end its flow is back at its menu: after a
   * save, or after a "back" that saved nothing. The menu can have other
   * sections now, as when a feature was turned on.
   */
  async _backAtMenu(menu) {
    // The menu instead of the section: do not keep asking for it.
    if (!this._step) throw new Error("This section could not be opened.");
    const { id, source } = this._section;
    if (source === this._pageSource) await this._page.load();
    this._listSections(menu ?? this._pageMenu, source);
    const now = (await this._entryOf(source))?.modified_at;
    if (now !== this._modified) {
      this._saved = true;
      this._on.saved();
    }
    const its = this._sections.filter((s) => s.source === source);
    await this._openSection(its.find((s) => s.id === id) ?? its[0], menu);
  }

  _submit(payload) {
    if (this._busy || !this._flowId) return undefined;
    this._message = null;
    this._saved = false;
    return this._run(async () => {
      await this._applyStep(await this._post(payload));
    });
  }

  async _applyStep(step) {
    if (this._source.endsInMenu && step.step_id === this._menuId) {
      await this._backAtMenu(step);
      return;
    }
    // Back at a section that has a page of its own.
    if (this._hasPage({ source: this._source, id: step.step_id })) {
      await this._backAtMenu(null);
      return;
    }
    if (step.type === "create_entry") {
      // Saved. Reopen the section so it shows the stored values.
      this._flowId = null;
      this._saved = true;
      this._on.saved();
      await this._openSection(this._section);
      return;
    }
    if (step.type === "abort") {
      this._flowId = null;
      this._step = null;
      this._on.saved();
      const reason = this._t(
        `abort.${step.reason}`,
        step.description_placeholders,
      );
      this._message = { error: false, text: reason || step.reason };
      return;
    }
    // The same step with errors: what was filled in is still not saved.
    const refused =
      this._step?.step_id === step.step_id &&
      Object.keys(step.errors ?? {}).length > 0;
    this._flowId = step.flow_id ?? this._flowId;
    this._step = step;
    if (step.type === "form") {
      this._data = initialData(step.data_schema);
      if (!refused) this._loaded = this._data;
    }
    const last = this._trail[this._trail.length - 1];
    if (!last || last.step_id !== step.step_id) {
      this._trail.push({ step_id: step.step_id, title: this._title(step) });
    }
  }

  // ---- rendering ------------------------------------------------------

  _el(tag, props = {}, ...children) {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children.filter((c) => c !== null && c !== undefined));
    return node;
  }

  _iconOf({ id, source }) {
    const group = source.groups.find(([, ids]) => ids[id]);
    return outline(group ? group[1][id] : source.icon);
  }

  /** The groups of an integration: its page can say what is in each. */
  _groupsOf(source) {
    const own =
      source === this._pageSource
        ? (this._page.visibleGroups?.() ?? this._page.groups)
        : [];
    if (!own.length) return source.groups;
    return own.map(({ name, steps }) => [
      name,
      Object.fromEntries(steps.map((id) => [id, true])),
    ]);
  }

  _renderNav() {
    const nav = this._el("nav", { className: "settings-nav" });
    for (const source of this._sources) {
      const groups = this._groupsOf(source);
      groups.forEach(([name, ids], i) => {
        const known = (id) => groups.some(([, all]) => all[id]);
        const last = i === groups.length - 1;
        const sections = this._sections.filter(
          (s) => s.source === source && (ids[s.id] || (last && !known(s.id))),
        );
        if (!sections.length) return;
        nav.append(
          this._el("div", { className: "nav-group", textContent: name }),
          ...sections.map((section) => this._renderNavItem(section)),
        );
      });
    }
    return nav;
  }

  _renderNavItem(section) {
    const { id, label } = section;
    const { text, badge, warn } = this._facts[id] ?? {};
    const item = this._el(
      "button",
      {
        className: `nav-item ${section === this._section ? "on" : ""}`,
        disabled: this._busy,
      },
      this._el("span", {
        className: "nav-icon",
        innerHTML: this._iconOf(section),
      }),
      this._el(
        "span",
        { className: "nav-text" },
        this._el("span", { className: "nav-label", textContent: label }),
        text ? this._el("span", { className: "muted", textContent: text }) : null,
      ),
      badge
        ? this._el("span", {
            className: `chip ${warn ? "warn" : "new"}`,
            textContent: badge,
          })
        : null,
      this._hasPage(section) && this._page.unsaved.has(id)
        ? this._el("span", { className: "nav-dot", title: "Not saved yet" })
        : null,
      this._el("span", { className: "nav-next", innerHTML: outline(NEXT_PATH) }),
    );
    item.addEventListener("click", () => this._pickSection(section));
    return item;
  }

  /** The bar above the section: its sub-menu, or the steps taken. */
  _renderSubBar() {
    const step = this._step;
    if (step?.type === "menu") {
      const bar = this._el("div", { className: "subbar" });
      for (const opt of this._menuOptions(step)) {
        const tab = this._el("button", {
          className: "subtab",
          textContent: opt.label,
          disabled: this._busy,
        });
        tab.addEventListener("click", () =>
          this._submit({ next_step_id: opt.id }),
        );
        bar.append(tab);
      }
      return bar;
    }
    if (this._trail.length < 2) return null;
    const bar = this._el("div", { className: "subbar" });
    this._trail.forEach((crumb, i) => {
      const current = i === this._trail.length - 1;
      const tab = this._el("button", {
        className: `subtab ${current ? "on" : ""}`,
        textContent: crumb.title,
        disabled: this._busy || (i !== 0 && !current),
      });
      if (i === 0) {
        tab.title = "Back to the start of this section";
        tab.addEventListener("click", () =>
          this.leave(() => this._selectSection(this._section)),
        );
      }
      if (i > 0) bar.append(this._el("span", { className: "sep" }, "›"));
      bar.append(tab);
    });
    return bar;
  }

  _renderForm(step, body) {
    this._forms = [];
    for (const field of step.data_schema ?? [])
      body.append(this._renderField(step, field));

    const note = this._el("span", {});
    note.setAttribute("role", "status");
    const reset = this._el("button", {
      className: "act",
      textContent: "Reset",
      title: "Discard changes and reload this section",
      disabled: this._busy,
    });
    reset.addEventListener("click", () => this._selectSection(this._section));
    const clears = step.step_id === "clear_cache";
    const save = this._el("button", {
      className: `act accept ${clears ? "clears" : ""}`,
      textContent: clears ? "Clear" : step.last_step === false ? "Next" : "Save",
    });
    save.addEventListener("click", () => this._submit(this._data));
    this._bar = { note, reset, save };
    this._updateBar();
    body.append(
      this._el("div", { className: "form-actions" }, note, reset, save),
    );
  }

  /** The note and the buttons below the form, as what is filled in changes. */
  _updateBar() {
    const { note, reset, save } = this._bar;
    const dirty = this.dirty;
    note.className = `save-note ${dirty ? "" : "saved"}`;
    note.textContent = dirty
      ? "Not saved yet"
      : this._saved
        ? "Settings saved."
        : "";
    reset.hidden = !dirty;
    save.disabled =
      this._busy ||
      (!dirty && this._source.needsAChange?.has(this._step.step_id));
  }

  _renderField(step, field) {
    const nameOf = (f) => this._nameOf(step.step_id, f);
    const helpOf = ({ name }) =>
      this._t(`step.${step.step_id}.data_description.${name}`);
    const { row, form } = this._renderRow(field, nameOf(field), helpOf(field));
    // Callbacks first: they are used as soon as the schema is drawn.
    // A field can have others inside: those get their name from the form.
    form.computeLabel = (f) => (f.name === field.name ? "" : nameOf(f));
    form.computeHelper = (f) => (f.name === field.name ? "" : helpOf(f));
    form.localizeValue = (key) =>
      this._hass.localize(`component.${this._source.domain}.selector.${key}`);
    const code = step.errors?.[field.name];
    form.error = code
      ? { [field.name]: this._errorText(step, code) }
      : {};
    const show = () => {
      form.data =
        field.name in this._data ? { [field.name]: this._data[field.name] } : {};
    };
    show();
    form.schema = [asCheckboxes(field)];
    form.addEventListener("value-changed", (e) => {
      this._data = { ...this._data, ...e.detail.value };
      show();
      this._updateBar();
    });
    return row;
  }

  /**
   * The row of a field: its name and help, and Home Assistant's own form
   * element, to give what it shows. On a phone the help is behind the ⓘ.
   */
  _renderRow(field, label, help) {
    const form = document.createElement("ha-form");
    // The name is in the row.
    form.computeLabel = () => "";
    form.hass = this._hass;
    form.disabled = this._busy;
    this._forms.push(form);

    const row = this._el("div", {
      className: `field ${fitsBeside(field) ? "beside" : ""} ${
        field.selector?.boolean ? "switch" : ""
      }`,
    });
    row.setAttribute("role", "group");
    row.setAttribute("aria-label", label);
    const name = this._el(
      "div",
      { className: "field-name" },
      this._el("span", { textContent: label }),
    );
    const text = this._el("div", { className: "field-text" }, name);
    if (help) {
      const info = this._el("button", {
        className: "info",
        title: "What is this?",
        innerHTML: outline(INFO_PATH),
      });
      info.setAttribute("aria-label", `What is this: ${label}`);
      info.setAttribute("aria-expanded", "false");
      info.addEventListener("click", () =>
        info.setAttribute(
          "aria-expanded",
          String(row.classList.toggle("show-help")),
        ),
      );
      name.append(info);
      text.append(this._el("div", { className: "help", textContent: help }));
    }
    row.append(text, form);
    return { row, form };
  }

  _nameOf(stepId, { name, description }) {
    return this._t(`step.${stepId}.data.${name}`) || description?.label || name;
  }

  _errorText(step, code) {
    return this._t(`error.${code}`, step.description_placeholders) || code;
  }

  /** Which section this is, or which of its steps; on a phone a way back. */
  _renderHead() {
    const back = this._el("button", {
      className: "settings-back",
      title: "Back to the list",
      innerHTML: outline(BACK_PATH),
    });
    back.setAttribute("aria-label", "Back to the list");
    back.addEventListener("click", () => this._on.back());
    const section = this._section;
    return this._el(
      "div",
      { className: "settings-head" },
      this._only ? null : back,
      section
        ? this._el("span", {
            className: "nav-icon",
            innerHTML: this._iconOf(section),
          })
        : null,
      this._el("h2", { textContent: this._heading }),
    );
  }

  get _heading() {
    return this._step && this._trail.length > 1
      ? this._title(this._step)
      : (this._section?.label ?? this._sources[0].name);
  }

  _renderMain() {
    const main = this._el("section", { className: "settings-main" });
    const subbar = this._renderSubBar();
    if (subbar) main.append(subbar);

    const card = this._el("div", { className: "card" }, this._renderHead());
    main.append(card);

    const step = this._step;
    const said = [this._message];
    if (step?.errors?.base)
      said.push({ error: true, text: this._errorText(step, step.errors.base) });
    // A form says it next to its button.
    if (this._saved && step?.type !== "form")
      said.push({ error: false, text: "Settings saved." });
    for (const message of said.filter(Boolean))
      card.append(
        this._el("div", {
          className: message.error ? "error" : "notice",
          textContent: message.text,
        }),
      );

    this._forms = [];
    if (!step) {
      if (this._busy) {
        card.append(this._el("p", { className: "empty" }, "Loading…"));
      } else if (this._section) {
        const again = this._el("button", {
          className: "act accept",
          textContent: "Reload this section",
        });
        again.addEventListener("click", () =>
          this._selectSection(this._section),
        );
        card.append(again);
      } else {
        const again = this._el("button", {
          className: "act accept",
          textContent: "Load settings",
        });
        again.addEventListener("click", () => {
          this._started = false;
          this.show();
        });
        card.append(again);
      }
      return main;
    }

    if (step.type === "page") {
      card.append(this._page.render(step.step_id));
      const actions = this._source.actions?.[step.step_id];
      if (actions) card.append(this._renderActions(actions));
      return main;
    }

    const description = this._t(
      `step.${step.step_id}.description`,
      step.description_placeholders,
    );
    if (description) {
      let desc;
      if (customElements.get("ha-markdown")) {
        desc = document.createElement("ha-markdown");
        desc.breaks = true;
        desc.content = description;
      } else {
        desc = this._el("p", { textContent: description });
      }
      desc.classList.add("description");
      card.append(desc);
    }

    if (step.type === "form") this._renderForm(step, card);
    else if (step.type === "menu") {
      card.append(
        this._el("p", {
          className: "empty",
          textContent: "Choose an option in the bar above.",
        }),
      );
    } else {
      card.append(
        this._el("p", {
          textContent: `Step type "${step.type}" is not supported here.`,
        }),
      );
    }
    return main;
  }

  _renderActions(actions) {
    const row = this._el("div", { className: "section-actions" });
    for (const [action, textContent] of actions) {
      const button = this._el("button", {
        className: "act",
        textContent,
        disabled: this._busy,
      });
      button.addEventListener("click", () => this._openAction(action));
      row.append(button);
    }
    return row;
  }

  _render() {
    this._nav = this._only ? null : this._renderNav();
    const main = this._renderMain();
    this.el.replaceChildren(
      ...[this._nav, main, this._page?.bar].filter(Boolean),
    );
    this._size?.disconnect();
    this._size?.observe(main);
    this.el.classList.toggle("only", Boolean(this._only));
    this._showPart();
  }
}

const TREE_KEY = `${DOMAIN}.tree`;

const readCachedTree = () => {
  try {
    const tree = JSON.parse(localStorage.getItem(TREE_KEY));
    return Array.isArray(tree?.systems) ? tree : null;
  } catch {
    return null;
  }
};

const writeCachedTree = (tree) => {
  try {
    localStorage.setItem(TREE_KEY, JSON.stringify(tree));
  } catch {
    // Storage full or blocked: only the instant first draw is lost.
  }
};

// The tab ids the shell itself knows. Feature contributions can add theirs;
// a safe unknown id is kept while those are loading, so links keep working.
const TAB_ID = /^[a-z0-9][a-z0-9-]*$/;
// The settings are no tab in the bar: the gear opens them. Feature
// contributions can add the ids of their own settings tabs.
const SETTINGS_TABS = ["settings"];
// The tabs that draw the systems tree (the others draw the device list).
const TREE_TABS = ["overview", "home", "ventilation", "gateways"];
// Key of the tab in the history state of an entry, and in its `#hash`.
const TAB_STATE = "ramsesRfUiTab";
// Set in the entry of a section of the settings, on a phone.
const SECTION_STATE = "ramsesRfUiSection";

/** The tab named in the URL hash, or null. */
const tabFromHash = () => {
  const tab = String(location.hash || "").replace(/^#/, "");
  return TAB_ID.test(tab) ? tab : null;
};

const DISMISSED_KEY = `${DOMAIN}.owner_note_dismissed`;

const LOST_DISMISSED_KEY = `${DOMAIN}.faked_lost_dismissed`;

const FOREIGN_DISMISSED_KEY = `${DOMAIN}.foreign_gateway_dismissed`;

/** What is dismissed: the gateway with this owner, not with another. */
const foreignKey = (g) => `${g.id} ${g.owner}`;

/** The devices whose heads-up was dismissed in this browser. */
function readDismissed(key) {
  try {
    const ids = JSON.parse(localStorage.getItem(key));
    return new Set(Array.isArray(ids) ? ids : []);
  } catch {
    return new Set();
  }
}

function writeDismissed(key, ids) {
  try {
    localStorage.setItem(key, JSON.stringify([...ids]));
  } catch {
    // Storage full or blocked: dismissed until the page is reloaded.
  }
}

/**
 * The class that the panel extends. It has to have:
 * - _renderTabs(): what is above every page.
 * - _ownPage(notes): a page that is not of this class, or null. It gets what
 *   there is to tell above a page.
 * - _gatewayFirst: why something waits for a gateway.
 */
export class RamsesRfUiPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._narrow = false;
    this._tab = "overview";
    // Last known tree, so Home draws at once; refreshed in the background.
    this._tree = readCachedTree();
    this._treeError = null;
    this._queued = false;
    this._drawer = new Drawer(this._css);
    this._lights = new PacketLights(this.shadowRoot);
    this._turn = new RefreshTurn();
    this._wait = new ReloadWait();
    this._retry = null;
    // Taken off the page: nothing is loaded or drawn any more.
    this._gone = false;
    this._system = localStorage.getItem(`${DOMAIN}.system`) || "all";
    // The fan picked on the Ventilation tab, or all of them.
    this._fan = localStorage.getItem(`${DOMAIN}.fan`) || "all";
    // The fan whose card is zoomed in, the live card element, and the
    // import of its module while that is in flight.
    this._zoomFan = null;
    this._zoomCard = null;
    this._zoomLoading = null;
    this._zoomFailed = false;
    // The live fan card elements of the inline fan-cards view, by fan id.
    this._fanCardEls = {};
    // Also show what ramses_rf has learned and the schema lacks.
    this._learned = localStorage.getItem(`${DOMAIN}.learned`) === "1";
    // Zones per row on a phone-width view: 2 unless set to 1.
    this._phoneColumns =
      localStorage.getItem(`${DOMAIN}.phone_columns`) === "1" ? 1 : 2;
    this._filter = "all";
    this._search = "";
    this._data = null;
    // The device list could not be loaded / the last action failed.
    this._loadError = null;
    this._error = null;
    this._busy = new Set();
    // Owner typed for a new device, kept for when it is accepted.
    this._owners = new Map();
    // The owner save in flight (a click on another button waits for it).
    this._ownerSaving = null;
    // Devices whose owner was picked in the list.
    this._ownerFixed = new Set();
    // Devices whose heads-up about it was dismissed, in this browser.
    this._ownerDismissed = readDismissed(DISMISSED_KEY);
    this._lostDismissed = readDismissed(LOST_DISMISSED_KEY);
    this._foreignDismissed = readDismissed(FOREIGN_DISMISSED_KEY);
    // The open dialog, and whether a device is being dragged.
    this._noDialog();
    this._dragging = false;
    this._dragId = null;
    // The controller whose zones are being ordered, and a note to show.
    this._arrange = null;
    this._treeNote = null;
    // The buttons of the gateways: the one running, and its result.
    this._gatewayAction = { busy: null, note: null, error: null };
    this._timer = null;
    // Chosen in this browser.
    const every = localStorage.getItem(REFRESH_KEY);
    this._refreshEvery = REFRESH_EVERY.some(([s]) => String(s) === every)
      ? Number(every)
      : REFRESH_DEFAULT;
    this._loading = false;
    // Feature-owned custom settings editors, by settings-section step id.
    this._settingsEditorRegistry = new Map();
    this._settings = new SettingsView(
      {
        opened: () => this._sectionOpened(),
        back: () => this._backToSettings(),
        saved: () => this._settingsSaved(),
        editors: this._settingsEditorRegistry,
      },
      this._settingsSources,
    );
    // The tab the settings were opened from: closing them returns to it.
    this._beforeSettings = "overview";
    // When a section was saved: what the list says of it is loaded again.
    this._settingsSavedAt = -Infinity;
    this._onPop = (e) => this._popTab(e);
    // The browser tab is closed or loaded again: the browser asks.
    this._onUnload = (e) => {
      if (this._unsaved) e.preventDefault();
    };
    // A link to another page of Home Assistant, as in its sidebar.
    this._onLink = (e) => {
      if (!this._unsaved || e.ctrlKey || e.metaKey || e.shiftKey) return;
      const link = e.composedPath().find((el) => el.tagName === "A" && el.href);
      if (!link || link.target === "_blank") return;
      e.preventDefault();
      e.stopPropagation();
      this._leave(() => link.click());
    };
    this._onKey = (e) => {
      if (e.key !== "Escape") return;
      if (this._zoomFan) this._closeZoom();
      else this._closeDialog();
    };
    // The browser tab is hidden, or shown again.
    this._onSeen = () => {
      if (document.hidden) this._lights.stop();
      if (this._unseen) return;
      this._loadAnew();
      this._refresh();
    };
  }

  /** The styles of the panel. */
  get _css() {
    return STYLE;
  }

  get _title() {
    return "RAMSES RF";
  }

  /** The integrations that have their options in the settings. */
  get _settingsSources() {
    return [CC_SETTINGS];
  }

  /** The integration whose settings come first when opened from a tab. */
  _settingsOf() {
    return DOMAIN;
  }

  get _settingsTabs() {
    return SETTINGS_TABS;
  }

  get _inSettings() {
    return this._settingsTabs.includes(this._tab);
  }

  /** The settings that are open. */
  get _openSettings() {
    return this._settings;
  }

  /** Whether something in the open settings is not saved yet. */
  get _unsaved() {
    return this._inSettings && this._openSettings.unsaved;
  }

  /** Leave the page that is open by `go`: the settings may ask first. */
  _leave(go) {
    if (this._inSettings) this._openSettings.leave(go);
    else go();
  }

  /**
   * Open a tab and give it its own browser history entry, so Back
   * returns to the tab before instead of leaving the panel. The settings
   * can be opened on one of their sections.
   */
  _setTab(tab, section = null, deviceId = null, settingsDomain = null) {
    if (tab === this._tab) {
      // The gear again: close the settings.
      if (this._inSettings) this._setTab(this._beforeSettings);
      return;
    }
    this._showTab(tab, section, deviceId, settingsDomain);
    history.pushState(
      { ...history.state, [TAB_STATE]: tab, [SECTION_STATE]: false },
      "",
      `${location.pathname}${location.search}#${tab}`,
    );
    this._render();
  }

  /** Another tab: without the dialog and the errors of the one before. */
  _showTab(tab, section = null, deviceId = null, settingsDomain = null) {
    const before = this._tab;
    this._tab = tab;
    this._noDialog();
    this._dropZoom();
    this._error = null;
    this._treeNote = null;
    const fromSettings = this._settingsTabs.includes(before);
    if (this._inSettings && !fromSettings) this._beforeSettings = before;
    if (tab === "settings") {
      this._settings.startWith(
        settingsDomain ?? this._settingsOf(before),
        section,
        deviceId,
      );
      // Start with the list, or with the section, or what is not saved yet.
      this._settings.showSection(Boolean(section) || this._settings.dirty);
    }
    // Nothing was loaded meanwhile.
    if (fromSettings) this._loadAnew();
  }

  /** On a phone a section covers the list: Back returns to the list. */
  _sectionOpened() {
    if (!window.matchMedia?.(ONE_AT_A_TIME).matches) return;
    if (history.state?.[SECTION_STATE]) return;
    history.pushState({ ...history.state, [SECTION_STATE]: true }, "");
  }

  /** The list of the settings, by the browser history when it has it. */
  _backToSettings() {
    if (history.state?.[SECTION_STATE]) history.back();
    else this._settings.showSection(false);
  }

  /** RAMSES RF may reload now: the list shows it when it is back. */
  _settingsSaved() {
    this._settingsSavedAt = Date.now();
    this._loadAnew();
    this._pollSoon();
  }

  /** Whether feature-contributed tabs are all known already. */
  get _tabsSettled() {
    return true;
  }

  /** The tabs of the systems tree, as it is now known. */
  _visibleTabs() {
    const systems = this._tree?.systems;
    const fans = this._tree?.ventilation ?? [];
    // Home is hidden only in a ventilation-only house: the tree is in,
    // it has no heating systems, and there is a fan to show instead.
    const ventOnly =
      Array.isArray(systems) && systems.length === 0 && fans.length > 0;
    // The heating is a feature that can be off, and so can its page.
    const heating = !ventOnly && this._tree?.heating_enabled !== false;
    return [
      ...(heating ? ["home"] : []),
      ...(fans.length ? ["ventilation"] : []),
    ];
  }

  /** Back or Forward between two tab entries of this panel. */
  _popTab(event) {
    // Entries this panel marked know their tab. Without that mark a hash
    // that is a visible tab is still one: it may have been changed by hand.
    const marked = event.state?.[TAB_STATE];
    const hashed = event.state ? null : tabFromHash();
    const fallback =
      hashed && this._visibleTabs().includes(hashed) ? hashed : null;
    const tab = marked && TAB_ID.test(marked) ? marked : fallback;
    if (!tab) return;
    const other = tab !== this._tab;
    const section = Boolean(event.state?.[SECTION_STATE]);
    const toList = this._settings.inSection && !section && !this._settings.keeps;
    if (this._unsaved && (other || toList)) {
      // Gone already: put the settings back, and ask.
      this._putBack(tab);
      this._leave(() => history.back());
      return;
    }
    if (other) this._showTab(tab);
    if (tab === "settings") this._settings.showSection(section);
    if (other) this._render();
  }

  /** The settings again, as the entry after the one of tab `from`. */
  _putBack(from) {
    history.pushState(
      {
        ...history.state,
        [TAB_STATE]: this._tab,
        [SECTION_STATE]: from === this._tab,
      },
      "",
      `${location.pathname}${location.search}#${this._tab}`,
    );
  }

  set hass(hass) {
    // HA can set an empty hass before the real one: keep the last one.
    if (!hass) return;
    const before = this._hass;
    const first = !before;
    this._hass = hass;
    this._settings.hass = hass;
    // The zoomed fan card reads the new states at once.
    if (this._zoomCard) this._zoomCard.hass = hass;
    for (const el of Object.values(this._fanCardEls ?? {})) el.hass = hass;
    this._subscribeChanges();
    if (first) {
      // Draw the tree tab now from the saved tree, then fetch the fresh one.
      if (TREE_TABS.includes(this._tab) && this._tree) this._render();
      this._load();
    } else if (TREE_TABS.includes(this._tab)) this._queueRefresh();
    // A device renamed in HA: show the new name.
    else if (this._tab === "devices" && hass.devices !== before?.devices)
      this._refresh();
  }

  /** Redraw at most once a second as states change. */
  _queueRefresh() {
    if (this._queued || this._gone) return;
    this._queued = true;
    setTimeout(() => {
      this._queued = false;
      this._refresh();
    }, 1000);
  }

  /**
   * Redraw for new data, not for something the user did: only when it
   * looks different, and not in the user's way (then a moment later).
   */
  _refresh() {
    if (document.hidden || this._gone) return;
    if (this._keepsPage()) this._refreshTabs();
    else if (this._inUse()) this._queueRefresh();
    else this._render(true);
  }

  /** Whether the open page is never redrawn: a form of the settings. */
  _keepsPage() {
    if (this._tab === "settings") return true;
    // Feature settings are left when their contribution is not there.
    return this._inSettings && this._visibleTabs().includes(this._tab);
  }

  /** Redraw only what is above the page: the tabs. */
  _refreshTabs() {
    const drawn = document.createElement("div");
    drawn.innerHTML = this._renderTabs();
    this._bindTabs(drawn);
    this._bindRow(drawn);
    const old = this.shadowRoot.querySelectorAll("header ~ :not(main)");
    // More or fewer than before, as when the tree is here at last.
    if (old.length !== drawn.children.length) {
      this._render();
      return;
    }
    [...drawn.children].forEach((tabs, i) => {
      const { scrollLeft, scrollTop } = old[i];
      old[i].replaceWith(tabs);
      Object.assign(tabs, { scrollLeft, scrollTop });
      this._drawer.watch(tabs);
    });
    this._lights.update(this._hass);
  }

  /**
   * Whether a redraw would now close a list, drop what is dragged, lose
   * what is typed or miss a click.
   */
  _inUse() {
    const root = this.shadowRoot;
    return Boolean(
      this._dragging ||
        this._openDialog() ||
        // The zoomed fan card updates by itself; a redraw of the overview
        // behind it would only move it around for nothing.
        this._zoomFan ||
        this._drawer.pressed ||
        homeBusy(root) ||
        root?.activeElement?.classList?.contains("owner-in"),
    );
  }

  get hass() {
    return this._hass;
  }

  set narrow(narrow) {
    if (this._narrow === narrow) return;
    this._narrow = narrow;
    this._render();
  }

  connectedCallback() {
    adoptEarlyProps(this, ["narrow", "hass", "route", "panel"]);
    // Start on the tab of the URL hash (a reload, a link), and mark the
    // entry we are on with its tab for Back and Forward.
    this._tab = tabFromHash() ?? this._tab;
    history.replaceState({ ...history.state, [TAB_STATE]: this._tab }, "");
    window.addEventListener("popstate", this._onPop);
    window.addEventListener("beforeunload", this._onUnload);
    window.addEventListener("click", this._onLink, true);
    window.addEventListener("keydown", this._onKey);
    document.addEventListener("visibilitychange", this._onSeen);
    this._gone = false;
    this._render();
    this._startTimer();
    if (this._hass) this._loadAnew();
  }

  /** Refresh by itself, as often as chosen. */
  _startTimer() {
    clearInterval(this._timer);
    this._timer = setInterval(() => this._poll(), this._refreshEvery * 1000);
  }

  /**
   * Whether new data would not be seen: in a hidden browser tab, and in the
   * settings. Their list says a little of it, as it was when they were opened.
   */
  get _unseen() {
    return document.hidden || this._inSettings;
  }

  /** Load by itself: only when that is seen, or a section was just saved. */
  _poll() {
    const saved = Date.now() - this._settingsSavedAt < RELOAD_MS;
    if (!this._unseen || (saved && !document.hidden)) this._load();
  }

  /** RAMSES RF reloads after a change: load what it then has. */
  _pollSoon() {
    for (const wait of [3000, 10000, 30000])
      setTimeout(() => this._poll(), wait);
  }

  /** Load after a pause: RAMSES RF gets its time to reload from now on. */
  _loadAnew() {
    this._wait = new ReloadWait();
    this._load();
  }

  /**
   * Ask to be told when the ramses_cc entry changes: the schema and the
   * options decide what the panel shows, so it loads anew then instead of
   * waiting for the refresh timer. The timer stays the fallback — without
   * the subscription (an older backend, a restart that the ask came before)
   * nothing but the cadence is lost. A failed ask is tried again at the
   * next load.
   */
  _subscribeChanges() {
    const connection = this._hass?.connection;
    if (!connection?.subscribeMessage) return;
    // Once per connection: a new one after a restart has no subscription.
    if (this._changesSub && this._changesConn === connection) return;
    this._changesConn = connection;
    const sub = connection
      .subscribeMessage(
        () => {
          if (!this._gone) this._loadAnew();
        },
        { type: "ramses_extras/ramses_rf_ui/systems/changes" },
        { resubscribe: false },
      )
      .catch(() => {
        if (this._changesSub === sub) this._changesSub = null;
      });
    this._changesSub = sub;
  }

  disconnectedCallback() {
    this._changesSub
      ?.then((unsubscribe) => unsubscribe?.())
      .catch(() => {});
    this._changesSub = null;
    clearInterval(this._timer);
    this._timer = null;
    clearTimeout(this._retry);
    this._gone = true;
    this._lights.stop();
    window.removeEventListener("popstate", this._onPop);
    window.removeEventListener("beforeunload", this._onUnload);
    window.removeEventListener("click", this._onLink, true);
    window.removeEventListener("keydown", this._onKey);
    document.removeEventListener("visibilitychange", this._onSeen);
    this._settings.close();
  }

  async _load() {
    if (!this._hass || this._loading || this._gone) return;
    this._loading = true;
    // The next one by itself: that long after this one.
    this._startTimer();
    this._turn.start(this.shadowRoot);
    this._subscribeChanges();
    // Home needs only the tree: draw it as soon as it is here.
    const learned = this._learned;
    const tree = this._hass
      .callWS({
        type: "ramses_extras/ramses_rf_ui/systems/tree",
        include_runtime: learned,
      })
      .then((t) => {
        // The toggle was flipped meanwhile: a newer load will follow.
        if (learned !== this._learned) return;
        const changed = JSON.stringify(t) !== JSON.stringify(this._tree);
        this._tree = t;
        this._treeError = null;
        this._forgetLostDismissed();
        this._wait.loaded();
        // Only the schema view is cached: it is what draws first.
        if (changed && !learned) writeCachedTree(t);
        this._showFakedStatus();
        if (TREE_TABS.includes(this._tab)) this._refresh();
      })
      .catch((err) => {
        const error = this._wait.failed(err);
        // RAMSES RF reloads after a name is saved: keep the open dialog
        // and the last tree; the next load tries again.
        if (this._tree && this._openDialog()) return;
        this._treeError = error;
        if (TREE_TABS.includes(this._tab)) this._refresh();
      });
    try {
      this._data = await this._hass.callWS({
        type: "ramses_extras/ramses_rf_ui/discovery/devices",
      });
      this._loadError = null;
      this._forgetDismissed();
      this._forgetForeign();
    } catch (err) {
      this._loadError = this._wait.failed(err);
    } finally {
      await tree;
      this._loading = false;
      this._turn.stop(this.shadowRoot);
      this._settings.facts = settingsFacts(this._tree, this._data);
      // RAMSES RF is reloading: ask again soon.
      clearTimeout(this._retry);
      if (this._wait.waiting && !this._gone)
        this._retry = setTimeout(() => this._poll(), RELOAD_RETRY_MS);
      this._refresh();
    }
  }

  /**
   * Open the zone dialog for a device: to put it in a zone, or to move
   * it or take it out when it is in one. `zone`: the zone dropped on.
   */
  _openAssign(deviceId, zone = null, pick = null) {
    const found = findZoneDevice(this._tree, deviceId);
    if (!found) return;
    const { dev, from } = found;
    // Dropped back on its own zone: nothing to do.
    if (zone && zone === from) return;
    const controller = defaultController(this._tree, dev, from, zone);
    this._assign = {
      device: deviceId,
      // From a zone's "Edit device": the devices to pick from.
      pick,
      from,
      controller,
      // The zone dropped on, unless its controller is not accepted.
      zone: zone?.startsWith(`${controller}|`)
        ? zone
        : defaultZone(this._tree, controller, dev, from),
      type: defaultZoneType(this._tree, dev),
      // The edit starts from the schema `_name` only; the Home Assistant
      // name is the greyed placeholder, not editable text.
      name: dev.schema_name ?? "",
      nameNow: dev.schema_name ?? "",
      haName: deviceHaName(this._hass, dev),
      schemaName: dev.schema_name ?? "",
      busy: false,
      error: null,
    };
    this._render();
  }

  /** The open dialog, if any (a device, add-zone, rename or faked sensor). */
  _openDialog() {
    return this._assign || this._addZone || this._renameZone || this._faked;
  }

  /** Cancel, a click beside the dialog, or Escape. Not during a save. */
  _closeDialog() {
    const a = this._openDialog();
    if (!a || a.busy) return;
    this._noDialog();
    this._render();
  }

  /** No dialog is open; `_openDialog` lists them all. */
  _noDialog() {
    this._assign = null;
    this._addZone = null;
    this._renameZone = null;
    this._faked = null;
  }

  /** The fan node of the zoomed fan, when it is still in the tree. */
  _zoomedFan() {
    if (!this._zoomFan) return null;
    return (
      (this._tree?.ventilation ?? []).find((f) => f.id === this._zoomFan) ??
      null
    );
  }

  /**
   * Open the fan card of a fan, zoomed in. The module of the card is
   * imported when it is not loaded yet (the panel is not a dashboard,
   * so the card of a dashboard may never have been asked for).
   */
  async _openZoom(fanId) {
    this._noDialog();
    this._zoomFan = fanId;
    this._zoomFailed = false;
    this._render();
    const loaded = await this._loadFanCardModule();
    if (!this._zoomFan) return;
    this._zoomFailed = !loaded;
    this._mountZoomCard();
  }

  /** The feature-owned detailed ventilation card manifest, when enabled. */
  _ventilationCard() {
    const card = this._tree?.ventilation_card;
    return card?.feature_id && card?.element && card?.module ? card : null;
  }

  /** Import the detailed ventilation card once; whether its element is known. */
  async _loadFanCardModule() {
    const card = this._ventilationCard();
    if (!card) return false;
    if (customElements.get(card.element)) return true;
    if (!this._zoomLoading) {
      this._zoomLoading = ensureCustomElement(card.feature_id, {
        element: card.element,
        module: card.module,
      });
    }
    const loaded = await this._zoomLoading;
    // A failed import is not a permanent answer: the next open tries again.
    if (!loaded) this._zoomLoading = null;
    return loaded;
  }

  /**
   * Put the live fan card element in the slot of the drawn zoom view.
   * The element is kept between draws: appending it moves it, so its
   * open editors and subscriptions survive a redraw for new data.
   */
  _mountZoomCard() {
    const slot = this.shadowRoot?.getElementById("fan-zoom-slot");
    if (!slot || !this._zoomFan) return;
    if (!this._zoomCard) {
      const card = this._ventilationCard();
      if (!card || !customElements.get(card.element)) {
        // While the import is in flight the slot keeps its loading note.
        if (this._zoomFailed) {
          slot.textContent = "The detailed fan card could not be loaded.";
          slot.classList.add("empty");
        }
        return;
      }
      this._zoomCard = document.createElement(card.element);
      this._zoomCard.setConfig({ device_id: this._zoomFan });
    }
    this._zoomCard.hass = this._hass;
    if (this._zoomCard.parentNode !== slot) {
      slot.textContent = "";
      slot.append(this._zoomCard);
    }
  }

  /** Close, a click beside the overlay, the back button or Escape. */
  _closeZoom() {
    if (!this._zoomFan) return;
    this._dropZoom();
    this._render();
  }

  /** No fan is zoomed in any more; the card element is let go. */
  _dropZoom() {
    this._zoomFan = null;
    this._zoomCard?.remove();
    this._zoomCard = null;
    this._zoomFailed = false;
  }

  /**
   * Put the live fan card elements in the slots of the inline fan-cards
   * view. As with the zoomed card an element is kept between draws and
   * moved, not replaced; an element of a fan that leaves the tree is
   * let go.
   */
  _mountInlineFanCards() {
    const slots = this.shadowRoot?.querySelectorAll("[data-fan-slot]") ?? [];
    const card = this._ventilationCard();
    const loaded = card && customElements.get(card.element);
    for (const slot of slots) {
      const fanId = slot.dataset.fanSlot;
      if (!loaded) {
        // While the import is in flight the slot keeps its loading note.
        continue;
      }
      let el = (this._fanCardEls ??= {})[fanId];
      if (!el) {
        el = document.createElement(card.element);
        el.setConfig({ device_id: fanId });
        this._fanCardEls[fanId] = el;
      }
      el.hass = this._hass;
      if (el.parentNode !== slot) {
        slot.textContent = "";
        slot.append(el);
      }
    }
  }

  /**
   * Let the card of a fan that is no longer in the tree go. Apart from
   * the mounting, also when the tab is left or the tree loses its fans:
   * the elements of the fans that stay are kept warm.
   */
  _pruneFanCards() {
    const fanIds = new Set((this._tree?.ventilation ?? []).map((f) => f.id));
    for (const id of Object.keys(this._fanCardEls ?? {})) {
      if (!fanIds.has(id)) {
        this._fanCardEls[id].remove();
        delete this._fanCardEls[id];
      }
    }
  }

  /**
   * Send a schema write. RAMSES RF reloads after each one and refuses a
   * write meanwhile (`not_loaded`): wait for it, up to WRITE_WAIT_MS.
   */
  async _write(msg) {
    const until = Date.now() + WRITE_WAIT_MS;
    for (;;) {
      try {
        return await this._hass.callWS(msg);
      } catch (err) {
        if (err?.code !== "not_loaded" || Date.now() >= until) throw err;
        await new Promise((resolve) => setTimeout(resolve, WRITE_RETRY_MS));
      }
    }
  }

  /**
   * Send a schema change; RAMSES RF reloads, so fetch the tree after.
   * The open dialog closes, unless `onSaved` is given: it then stays
   * open, and `onSaved` brings it up to date. A dialog that is opened
   * while this waits for RAMSES RF is another one: it is left alone.
   * `busy`: what the dialog is busy with, when it shows that. `msg` can
   * also be a function that makes the change.
   */
  async _sendZoneChange(msg, onSaved = null, busy = true) {
    this._treeNote = null;
    this._error = null;
    const a = this._openDialog();
    if (a) {
      a.busy = busy;
      a.error = null;
      a.note = null;
      this._render();
    }
    const mine = () => a !== null && this._openDialog() === a;
    try {
      const result = await (typeof msg === "function" ? msg() : this._write(msg));
      if (a && onSaved) {
        a.busy = false;
        onSaved(a, result);
      } else if (mine()) {
        this._noDialog();
      }
      this._pollSoon();
    } catch (err) {
      const text = errorText(err);
      if (mine()) {
        a.busy = false;
        a.error = text;
      } else this._treeNote = text;
    }
    // Not over what is typed in that other dialog.
    if (this._openDialog() && !mine()) this._refresh();
    else this._render();
  }

  _saveAssign() {
    const a = this._assign;
    if (!a || a.busy || !a.zone || this._nameFirst()) return;
    const [controller, index] = a.zone.split("|");
    this._sendZoneChange({
      type: "ramses_extras/ramses_rf_ui/zones/assign",
      device_id: a.device,
      device_type: a.type,
      controller_id: controller,
      zone_idx: index,
    });
  }

  _openAddZone(controller) {
    const sys = this._tree?.systems?.find((s) => s.id === controller);
    if (!sys) return;
    this._addZone = {
      controller,
      index: freeZoneIndexes(sys)[0] ?? "",
      name: "",
      class: "",
      busy: false,
      error: null,
    };
    this._render();
  }

  _saveAddZone() {
    const a = this._addZone;
    if (!a || a.busy || !a.index) return;
    const msg = {
      type: "ramses_extras/ramses_rf_ui/zones/add",
      controller_id: a.controller,
      zone_idx: a.index,
    };
    if (a.class) msg.zone_class = a.class;
    if (a.name.trim()) msg.zone_name = a.name.trim();
    this._sendZoneChange(msg);
  }

  /** Add a faked sensor to a controller. */
  _openAddFaked(controller) {
    const a = { controller, name: "", source: "", busy: false, error: null };
    a.zone = this._onlyPlace(a);
    this._faked = a;
    this._pickFakedPlace(a.zone);
  }

  /** A zone or the hot water picked: keep the device type if it fits. */
  _pickFakedPlace(zone) {
    const a = this._faked;
    a.zone = zone;
    if (!a.device) {
      const types = fakedTypes(this._hass, this._tree, a).map((t) => t.type);
      if (!types.includes(a.type)) a.type = types[0] ?? "";
    }
    this._render();
  }

  /**
   * The place a faked sensor can go when there is only one, else "": the
   * user picks it, as it must be the one the controller is binding.
   */
  _onlyPlace(a) {
    const free = fakedPlaces(this._hass, this._tree, a).filter((p) => !p.sensor);
    return free.length === 1 ? free[0].id : "";
  }

  /** The dialog of a faked sensor: to bind it, or pick its source. */
  _openFaked(deviceId) {
    const feed = findDeviceNode(this._tree, deviceId)?.feed;
    if (!feed) return;
    const a = {
      device: deviceId,
      kind: feed.kind,
      source: feed.source ?? "",
      canRemove: this._canRemove(),
      busy: false,
      error: null,
    };
    a.zone = feed.zone ?? this._onlyPlace(a);
    this._faked = a;
    this._render();
  }

  /** What is known of a faked sensor that is no longer in the schema. */
  _restorable(deviceId) {
    return this._tree?.faked_restorable?.find((s) => s.id === deviceId);
  }

  /** The dialog to put such a faked sensor back, with all it had. */
  _openRestoreFaked(deviceId) {
    const sensor = this._restorable(deviceId);
    if (!sensor) return;
    const [ctl, index] = sensor.zone.split("_");
    const a = {
      restore: true,
      controller: ctl,
      device: sensor.id,
      name: sensor.name,
      kind: sensor.kind,
      type: sensor.type,
      source: sensor.source ?? "",
      was: `${index === "HW" ? "the hot water" : `zone ${index}`} of ${ctl}`,
      busy: false,
      error: null,
    };
    const free = fakedPlaces(this._hass, this._tree, a).filter((p) => !p.sensor);
    a.zone = free.some((p) => p.id === sensor.zone) ? sensor.zone : "";
    this._faked = a;
    this._render();
  }

  _restoreFaked() {
    const a = this._faked;
    if (!a || a.busy || !a.zone) return;
    // It stays open: to bind it after all, when the controller lost it.
    this._sendZoneChange(
      {
        type: "ramses_extras/ramses_rf_ui/faked/restore",
        device_id: a.device,
        zone_id: a.zone,
        source: a.source || null,
      },
      (dialog) =>
        Object.assign(dialog, {
          restore: false,
          bound: true,
          canRemove: this._canRemove(),
          note: `Restored. RAMSES RF reloads${
            dialog.source ? ", and sends the temperature within a minute or two" : ""
          }.`,
        }),
    );
  }

  /** Do not offer to restore this faked sensor any more. */
  _forgetRestorable() {
    const a = this._faked;
    if (!a || a.busy) return;
    if (!confirm(ACTIONS.forget.confirm.replace("%s", a.device))) return;
    this._sendZoneChange(() => this._forgetFaked(a.device));
  }

  /** Whether this ramses_cc can remove a device from the schema. */
  _canRemove() {
    return Boolean(this._hass?.services?.[DOMAIN]?.remove_device);
  }

  _addFaked() {
    const a = this._faked;
    if (!a || a.busy) return;
    const place = fakedPlaces(this._hass, this._tree, a).find(
      (p) => p.id === a.zone,
    );
    if (!place || !a.type) return;
    const msg = {
      type: "ramses_extras/ramses_rf_ui/faked/add",
      device_type: a.type,
      name: a.name.trim(),
    };
    if (a.source) msg.source = a.source;
    // It stays open, for the next step: binding it.
    this._sendZoneChange(msg, (dialog, result) =>
      Object.assign(dialog, {
        device: result.device_id,
        kind: place.kind,
        canRemove: this._canRemove(),
        note: `Added as ${result.device_id}. Now bind it to the controller.`,
      }),
    );
  }

  _bindFaked() {
    const a = this._faked;
    if (!a || a.busy || !a.zone) return;
    const picked = a.zone;
    this._sendZoneChange(
      {
        type: "ramses_extras/ramses_rf_ui/faked/bind",
        device_id: a.device,
        zone_id: a.zone,
      },
      (dialog, { zone_id }) => {
        dialog.bound = true;
        dialog.zone = zone_id;
        const place = fakedPlaces(this._hass, this._tree, dialog).find(
          (p) => p.id === zone_id,
        );
        dialog.note =
          `Controller ${zone_id.split("_")[0]} answered, for ` +
          `${place?.label ?? `zone ${zone_id.split("_")[1]}`}` +
          (zone_id === picked
            ? ". "
            : ". That is not what you picked: the sensor was put there. ") +
          "Check that the controller shows it as bound; if not, bind again. " +
          "RAMSES RF reloads, and sends the temperature within a minute or two.";
      },
      "bind",
    );
  }

  /** Another Home Assistant sensor picked: saved at once, once added. */
  _pickFakedSource(source) {
    const a = this._faked;
    a.source = source;
    // Saved with the rest, by Add sensor or Restore.
    if (!a.device || a.restore) return;
    this._sendZoneChange(
      {
        type: "ramses_extras/ramses_rf_ui/faked/source",
        device_id: a.device,
        source: a.source || null,
      },
      (dialog, result) => {
        const node = findDeviceNode(this._tree, dialog.device);
        if (node && result?.feed) node.feed = result.feed;
        dialog.note = "Temperature source saved.";
      },
    );
  }

  /** Remove a faked sensor, with the ramses_cc action. */
  _removeFaked() {
    const a = this._faked;
    if (!a || a.busy) return;
    if (
      !confirm(
        `Remove the faked sensor ${a.device}? RAMSES RF stops sending for ` +
          "it, and it goes out of the schema and Home Assistant. The " +
          "controller is not told: if it was bound, unbind it there too.",
      )
    )
      return;
    this._sendZoneChange(async () => {
      await this._hass.callService(DOMAIN, "remove_device", {
        device_id: a.device,
      });
      await this._forgetFaked(a.device);
    });
  }

  /** Not to be restored: this faked sensor was removed on purpose. */
  _forgetFaked(deviceId) {
    return this._write({
      type: "ramses_extras/ramses_rf_ui/faked/forget",
      device_id: deviceId,
    });
  }

  /** Bring the status in the open dialog of a faked sensor up to date. */
  _showFakedStatus() {
    const line = this._faked?.device
      ? this.shadowRoot.getElementById("faked-status")
      : null;
    if (line)
      line.textContent = fakedStatus(this._hass, this._tree, this._faked);
  }

  _openRenameZone(controller, index) {
    const sys = this._tree?.systems?.find((s) => s.id === controller);
    const zone = sys?.zones?.find((z) => z.index === index);
    if (!zone) return;
    this._renameZone = {
      controller,
      index,
      // Edit the schema `_name` only; HA name is the greyed placeholder.
      name: zone.name ?? "",
      nameNow: zone.name ?? "",
      haName: zoneHaName(this._hass, zone),
      schemaName: zone.name ?? "",
      busy: false,
      error: null,
    };
    this._render();
  }

  /** Name a controller or gateway (the schema `_name` of the device). */
  _openRenameDevice(deviceId) {
    const node = findDeviceNode(this._tree, deviceId);
    this._renameZone = {
      device: deviceId,
      // Edit the schema `_name` only; HA name is the greyed placeholder.
      name: node?.schema_name ?? "",
      nameNow: node?.schema_name ?? "",
      haName: node ? deviceHaName(this._hass, node) : "",
      schemaName: node?.schema_name ?? "",
      busy: false,
      error: null,
    };
    this._render();
  }

  _saveRenameZone() {
    const a = this._renameZone;
    if (!a || a.busy) return;
    // The name it started from: nothing to save, the schema stays.
    if (!this._nameChanged(a)) {
      this._renameZone = null;
      this._render();
      return;
    }
    if (a.device) {
      this._sendZoneChange({
        type: "ramses_extras/ramses_rf_ui/devices/name",
        device_id: a.device,
        name: a.name.trim(),
      });
      return;
    }
    // A blank name is allowed: it removes the schema `_name`, so the zone
    // goes back to its Home Assistant name.
    this._sendZoneChange({
      type: "ramses_extras/ramses_rf_ui/zones/rename",
      controller_id: a.controller,
      zone_idx: a.index,
      name: a.name.trim(),
    });
  }

  /** A button of the Gateways card: a ramses_cc action. */
  async _runGatewayAction(service) {
    const action = GATEWAY_ACTIONS.find((x) => x.service === service);
    if (!action || this._gatewayAction.busy) return;
    this._gatewayAction = { busy: service, note: null, error: null };
    this._render();
    const result = { busy: null, note: null, error: null };
    try {
      await this._hass.callService(DOMAIN, service, {});
      result.note = `${action.label}: ${action.done}`;
    } catch (err) {
      result.error = `${action.label}: ${errorText(err)}`;
    }
    this._gatewayAction = result;
    this._render();
    this._load();
  }

  /** Whether the name typed in the device dialog is not saved yet. */
  _nameDirty() {
    const a = this._assign;
    return Boolean(a) && this._nameChanged(a);
  }

  /**
   * Whether saving the typed name would change the schema. The edit
   * starts from the schema `_name` (empty when there is none), so a
   * blank left blank is a no-op, and clearing an existing name is a
   * change that removes it.
   */
  _nameChanged(a) {
    return a.name.trim() !== a.nameNow;
  }

  /**
   * The "Save name" button: only the schema `_name`. The dialog stays
   * open, with the zone and type as picked; RAMSES RF reloads.
   */
  _saveName() {
    const a = this._assign;
    if (!a || a.busy || !this._nameDirty()) return undefined;
    const name = a.name.trim();
    return this._sendZoneChange(
      {
        type: "ramses_extras/ramses_rf_ui/devices/name",
        device_id: a.device,
        name,
      },
      (dialog) => {
        dialog.name = name;
        dialog.nameNow = name;
        dialog.schemaName = name;
        dialog.note = name ? "Name saved." : "Name removed.";
        // Show it at once; the next load brings the same from the schema.
        const node = findDeviceNode(this._tree, dialog.device);
        if (node) node.schema_name = name;
      },
    );
  }

  /** Other changes wait for the name, which is saved on its own. */
  _nameFirst() {
    if (!this._nameDirty()) return false;
    this._assign.error = "Save the name first, or put it back.";
    this._render();
    return true;
  }

  _removeAssign() {
    const a = this._assign;
    if (!a || a.busy || this._nameFirst()) return;
    this._sendZoneChange({
      type: "ramses_extras/ramses_rf_ui/zones/remove",
      device_id: a.device,
    });
  }

  /** Take a dropped zone device out of its zone, after a confirmation. */
  _dropOnOther(deviceId) {
    const found = findZoneDevice(this._tree, deviceId);
    if (!found?.from) return;
    const index = found.from.split("|")[1];
    if (
      !confirm(
        `Take ${deviceId} out of zone ${index}? It moves to the orphans ` +
          "(orphans_heat) in the system schema, and RAMSES RF reloads. " +
          "Only the schema changes, not the controller or the device.",
      )
    )
      return;
    this._sendZoneChange({
      type: "ramses_extras/ramses_rf_ui/zones/remove",
      device_id: deviceId,
    });
  }

  /** Delete a zone after a confirmation; its devices become orphans. */
  _deleteZone(zoneId) {
    const [controller, index] = zoneId.split("|");
    if (
      !confirm(
        `Delete zone ${index} of ${controller}? Its devices move to the ` +
          "orphans (orphans_heat) in the system schema, and RAMSES RF " +
          "reloads. Only the schema changes: the controller and the " +
          "devices are not changed. The zone's own device stays in Home " +
          "Assistant: delete it there if you do not need it any more.",
      )
    )
      return;
    this._sendZoneChange({
      type: "ramses_extras/ramses_rf_ui/zones/delete",
      controller_id: controller,
      zone_idx: index,
    });
  }

  /** Swap two devices of a zone in its display order. */
  async _swapDevices(id, belowId) {
    const zone = (this._tree?.systems ?? [])
      .flatMap((s) => s.zones)
      .find((z) => z.devices.some((d) => d.id === id));
    if (!zone) return;
    const devices = [...zone.devices];
    const a = devices.findIndex((d) => d.id === id);
    const b = devices.findIndex((d) => d.id === belowId);
    if (b < 0) return;
    [devices[a], devices[b]] = [devices[b], devices[a]];
    // Shown at once; saved in Ramses Extras for every browser.
    zone.devices = devices;
    writeCachedTree(this._tree);
    this._treeNote = null;
    this._render();
    try {
      await this._hass.callWS({
        type: "ramses_extras/ramses_rf_ui/zones/device_order",
        zone_id: zone.id,
        order: sortableDevices(zone).map((d) => d.id),
      });
    } catch (err) {
      await this._orderNotSaved("device", err);
    }
  }

  /** Show the order as it still is, and why it was not saved. */
  async _orderNotSaved(what, err) {
    this._treeNote = `Could not save the ${what} order: ${errorText(err)}`;
    await this._load();
    this._render();
  }

  /** Move a zone in the display order: before `targetId`, or by `step`. */
  async _moveZone(zoneId, { targetId = null, step = 0 } = {}) {
    const sys = (this._tree?.systems ?? []).find((s) =>
      s.zones.some((z) => z.id === zoneId),
    );
    if (!sys) return;
    const zones = [...sys.zones];
    const from = zones.findIndex((z) => z.id === zoneId);
    const to = targetId ? zones.findIndex((z) => z.id === targetId) : from + step;
    if (to < 0 || to >= zones.length || to === from) return;
    const [moved] = zones.splice(from, 1);
    zones.splice(to, 0, moved);
    // Shown at once; saved in Ramses Extras for every browser.
    sys.zones = zones;
    writeCachedTree(this._tree);
    this._treeNote = null;
    this._render();
    try {
      await this._hass.callWS({
        type: "ramses_extras/ramses_rf_ui/zones/order",
        controller_id: sys.id,
        order: zones.map((z) => z.index),
      });
    } catch (err) {
      await this._orderNotSaved("zone", err);
    }
  }

  _bindFakedDialog(root) {
    const on = (selector, type, run) =>
      root.querySelector(selector)?.addEventListener(type, run);
    on("#faked-zone", "change", (e) => this._pickFakedPlace(e.target.value));
    on("#faked-type", "change", (e) => (this._faked.type = e.target.value));
    bindSourcePicker(root, (source) => this._pickFakedSource(source));
    on("#faked-name", "input", (e) => (this._faked.name = e.target.value));
    on("[data-faked-add]", "click", () => this._addFaked());
    on("[data-faked-bind]", "click", () => this._bindFaked());
    on("[data-faked-remove]", "click", () => this._removeFaked());
    on("[data-faked-restore]", "click", () => this._restoreFaked());
    on("[data-faked-forget]", "click", () => this._forgetRestorable());
  }

  _bindAssign(root) {
    const clearTargets = () =>
      root
        .querySelectorAll(".drop-target")
        .forEach((z) => z.classList.remove("drop-target"));
    root.querySelectorAll("[data-assign]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        this._openAssign(b.dataset.assign);
      }),
    );
    root.querySelectorAll("[data-edit-devices]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        const ids = zoneDeviceIds(this._tree, b.dataset.editDevices);
        if (ids.length) this._openAssign(ids[0], null, ids);
      }),
    );
    root.querySelectorAll("[data-add-zone]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        this._openAddZone(b.dataset.addZone);
      }),
    );
    root.querySelectorAll("[data-add-faked]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        this._openAddFaked(b.dataset.addFaked);
      }),
    );
    root.querySelectorAll("[data-restore-faked]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        this._openRestoreFaked(b.dataset.restoreFaked);
      }),
    );
    root.querySelectorAll("[data-faked]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        this._openFaked(b.dataset.faked);
      }),
    );
    root.querySelectorAll("[data-delete-zone]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        this._deleteZone(b.dataset.deleteZone);
      }),
    );
    root.querySelectorAll("[data-main-tcs]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        const ctl = b.dataset.mainTcs;
        if (
          !confirm(
            `Make ${ctl} the main controller? Devices that ramses_cc accepts ` +
              "from now on go under it. Only the schema changes, and " +
              "RAMSES RF reloads.",
          )
        )
          return;
        this._sendZoneChange({
          type: "ramses_extras/ramses_rf_ui/systems/main",
          controller_id: ctl,
        });
      }),
    );
    root.querySelectorAll("[data-zone-use-name]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        const [controller, index] = b.dataset.zoneUseName.split("|");
        this._sendZoneChange({
          type: "ramses_extras/ramses_rf_ui/zones/use_name",
          controller_id: controller,
          zone_idx: index,
        });
      }),
    );
    root.querySelectorAll("[data-rename-zone]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        const [controller, index] = b.dataset.renameZone.split("|");
        this._openRenameZone(controller, index);
      }),
    );
    root.querySelectorAll("[data-arrange]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        this._arrange = b.dataset.arrange || null;
        this._render();
      }),
    );
    root.querySelectorAll("[data-zone-move]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        this._moveZone(b.dataset.zoneMove, { step: Number(b.dataset.step) });
      }),
    );
    root.querySelectorAll("[data-swap]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        this._swapDevices(...b.dataset.swap.split("|"));
      }),
    );
    // What is dragged: a device or (arranging) a zone.
    const startDrag = (el, kind, id) => {
      el.addEventListener("dragstart", (e) => {
        e.stopPropagation();
        this._dragging = kind;
        this._dragId = id;
        e.dataTransfer.setData("text/plain", id);
        e.dataTransfer.effectAllowed = "move";
        el.classList.add("dragged");
        // Faded a moment later: the browser first copies the row as it is
        // for the picture under the mouse.
        setTimeout(() => {
          if (this._dragging) el.classList.add("lifted");
        });
      });
      el.addEventListener("dragend", () => {
        el.classList.remove("dragged", "lifted");
        this._dragging = false;
        clearTargets();
      });
    };
    root
      .querySelectorAll("[data-drag-device]")
      .forEach((el) => startDrag(el, "device", el.dataset.dragDevice));
    root
      .querySelectorAll("[data-drag-zone]")
      .forEach((el) => startDrag(el, "zone", el.dataset.dragZone));
    const dropTarget = (el, accepts, onDrop) => {
      el.addEventListener("dragover", (e) => {
        if (!accepts()) return;
        e.preventDefault();
        e.dataTransfer.dropEffect = "move";
        el.classList.add("drop-target");
      });
      el.addEventListener("dragleave", (e) => {
        if (!el.contains(e.relatedTarget)) el.classList.remove("drop-target");
      });
      el.addEventListener("drop", (e) => {
        if (!accepts()) return;
        e.preventDefault();
        e.stopPropagation();
        const kind = this._dragging;
        const id = this._dragId;
        this._dragging = false;
        clearTargets();
        onDrop(kind, id);
      });
    };
    root.querySelectorAll("[data-drop-zone]").forEach((zone) => {
      const zoneId = zone.dataset.dropZone;
      dropTarget(
        zone,
        () =>
          this._dragging === "device" ||
          (this._dragging === "zone" &&
            // Only among the zones of the same controller.
            zoneId.slice(0, zoneId.lastIndexOf("_")) ===
              String(this._dragId).slice(
                0,
                String(this._dragId).lastIndexOf("_"),
              )),
        (kind, id) => {
          if (kind === "zone") {
            this._moveZone(id, { targetId: zoneId });
            return;
          }
          // The zone id is "<controller>_<index>".
          const cut = zoneId.lastIndexOf("_");
          this._openAssign(
            id,
            `${zoneId.slice(0, cut)}|${zoneId.slice(cut + 1)}`,
          );
        },
      );
    });
    root.querySelectorAll("[data-drop-other]").forEach((section) =>
      dropTarget(
        section,
        () =>
          this._dragging === "device" &&
          Boolean(findZoneDevice(this._tree, this._dragId)?.from),
        (_kind, id) => this._dropOnOther(id),
      ),
    );
    root.getElementById("addzone-index")?.addEventListener("change", (e) => {
      this._addZone.index = e.target.value;
    });
    root.getElementById("addzone-class")?.addEventListener("change", (e) => {
      this._addZone.class = e.target.value;
    });
    root.getElementById("addzone-name")?.addEventListener("input", (e) => {
      this._addZone.name = e.target.value;
    });
    root.getElementById("renamezone-name")?.addEventListener("input", (e) => {
      this._renameZone.name = e.target.value;
    });
    root.getElementById("renamezone-name")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") this._saveRenameZone();
    });
    root
      .querySelectorAll(
        "[data-assign-cancel], [data-addzone-cancel], " +
          "[data-renamezone-cancel], [data-faked-cancel]",
      )
      .forEach((el) =>
        el.addEventListener("click", (e) => {
          // The overlay closes only on a click outside the dialog.
          if (e.target === el) this._closeDialog();
        }),
      );
    root
      .querySelector("[data-renamezone-save]")
      ?.addEventListener("click", () => this._saveRenameZone());
    root
      .querySelector("[data-addzone-save]")
      ?.addEventListener("click", () => this._saveAddZone());
    if (this._faked) this._bindFakedDialog(root);
    if (!this._assign) return;
    // Another device picked: the dialog starts over for that device, once
    // a name typed for this one is saved or put back.
    root.getElementById("assign-device")?.addEventListener("change", (e) => {
      if (this._nameFirst()) return;
      this._openAssign(e.target.value, null, this._assign.pick);
    });
    root.getElementById("assign-name")?.addEventListener("input", (e) => {
      this._assign.name = e.target.value;
      this._assign.note = null;
      root.querySelector(".ok-note")?.remove();
    });
    root
      .querySelector("[data-assign-name]")
      ?.addEventListener("click", () => this._saveName());
    // Another controller: its zones, starting on the first one to offer.
    root
      .getElementById("assign-controller")
      ?.addEventListener("change", (e) => {
        const a = this._assign;
        const dev = findZoneDevice(this._tree, a.device)?.dev;
        a.controller = e.target.value;
        a.zone = defaultZone(this._tree, a.controller, dev, a.from);
        this._render();
      });
    root.getElementById("assign-zone")?.addEventListener("change", (e) => {
      this._assign.zone = e.target.value;
    });
    root.getElementById("assign-type")?.addEventListener("change", (e) => {
      this._assign.type = e.target.value;
      this._render();
    });
    root
      .querySelector("[data-assign-save]")
      ?.addEventListener("click", () => this._saveAssign());
    root
      .querySelector("[data-assign-remove]")
      ?.addEventListener("click", () => this._removeAssign());
  }

  async _weakSignal(action, deviceId) {
    const def = WEAK_ACTIONS[action];
    if (!def) return;
    if (def.confirm && !confirm(def.confirm.replace("%s", deviceId))) return;
    this._busy.add(deviceId);
    this._render();
    try {
      const res = await this._write({
        type: "ramses_extras/ramses_rf_ui/health/weak_signal",
        device_id: deviceId,
        action,
      });
      this._error =
        action === "suppress" && !res?.suppressed
          ? `${deviceId} is not in the system schema, so its warnings ` +
            "cannot be suppressed: it was dismissed instead."
          : null;
    } catch (err) {
      this._error = `${def.label} ${deviceId}: ${errorText(err)}`;
    } finally {
      this._busy.delete(deviceId);
      await this._load();
    }
  }

  /** Stop reporting a silent device for some days. */
  async _keep(deviceId) {
    this._busy.add(deviceId);
    this._render();
    try {
      await this._write({
        type: "ramses_extras/ramses_rf_ui/health/keep",
        device_id: deviceId,
      });
      this._error = null;
    } catch (err) {
      this._error = `Keep ${deviceId}: ${errorText(err)}`;
    } finally {
      this._busy.delete(deviceId);
      await this._load();
    }
  }

  async _act(action, deviceId) {
    const def = ACTIONS[action];
    if (!def) return;
    // A gateway owner typed just before this click is saved first.
    if (this._ownerSaving) await this._ownerSaving;
    if (def.confirm && !confirm(def.confirm.replace("%s", deviceId))) return;
    // The owner typed, else the one the schema already has, else the
    // default. Not another owner's of a discarded device: it is ours now.
    const known = (this._data?.devices ?? []).find(
      (d) => d.device_id === deviceId,
    );
    const owner = (
      this._owners.get(deviceId) ||
      (known?.status !== "discarded" && known?.schema_owner) ||
      this._data?.owner ||
      ""
    ).trim();
    let setRoot = false;
    if (action === "accept" && owner) {
      const choice = this._askGatewayOwner(deviceId, owner);
      if (!choice) return;
      setRoot = choice.setRoot;
    }
    // ramses_cc can save the schema's own owner along with the accept.
    // Saved after it, RAMSES RF reloads and forgets every device that is
    // not accepted yet. A gateway needs that reload: ramses_cc cannot send
    // through it before.
    const withOwner =
      action === "accept" &&
      !deviceId.startsWith("18:") &&
      owner === this._data?.root_owner;
    this._busy.add(deviceId);
    this._render();
    try {
      if (def.service)
        await this._hass.callService(DOMAIN, def.service, {
          device_id: deviceId,
          ...(withOwner ? { owner } : {}),
        });
      this._error = null;
      this._owners.delete(deviceId);
      // As ramses_cc's review: the device gets the owner, by default
      // the schema's own.
      if (action === "accept" && owner)
        await this._saveOwner(deviceId, owner, setRoot);
      if (action === "forget" || (action === "remove" && known?.faked))
        await this._forgetFaked(deviceId);
    } catch (err) {
      this._error = `${def.label} ${deviceId}: ${errorText(err)}`;
    } finally {
      this._busy.delete(deviceId);
      await this._load();
    }
  }

  _anyBusy(devices) {
    return devices.some((d) => this._busy.has(d.device_id));
  }

  /**
   * Discard the new devices heard with a controller that is not ours,
   * and the controller when it is new too. It goes last: when one of them
   * fails, its button is still there.
   */
  async _notMine(ctlId) {
    if (this._ownerSaving) await this._ownerSaving;
    const devices = this._data?.devices ?? [];
    const found = newDevicesOf(devices, ctlId);
    const ctl = devices.find((d) => d.device_id === ctlId);
    const isNew = ctl?.status === "new";
    if (!found.length) return;
    // A second click, or one of them is being accepted.
    if (this._busy.has(ctlId) || this._anyBusy(found)) return;
    const list = found
      .map((d) =>
        [d.device_id, d.likely_type, this._nameOf(d.device_id) || d.name]
          .filter(Boolean)
          .join("  "),
      )
      .join("\n");
    if (
      !confirm(
        `Discard ${isNew ? `controller ${ctlId} and ` : ""}the ` +
          `${plural(found.length, "new device")} heard with ` +
          `${isNew ? "it" : `controller ${ctlId}`}?\n\n${list}\n\n` +
          `Check that none of them is yours. Devices you accepted do not ` +
          `change.`,
      )
    )
      return;
    const ids = [...found.map((d) => d.device_id), ...(isNew ? [ctlId] : [])];
    // The controller always, so none of its buttons can be pressed.
    const busy = new Set([...ids, ctlId]);
    for (const id of busy) this._busy.add(id);
    this._error = null;
    this._render();
    let at;
    try {
      for (at of ids) {
        await this._hass.callService(DOMAIN, ACTIONS.discard.service, {
          device_id: at,
        });
        this._owners.delete(at);
      }
    } catch (err) {
      this._error = `Not mine ${at}: ${errorText(err)}`;
    } finally {
      for (const id of busy) this._busy.delete(id);
      await this._load();
    }
  }

  /** Put an owner name on a device in the schema (`_owner`). */
  async _saveOwner(deviceId, owner, setRoot = false) {
    try {
      await this._write({
        type: "ramses_extras/ramses_rf_ui/devices/owner",
        device_id: deviceId,
        owner,
        set_root: setRoot,
      });
    } catch (err) {
      this._error = `Owner of ${deviceId}: ${errorText(err)}`;
    }
  }

  /**
   * Ask what to do with a gateway owner that ramses_cc would treat as
   * another owner's: such a gateway is left out of the gateway pool,
   * and if it is the only one, ramses_cc has no radio and the scan sees
   * no devices. Offers to make the name the schema's own owner too.
   * Returns null to cancel, else whether to set the schema's owner.
   */
  _askGatewayOwner(deviceId, name) {
    const stay = { setRoot: false };
    const root = this._data?.root_owner;
    if (!deviceId.startsWith("18:") || !root || name === root) return stay;
    const devices = this._data?.devices ?? [];
    if (
      confirm(
        `The owner "${name}" is not the schema's own owner ("${root}"), ` +
          `so ramses_cc would treat gateway ${deviceId} as another owner's.\n\n` +
          `Also set the schema's own owner to "${name}"? Devices with ` +
          `"${root}" get "${name}" too, and the gateway stays in the pool.`,
      )
    )
      return { setRoot: true };
    const others = devices.some(
      (d) =>
        d.device_id.startsWith("18:") &&
        d.device_id !== deviceId &&
        d.in_schema &&
        d.schema_owner === root,
    );
    const alone = others
      ? ""
      : " It is the only gateway with the schema's owner: ramses_cc " +
        "would have no radio and the scan would see no devices.";
    return confirm(
      `Keep the schema's own owner "${root}" and give ${deviceId} the ` +
        `owner "${name}" anyway? ramses_cc then leaves it out of the ` +
        `gateway pool.${alone}`,
    )
      ? stay
      : null;
  }

  /**
   * The gateways ramses_cc treats as another owner's, and so does not
   * use. Red and always there when it leaves no gateway: no device is
   * detected then. With another gateway it can be a neighbour's, which
   * is fine: a calm note that can be dismissed.
   */
  _foreignNotice() {
    const data = this._data ?? {};
    return (data.foreign_gateways ?? [])
      .filter(
        (g) =>
          !data.other_gateway || !this._foreignDismissed.has(foreignKey(g)),
      )
      .map((g) => this._foreignNote(g, Boolean(data.other_gateway)))
      .join("");
  }

  /** The note for one gateway; `calm` when there is another gateway. */
  _foreignNote(g, calm) {
    const root = this._data.root_owner;
    const id = esc(g.id);
    const owner = esc(g.owner);
    const all = (this._data.adoptable_owners ?? []).includes(g.owner);
    // Each button is explained where it is offered, and only there.
    const button = (attr, text) =>
      `<button class="act" ${attr}="${id}" data-name="${owner}">${text}</button>`;
    const buttons = !this._hass?.user?.is_admin
      ? []
      : [
          all &&
            button("data-owner-for-all", `Use "${owner}" for the whole schema`),
          button("data-gateway-mine", "Use this gateway as mine"),
          calm && button("data-dismiss-foreign", "Dismiss"),
        ].filter(Boolean);
    return `<div class="${calm ? "note heads-up" : "error"} foreign">
      <div><b>Gateway ${id} is not used${
        calm ? "" : ", and there is no other gateway"
      }.</b> Its owner is "${owner}" and the schema's own owner is
      "${esc(root)}", so ramses_cc takes it for another owner's.${
        calm
          ? " If it is a neighbour's, there is nothing to do."
          : " No devices are detected without a gateway of your own."
      }${
        all
          ? ` Other devices have the owner "${owner}" too, and none has
              "${esc(root)}": if they are yours, use "${owner}" for the whole
              schema.`
          : ""
      }</div>
      ${buttons.length ? `<div class="acts">${buttons.join("")}</div>` : ""}
    </div>`;
  }

  /** Give a gateway the schema's own owner, so it is used again. */
  async _useGateway(deviceId, owner) {
    const root = this._data.root_owner;
    if (
      !confirm(
        `Use gateway ${deviceId} as yours? Its owner changes from ` +
          `"${owner}" to "${root}", and nothing else.\n\n` +
          `Do not do this with a neighbour's gateway.`,
      )
    )
      return;
    await this._saveForeign(deviceId, root, false);
  }

  /** Make a gateway's owner the whole schema's. */
  async _useOwnerForAll(deviceId, owner) {
    const root = this._data.root_owner;
    if (
      !confirm(
        `Change the owner of the whole schema from "${root}" to ` +
          `"${owner}"?\n\nAll devices with the owner "${owner}" are then ` +
          `yours, and gateway ${deviceId} is used. Do not do this when ` +
          `"${owner}" is a neighbour.`,
      )
    )
      return;
    await this._saveForeign(deviceId, owner, true);
  }

  async _saveForeign(deviceId, owner, setRoot) {
    this._error = null;
    await this._saveOwner(deviceId, owner, setRoot);
    await this._load();
  }

  /** Hide the note of a gateway, until it gets another owner. */
  _dismissForeign(id, owner) {
    this._foreignDismissed.add(foreignKey({ id, owner }));
    writeDismissed(FOREIGN_DISMISSED_KEY, this._foreignDismissed);
  }

  /**
   * A dismissal ends when the gateway gets another owner or is gone, so
   * the note shows when it happens again. Not while the scan is off: the
   * gateways are not known then.
   */
  _forgetForeign() {
    const gateways = this._data?.foreign_gateways;
    if (!gateways || !this._foreignDismissed.size) return;
    const now = new Set(gateways.map(foreignKey));
    let changed = false;
    for (const key of this._foreignDismissed)
      if (!now.has(key))
        changed = this._foreignDismissed.delete(key) || changed;
    if (changed) writeDismissed(FOREIGN_DISMISSED_KEY, this._foreignDismissed);
  }

  /**
   * Save the owner typed in a gateway's box, when it is left (click
   * elsewhere, another button, Enter). The row is not redrawn before
   * the save is done, so the click on another button still lands.
   */
  _commitOwner(deviceId, value) {
    const name = value.trim();
    const dev = (this._data?.devices ?? []).find((d) => d.device_id === deviceId);
    const now = dev?.schema_owner ?? this._data?.owner;
    if (!name || name === now || this._busy.has(deviceId)) {
      this._render();
      return null;
    }
    const choice = this._askGatewayOwner(deviceId, name);
    if (!choice) {
      this._render();
      return null;
    }
    this._error = null;
    this._ownerSaving = (async () => {
      await this._saveOwner(deviceId, name, choice.setRoot);
      await this._load();
      this._ownerSaving = null;
    })();
    return this._ownerSaving;
  }

  /**
   * A device's name: the schema's, else the one Home Assistant has for
   * it, found the same way as on Home.
   */
  _nameOf(id) {
    return (
      this._tree?.device_names?.[id] ||
      deviceHaName(
        this._hass,
        findDeviceNode(this._tree, id) ?? { id, entities: [] },
      )
    );
  }

  _devices() {
    const q = this._search.trim().toLowerCase();
    return this._managed().filter((d) => {
      if (this._filter === "problems") {
        if (!problems(d).length) return false;
      } else if (this._filter !== "all" && d.status !== this._filter)
        return false;
      if (!q) return true;
      return [
        d.device_id,
        this._nameOf(d.device_id) || d.name,
        d.likely_type,
        boundTo(d).id,
        d.was_faked,
        d.owner,
      ]
        .filter(Boolean)
        .some((v) => String(v).toLowerCase().includes(q));
    });
  }

  /**
   * The order on Devices: the new ones first, as they wait for Accept, then
   * the others, both by type and by name. One without a type or a name comes
   * after those with one.
   */
  _inOrder(devices) {
    const text = (a, b) => !a - !b || byText(a, b);
    return devices
      .map((d) => ({
        d,
        waits: d.status === "new",
        type: d.likely_type || "",
        name: this._nameOf(d.device_id) || "",
      }))
      .sort(
        (a, b) =>
          b.waits - a.waits || text(a.type, b.type) || text(a.name, b.name),
      )
      .map(({ d }) => d);
  }

  /** The devices of the page Devices. */
  _managed() {
    return this._data?.devices ?? [];
  }

  _counts() {
    const counts = { all: 0, problems: 0 };
    for (const d of this._managed()) {
      counts.all += 1;
      if (problems(d).length) counts.problems += 1;
      counts[d.status] = (counts[d.status] || 0) + 1;
    }
    return counts;
  }

  /**
   * How many new devices wait for Accept. Not one whose owner was
   * corrected here: ramses_cc accepts that one by itself (see
   * _ownerFixedIds).
   */
  _toAccept() {
    return this._managed().filter(
      (d) =>
        d.status === "new" &&
        !(d.in_schema && this._ownerFixed.has(d.device_id)),
    ).length;
  }

  /** The badge on Devices: the new ones, or nothing. */
  _acceptBadge() {
    const n = this._toAccept();
    if (!n) return "";
    const text = `${n} new device${n === 1 ? "" : "s"} to accept`;
    return ` <span class="to-accept" role="img" title="${text}" aria-label="${text}"><svg
      viewBox="0 0 24 24" aria-hidden="true"><path d="${BELL_PATH}"/></svg>${n}</span>`;
  }

  /**
   * Heads-up for a device that has the right owner again. ramses_cc
   * corrects its status later, one step at each check: removed, new,
   * accepted. Accept is not the way: it places the device anew, where
   * the scan has it. A new device is only named when its owner was
   * picked here: any other one does need Accept.
   */
  _ownerFixedIds() {
    const root = this._data?.root_owner;
    return (this._data?.devices ?? [])
      .filter(
        (d) =>
          d.in_schema &&
          d.schema_owner === root &&
          !d.device_id.startsWith("18:") &&
          (d.status === "removed" ||
            (d.status === "new" && this._ownerFixed.has(d.device_id))) &&
          !this._ownerDismissed.has(d.device_id),
      )
      .map((d) => d.device_id);
  }

  /** Hide the heads-up for the devices it names; others still show it. */
  _dismissOwnerNote() {
    for (const id of this._ownerFixedIds()) this._ownerDismissed.add(id);
    writeDismissed(DISMISSED_KEY, this._ownerDismissed);
  }

  /**
   * A dismissal ends when the device is accepted again or gets another
   * owner, so a later correction shows the heads-up again.
   */
  _forgetDismissed() {
    if (!this._ownerDismissed.size) return;
    const root = this._data?.root_owner;
    let changed = false;
    for (const d of this._data?.devices ?? [])
      if (d.status === "accepted" || d.schema_owner !== root)
        changed = this._ownerDismissed.delete(d.device_id) || changed;
    if (changed) writeDismissed(DISMISSED_KEY, this._ownerDismissed);
  }

  /** The faked sensors that nothing reports any more. */
  _lostFaked() {
    return (this._tree?.faked_restorable ?? []).filter((s) => s.lost);
  }

  /** Hide the alert for those it names, until they are lost again. */
  _dismissLostNote() {
    this._lostDismissed = new Set(this._lostFaked().map((s) => s.id));
    writeDismissed(LOST_DISMISSED_KEY, this._lostDismissed);
  }

  /** One that is back can get lost again: then the alert shows again. */
  _forgetLostDismissed() {
    const lost = this._lostFaked().map((s) => s.id);
    const kept = [...this._lostDismissed].filter((id) => lost.includes(id));
    if (kept.length === this._lostDismissed.size) return;
    this._lostDismissed = new Set(kept);
    writeDismissed(LOST_DISMISSED_KEY, this._lostDismissed);
  }

  /** Where Sync topology is: a heads-up can be read elsewhere. */
  get _syncPlace() {
    return "on the gateway (HGI)";
  }

  /** Where the list of the devices is, when it is not the open one. */
  get _devicesPlace() {
    return "in the Devices tab";
  }

  /** The alert for lost faked sensors, or nothing without one. */
  _lostFakedNote() {
    const lost = this._lostFaked().filter((s) => !this._lostDismissed.has(s.id));
    if (!lost.length) return "";
    const list = lost
      .map(
        (s) =>
          `<li>${goneFaked(s, "last seen in")} of <span class="mono">${esc(
            s.zone.split("_")[0],
          )}</span></li>`,
      )
      .join("");
    return `<div class="note heads-up lost-faked" role="alert"><div>
      <strong>Faked sensor lost</strong><ul>${list}</ul>
      Not in the system schema, and not reported for a month: nothing sends
      its temperature. If the controller still has it, press <b>Sync
      topology</b> ${this._syncPlace}: once it is reported, you can restore
      it. Else use <b>Forget</b>${
        this._tab === "devices" ? "" : ` ${this._devicesPlace}`
      }.</div>
      <button class="act" data-dismiss-lost-note
        title="Hide this. The sensor is not forgotten.">Dismiss</button>
    </div>`;
  }

  /** The faked sensors whose zone is back, but that are not detected yet. */
  _missingFaked() {
    return (this._tree?.faked_restorable ?? []).filter((s) => s.missing);
  }

  /**
   * The heads-up for a controller with a zone that is back, but without
   * the faked sensor it had, or nothing. It stays until the user says that
   * the controller was power cycled, or the sensor is detected.
   */
  _powerCycleNote(ctl) {
    const missing = this._missingFaked().filter((s) =>
      s.zone.startsWith(`${ctl}_`),
    );
    if (!missing.length) return "";
    const list = missing
      .map(
        (s) =>
          `<li>${goneFaked(s, "in")} <button class="act" data-action="forget"
            data-id="${esc(s.id)}" ${this._busy.has(s.id) ? "disabled" : ""}>Forget</button></li>`,
      )
      .join("");
    return `<div class="note heads-up missing-faked" role="alert"><div>
      <strong>Please power cycle this controller, to have its faked
      ${missing.length > 1 ? "sensors" : "sensor"} detected again:</strong>
      <ul>${list}</ul>
      The zone is back in the system schema, but the sensor is not. It usually
      is detected after a power cycle: then use <b>Restore faked</b> ${
        this._tab === "devices"
          ? "on its line"
          : "in its zone or under Other devices"
      }. If the controller no longer has it, use <b>Forget</b> above.</div>
      <button class="act" data-power-cycled="${esc(ctl)}" ${
        this._busy.has(ctl) ? "disabled" : ""
      }>I have power cycled my controller</button>
    </div>`;
  }

  /** Do not ask to power cycle this controller any more. */
  async _powerCycled(ctl) {
    this._busy.add(ctl);
    this._render();
    try {
      await this._write({
        type: "ramses_extras/ramses_rf_ui/faked/power_cycled",
        controller_id: ctl,
      });
      this._error = null;
    } catch (err) {
      this._error = `Controller ${ctl}: ${errorText(err)}`;
    } finally {
      this._busy.delete(ctl);
      await this._load();
    }
  }

  /**
   * New devices of a controller that is not ours: a valve can be heard
   * hours after its controller was discarded. For each such controller a
   * note, with a button to discard them too.
   */
  _strangersNote() {
    const devices = this._data?.devices ?? [];
    const root = this._data?.root_owner;
    return devices
      .filter(isController)
      .map((ctl) => {
        const foreign =
          ctl.in_schema && ctl.schema_owner && ctl.schema_owner !== root;
        if (!foreign && ctl.status !== "discarded") return "";
        const found = newDevicesOf(devices, ctl.device_id);
        if (!found.length) return "";
        const ids = found.map((d) => esc(d.device_id));
        const off = this._anyBusy([ctl, ...found]) ? "disabled" : "";
        const id = esc(ctl.device_id);
        return `<div class="note heads-up strangers"><div><strong>Not
          yours?</strong> ${plural(ids.length, "new device")} heard with
          controller <span class="mono">${id}</span>, which ${
            foreign ? "is another owner's" : "you discarded"
          }: <span class="mono">${ids.join(", ")}</span>.</div>
          <button class="act" data-not-mine="${id}" ${off}>Not mine</button></div>`;
      })
      .join("");
  }

  /** The heads-up itself, or nothing when no device needs it. */
  _ownerFixedNote() {
    const ids = this._ownerFixedIds();
    if (!ids.length) return "";
    return `<div class="note heads-up"><div><strong>Owner saved, status not updated
      yet:</strong> <span class="mono">${ids.map(esc).join(", ")}</span>.
      ramses_cc corrects the status in two steps: removed → new → accepted.
      Press <b>Sync topology</b> ${this._syncPlace} <b>twice</b>, or wait
      about 10 minutes. <b>Do not press Accept or Discard</b> meanwhile:
      Accept can move the device to another zone, and Discard removes it
      from the schema.<br>In some cases the status is never corrected, for
      example when ramses_cc has no scan data of the device. This note then
      stays: press <b>Dismiss</b>.</div>
      <button class="act" data-dismiss-owner-note
        title="Hide this. It shows again for another device.">Dismiss</button>
    </div>`;
  }

  /**
   * Owner of a device. A gateway (18:) takes any name: a field when
   * new, an edit button once in the schema. Any other device only takes
   * the owner of a gateway: a list with several, or when its owner is
   * missing or not one of them, else fixed.
   */
  _ownerCell(d, block) {
    const root = this._data?.owner ?? "me";
    const owners = this._data?.owners ?? [root];
    const id = esc(d.device_id);
    const gateway = d.device_id.startsWith("18:");
    const busy = this._busy.has(d.device_id) ? "disabled" : "";
    // The owner is a gateway's own, so a gateway (HGI) can always be
    // given one — that is how it is accepted. Every other device can
    // only have an owner edited once a gateway is accepted.
    const hgiAccepted = !!this._data?.accepted?.hgi;
    if (!gateway && !hgiAccepted)
      return `<span class="muted" title="${this._gatewayFirst}">–</span>`;
    // The owner it has is always in the list, also when it is not a
    // gateway's; with none, a "–" is shown that cannot be picked.
    const choose = (attr, picked) =>
      `<select class="owner-in" ${attr}="${id}" ${busy}
        title="Owner of a gateway. Another owner marks the device as another owner's, and ramses_cc blocks it.">${
          picked ? "" : '<option value="" selected disabled>–</option>'
        }${[...new Set([...owners, ...(picked ? [picked] : [])])]
          .map(
            (o) =>
              `<option value="${esc(o)}" ${o === picked ? "selected" : ""}>${esc(o)}</option>`,
          )
          .join("")}</select>`;
    if (d.status === "new" && !block && !d.in_schema) {
      if (gateway)
        return `<input class="owner-in" data-owner="${id}" size="8"
          placeholder="${esc(root)}" value="${esc(this._owners.get(d.device_id) ?? "")}"
          title="Owner when accepted. Empty: ${esc(root)}. A name other than the schema's own owner marks it as another owner's gateway.">`;
      if (owners.length > 1)
        return choose("data-owner", this._owners.get(d.device_id) ?? root);
      return esc(root);
    }
    if (!d.in_schema) return "–";
    const own = d.schema_owner;
    // A gateway in the schema: always a box with its current owner
    // (or the default); leaving the box saves it.
    if (gateway)
      return `<input class="owner-in" data-owner-edit="${id}" size="8" ${busy}
        value="${esc(this._owners.get(d.device_id) ?? own ?? root)}"
        title="Owner of this gateway. Click elsewhere or press Enter to save, Escape to undo. A name other than the schema's own owner marks it as another owner's gateway.">${
          own && own !== root
            ? ' <span class="chip off" title="Another owner: ramses_cc blocks it">other</span>'
            : ""
        }`;
    // A missing owner is not offered on a new device: Accept sets it.
    const wrong = own ? !owners.includes(own) : d.status !== "new";
    // While it is saved: the one picked, not yet in the schema.
    if (owners.length > 1 || wrong)
      return choose(
        "data-set-owner",
        (busy && this._owners.get(d.device_id)) || own,
      );
    return own ? esc(own) : '<span class="muted">–</span>';
  }

  /** What can be done with a device; `block`: why it cannot be accepted. */
  _actionButtons(d, block) {
    const busy = this._busy.has(d.device_id);
    return actionsFor(d)
      .map((a) => {
        const off = busy || (a === "accept" && block);
        return `<button class="act ${a}" data-action="${a}" data-id="${esc(
          d.device_id,
        )}" ${off ? "disabled" : ""} ${
          a === "accept" && block ? `title="${esc(block)}"` : ""
        }>${ACTIONS[a].label}</button>`;
      })
      .join("");
  }

  /** Its health problems, but those in `not`. */
  _problemChips(d, not = []) {
    return problems(d)
      .filter(([label]) => !not.includes(label))
      .map(
        ([label, detail]) =>
          `<span class="chip warn" title="${esc(detail)}">${esc(label)}</span>`,
      )
      .join("");
  }

  /** For a silent device: stop reporting it for some days. */
  _keepButton(d) {
    if (!this._data?.can_keep || !canBeKept(d)) return "";
    return `<button class="act keep" data-keep="${esc(d.device_id)}" title="${
      "Leave it in the schema, and do not report it as not seen for 7 days"
    }">Keep</button>`;
  }

  /** What can be done about a warning for a weak signal. */
  _weakButtons(d) {
    if (!weakSignal(d)) return "";
    const off = this._busy.has(d.device_id) ? "disabled" : "";
    return Object.entries(WEAK_ACTIONS)
      .map(
        ([a, def]) =>
          `<button class="act weak" data-weak="${a}" data-id="${esc(
            d.device_id,
          )}" title="${esc(def.title)}" ${off}>${def.label}</button>`,
      )
      .join("");
  }

  _renderRow(d) {
    const busy = this._busy.has(d.device_id);
    // Accepting is in order: gateway, controller, heating devices.
    const block = acceptBlock(d, this._data, this._gatewayFirst);
    const buttons = this._actionButtons(d, block);
    // Of a controller that is a neighbour's: its devices are too.
    const its =
      d.status === "new" && isController(d)
        ? newDevicesOf(this._data?.devices ?? [], d.device_id)
        : [];
    const notMine = its.length
      ? `<button class="act discard" data-not-mine="${esc(d.device_id)}"
          ${this._anyBusy(its) ? "disabled" : ""}
          title="Discard it, and the ${plural(its.length, "new device")} heard with it">Not mine</button>`
      : "";
    // What a faked sensor sends, as on Home. One to restore may not be
    // on Home (yet): the controller did not report it.
    const dev = {
      id: d.device_id,
      was_faked: d.was_faked,
      restorable: d.restorable,
      ...findDeviceNode(this._tree, d.device_id),
      faked: d.faked,
    };
    const restore = d.restorable ? restoreButton(dev, "act") : "";
    // What a device waits for is next to its status, the rest is at the
    // end of the row.
    const waits = canAccept(d);
    const decide =
      waits || restore
        ? `<span class="decide">${restore}${
            waits ? (busy ? "…" : buttons + notMine) : ""
          }</span>${
            waits && block ? `<div class="muted">${esc(block)}</div>` : ""
          }`
        : neverSent(d)
          ? `<div class="muted">It never sent anything: it can be accepted once
              it does. To take it off the list: ${gear()} → Clear cache → Clear
              discovery state.</div>`
          : "";
    const name = this._nameOf(d.device_id) || d.name;
    const note = this._powerCycleNote(d.device_id);
    return `
      <tr ${note ? 'class="noted"' : ""}>
        <td>${
          name
            ? `<div class="dev-name">${esc(name)}</div>
               <div class="mono muted">${esc(d.device_id)}</div>`
            : `<span class="mono">${esc(d.device_id)}</span>`
        }</td>
        <td title="${esc(
          d.codes_seen?.length ? `Codes seen: ${d.codes_seen.join(", ")}` : "",
        )}">${esc(d.likely_type || "?")}
          <span class="muted">${esc(d.confidence || "")}</span>${
            d.is_battery ? ' <span class="muted" title="Battery device">🔋</span>' : ""
          }</td>
        <td><span class="chip ${esc(d.status)}">${esc(d.status)}</span>
          ${
            d.enabled || d.status === "new" || d.status === "discarded"
              ? ""
              : '<span class="chip off">disabled</span>'
          }
          ${fakedMark(this._hass, dev, true)}
          ${
            // "Lost" is already shown as the status chip.
            this._problemChips(d, ["Lost"])
          }
          ${decide}</td>
        ${boundCell(d)}
        <td>${this._ownerCell(d, block)}</td>
        ${rssiCell(d)}
        <td class="${isSilent(d) ? "silent" : ""}" title="Packets: ${esc(
          d.source_count ?? 0,
        )} sent, ${esc(
          d.destination_count ?? 0,
        )} received">${ago(d.last_seen)}</td>
        <td class="actions">${
          busy
            ? waits
              ? ""
              : "…"
            : this._keepButton(d) +
              this._weakButtons(d) +
              (waits ? "" : buttons)
        }</td>
      </tr>${note ? `<tr><td class="row-note" colspan="8">${note}</td></tr>` : ""}`;
  }

  /** Which devices to look at, and the search box. */
  _renderFilters() {
    const counts = this._counts();
    return `<div class="filters">${FILTERS.map(
      (s) =>
        `<button class="filter ${
          this._filter === s ? "on" : ""
        }" data-filter="${s}">${s} <span>${counts[s] || 0}</span></button>`,
    ).join("")}
      <input id="search" type="search" placeholder="Search name, id, type…"
        value="${esc(this._search)}"></div>`;
  }

  /** The devices the scan found, as filtered. */
  _renderList() {
    if (!this._data)
      return this._loadError ? "" : `<p class="empty">Loading…</p>`;
    if (!this._data.scan_enabled)
      return `<p class="empty">The passive device scan is off. Turn it on
        in ${gear()} → Advanced features.</p>`;
    const devices = this._inOrder(this._devices());
    if (!devices.length)
      return `<p class="empty">${
        this._filter === "problems" ? "No health problems. 🎉" : "No devices."
      }</p>`;
    return `
        <div class="table-wrap"><table>
          <thead><tr>
            <th>Device</th><th>Type</th><th>Status</th><th>Bound to</th>
            <th>Owner</th><th class="num">RSSI</th><th>Last seen</th><th></th>
          </tr></thead>
          <tbody>${devices.map((d) => this._renderRow(d)).join("")}</tbody>
        </table></div>`;
  }

  /**
   * The Ventilation tab: the fan overview, or the zoomed fan card inline
   * on a narrow view; on a wide one the zoom is an overlay on the
   * overview.
   */
  _ventilationBody() {
    const zoomed = this._zoomedFan();
    if (zoomed && this._narrow) {
      return fanZoomView(this._hass, zoomed, { narrow: true });
    }
    return (
      renderVentilation(
        this._hass,
        this._tree,
        this._treeError,
        this._fan,
        {
          editable: Boolean(this._hass?.user?.is_admin),
          zoomEnabled: Boolean(this._tree?.ventilation_card),
          phoneColumns: this._phoneColumns,
        },
      ) + (zoomed ? fanZoomView(this._hass, zoomed) : "")
    );
  }


  /** The start of the header: the menu button and the title. */
  _renderTitle() {
    return `${
      this._narrow
        ? '<button class="icon" id="menu" title="Menu">☰</button>'
        : ""
    }
        <h1>${this._title}</h1>`;
  }

  /** The page of the settings: its content is put in the slot. */
  _settingsPage() {
    return '<div id="settings-slot"></div>';
  }

  _bindTabs(el) {
    el.querySelectorAll("[data-tab]").forEach((b) =>
      b.addEventListener("click", () =>
        this._leave(() => this._setTab(b.dataset.tab)),
      ),
    );
  }

  _render(onlyIfNew = false) {
    if (!this.shadowRoot) return;
    // A tab the tree no longer has anything for is left for the first
    // one that is shown. The settings are no tab: the gear opens them.
    // Not before there is a tree: a link can be to the ventilation.
    const visibleTabs = this._visibleTabs();
    if (
      this._tree &&
      this._tab !== "settings" &&
      !visibleTabs.includes(this._tab) &&
      this._tabsSettled
    )
      this._tab = visibleTabs[0];
    // A fan that is no longer in the tree cannot stay zoomed in.
    if (
      this._zoomFan &&
      this._tree &&
      (!this._zoomedFan() || !this._ventilationCard())
    )
      this._dropZoom();

    const settings = this._inSettings;
    const home = this._tab === "home";
    const vent = this._tab === "ventilation";
    const treeTab = TREE_TABS.includes(this._tab);

    const errors = [this._treeNote, treeTab ? null : this._loadError, this._error]
      .filter(Boolean)
      .map((text) => `<div class="error">${esc(text)}</div>`)
      .join("");
    const waiting = this._wait.waiting ? RELOAD_NOTE : "";
    const own = this._ownPage(waiting + errors);

    // Keep focus and caret in the search box across re-renders.
    const active = this.shadowRoot.activeElement;
    const caret = active?.id === "search" ? active.selectionStart : null;

    const html = `
      <header>
        ${this._renderTitle()}
        <span class="spacer"></span>
        <button class="icon" id="refresh" title="Refresh now" aria-label="Refresh now"><svg
          viewBox="0 0 24 24" aria-hidden="true"><path d="${REFRESH_PATH}"/></svg></button>
        <select id="refresh-every" aria-label="Automatic refresh"
          title="How often this page refreshes by itself">${REFRESH_EVERY.map(
            ([s, text]) =>
              `<option value="${s}" ${
                s === this._refreshEvery ? "selected" : ""
              }>${text}</option>`,
          ).join("")}</select>
        <button class="icon ${settings ? "on" : ""}" id="open-settings"
          data-tab="settings" aria-label="Settings"
          title="${settings ? "Close the settings" : "Settings"}"
          aria-pressed="${settings}"><svg viewBox="0 0 24 24"
          aria-hidden="true"><path d="${COG_PATH}"/></svg></button>
      </header>
      ${this._renderTabs()}
      <main>
        ${
          settings || own !== null
            ? settings
              ? this._settingsPage()
              : own
            : home
              ? waiting +
                this._foreignNotice() +
                this._lostFakedNote() +
                errors +
                renderHome(
                  this._hass,
                  this._tree,
                  this._treeError,
                  this._system,
                  {
                    editable: Boolean(this._hass?.user?.is_admin),
                    noteOf: (ctl) => this._powerCycleNote(ctl),
                    missingIn: this._missingFaked().map((s) => s.zone),
                    assign: this._assign,
                    addZone: this._addZone,
                    faked: this._faked,
                    arrange: this._arrange,
                    reloading: this._wait.waiting,
                    learned: this._learned,
                    phoneColumns: this._phoneColumns,
                    phoneColumnsToggle: true,
                    gateways: false,
                    ventilation: false,
                  },
                )
              : vent
                ? waiting +
                  errors +
                  this._ventilationBody()
                : `${waiting}${this._foreignNotice()}${this._lostFakedNote()}${this._ownerFixedNote()}${this._strangersNote()}${
                      this._counts().new ? ACCEPT_NOTE : ""
                    }
        ${errors}
        ${this._renderFilters()}
        ${this._renderList()}
        ${this._faked ? fakedDialog(this._hass, this._tree, this._faked) : ""}`
        }
        ${this._renameZone ? renameZoneDialog(this._tree, this._renameZone) : ""}
      </main>`;
    // What is scrolled sideways on a phone stays where it is: the tabs, and
    // the list of the devices.
    const wide = ["nav", ".table-wrap"].map((sel) => [
      sel,
      this.shadowRoot.querySelector(sel)?.scrollLeft,
    ]);
    const drawn = this._drawer.draw(this.shadowRoot, html, onlyIfNew);
    this._lights.update(this._hass);
    if (!drawn) return;
    this._turn.show(this.shadowRoot);
    for (const [sel, left] of wide) {
      const el = left ? this.shadowRoot.querySelector(sel) : null;
      if (el) el.scrollLeft = left;
    }

    if (settings) {
      // The blue gear does not show on a header of the same blue.
      const gear = this.shadowRoot.getElementById("open-settings");
      const { color } = window.getComputedStyle(gear);
      const header = window.getComputedStyle(gear.parentElement).backgroundColor;
      gear.classList.toggle("on-blue", color === header);
      const view = this._openSettings;
      this.shadowRoot.getElementById("settings-slot").append(view.el);
      view.show();
    }

    // The zoomed fan card is moved into the drawn slot, not replaced.
    if (this._zoomFan) this._mountZoomCard();
    if (this._tab === "ventilation-cards") this._mountInlineFanCards();
    this._pruneFanCards();
    const ventilationCard = this._ventilationCard();
    if (
      this._tab === "ventilation-cards" &&
      ventilationCard &&
      !customElements.get(ventilationCard.element)
    )
      this._loadFanCardModule().then(() => this._mountInlineFanCards());

    if (caret !== null) {
      const input = this.shadowRoot.getElementById("search");
      input.focus();
      input.setSelectionRange(caret, caret);
    }
    this._bind();
  }

  /** What can be done with a device in a row, and with the gateways. */
  _bindRow(root) {
    root
      .querySelectorAll("[data-weak]")
      .forEach((b) =>
        b.addEventListener("click", () =>
          this._weakSignal(b.dataset.weak, b.dataset.id),
        ),
      );
    root
      .querySelectorAll("[data-keep]")
      .forEach((b) =>
        b.addEventListener("click", () => this._keep(b.dataset.keep)),
      );
    root.querySelectorAll("[data-more-info], [data-device]").forEach((el) =>
      el.addEventListener("click", (e) => {
        e.stopPropagation();
        openItem(this, this._hass, el);
      }),
    );
    root
      .querySelectorAll("[data-action]")
      .forEach((b) =>
        b.addEventListener("click", () =>
          this._act(b.dataset.action, b.dataset.id),
        ),
      );
    root.querySelectorAll("[data-rename-device]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        this._openRenameDevice(b.dataset.renameDevice);
      }),
    );
    root.querySelectorAll("[data-gateway-action]").forEach((b) =>
      b.addEventListener("click", () =>
        this._runGatewayAction(b.dataset.gatewayAction),
      ),
    );
    root.querySelectorAll("[data-owner]").forEach((i) =>
      ["input", "change"].forEach((ev) =>
        i.addEventListener(ev, () => this._owners.set(i.dataset.owner, i.value)),
      ),
    );
    root.querySelectorAll("[data-owner-edit]").forEach((i) => {
      i.addEventListener("input", () =>
        this._owners.set(i.dataset.ownerEdit, i.value),
      );
      i.addEventListener("change", () => {
        // After Enter: done typing, let the row update.
        i.blur();
        this._owners.delete(i.dataset.ownerEdit);
        this._commitOwner(i.dataset.ownerEdit, i.value);
      });
      i.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
          this._owners.delete(i.dataset.ownerEdit);
          this._render();
        }
      });
    });
  }

  _bind() {
    const root = this.shadowRoot;
    root
      .getElementById("refresh")
      ?.addEventListener("click", () => {
        this._error = null;
        this._treeNote = null;
        this._render();
        this._load();
      });
    const every = root.getElementById("refresh-every");
    if (every) {
      noteOpening(every);
      every.addEventListener("change", () => {
        // Done choosing: let the view update again.
        every.blur();
        this._refreshEvery = Number(every.value);
        localStorage.setItem(REFRESH_KEY, every.value);
        this._startTimer();
        this._load();
      });
    }
    root
      .getElementById("menu")
      ?.addEventListener("click", () =>
        this.dispatchEvent(
          new Event("hass-toggle-menu", { bubbles: true, composed: true }),
        ),
      );
    root.getElementById("search")?.addEventListener("input", (e) => {
      this._search = e.target.value;
      this._render();
    });
    this._bindTabs(root);
    root.querySelectorAll("[data-filter]").forEach((b) =>
      b.addEventListener("click", () => {
        this._filter = b.dataset.filter;
        this._render();
      }),
    );
    root.querySelectorAll("[data-learned]").forEach((box) =>
      box.addEventListener("change", () => {
        this._learned = box.checked;
        localStorage.setItem(`${DOMAIN}.learned`, this._learned ? "1" : "0");
        this._loading = false;
        this._load();
      }),
    );
    root.querySelectorAll("[data-phone-cols]").forEach((b) =>
      b.addEventListener("click", () => {
        this._phoneColumns = b.dataset.phoneCols === "1" ? 1 : 2;
        localStorage.setItem(
          `${DOMAIN}.phone_columns`,
          String(this._phoneColumns),
        );
        this._render();
      }),
    );
    root.querySelectorAll("[data-system]").forEach((b) =>
      b.addEventListener("click", () => {
        this._system = b.dataset.system;
        localStorage.setItem(`${DOMAIN}.system`, this._system);
        this._render();
      }),
    );
    root.querySelectorAll("[data-fan]").forEach((b) =>
      b.addEventListener("click", () => {
        this._fan = b.dataset.fan;
        localStorage.setItem(`${DOMAIN}.fan`, this._fan);
        this._render();
      }),
    );
    root.querySelectorAll("[data-zoom-fan]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        this._openZoom(b.dataset.zoomFan);
      }),
    );
    root.querySelectorAll("[data-fan-toggle]").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        this._hass?.callService("switch", "toggle", {
          entity_id: b.dataset.fanToggle,
        });
      }),
    );
    root.querySelectorAll("[data-area-toggle]").forEach((b) =>
      b.addEventListener("click", async (e) => {
        e.stopPropagation();
        // Optimistic: the write is the truth, so show it at once
        // instead of waiting for the reload and the tree round-trip.
        const wasOn = b.dataset.areaOn === "1";
        const row = b.closest(".air-row");
        const flip = (on) => {
          b.dataset.areaOn = on ? "1" : "0";
          b.textContent = on ? "on" : "off";
          b.classList.toggle("on", on);
          row?.classList.toggle("area-off", !on);
        };
        flip(!wasOn);
        // Patch the cached tree too: a redraw before the refetch
        // otherwise renders the stale flag and reverts the flip.
        const fanNode = (this._tree?.ventilation ?? []).find(
          (f) => f.id === b.dataset.areaDevice,
        );
        const areaNode = fanNode?.areas?.find(
          (a) => (a.area_id || a.source_id) === b.dataset.areaId,
        );
        if (areaNode) areaNode.enabled = !wasOn;
        b.disabled = true;
        try {
          if (!b.dataset.areaCommand) throw new Error("no area command");
          await this._hass?.callWS({
            type: b.dataset.areaCommand,
            device_id: b.dataset.areaDevice,
            area_id: b.dataset.areaId,
            enabled: !wasOn,
          });
          // The write lands in the options at once, but the control
          // features reload on it — fetch the fresh tree a few times
          // while the reload settles.
          for (const delay of [2000, 5000])
            setTimeout(() => this._load(), delay);
        } catch {
          flip(wasOn);
          b.disabled = false;
        }
      }),
    );
    root.querySelectorAll("[data-close-zoom]").forEach((b) =>
      b.addEventListener("click", () => this._closeZoom()),
    );
    root.querySelectorAll("[data-zoom-backdrop]").forEach((el) =>
      el.addEventListener("click", (e) => {
        // Only the dimmed backdrop itself closes, not the dialog on it.
        if (e.target === el) this._closeZoom();
      }),
    );
    this._bindRow(root);
    this._bindAssign(root);
    root
      .querySelectorAll("[data-not-mine]")
      .forEach((b) =>
        b.addEventListener("click", () => this._notMine(b.dataset.notMine)),
      );
    root.querySelectorAll("[data-set-owner]").forEach((i) =>
      i.addEventListener("change", async () => {
        const id = i.dataset.setOwner;
        const owner = i.value;
        // Done choosing: let the row update.
        i.blur();
        this._busy.add(id);
        this._error = null;
        this._ownerFixed.add(id);
        this._owners.set(id, owner);
        // It may wait for RAMSES RF to finish reloading.
        this._render();
        await this._saveOwner(id, owner);
        this._owners.delete(id);
        this._busy.delete(id);
        await this._load();
      }),
    );
    root
      .querySelector("[data-dismiss-owner-note]")
      ?.addEventListener("click", () => {
        this._dismissOwnerNote();
        this._render();
      });
    root
      .querySelector("[data-dismiss-lost-note]")
      ?.addEventListener("click", () => {
        this._dismissLostNote();
        this._render();
      });
    root
      .querySelectorAll("[data-power-cycled]")
      .forEach((b) =>
        b.addEventListener("click", () =>
          this._powerCycled(b.dataset.powerCycled),
        ),
      );
    root
      .querySelectorAll("[data-gateway-mine]")
      .forEach((b) =>
        b.addEventListener("click", () =>
          this._useGateway(b.dataset.gatewayMine, b.dataset.name),
        ),
      );
    root
      .querySelectorAll("[data-owner-for-all]")
      .forEach((b) =>
        b.addEventListener("click", () =>
          this._useOwnerForAll(b.dataset.ownerForAll, b.dataset.name),
        ),
      );
    root.querySelectorAll("[data-dismiss-foreign]").forEach((b) =>
      b.addEventListener("click", () => {
        this._dismissForeign(b.dataset.dismissForeign, b.dataset.name);
        this._render();
      }),
    );
  }
}

const STYLE = `
${HOME_STYLE}
  :host {
    display: block;
    min-height: 100vh;
    background: var(--primary-background-color);
    color: var(--primary-text-color);
    font-family: var(--ha-font-family-body, Roboto, sans-serif);
  }
  header {
    display: flex; align-items: center; gap: 8px;
    height: 56px; padding: 0 16px;
    background: var(--app-header-background-color, var(--primary-color));
    color: var(--app-header-text-color, #fff);
  }
  h1 {
    font-size: 20px; font-weight: 400; margin: 0;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .spacer { flex: 1; }
  button {
    font: inherit; cursor: pointer; border: none; border-radius: 6px;
    background: transparent; color: inherit;
  }
  button:disabled { opacity: .5; cursor: default; }
  .icon { font-size: 20px; width: 40px; height: 40px; flex: none; }
  #refresh, #open-settings { display: grid; place-items: center; }
  #refresh svg, #open-settings svg {
    width: 22px; height: 22px; fill: currentColor;
  }
  #open-settings.on { color: var(--primary-color); }
  #open-settings.on-blue { background: var(--card-background-color); }
  #refresh-every {
    font: inherit; font-size: 13px; padding: 4px 6px; border-radius: 6px;
    border: 1px solid currentColor; background: transparent; color: inherit;
    opacity: .85;
  }
  #refresh-every option {
    background: var(--card-background-color); color: var(--primary-text-color);
  }
  nav {
    display: flex; align-items: center; gap: 4px; flex-wrap: wrap;
    padding: 8px 16px;
    background: var(--card-background-color);
    border-bottom: 1px solid var(--divider-color);
  }
  .tab { padding: 8px 14px; color: var(--secondary-text-color); }
  .tab.on {
    color: var(--primary-color);
    box-shadow: inset 0 -2px 0 var(--primary-color);
  }
  .tab span, .filter span {
    font-size: 12px; padding: 0 6px; border-radius: 10px;
    background: var(--secondary-background-color);
  }
  .tab .to-accept {
    display: inline-flex; align-items: center; gap: 2px; font-weight: 600;
  }
  .to-accept svg { width: 12px; height: 12px; fill: currentColor; }
  input[type=search] {
    font: inherit; padding: 6px 10px; min-width: 180px;
    border: 1px solid var(--divider-color); border-radius: 6px;
    background: var(--primary-background-color);
    color: var(--primary-text-color);
  }
  main { padding: 16px; }
  /* Phone: tabs scroll sideways instead of wrapping onto two lines. */
  @media (max-width: 600px) {
    main { padding: 10px; }
    header { gap: 4px; padding: 0 8px; }
    nav { flex-wrap: nowrap; overflow-x: auto; padding: 6px 8px; }
    nav .tab { flex: none; white-space: nowrap; }
  }
  /* Phone in landscape: a lower header leaves more room for zones. */
  @media (orientation: landscape) and (max-height: 500px) {
    header { height: 44px; }
    nav { padding: 4px 8px; }
    main { padding: 8px 10px; }
  }
  .filters { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 12px; }
  .filters #search { margin-left: auto; }
  .filter {
    padding: 4px 10px; text-transform: capitalize;
    border: 1px solid var(--divider-color);
    background: var(--card-background-color);
  }
  .filter.on {
    border-color: var(--primary-color); color: var(--primary-color);
  }
  .table-wrap {
    overflow-x: auto; container-type: inline-size;
    background: var(--card-background-color);
    border-radius: var(--ha-card-border-radius, 12px);
    border: 1px solid var(--divider-color);
  }
  table { width: 100%; border-collapse: collapse; font-size: 14px; }
  th, td {
    text-align: left; padding: 10px 12px; vertical-align: middle;
    border-bottom: 1px solid var(--divider-color);
  }
  tr:last-child td, tr.noted td { border-bottom: none; }
  /* As wide as what is in view: the table itself can be wider. */
  .row-note { padding-top: 0; }
  .row-note .note {
    position: sticky; left: 12px; margin: 0; box-sizing: border-box;
    width: calc(100cqw - 24px);
  }
  th {
    font-weight: 500; font-size: 12px; text-transform: uppercase;
    color: var(--secondary-text-color);
  }
  .num { text-align: right; }
  .mono { font-family: var(--ha-font-family-code, monospace); }
  .dev-name { font-weight: 500; }
  .muted { color: var(--secondary-text-color); font-size: 12px; }
  .foreign {
    display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
  }
  .foreign > div { flex: 1 1 260px; }
  .foreign > .acts { display: flex; flex: 0 1 auto; flex-wrap: wrap; gap: 8px; }
  .foreign .act { margin: 0; }
  .error.foreign .act {
    background: #fff; color: var(--error-color, #db4437);
  }
  .note {
    margin-bottom: 12px; padding: 10px 14px; font-size: 13px;
    border-left: 4px solid var(--primary-color);
    border-radius: 4px; background: var(--secondary-background-color);
    color: var(--primary-text-color);
  }
  .note.heads-up {
    display: flex; gap: 12px; align-items: flex-start;
    border-left-color: var(--warning-color, #ffa600);
  }
  .note.heads-up > div { flex: 1; min-width: 0; }
  .note.foreign { flex-wrap: wrap; align-items: center; }
  .note.foreign > div:first-child { flex-basis: 260px; }
  .note.foreign > .acts { flex: 0 1 auto; }
  .lost-faked ul, .missing-faked ul { margin: 4px 0; padding-left: 20px; }
  .note.missing-faked {
    flex-wrap: wrap; border-left-color: var(--error-color, #db4437);
  }
  .note.missing-faked > div { flex-basis: 260px; }
  .chip {
    display: inline-block; font-size: 12px; padding: 1px 8px;
    margin: 1px 2px 1px 0; border-radius: 10px;
    background: var(--secondary-background-color);
  }
  .chip.new, .tab .to-accept { background: var(--info-color, #039be5); color: #fff; }
  .rssi { font-weight: 600; }
  .rssi.good { color: var(--success-color, #43a047); }
  .rssi.weak { color: var(--warning-color, #ffa600); }
  .rssi.bad { color: var(--error-color, #db4437); }
  .silent { color: var(--warning-color, #ffa600); font-weight: 700; }
  .chip.accepted { background: var(--success-color, #43a047); color: #fff; }
  .chip.lost, .chip.warn {
    background: var(--warning-color, #ffa600); color: #000;
  }
  .chip.discarded, .chip.removed, .chip.off {
    color: var(--secondary-text-color);
  }
  .actions { white-space: nowrap; text-align: right; }
  .decide { display: inline-block; margin: 2px 0; white-space: nowrap; }
  .decide .act:first-child { margin-left: 0; }
  /* On a phone below each other, so Bound to stays in view. */
  @media (max-width: 600px) {
    .decide .act { display: block; width: 100%; margin: 4px 0 0; }
  }
  .owner-in {
    font: inherit; width: 90px; padding: 3px 6px; border-radius: 6px;
    border: 1px solid var(--divider-color);
    background: var(--card-background-color); color: var(--primary-text-color);
  }
  select.owner-in { width: auto; max-width: 140px; }
  .act {
    padding: 4px 10px; margin-left: 4px;
    border: 1px solid var(--divider-color);
  }
  .act.accept { background: var(--primary-color); color: #fff; border: none; }
  .act.remove, .act.discard { color: var(--error-color, #db4437); }
  .error {
    margin-bottom: 12px; padding: 10px 12px; border-radius: 6px;
    background: var(--error-color, #db4437); color: #fff;
  }
  .empty { color: var(--secondary-text-color); padding: 24px 0; }
  .settings {
    display: grid; grid-template-columns: 350px minmax(0, 1fr);
    gap: 16px; align-items: start; max-width: 1140px; margin: 0 auto;
  }
  .settings.only { grid-template-columns: minmax(0, 1fr); max-width: 780px; }
  .settings-nav {
    display: flex; flex-direction: column; gap: 0; padding: 4px 8px 8px;
    background: var(--card-background-color);
    border-radius: var(--ha-card-border-radius, 12px);
    border: 1px solid var(--divider-color);
  }
  /* The whole list fits: it stays in view next to a long section. */
  @media (min-height: 700px) and (min-width: 761px) {
    .settings-nav { position: sticky; top: 8px; }
  }
  .nav-group {
    align-self: stretch; padding: 12px 8px 4px;
    font-size: 13px; color: var(--secondary-text-color);
  }
  .nav-item {
    display: flex; align-items: center; gap: 14px;
    width: 100%; min-height: 56px; box-sizing: border-box;
    text-align: left; padding: 6px 8px; border-radius: 8px;
    color: var(--primary-text-color);
  }
  .nav-item:hover:not(:disabled) {
    background: var(--secondary-background-color);
  }
  .nav-item.on {
    background: rgba(var(--rgb-primary-color, 3, 169, 244), .16);
  }
  .nav-text { flex: 1; min-width: 0; line-height: 1.3; }
  .nav-text span { display: block; }
  .nav-text .muted { font-size: 13px; }
  .outline {
    display: block; width: 24px; height: 24px; fill: none;
    stroke: currentColor; stroke-width: 1.8;
    stroke-linecap: round; stroke-linejoin: round;
  }
  .nav-icon { flex: none; color: var(--primary-color); }
  .nav-next { color: var(--secondary-text-color); }
  .nav-next .outline { width: 18px; height: 18px; }
  .nav-next, .settings-back, .info { display: none; }
  .subbar {
    display: flex; align-items: center; flex-wrap: wrap; gap: 6px;
    margin-bottom: 12px;
  }
  .subtab {
    padding: 6px 14px; border-radius: 16px;
    border: 1px solid var(--divider-color);
    background: var(--card-background-color);
  }
  .subtab.on {
    border-color: var(--primary-color); color: var(--primary-color);
  }
  .subtab:disabled:not(.on) { opacity: .6; }
  .subbar .sep { color: var(--secondary-text-color); }
  .card {
    padding: 16px 20px;
    background: var(--card-background-color);
    border-radius: var(--ha-card-border-radius, 12px);
    border: 1px solid var(--divider-color);
  }
  .settings-main { container-type: inline-size; }
  /* It stays in view next to a longer list. One that is higher than the screen
     does so with its end, above the bar with what is changed. */
  @media (min-width: 761px) {
    .settings-main {
      position: sticky;
      top: min(
        8px + var(--gateway-bar, 0px),
        100vh - var(--section, 0px) - var(--below, 8px)
      );
    }
    .settings:has(> .unsaved:not([hidden])) { --below: 150px; }
  }
  .settings-main .card { padding: 0 16px 16px; }
  .settings-head { display: flex; align-items: center; gap: 12px; min-height: 60px; }
  .settings-head h2 { font-size: 19px; font-weight: 400; margin: 0; }
  .settings-back { width: 44px; height: 44px; padding: 10px; margin: 0 -8px 0 -12px; }
  .description { display: block; margin-bottom: 16px; }
  .field {
    display: flex; flex-direction: column; gap: 8px; padding: 12px 0;
    border-top: 1px solid var(--divider-color);
  }
  .field.beside { flex-direction: row; align-items: center; gap: 20px; }
  .field-text { flex: 1; min-width: 0; }
  .field-name { display: flex; align-items: center; gap: 4px; }
  .field-name span { min-width: 0; overflow-wrap: anywhere; }
  .field .help { margin-top: 2px; font-size: 13px; color: var(--secondary-text-color); }
  .field.beside ha-form { flex: 0 0 min(320px, 45%); }
  .field.switch ha-form { flex: none; }
  /* Too narrow for both: the switch stays beside its name. */
  @container (max-width: 560px) {
    .field.beside:not(.switch) {
      flex-direction: column; align-items: stretch; gap: 8px;
    }
    .field.beside:not(.switch) ha-form { flex: none; }
  }
  @media (max-width: 760px) {
    .settings { grid-template-columns: minmax(0, 1fr); }
    .settings:not(.in-section) .settings-main, .settings.in-section .settings-nav {
      display: none;
    }
    .nav-item.on:not(:hover) { background: transparent; }
    .nav-next, .settings-back { display: block; }
    .info {
      display: block; flex: none; width: 44px; height: 44px; padding: 12px;
      margin: -10px 0; color: var(--primary-color);
    }
    .info .outline { width: 20px; height: 20px; }
    .field:not(.show-help) .help { display: none; }
  }
  /* In view also when the form is longer than the screen. */
  .form-actions {
    position: sticky; bottom: 0; z-index: 1;
    display: flex; align-items: center; justify-content: flex-end; gap: 8px;
    margin: 0 -16px -16px; padding: 10px 16px;
    border-top: 1px solid var(--divider-color); border-radius: 0 0 12px 12px;
    background: var(--card-background-color);
  }
  .form-actions .act { min-height: 44px; padding: 8px 16px; margin: 0; }
  .form-actions .clears, .ask .clears {
    background: var(--error-color, #db4437);
  }
  .ask {
    box-sizing: border-box; width: 440px; max-width: calc(100vw - 32px);
    padding: 20px; border: 1px solid var(--divider-color); border-radius: 12px;
    background: var(--card-background-color); color: var(--primary-text-color);
  }
  .ask::backdrop { background: rgba(0, 0, 0, 0.6); }
  .ask h2 { margin: 0 0 12px; font-size: 20px; font-weight: 400; }
  .ask p { margin: 0; }
  .ask ul { margin: 8px 0 20px; padding-left: 20px; }
  .ask-actions {
    display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px;
  }
  .ask .act { min-height: 44px; padding: 8px 16px; margin: 0; }
  .save-note {
    flex: 1; min-width: 0; font-size: 14px; color: var(--warning-color, #ffa600);
  }
  .save-note.saved { color: var(--success-color, #43a047); }
  .notice {
    margin-bottom: 12px; padding: 10px 12px; border-radius: 6px;
    background: var(--success-color, #43a047); color: #fff;
  }
`;
