/* global URL, ResizeObserver, localStorage, history */
/**
 * Ramses Extras panel for Home Assistant (feature ramses_rf_ui): all
 * components in one place, the first version of issue 425.
 *
 * It is the panel of ramses-rf-ui-panel.js with an overview before it: a
 * box for each component. On a big screen each component also has a tab,
 * and the overview names all zones. The gateways are in a bar there, on every
 * page and always in view.
 * On a phone or a tablet the boxes are the way around, with an arrow back.
 * The gateways have a box there too: a bar would take too much of the screen.
 * The bar or the page of that box is the place for all that is done with them.
 * What opens in a component is drawn by that panel, as it is there.
 * It takes the place of that panel in the sidebar when it is switched on.
 *
 * The overview and the bar are drawn from what that panel loads anyway.
 *
 * The debugger has the cards of the Ramses Debugger feature, when that is
 * on. Only the card that is open is on the page: the others are silent.
 */

// The same ?v= as this file, so the browser never mixes versions.
const load = (name) =>
  import(
    new URL(`./${name}${new URL(import.meta.url).search}`, import.meta.url)
      .href
  );
const { RamsesRfUiPanel, SettingsView } = await load("ramses-rf-ui-panel.js");
const {
  airValue,
  esc,
  fanAirState,
  fanSpeedState,
  fmtTemp,
  gatewayActions,
  gatewayRow,
  haNameOf,
  heatingCount,
  isHeating,
  label,
  missingCount,
  readings,
  statesOf,
  systemName,
  zoneNameNow,
} = await load("ramses-rf-ui-home.js");

const isGateway = (d) => d.device_id.startsWith("18:");

const DOMAIN = new URL(import.meta.url).searchParams.get("cc") || "ramses_cc";

// Kept in this browser: each device opens the way its user likes.
// What the page opens on: a tab, or LAST_USED for the one used last.
const OPEN_ON_KEY = `${DOMAIN}.open_on`;
const LAST_TAB_KEY = `${DOMAIN}.last_tab`;
const LAST_USED = "last";

const keep = (key, value) => {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Storage full or blocked: the next visit starts on the overview.
  }
};

// Set in the history entry of a part that was opened from the overview.
const FROM_OVERVIEW = "ramsesExtrasFromOverview";

// Cards instead of tabs: a phone or a tablet, also turned on its side. The
// width is the one where Home Assistant hides its own sidebar.
// "pointer" is what the device is mainly used with. A laptop with a touch
// screen has its touchpad or mouse there, so it is no small screen; asking
// for "any-pointer" would make it one.
const SMALL_SCREEN = "(max-width: 870px), (pointer: coarse)";

const PARTS = {
  overview: {
    name: "Overview",
    color: "#29b6f6",
    icon: "M4 4h7v9H4zM13 4h7v6h-7zM13 13h7v7h-7zM4 16h7v4H4z",
  },
  heating: {
    name: "Heating",
    color: "#ff8100",
    icon:
      "M12 3c1 4 5 5.5 5 10a5 5 0 0 1-10 0c0-2 1-3 2-4 .5 1.5 1 2 2 2 " +
      "0-3-.5-5 1-8z",
  },
  ventilation: {
    name: "Ventilation",
    color: "#26c6da",
    icon: "M3 9h11a3 3 0 1 0-3-3M3 13h15a3 3 0 1 1-3 3M3 17h8",
  },
  gateways: {
    name: "Gateways",
    color: "#78909c",
    icon:
      "M4 14h16v6H4zM8 17h.01M12 17h.01M12 14v-4M8.5 7a5 5 0 0 1 7 0" +
      "M6 4.5a8.5 8.5 0 0 1 12 0",
  },
  debugger: {
    name: "Debugger",
    color: "#b39ddb",
    icon: "M4 5h16v14H4zM7 9l3 3-3 3M13 15h4",
  },
};
// The pages of the debugger: the cards of the ramses_debugger feature.
const DEBUG_PAGES = {
  log: { name: "Log", card: "ramses-log-explorer" },
  traffic: { name: "Traffic", card: "ramses-traffic-analyser" },
  "packet-log": { name: "Packet log", card: "ramses-packet-log-explorer" },
};
// The settings of only the debugger: what the gear opens in the debugger.
const DEBUG_SETTINGS = "debugger-settings";

const FAN_ICON = PARTS.ventilation.icon;
const WATER_ICON = "M12 3s6 6.5 6 11a6 6 0 0 1-12 0c0-4.5 6-11 6-11z";
// RAMSES RF UI is the name of this whole page. In its settings the feature of
// that name is the heating, next to Humidity Control and the others.
const HEATING = "Heating Control";

/** A step of the options of Ramses Extras, with that name for the feature. */
const withHeating = (step) => {
  const info = step.description_placeholders?.info;
  const rename = (option) =>
    option.value === "ramses_rf_ui"
      ? {
          ...option,
          label:
            `${HEATING} - Heating and its dashboard card. ` +
            "Turned off, this whole page is gone too (temporary, until the " +
            "transition to the general UI is complete)",
        }
      : option;
  return {
    ...step,
    ...(info && {
      description_placeholders: {
        ...step.description_placeholders,
        info: info.replaceAll("RAMSES RF UI", HEATING),
      },
    }),
    ...(step.step_id === "features" && {
      data_schema: step.data_schema.map((field) => {
        const select = field.selector?.select;
        if (!select) return field;
        const options = select.options.map(rename);
        return { ...field, selector: { select: { ...select, options } } };
      }),
    }),
  };
};

/** The options of Ramses Extras, for the settings: see CC_SETTINGS. */
const EXTRAS_SETTINGS = {
  domain: "ramses_extras",
  name: "Ramses Extras",
  groups: [
    [
      "Ramses Extras",
      {
        features: "M8 7h8a5 5 0 0 1 0 10H8A5 5 0 0 1 8 7zM16 12h.01",
        advanced_settings: "M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4",
        feature_ramses_rf_ui: PARTS.heating.icon,
        feature_ramses_debugger: PARTS.debugger.icon,
        feature_hvac_fan_card: FAN_ICON,
        feature_sensor_control: FAN_ICON,
        feature_co2_control: FAN_ICON,
        feature_temp_control: "M10 14V5a2 2 0 0 1 4 0v9a4 4 0 1 1-4 0z",
        feature_humidity_control: WATER_ICON,
      },
    ],
  ],
  // A piece of a puzzle, for the other features.
  icon:
    "M4 8h4a2.5 2.5 0 1 1 4 0h4v4a2.5 2.5 0 1 1 0 4v4H4z",
  needsAChange: new Set([
    "features",
    "feature_ramses_rf_ui",
    "feature_ramses_debugger",
  ]),
  endsInMenu: true,
  names: { feature_ramses_rf_ui: HEATING },
  asShown: withHeating,
  bare: new Set(["features", "feature_ramses_rf_ui"]),
  asks: { features: "confirm" },
  // "Feature: Ramses Debugger" is in a list of only those.
  drop: /^[^:]+: /,
};
const BACK_PATH = "M20 12H4M11 5l-7 7 7 7";
const NEXT_PATH = "M9 5l7 7-7 7";
const DOWN_PATH = "M5 9l7 7 7-7";

const outline = (path, color = "") =>
  `<svg class="outline" viewBox="0 0 24 24" aria-hidden="true" ${
    color ? `style="color: ${color}"` : ""
  }><path d="${path}"/></svg>`;

/**
 * What a box says: [name, value, look], the look being "good", "warn",
 * "bad" or "new". A row with only a name is a remark.
 */
const heatingRows = (hass, tree, small) => {
  const systems = tree.systems ?? [];
  const zones = systems.reduce((n, sys) => n + sys.zones.length, 0);
  const heating = systems.reduce((n, sys) => n + heatingCount(hass, sys), 0);
  const water = systems
    .filter((sys) => sys.dhw)
    .map((sys) =>
      fmtTemp(readings(statesOf(hass, sys.dhw.entities)).temperature),
    );
  if (!systems.length) return [["No heating system found yet"]];
  // On a big screen the zones themselves are there.
  if (!small) return [];
  return [
    zones ? ["Zones heating", `${heating} of ${zones}`] : ["No zones yet"],
    ...(water.length ? [["Hot water", water.join(" / ")]] : []),
  ];
};

/** A zone or the hot water, with its temperature. */
const zoneLine = (name, { temperature }, icon, look) =>
  `<span class="zone-line ${look}">${outline(icon)}<span title="${esc(
    name,
  )}">${esc(name)}</span><b>${fmtTemp(temperature)}</b></span>`;

/** Every zone, by controller, for a big screen. */
const zoneList = (hass, systems) =>
  systems
    .map((sys) => {
      const total = sys.zones.length;
      const lines = sys.zones.map((zone) => {
        const r = readings(statesOf(hass, zone.entities));
        const name = zoneNameNow(hass, zone) || `Zone ${zone.index}`;
        return zoneLine(name, r, PARTS.heating.icon, isHeating(r) ? "on" : "");
      });
      if (sys.dhw) {
        const r = readings(statesOf(hass, sys.dhw.entities));
        lines.push(zoneLine("Hot water", r, WATER_ICON, "water"));
      }
      return `<span class="sys-line"><b>${esc(systemName(hass, sys))}</b><span>${
        total ? `${heatingCount(hass, sys)} of ${total} heating` : "No zones yet"
      }</span></span><span class="zone-lines">${lines.join("")}</span>`;
    })
    .join("");

const fanName = (hass, fan) => fan.schema_name || haNameOf(hass, fan) || fan.id;

/** The fan with the highest reading, as "1140 ppm, Bathroom", or null. */
const worst = (hass, fans, suffix, kind) => {
  let most = null;
  for (const fan of fans) {
    const state = fanAirState(hass, fan, suffix);
    const value = Number.parseFloat(state?.state);
    if (Number.isFinite(value) && !(most && most.value >= value))
      most = { value, text: `${airValue(state, kind)}, ${fanName(hass, fan)}` };
  }
  return most?.text ?? null;
};

/**
 * One fan: its speed and its air. Several: how many, and where the air is
 * the worst. On a small screen there is less of both.
 */
const ventilationRows = (hass, fans, small) => {
  const rows = [];
  const add = (name, value) => {
    if (value) rows.push([name, value]);
    return Boolean(value);
  };
  if (fans.length > 1) {
    add("Fans", String(fans.length));
    const co2 = add("Worst CO₂", worst(hass, fans, "_co2_level", "ppm"));
    if (!(small && co2))
      add("Most humid", worst(hass, fans, "_indoor_humidity", "pct"));
    return rows;
  }
  const [fan] = fans;
  const air = (suffix, kind) => airValue(fanAirState(hass, fan, suffix), kind);
  const speed = fanSpeedState(hass, fan);
  add("Fan speed", speed ? label(hass, speed, null, speed.state) : "--");
  if (!small) add("Indoor", air("_indoor_temp", "temp"));
  add("CO₂", air("_co2_level", "ppm"));
  add("Humidity", air("_indoor_humidity", "pct"));
  return rows;
};

/** The "Gateway status" sensor of ramses_cc: on means a problem. */
const hasProblem = (hass, gw) =>
  statesOf(hass, gw.entities).some(
    (s) => s.entity_id.startsWith("binary_sensor.") && s.state === "on",
  );

/** How many gateways there are and how they do together, for a small screen. */
const gatewayRows = (hass, gateways, reloading) => {
  const total = gateways.length;
  if (!total) return [["No gateway found yet"]];
  const connected = gateways.filter((g) => g.pool?.connected);
  const down = gateways.filter((g) => g.pool && !g.pool.connected).length;
  const trouble = connected.filter((g) => hasProblem(hass, g)).length;
  const wrong = [
    down ? `${down} not connected` : "",
    trouble ? `${trouble} with a problem` : "",
  ].filter(Boolean);
  let status = [`${connected.length} connected`, ""];
  if (reloading) status = ["connecting", "warn"];
  else if (wrong.length) status = [wrong.join(", "), "bad"];
  else if (!connected.length) status = ["--", ""];
  else if (connected.length === total)
    status = [total > 1 ? "all connected" : "connected", "good"];
  return [
    ["Gateways", String(total)],
    ["Status", ...status],
  ];
};

/** The problems in the log, and how many messages were heard. */
const debuggerRows = (hass, { errors, warnings, messages }) => {
  const rows = [];
  const add = (name, n, look) => {
    // Not known: nothing to say.
    if (n === null || n === undefined) return;
    const text = new Intl.NumberFormat(hass.locale?.language).format(n);
    rows.push([name, text, n ? look : ""]);
  };
  add("Errors", errors, "bad");
  add("Warnings", warnings, "warn");
  add("Messages", messages, "");
  return rows;
};

/**
 * The count in the corner of the debugger's tab: its errors, or its
 * warnings when there are no errors. Nothing for none.
 */
const debuggerBadge = ({ errors, warnings }) => {
  const n = errors || warnings;
  if (!n) return "";
  const text = [
    [errors, "error"],
    [warnings, "warning"],
  ]
    .filter(([count]) => count)
    .map(([count, name]) => `${count} ${name}${count === 1 ? "" : "s"}`)
    .join(" and ");
  return `<span class="missing-count ${
    errors ? "" : "warnings"
  }" role="img" title="${text} in the log" aria-label="${text} in the log">${n}</span>`;
};

class RamsesExtrasPanel extends RamsesRfUiPanel {
  constructor() {
    super();
    // The overview, until the user picks another page.
    this._openOn = localStorage.getItem(OPEN_ON_KEY) || "overview";
    this._tab =
      this._openOn === LAST_USED
        ? localStorage.getItem(LAST_TAB_KEY) || "overview"
        : this._openOn;
    // Whether the bar also shows what can be done with the gateways.
    this._barOpen = false;
    this._barSize =
      window.ResizeObserver &&
      new ResizeObserver(([{ target }]) =>
        this.style.setProperty("--gateway-bar", `${target.offsetHeight}px`),
      );
    // Where the gear goes back to when it closes the settings.
    this._beforeSettings = "overview";
    this._screen = window.matchMedia?.(SMALL_SCREEN);
    this._onScreen = () => this._render();
    // The cards of the debugger that were opened, by tab, and the loading
    // of their modules.
    this._debugCards = {};
    this._debugLoads = {};
    this._debugSettings = new SettingsView(
      { saved: () => this._settingsSaved() },
      [EXTRAS_SETTINGS],
      "feature_ramses_debugger",
    );
  }

  set hass(hass) {
    const before = this._hass;
    this._debugSettings.hass = hass;
    super.hass = hass;
    // The others get it when they are opened.
    const card = this._debugCards[this._tab];
    if (card) card.hass = this._hass;
    // Not every page is drawn again for a new state, the bar is.
    const isNew = (id) => this._hass.states[id] !== before?.states[id];
    if (this._tree?.gateways?.some((gw) => gw.entities.some(isNew)))
      this._refreshBar();
  }

  // A setter alone would hide the getter of the class above.
  get hass() {
    return super.hass;
  }

  get _css() {
    return super._css + STYLE;
  }

  get _homeName() {
    return "Overview";
  }

  get _settingsSources() {
    return [EXTRAS_SETTINGS, ...super._settingsSources];
  }

  /** From the overview those of Ramses Extras come first. */
  _settingsOf(tab) {
    return tab === "overview" ? EXTRAS_SETTINGS.domain : super._settingsOf(tab);
  }

  get _openSettings() {
    return this._tab === DEBUG_SETTINGS ? this._debugSettings : super._openSettings;
  }

  /** On a big screen the gateways are in view in the settings too. */
  get _unseen() {
    return this._small ? super._unseen : document.hidden;
  }

  /** Whether there are cards instead of tabs. */
  get _small() {
    return Boolean(this._screen?.matches);
  }

  connectedCallback() {
    super.connectedCallback();
    // A reload, or a link: the gear closes them to the debugger.
    if (this._tab === DEBUG_SETTINGS) this._beforeSettings = "log";
    this._remember();
    this._screen?.addEventListener("change", this._onScreen);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._debugSettings.close();
    this._screen?.removeEventListener("change", this._onScreen);
  }

  /**
   * The parts that are shown, each with its tabs. The device lists are of
   * all components: they are in the first one.
   */
  _parts() {
    const tabs = super._visibleTabs();
    const lists = ["devices", "health"];
    const heating = tabs.includes("home");
    const parts = [{ id: "overview", tabs: ["overview"] }];
    if (heating) parts.push({ id: "heating", tabs: ["home", ...lists] });
    if (tabs.includes("ventilation"))
      parts.push({
        id: "ventilation",
        tabs: ["ventilation", ...(heating ? [] : lists)],
      });
    if (this._small) parts.push({ id: "gateways", tabs: ["gateways"] });
    // Only when the user turned the debugger on.
    if (this._tree?.debugger)
      parts.push({
        id: "debugger",
        tabs: [...Object.keys(DEBUG_PAGES), DEBUG_SETTINGS],
      });
    return parts.map((part) => ({ ...PARTS[part.id], ...part }));
  }

  /** The part that is open, or undefined in the settings. */
  _part() {
    return this._parts().find((part) => part.tabs.includes(this._tab));
  }

  _visibleTabs() {
    return this._parts().flatMap((part) => part.tabs);
  }

  _barTabs() {
    return this._part()?.tabs ?? [];
  }

  /**
   * Back to the overview that a part was opened from is a step back, not
   * one more: the Back button of a phone then leaves the panel.
   */
  _setTab(tab) {
    const from = this._tab;
    // In the debugger the gear is for the debugger.
    if (tab === "settings" && this._part()?.id === "debugger")
      tab = DEBUG_SETTINGS;
    if (tab === "overview" && history.state?.[FROM_OVERVIEW]) {
      history.back();
      return;
    }
    super._setTab(tab);
    if (tab !== from)
      history.replaceState(
        { ...history.state, [FROM_OVERVIEW]: from === "overview" },
        "",
      );
  }

  _showTab(tab) {
    super._showTab(tab);
    this._remember();
  }

  _putBack(from) {
    super._putBack(from);
    history.replaceState(
      { ...history.state, [FROM_OVERVIEW]: from === "overview" },
      "",
    );
  }

  /** One step back from a section is the list of the settings. */
  _sectionOpened() {
    super._sectionOpened();
    history.replaceState({ ...history.state, [FROM_OVERVIEW]: false }, "");
  }

  /**
   * The pages to open on: of the parts that are shown now, or the one used
   * last. A part that is not there, as a debugger that was turned off,
   * leaves the first: the overview.
   */
  _openOnOptions() {
    return [
      ...this._parts().map(({ name, tabs }) => [tabs[0], name]),
      [LAST_USED, "The page I used last"],
    ]
      .map(
        ([value, name]) =>
          `<option value="${value}" ${
            value === this._openOn ? "selected" : ""
          }>${name}</option>`,
      )
      .join("");
  }

  /** The gateways are not on Device management: all is done where they are. */
  _managed() {
    return super._managed().filter((d) => !isGateway(d));
  }

  /** Also where: it is not in the list that says so. */
  get _gatewayFirst() {
    return `Accept the gateway (HGI) first, ${
      this._small ? "on the Gateways page" : "in the bar at the top"
    }.`;
  }

  /** The gateways the device scan has found. */
  _scannedGateways() {
    return (this._data?.devices ?? []).filter(isGateway);
  }

  /**
   * Each gateway, also one that waits for Accept. `all`: with all that can be
   * done with them, and also those that are not used, such as a discarded one.
   */
  _gatewayList(all) {
    const gateways = this._tree.gateways;
    const can = Boolean(this._hass.user?.is_admin);
    const scanned = this._scannedGateways();
    const others = scanned.filter(
      (d) =>
        (all || d.status === "new") &&
        !gateways.some((gw) => gw.id === d.device_id),
    );
    const rows = [
      ...gateways,
      ...others.map((d) => ({ id: d.device_id, entities: [] })),
    ].map((gw) => {
      const d = scanned.find(({ device_id }) => device_id === gw.id);
      const row = gatewayRow(this._hass, gw, {
        edit: can,
        reloading: this._wait.waiting,
        scan: d?.status,
      });
      return can && d && (all || d.status === "new")
        ? row + this._gatewayDecide(d)
        : row;
    });
    const services = Object.keys(this._hass.services?.[DOMAIN] ?? {});
    return `<ul class="devs">${
      rows.join("") ||
      `<li class="muted">No gateway found yet. One appears here when
        ramses_cc connects to it.</li>`
    }</ul>${
      all && can ? gatewayActions({ ...this._gatewayAction, services }) : ""
    }`;
  }

  /** The gateways above the tabs of a big screen, always in view. */
  _gatewayBar() {
    if (!this._hass || !this._tree?.gateways) return "";
    const open = this._barOpen;
    // The settings and the debugger do not show what went wrong.
    const error =
      this._inSettings || DEBUG_PAGES[this._tab]
        ? (this._error ?? this._treeNote)
        : null;
    return `<section class="gateway-bar ${open ? "open" : ""}" aria-label="Gateways">
        <div>${
          this._treeError
            ? '<p class="muted">The gateways are not known now.</p>'
            : this._gatewayList(open)
        }${error ? `<div class="error">${esc(error)}</div>` : ""}</div>
        <button data-bar aria-expanded="${open}" title="${
          open ? "Close" : "What you can do with the gateways"
        }">Actions${outline(DOWN_PATH)}</button>
      </section>`;
  }

  /** The page of the gateways, on a small screen. */
  _gatewayPage() {
    if (this._treeError) return `<div class="error">${esc(this._treeError)}</div>`;
    if (!this._hass || !this._tree?.gateways)
      return `<p class="empty">Loading…</p>`;
    return `<div class="home"><section class="system">${this._gatewayList(
      true,
    )}</section></div>`;
  }

  /** Below its line: a click on that opens the gateway in Home Assistant. */
  _gatewayDecide(d) {
    const owner =
      d.in_schema || d.status === "new"
        ? `<label>Owner ${this._ownerCell(d, null)}</label>`
        : "";
    const acts = this._busy.has(d.device_id)
      ? "…"
      : this._actionButtons(d, null);
    return owner || acts ? `<li class="decide-row">${owner}${acts}</li>` : "";
  }

  get _bar() {
    return this.shadowRoot.querySelector(".gateway-bar");
  }

  /** Not while the user types or presses in it. */
  _refreshBar() {
    if (!this._barInUse()) this._drawBar();
  }

  /** Draw only the bar. */
  _drawBar() {
    const old = this._bar;
    if (!old) return;
    const drawn = document.createElement("div");
    drawn.innerHTML = this._gatewayBar();
    this._bindRow(drawn);
    const bar = drawn.firstElementChild;
    const { scrollTop } = old;
    old.replaceWith(bar);
    bar.scrollTop = scrollTop;
    this._drawer.watch(bar);
    this._lights.update(this._hass);
    this._measureBar();
  }

  _barInUse() {
    const active = this.shadowRoot.activeElement;
    return (
      this._drawer.pressed ||
      Boolean(active?.matches(".gateway-bar .owner-in"))
    );
  }

  _toggleBar() {
    this._barOpen = !this._barOpen;
    // How the last action went is old by the next time.
    if (!this._gatewayAction.busy)
      this._gatewayAction = { busy: null, note: null, error: null };
    this._drawBar();
    this.shadowRoot.querySelector("[data-bar]").focus();
  }

  _bindRow(root) {
    super._bindRow(root);
    root
      .querySelector("[data-bar]")
      ?.addEventListener("click", () => this._toggleBar());
  }

  /** Its height, for what else stays in view: see the styles. */
  _measureBar() {
    if (!this._barSize) return;
    this._barSize.disconnect();
    if (this._bar) this._barSize.observe(this._bar);
    else this.style.removeProperty("--gateway-bar");
  }

  _render(onlyIfNew = false) {
    const scrollTop = this._bar?.scrollTop;
    super._render(onlyIfNew);
    if (scrollTop && this._bar) this._bar.scrollTop = scrollTop;
    this._measureBar();
  }

  /** The settings are not drawn again: what can be picked there may change. */
  _refreshTabs() {
    if (this._barInUse()) {
      this._queueRefresh();
      return;
    }
    super._refreshTabs();
    this._measureBar();
    const select = this.shadowRoot.getElementById("open-on");
    const options = this._openOnOptions();
    if (!select || options === this._openOnDrawn) return;
    this._openOnDrawn = options;
    select.innerHTML = options;
  }

  /** The page, for when the user wants it again the next time. */
  _remember() {
    if (!this._inSettings) keep(LAST_TAB_KEY, this._tab);
  }

  _renderTitle() {
    if (!this._small || this._tab === "overview")
      return super._renderTitle();
    return `<button class="icon" id="to-overview" data-tab="overview"
          title="Back to the overview" aria-label="Back to the overview">${outline(
            BACK_PATH,
          )}</button>
        <h1>${this._part()?.name ?? "Settings"}</h1>`;
  }

  /** The counts in the tab or box of a part. */
  _partBadges(part) {
    return `${part.tabs.includes("devices") ? this._acceptBadge() : ""}${
      part.id === "heating" ? missingCount(this._missingFaked().length) : ""
    }${part.id === "debugger" ? debuggerBadge(this._tree.debugger) : ""}`;
  }

  /** The gateways, the tabs of the components, and those of what is open. */
  _renderTabs() {
    const open = this._part();
    const parts = this._small
      ? ""
      : `${this._gatewayBar()}<nav class="parts">${this._parts()
          .map(
            (part) => `<button class="tab ${
              part.id === open?.id ? "on" : ""
            }" data-tab="${part.tabs[0]}">${outline(part.icon, part.color)}${
              part.name
            }${this._partBadges(part)}</button>`,
          )
          .join("")}</nav>`;
    if (open?.id === "debugger") return parts + this._debugTabs();
    return parts + (this._barTabs().length > 1 ? super._renderTabs() : "");
  }

  _debugTabs() {
    return `<nav>${Object.entries(DEBUG_PAGES)
      .map(
        ([tab, { name }]) =>
          `<button class="tab ${
            tab === this._tab ? "on" : ""
          }" data-tab="${tab}">${name}${
            tab === "log" ? debuggerBadge(this._tree.debugger) : ""
          }</button>`,
      )
      .join("")}</nav>`;
  }

  _rows(part) {
    const tree = this._tree;
    let rows;
    if (part.id === "heating") rows = heatingRows(this._hass, tree, this._small);
    else if (part.id === "ventilation")
      rows = ventilationRows(this._hass, tree.ventilation, this._small);
    else if (part.id === "debugger")
      rows = debuggerRows(this._hass, tree.debugger);
    else {
      rows = gatewayRows(this._hass, tree.gateways ?? [], this._wait.waiting);
      const isNew = this._scannedGateways().filter((d) => d.status === "new");
      if (isNew.length) rows.push(["New gateways", String(isNew.length), "new"]);
    }
    const toAccept = part.tabs.includes("devices") ? this._toAccept() : 0;
    if (toAccept) rows.push(["New devices", String(toAccept), "new"]);
    const missing = part.id === "heating" ? this._missingFaked().length : 0;
    if (missing)
      rows.push(["Faked sensors not detected", String(missing), "bad"]);
    return rows;
  }

  _ownPage(notes) {
    if (this._tab === "overview") return notes + this._overviewPage();
    if (this._tab === "gateways") return notes + this._gatewayPage();
    if (!DEBUG_PAGES[this._tab]) return null;
    return '<div id="debug-slot"><p class="empty">Loading…</p></div>';
  }

  /** A card of the debugger keeps itself up to date, once it is there. */
  _keepsPage() {
    return (
      super._keepsPage() ||
      Boolean(
        this._tree?.debugger && this._debugCards[this._tab]?.isConnected,
      )
    );
  }

  /**
   * Put the card of the open page of the debugger in its place. The card
   * is kept: it still has what the user picked when it is opened again.
   */
  async _mountDebugCard() {
    const page = this._tab;
    const slot = this.shadowRoot.getElementById("debug-slot");
    // Not before the tree says that the debugger is on.
    if (!slot || !this._tree?.debugger) return;
    const loaded = await this._loadDebugCard(page);
    // Another page was opened meanwhile, or this one was drawn again.
    if (this.shadowRoot.getElementById("debug-slot") !== slot) return;
    if (!loaded) {
      slot.innerHTML =
        '<p class="empty">This page of the debugger could not be loaded.</p>';
      return;
    }
    let card = this._debugCards[page];
    if (!card) {
      card = document.createElement(DEBUG_PAGES[page].card);
      card.setConfig(card.getDefaultConfig?.() ?? {});
      this._debugCards[page] = card;
    }
    card.hass = this._hass;
    slot.replaceChildren(card);
  }

  /** Import the module of a card once; whether the card is there. */
  async _loadDebugCard(page) {
    const { card } = DEBUG_PAGES[page];
    if (!customElements.get(card)) {
      const base = window.ramsesExtras?.assetBase ?? "/local/ramses_extras";
      // As main.js does: the browser keeps these files for a month.
      this._debugLoads[page] ??= import(
        `${base}/features/ramses_debugger/${card}.js?_=${Date.now()}`
      ).catch(() => {
        // The next time it is tried again.
        this._debugLoads[page] = null;
      });
      await this._debugLoads[page];
    }
    // The cards ask the list that the browser loaded with the page, which
    // is older than the switch.
    const { features } = window.ramsesExtras ?? {};
    if (features) features.ramses_debugger = true;
    return Boolean(customElements.get(card));
  }

  _box(part) {
    const { systems } = this._tree;
    const rows = this._rows(part);
    const bad = rows.some(([, , look]) => look === "bad");
    return `<button class="box ${bad ? "bad" : ""}" data-tab="${part.tabs[0]}">
          <span class="box-head">${outline(part.icon, part.color)}<span>${
            part.name
          }</span>${outline(NEXT_PATH)}</span>
          ${
            part.id === "heating" && !this._small
              ? zoneList(this._hass, systems)
              : ""
          }${rows
            .map(
              ([name, value, look = ""]) =>
                `<span class="box-row"><span>${esc(name)}</span>${
                  value ? `<b class="${look}">${esc(value)}</b>` : ""
                }</span>`,
            )
            .join("")}
        </button>`;
  }

  _overviewPage() {
    if (this._treeError) return `<div class="error">${esc(this._treeError)}</div>`;
    if (!this._hass || !Array.isArray(this._tree?.systems))
      return `<p class="empty">Loading…</p>`;
    return `<div class="boxes">${this._parts()
      .filter((part) => part.id !== "overview")
      .map((part) => this._box(part))
      .join("")}</div>`;
  }

  _settingsPage() {
    if (this._tab === DEBUG_SETTINGS) return super._settingsPage();
    this._openOnDrawn = this._openOnOptions();
    return `<section class="card extras-settings">
        <label><span>Open on
          <small class="muted">What you see first. Kept in this browser, so
          each of your devices can have its own.</small></span>
          <select id="open-on">${this._openOnDrawn}</select></label>
      </section>
      ${super._settingsPage()}`;
  }

  _bind() {
    super._bind();
    this.shadowRoot
      .getElementById("open-on")
      ?.addEventListener("change", (e) => {
        this._openOn = e.target.value;
        this._openOnDrawn = this._openOnOptions();
        keep(OPEN_ON_KEY, this._openOn);
      });
    this._mountDebugCard();
  }
}

const STYLE = `
  #to-overview { display: grid; place-items: center; }
  .parts { padding-bottom: 0; }
  .parts .tab {
    display: flex; align-items: center; gap: 8px; padding: 10px 16px 12px;
    font-size: 15px;
  }
  .parts .outline { width: 20px; height: 20px; }
  .parts .tab .missing-count { top: 0; }
  .missing-count.warnings { background: var(--warning-color, #ffa600); }
  .parts ~ nav { background: transparent; }
  .gateway-bar {
    position: sticky; top: 0; z-index: 2; box-sizing: border-box;
    display: flex; align-items: flex-start; gap: 12px;
    max-height: 60vh; overflow-y: auto; padding: 0 16px;
    background: var(--card-background-color);
    border-bottom: 1px solid var(--divider-color);
  }
  .gateway-bar > div { flex: 1; min-width: 0; }
  .gateway-bar .devs { margin: 0; border-top: none; }
  .gateway-bar .devs li { min-height: 28px; font-size: 14px; }
  .system > .devs:first-child { margin-top: 0; border-top: none; }
  .devs li:has(+ .decide-row) { border-bottom: none; }
  .decide-row label { margin-right: 6px; }
  .gateway-bar [data-bar] {
    display: flex; align-items: center; gap: 6px; flex: none; height: 28px;
    margin: 5px 0; padding: 0 8px; background: none;
    color: var(--secondary-text-color);
  }
  .gateway-bar [data-bar]:hover { color: var(--primary-color); }
  .gateway-bar [data-bar] .outline { width: 18px; height: 18px; }
  .gateway-bar.open [data-bar] .outline { transform: rotate(180deg); }
  .gateway-bar .arrange-row, .gateway-bar .ok-note, .gateway-bar .error {
    margin: 8px 0;
  }
  /* What else stays in view goes below the bar. */
  .settings { scroll-margin-top: var(--gateway-bar, 0px); }
  .settings-nav { top: calc(8px + var(--gateway-bar, 0px)); }
  .boxes {
    display: grid; gap: 16px; align-items: start; max-width: 1400px;
    margin: 0 auto;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  }
  .box {
    display: flex; flex-direction: column; padding: 4px 16px 8px;
    min-width: 0; text-align: left; font-size: 15px;
    border-radius: var(--ha-card-border-radius, 12px);
    border: 1px solid var(--divider-color);
    background: var(--card-background-color);
    color: var(--primary-text-color);
  }
  .box:hover { border-color: var(--primary-color); }
  .box.bad { border-color: var(--error-color, #db4437); }
  .box-head {
    display: flex; align-items: center; gap: 14px; min-height: 56px;
    font-size: 18px; font-weight: 500;
  }
  .box-head > span { flex: 1; }
  .box-head .outline:last-child {
    width: 18px; height: 18px; color: var(--secondary-text-color);
  }
  .box-row {
    display: flex; justify-content: space-between; gap: 12px;
    padding: 9px 0; border-top: 1px solid var(--divider-color);
  }
  .box-row > span { color: var(--secondary-text-color); }
  .box-row b { font-weight: 500; text-align: right; }
  .box-row .good { color: var(--success-color, #43a047); }
  .box-row .warn { color: var(--warning-color, #ffa600); }
  .box-row .bad { color: var(--error-color, #db4437); }
  .box-row .new { color: var(--info-color, #039be5); }
  .sys-line {
    display: flex; justify-content: space-between; gap: 12px;
    padding: 9px 0 4px; border-top: 1px solid var(--divider-color);
  }
  .sys-line b { font-weight: 500; min-width: 0; }
  .sys-line span { flex: none; color: var(--secondary-text-color); }
  .zone-lines {
    display: grid; column-gap: 24px; padding-bottom: 8px;
    grid-template-columns: repeat(auto-fill, minmax(min(100%, 150px), 1fr));
  }
  .zone-line {
    display: flex; align-items: center; gap: 8px; padding: 4px 0;
    min-width: 0;
  }
  .zone-line .outline {
    flex: none; width: 16px; height: 16px;
    color: var(--disabled-text-color, #6f6f6f);
  }
  .zone-line.on .outline { color: #ff8100; }
  .zone-line.water .outline { color: #29b6f6; }
  .zone-line > span {
    flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .zone-line b { font-weight: 500; }
  .extras-settings {
    display: flex; flex-direction: column; max-width: 1140px;
    box-sizing: border-box; margin: 0 auto 16px; padding: 4px 16px;
  }
  .extras-settings > * {
    display: flex; align-items: center; gap: 12px; min-height: 56px;
    color: inherit; cursor: pointer;
  }
  .extras-settings span { flex: 1; padding: 8px 0; }
  .extras-settings small { display: block; font-size: 13px; }
  .extras-settings select {
    flex: none; max-width: 50%; padding: 8px; font: inherit; font-size: 15px;
    cursor: pointer; border-radius: 6px; border: 1px solid var(--divider-color);
    background: var(--card-background-color); color: inherit;
  }
  /* On a phone a section of the settings has the screen to itself. */
  @media (max-width: 760px) {
    main:has(.settings.in-section .nav-item) .extras-settings {
      display: none;
    }
  }
`;

if (!customElements.get("ramses-extras-panel")) {
  customElements.define("ramses-extras-panel", RamsesExtrasPanel);
}
