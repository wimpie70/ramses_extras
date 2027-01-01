/* global URL, ResizeObserver, localStorage, history */
/**
 * The panel of Ramses Extras for Home Assistant (feature ramses_rf_ui): all
 * components in one place. Home Assistant creates <ramses-extras-panel> and
 * sets `hass`, `narrow` and `panel` on it.
 *
 * It opens on an overview, with a box for each component. On a big screen each
 * component also has a tab, and the overview names all zones. The gateways are
 * in a bar there, on every page and always in view.
 * On a phone or a tablet the boxes are the way around, with an arrow back.
 * The gateways have a box there too: a bar would take too much of the screen.
 * The bar or the page of that box is the place for all that is done with them.
 * What opens in the heating or the ventilation, the device lists and the
 * settings are drawn by the class of ramses-rf-ui-panel.js.
 *
 * The page itself has no switch. Feature contributions, such as the debugger,
 * can add their own parts and pages when their feature is enabled. The devices
 * are those of all components: they are always there.
 *
 * The overview and the bar are drawn from what that class loads anyway.
 * Only the feature card that is open is on the page: the others are silent.
 */

// The same ?v= as this file, so the browser never mixes versions.
const load = (name) =>
  import(
    new URL(`./${name}${new URL(import.meta.url).search}`, import.meta.url)
      .href
  );
const { RamsesRfUiPanel, SettingsView, problems } = await load(
  "ramses-rf-ui-panel.js"
);
const { DESCRIBED_STYLE, DescribedSettings } = await load(
  "ramses-extras-settings.js"
);
const {
  RELOAD_MS,
  airValue,
  errorText,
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
  perRowSwitch,
  readings,
  fanZoomView,
  renderHome,
  renderVentilation,
  statesOf,
  ventilationFanCardsPage,
  systemName,
  zoneNameNow,
} = await load("ramses-rf-ui-home.js");
const { createExampleSupport, EXAMPLE_STYLE } = await load(
  "example-fixtures.js"
);
const {
  contributionParts,
  ensureCustomElement,
  loadPanelContributions,
  loadPanelExamples,
} = await load("feature-contributions.js");

const isGateway = (d) => d.device_id.startsWith("18:");

/** Call a render hook of a feature without letting it break the shell. */
const contributionValue = (fn, ...args) => {
  try {
    return fn?.(...args);
  } catch {
    return undefined;
  }
};

// Shell-owned artwork behind the operational core boxes. Feature-owned boxes
// use the overviewBackground hook of their contribution instead.
const shellExampleSupport = createExampleSupport(renderHome, renderVentilation);
const CORE_BEHIND = {
  devices: shellExampleSupport.deviceStatus,
  heating: shellExampleSupport.heating,
  ventilation: shellExampleSupport.fanCard,
  gateways: shellExampleSupport.gateways,
};

const DOMAIN = new URL(import.meta.url).searchParams.get("cc") || "ramses_cc";

/**
 * Generic navigation request a feature workspace can send to the shell.
 * The detail names a settings section and optionally a device fold in it.
 */
const OPEN_SETTINGS_EVENT = "ramses-extras-open-settings";

// Kept in this browser: each device opens the way its user likes.
// What the page opens on: a tab, or LAST_USED for the one used last.
const OPEN_ON_KEY = `${DOMAIN}.open_on`;
const EXAMPLES_KEY = `${DOMAIN}.examples`;
const PER_ROW_KEY = `${DOMAIN}.cards_per_row`;
// Auto: as many as fit, which is one on a phone in portrait.
const PER_ROW = ["Auto", "1", "2", "3"];
const LAST_TAB_KEY = `${DOMAIN}.last_tab`;
const LAST_USED = "last";
const PANEL_UI_STEP = "panel_ui";
const PANEL_UI_CHANGE = "ramses-panel-ui-change";
const PANEL_UI_READY = "ramses-panel-ui-ready";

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

const createPanelSettings = () => {
  const element = document.createElement("div");
  element.className = "panel-ui-settings";
  let openOn = localStorage.getItem(OPEN_ON_KEY) || "overview";
  let examples = localStorage.getItem(EXAMPLES_KEY) !== "0";
  let options = [
    ["overview", "Overview"],
    [LAST_USED, "The page I used last"],
  ];

  const selected = () =>
    options.some(([value]) => value === openOn) ? openOn : "overview";
  const optionsHtml = () =>
    options
      .map(
        ([value, name]) =>
          `<option value="${esc(value)}" ${value === selected() ? "selected" : ""}>${esc(name)}</option>`,
      )
      .join("");
  const changed = (key, value) =>
    element.dispatchEvent(
      new CustomEvent(PANEL_UI_CHANGE, {
        detail: { key, value },
        bubbles: true,
      }),
    );
  const render = () => {
    element.innerHTML = `<label><span>Open on
      <small class="muted">What you see first. Kept in this browser, so
      each of your devices can have its own.</small></span>
      <select id="panel-open-on">${optionsHtml()}</select></label>
    <label><span>Show examples
      <small class="muted">On the overview, of the features that are off.
      Kept in this browser too.</small></span>
      <input type="checkbox" id="panel-examples" ${examples ? "checked" : ""}></label>`;
    element.querySelector("#panel-open-on").addEventListener("change", (event) => {
      openOn = event.target.value;
      changed("open_on", openOn);
    });
    element.querySelector("#panel-examples").addEventListener("change", (event) => {
      examples = event.target.checked;
      changed("examples", examples);
    });
  };

  Object.defineProperties(element, {
    openOn: {
      get: () => openOn,
      set: (value) => {
        openOn = value;
        const select = element.querySelector("#panel-open-on");
        if (select && [...select.options].some((option) => option.value === value))
          select.value = value;
      },
    },
    showExamples: {
      get: () => examples,
      set: (value) => {
        examples = value;
        const input = element.querySelector("#panel-examples");
        if (input) input.checked = value;
      },
    },
    openOnOptions: {
      set: (next) => {
        if (JSON.stringify(next) === JSON.stringify(options)) return;
        options = next;
        const select = element.querySelector("#panel-open-on");
        if (select) select.innerHTML = optionsHtml();
      },
    },
  });
  element.editorConnected = () =>
    Promise.resolve().then(() =>
      element.dispatchEvent(new CustomEvent(PANEL_UI_READY, { bubbles: true })),
    );
  render();
  return element;
};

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
  devices: {
    name: "Devices",
    color: "#ffb74d",
    icon: "M4 5h16v5H4zM4 14h16v5H4zM8 7.5h.01M8 16.5h.01",
  },
  gateways: {
    name: "Gateways",
    color: "#78909c",
    icon:
      "M4 14h16v6H4zM8 17h.01M12 17h.01M12 14v-4M8.5 7a5 5 0 0 1 7 0" +
      "M6 4.5a8.5 8.5 0 0 1 12 0",
  },
};
// Ids of the shell itself: feature contributions cannot take them.
const CORE_PANEL_IDS = [
  "overview",
  "devices",
  "heating",
  "home",
  "ventilation",
  "gateways",
  "settings",
];
const FEATURES_ICON = "M8 7h8a5 5 0 0 1 0 10H8A5 5 0 0 1 8 7zM16 12h.01";
const WATER_ICON = "M12 3s6 6.5 6 11a6 6 0 0 1-12 0c0-4.5 6-11 6-11z";

/** The icon of a feature: that of its settings. */
const featureIcon = (id) =>
  EXTRAS_SETTINGS.groups[0][1][`feature_${id}`] ?? EXTRAS_SETTINGS.icon;

/**
 * Turn on a feature of Ramses Extras, as is done in its settings: added to
 * the list of those that are on, and confirmed. `choose` gets the switches of
 * what it shows, when it has those: [{name, label, on}], and gives what was
 * chosen, or null. False when something else is asked, null when `choose`
 * gave that: then nothing has changed.
 */
const turnOn = async (hass, feature, choose) => {
  const { domain, name } = EXTRAS_SETTINGS;
  const [entry] = await hass.callWS({ type: "config_entries/get", domain });
  if (!entry) throw new Error(`No ${name} config entry found.`);
  const flow = "config/config_entries/options/flow";
  const { flow_id } = await hass.callApi("POST", flow, {
    handler: entry.entry_id,
    show_advanced_options: true,
  });
  const send = (body) => hass.callApi("POST", `${flow}/${flow_id}`, body);
  try {
    const form = await send({ next_step_id: "features" });
    const list = form.data_schema?.find((field) => field.name === "features");
    if (!list) return false;
    const body = { features: [...new Set([...list.default, feature])] };
    // What can be shown of it: a section with the name of the feature.
    const parts = form.data_schema.find((field) => field.name === feature);
    if (parts) {
      await hass.loadBackendTranslation?.("options", domain);
      const texts = `component.${domain}.options.step.features.sections.${feature}`;
      const chosen = await choose(
        parts.schema.map((field) => ({
          name: field.name,
          label: hass.localize(`${texts}.data.${field.name}`) || field.name,
          on: field.default,
        })),
      );
      if (!chosen) return null;
      body[feature] = chosen;
    }
    if ((await send(body)).step_id !== "confirm") return false;
    await send({});
    return true;
  } finally {
    // Not kept open; it may already be gone.
    hass.callApi("DELETE", `${flow}/${flow_id}`).catch(() => {});
  }
};

/** The options of Ramses Extras, for the settings: see CC_SETTINGS. */
const EXTRAS_SETTINGS = {
  domain: "ramses_extras",
  name: "Ramses Extras",
  groups: [
    [
      "Ramses Extras",
      {
        features: FEATURES_ICON,
        advanced_settings: "M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4",
      },
    ],
  ],
  // A piece of a puzzle, for the other features.
  icon:
    "M4 8h4a2.5 2.5 0 1 1 4 0h4v4a2.5 2.5 0 1 1 0 4v4H4z",
  endsInMenu: true,
  // Those that are described by their feature. The shell owns loading of
  // feature modules, also for a feature-owned custom settings editor.
  page: (on) => new DescribedSettings({ ...on, ensure: ensureCustomElement }),
  actions: {
    advanced_settings: [
      ["export_yaml", "Export config to YAML"],
      ["import_yaml", "Import config from YAML"],
    ],
  },
  // "Feature: Ramses Debugger" is in a list of only those.
  drop: /^[^:]+: /,
};


/** Panel-local settings sections declared as feature metadata, by step id. */
const panelSettingsSections = (tree) => {
  const sections = {};
  for (const meta of tree?.panel_settings ?? []) {
    if (!meta?.feature_id) continue;
    for (const section of meta.settings_sections ?? []) {
      if (!section?.step_id || sections[section.step_id]) continue;
      sections[section.step_id] = { ...section, feature_id: meta.feature_id };
    }
  }
  return sections;
};

/** Add the feature-owned settings metadata of the systems tree. */
const applyPanelSettings = (tree) => {
  const icons = EXTRAS_SETTINGS.groups[0][1];
  for (const meta of tree?.panel_settings ?? []) {
    if (!meta?.feature_id) continue;
    if (meta.icon) icons[`feature_${meta.feature_id}`] = meta.icon;
    for (const section of meta.settings_sections ?? [])
      if (section?.step_id && section.icon) icons[section.step_id] = section.icon;
  }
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
    // Cards per row of the overview.
    this._perRow = localStorage.getItem(PER_ROW_KEY);
    if (!PER_ROW.includes(this._perRow)) this._perRow = PER_ROW[0];
    // Whether the features that are off have an example on the overview.
    this._examples = localStorage.getItem(EXAMPLES_KEY) !== "0";
    // The feature that is being turned on, and since when.
    this._turningOn = null;
    // The dialog that asks what to show of it: {name, parts, answer}.
    this._choosing = null;
    this._screen = window.matchMedia?.(SMALL_SCREEN);
    this._onScreen = () => this._render();
    // Opened feature cards by page or shared key, and their module loads.
    this._contributionCards = {};
    this._contributionCardConfigs = {};
    this._contributionCardKeys = {};
    this._contributionLoads = {};
    this._panelContributions = new Map();
    this._panelContributionErrors = new Map();
    this._panelContributionKey = null;
    this._panelContributionLoading = false;
    this._panelContributionRetryAt = 0;
    this._panelSettingsKey = null;
    this._panelExamples = new Map();
    this._panelExampleErrors = new Map();
    this._panelExampleKey = null;
    this._panelExampleLoading = false;
    this._panelExampleRetryAt = 0;
    this._featureSettings = new Map();
    this._contributionCardFeatures = {};
    this._handleOpenSettings = (event) => this._openRequestedSettings(event);
    this._handlePanelUiChange = (event) => this._panelUiChanged(event);
    this._handlePanelUiReady = (event) => this._syncPanelSettingsEditor(event.target);
    applyPanelSettings(this._tree);
  }

  /** Draw with the latest feature-owned settings metadata. */
  _refresh() {
    applyPanelSettings(this._tree);
    super._refresh();
  }

  set hass(hass) {
    const before = this._hass;
    for (const settings of this._featureSettings.values()) settings.hass = hass;
    super.hass = hass;
    // The others get it when they are opened. A kept card that is between
    // panel pages must not start yet: connecting it later resumes its state.
    const card = this._contributionCards[this._contributionCardKeys[this._tab]];
    if (card?.isConnected) card.hass = this._hass;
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

  get _settingsSources() {
    return [EXTRAS_SETTINGS, ...super._settingsSources];
  }

  /** From the overview those of Ramses Extras come first. */
  _settingsOf(tab) {
    return tab === "overview" ? EXTRAS_SETTINGS.domain : super._settingsOf(tab);
  }

  get _settingsTabs() {
    return [
      ...super._settingsTabs,
      ...contributionParts(this._panelContributions)
        .map((part) => part.settingsTab)
        .filter(Boolean),
    ];
  }

  /** The settings of a feature contribution, when its tab is open. */
  _featureSettingsOf(part) {
    if (!part?.settingsTab || !part.settingsSection) return null;
    const key = `${part.featureId}:${part.settingsTab}`;
    if (!this._featureSettings.has(key))
      this._featureSettings.set(
        key,
        new SettingsView(
          { saved: () => this._settingsSaved() },
          [EXTRAS_SETTINGS],
          part.settingsSection,
        ),
      );
    const settings = this._featureSettings.get(key);
    settings.hass = this._hass;
    return settings;
  }

  get _openSettings() {
    const part = this._contributionPartOfTab(this._tab);
    return this._featureSettingsOf(part) ?? super._openSettings;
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
    this._remember();
    this.shadowRoot?.addEventListener?.(
      OPEN_SETTINGS_EVENT,
      this._handleOpenSettings,
    );
    this.shadowRoot?.addEventListener?.(PANEL_UI_CHANGE, this._handlePanelUiChange);
    this.shadowRoot?.addEventListener?.(PANEL_UI_READY, this._handlePanelUiReady);
    this._screen?.addEventListener("change", this._onScreen);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this.shadowRoot?.removeEventListener?.(
      OPEN_SETTINGS_EVENT,
      this._handleOpenSettings,
    );
    this.shadowRoot?.removeEventListener?.(PANEL_UI_CHANGE, this._handlePanelUiChange);
    this.shadowRoot?.removeEventListener?.(PANEL_UI_READY, this._handlePanelUiReady);
    // Nobody can answer it any more.
    if (this._choosing) this._noDialog();
    for (const settings of this._featureSettings.values()) settings.close();
    this._screen?.removeEventListener("change", this._onScreen);
  }

  /** Open the settings section a feature workspace asks for. */
  _openRequestedSettings(event) {
    const { domain, section, deviceId } = event.detail ?? {};
    if (typeof section !== "string" || !/^[a-z0-9_]+$/.test(section)) return;
    const settingsDomain =
      typeof domain === "string" && /^[a-z0-9_]+$/.test(domain)
        ? domain
        : EXTRAS_SETTINGS.domain;
    const settingsDevice = typeof deviceId === "string" ? deviceId : null;
    event.preventDefault();
    event.stopPropagation();
    this._leave(() => {
      // Already in the settings: switch the section inside them. Calling
      // _setTab("settings") again would close them as the gear toggle does.
      if (this._tab === "settings") {
        this._settings.startWith(settingsDomain, section, settingsDevice);
        this._settings.showSection(true);
        this._settings.show();
        return;
      }
      this._setTab("settings", section, settingsDevice, settingsDomain);
    });
  }

  /** Load the small contribution modules declared in the tree. */
  _syncPanelContributions() {
    const settingsKey = JSON.stringify(this._tree?.panel_settings ?? []);
    if (settingsKey !== this._panelSettingsKey) {
      this._panelSettingsKey = settingsKey;
      this._syncSettingsEditors();
    }
    const manifests = Array.isArray(this._tree?.panel_contributions)
      ? this._tree.panel_contributions.filter((m) => m?.feature_id)
      : [];
    const key = JSON.stringify(manifests);
    if (key === this._panelContributionKey) {
      const failed = manifests.some(({ feature_id }) =>
        this._panelContributionErrors.has(feature_id),
      );
      const wait = Date.now() - this._panelContributionRetryAt < 10000;
      if (!failed || wait) return;
    }
    this._panelContributionKey = key;
    this._panelContributionRetryAt = Date.now();
    if (!manifests.length) {
      this._panelContributions = new Map();
      this._panelContributionErrors = new Map();
      this._panelContributionLoading = false;
      this._syncSettingsEditors();
      return;
    }
    this._panelContributionLoading = true;
    const loading = key;
    loadPanelContributions(
      manifests,
      CORE_PANEL_IDS,
      this._hass?.locale?.language,
    )
      .then(({ contributions, errors }) => {
        if (this._gone || this._panelContributionKey !== loading) return;
        this._panelContributions = contributions;
        this._panelContributionErrors = errors;
        this._panelContributionLoading = false;
        this._syncSettingsEditors();
        const part = this._contributionPartOfTab(this._tab);
        if (part?.settingsTab === this._tab && this._beforeSettings === "overview")
          this._beforeSettings = part.pages?.[0]?.id ?? this._beforeSettings;
        this._render();
      })
      .catch(() => {
        if (this._panelContributionKey === loading)
          this._panelContributionLoading = false;
      });
  }

  /** The feature-owned editors of settings sections, by their step id. */
  _syncSettingsEditors() {
    this._settingsEditorRegistry.clear();
    const panelUi = panelSettingsSections(this._tree)[PANEL_UI_STEP];
    if (panelUi) {
      this._settingsEditorRegistry.set(PANEL_UI_STEP, {
        create: createPanelSettings,
        navigation: {
          group: panelUi.group,
          label: panelUi.label,
          after: panelUi.after,
        },
        featureId: panelUi.feature_id,
      });
    }
    for (const part of contributionParts(this._panelContributions)) {
      if (!part.settingsSection || !part.settingsPage) continue;
      this._settingsEditorRegistry.set(part.settingsSection, {
        ...part.settingsPage,
        featureId: part.featureId,
      });
    }
    this._settings?.refreshPageSections?.();
    this._syncPanelSettingsEditor();
  }

  _panelUiChanged(event) {
    const { key, value } = event.detail ?? {};
    if (key === "open_on") {
      this._openOn = value;
      keep(OPEN_ON_KEY, this._openOn);
    } else if (key === "examples") this._showExamples(value);
  }

  _syncPanelSettingsEditor(element = null) {
    const editor = element?.classList?.contains("panel-ui-settings")
      ? element
      : this.shadowRoot?.querySelector(".panel-ui-settings");
    if (!editor) return;
    editor.openOnOptions = this._openOnChoices();
    editor.openOn = this._openOn;
    editor.showExamples = this._examples;
  }

  /** Load the small example modules of these features. */
  _syncPanelExamples(features) {
    const wanted = new Set(features.map(({ id }) => id));
    const all = Array.isArray(this._tree?.panel_examples)
      ? this._tree.panel_examples.filter((m) => m?.feature_id)
      : [];
    const manifests = all.filter(({ feature_id }) => wanted.has(feature_id));
    const key = JSON.stringify(manifests);
    if (key === this._panelExampleKey) {
      const failed = manifests.some(({ feature_id }) =>
        this._panelExampleErrors.has(feature_id),
      );
      const wait = Date.now() - this._panelExampleRetryAt < 10000;
      if (!failed || wait) return;
    }
    this._panelExampleKey = key;
    this._panelExampleRetryAt = Date.now();
    if (!manifests.length) {
      this._panelExamples = new Map();
      this._panelExampleErrors = new Map();
      this._panelExampleLoading = false;
      return;
    }
    this._panelExampleLoading = true;
    const loading = key;
    const controls = all
      .filter((manifest) => manifest.ventilation_control)
      .map((manifest) => ({
        ...manifest.ventilation_control,
        feature_id: manifest.feature_id,
      }));
    const support = createExampleSupport(
      renderHome,
      renderVentilation,
      controls,
    );
    loadPanelExamples(manifests, support)
      .then(({ examples, errors }) => {
        if (this._gone || this._panelExampleKey !== loading) return;
        this._panelExamples = examples;
        this._panelExampleErrors = errors;
        this._panelExampleLoading = false;
        this._render();
      })
      .catch(() => {
        if (this._panelExampleKey === loading)
          this._panelExampleLoading = false;
      });
  }

  /** The panel example metadata of a feature, when it declares one. */
  _exampleManifest(id) {
    return (this._tree?.panel_examples ?? []).find(
      (manifest) => manifest.feature_id === id,
    );
  }

  /** The visible operational parts contributed by enabled features. */
  _featureParts() {
    this._syncPanelContributions();
    return contributionParts(this._panelContributions)
      .filter((part) => contributionValue(part.visible, this._tree) ?? true)
      .map((part) => {
        const pages = part.pages ?? [];
        return {
          ...part,
          pages,
          tabs: [
            ...pages.map(({ id }) => id),
            ...(part.settingsTab ? [part.settingsTab] : []),
          ],
        };
      })
      .filter((part) => part.pages.length);
  }

  /** The enabled feature contributions whose module could not be loaded. */
  _failedContributionParts() {
    const manifests = Array.isArray(this._tree?.panel_contributions)
      ? this._tree.panel_contributions.filter((m) => m?.feature_id)
      : [];
    const features = this._tree?.features ?? [];
    return manifests
      .filter(({ feature_id }) => this._panelContributionErrors.has(feature_id))
      .map(({ feature_id }) => {
        const feature = features.find(({ id }) => id === feature_id);
        return {
          id: feature_id,
          name: feature?.name ?? feature_id,
          color: "var(--error-color, #db4437)",
          icon: featureIcon(feature_id),
        };
      });
  }

  /** The feature contribution a tab belongs to, when there is one. */
  _contributionPartOfTab(tab) {
    return this._featureParts().find((part) => part.tabs.includes(tab));
  }

  /** The parts that are shown, each with its pages and tabs. */
  _parts() {
    const tabs = super._visibleTabs();
    // The devices come first: they are of all components, and always there.
    // Shell parts declare their pages like feature parts do; one page of a
    // shell part is a shell-rendered view rather than a slotted element.
    const shellPage = (id, name) => ({ id, name });
    const parts = [
      {
        id: "overview",
        pages: [shellPage("overview", "Overview")],
        tabs: ["overview"],
      },
      {
        id: "devices",
        pages: [shellPage("devices", "Devices")],
        tabs: ["devices"],
      },
    ];
    if (tabs.includes("home"))
      parts.push({
        id: "heating",
        pages: [shellPage("home", "Heating")],
        tabs: ["home"],
      });
    if (tabs.includes("ventilation"))
      parts.push({
        id: "ventilation",
        pages: this._ventilationPages(),
        tabs: this._ventilationPages().map(({ id }) => id),
      });
    if (this._small)
      parts.push({
        id: "gateways",
        pages: [shellPage("gateways", "Gateways")],
        tabs: ["gateways"],
      });
    parts.push(...this._featureParts());
    return parts.map((part) => ({ ...PARTS[part.id], ...part }));
  }

  /**
   * The pages of the ventilation part: the shell-rendered summary, and the
   * fan cards when a detailed ventilation card feature is enabled. The fan
   * picker is shared scoped context above the pages, not a view of its own.
   */
  _ventilationPages() {
    const pages = [{ id: "ventilation", name: "Summary" }];
    if (this._tree?.ventilation_card)
      pages.push({ id: "ventilation-cards", name: "Fan cards" });
    return pages;
  }

  /**
   * The Fan cards page: the detailed card of each shown fan. The zoom is a
   * drill-down over the part, not a page: inline instead of the cards on a
   * narrow view, an overlay on a wide one.
   */
  _ventilationCardsBody() {
    const zoomed = this._zoomedFan();
    if (zoomed && this._narrow) return fanZoomView(this._hass, zoomed, { narrow: true });
    return (
      ventilationFanCardsPage(this._hass, this._tree, this._fan) +
      (zoomed ? fanZoomView(this._hass, zoomed) : "")
    );
  }

  /** The part that is open, or undefined in the settings. */
  _part() {
    return this._parts().find((part) => part.tabs.includes(this._tab));
  }

  _visibleTabs() {
    return this._parts().flatMap((part) => part.tabs);
  }

  /**
   * Back to the overview that a part was opened from is a step back, not
   * one more: the Back button of a phone then leaves the panel.
   */
  _setTab(tab, section = null, deviceId = null, settingsDomain = null) {
    const from = this._tab;
    // In a feature part the gear is for that feature when it says so. A
    // workspace deep link names its own section instead, and is not the gear.
    const featureSettings = this._part()?.settingsTab;
    if (
      tab === "settings" &&
      !section &&
      !deviceId &&
      !settingsDomain &&
      featureSettings
    )
      tab = featureSettings;
    if (tab === "overview" && history.state?.[FROM_OVERVIEW]) {
      history.back();
      return;
    }
    super._setTab(tab, section, deviceId, settingsDomain);
    if (tab !== from)
      history.replaceState(
        { ...history.state, [FROM_OVERVIEW]: from === "overview" },
        "",
      );
  }

  _showTab(tab, section = null, deviceId = null, settingsDomain = null) {
    super._showTab(tab, section, deviceId, settingsDomain);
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
   * last. A part that is not there, as one of a feature that was turned off,
   * leaves the first: the overview.
   */
  _openOnChoices() {
    return [
      ...this._parts().map(({ name, tabs }) => [tabs[0], name]),
      [LAST_USED, "The page I used last"],
    ];
  }

  /** The gateways are not on Devices: all is done where they are. */
  _managed() {
    return super._managed().filter((d) => !isGateway(d));
  }

  /** Also where: it is not in the list that says so. */
  get _gatewayFirst() {
    return `Accept the gateway (HGI) first, ${
      this._small ? "on the Gateways page" : "in the bar at the top"
    }.`;
  }

  get _syncPlace() {
    return this._small
      ? "on the Gateways page"
      : "under Actions in the bar at the top";
  }

  get _devicesPlace() {
    return this._small ? "on the Devices page" : super._devicesPlace;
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
      return d ? row + this._gatewayDecide(d, all, can) : row;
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
    // The settings and feature pages do not show what went wrong.
    const error =
      this._inSettings || this._contributionPage(this._tab)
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

  /**
   * Below its line, as a click on that opens the gateway in Home Assistant:
   * its health problems, and what can be done with it.
   */
  _gatewayDecide(d, all, can) {
    const isNew = d.status === "new";
    const parts = [this._problemChips(d)];
    if (can && (all || isNew)) {
      if (d.in_schema || isNew)
        parts.push(`<label>Owner ${this._ownerCell(d, null)}</label>`);
      parts.push(
        this._busy.has(d.device_id)
          ? "…"
          : this._weakButtons(d) + this._actionButtons(d, null),
      );
    }
    const row = parts.join("");
    return row ? `<li class="decide-row">${row}</li>` : "";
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
    this._syncPanelContributions();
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
    this._syncPanelSettingsEditor();
  }

  /** The page, for when the user wants it again the next time. */
  _remember() {
    // Contribution settings may not be loaded yet, but the contract gives
    // them this suffix.
    if (!this._inSettings && !this._tab.endsWith("-settings"))
      keep(LAST_TAB_KEY, this._tab);
  }

  _renderTitle() {
    if (!this._small || this._tab === "overview")
      return super._renderTitle();
    return `<button class="icon" id="to-overview" data-tab="overview"
          title="Back to the overview" aria-label="Back to the overview">${outline(
            BACK_PATH,
          )}</button>
        <h1>${esc(this._part()?.name ?? "Settings")}</h1>`;
  }

  /** The counts in the tab or box of a part. */
  _partBadges(part) {
    if (part.contribution)
      return contributionValue(part.badge, this._tree) ?? "";
    // To be done in the heating, or on Devices.
    const missing = ["heating", "devices"].includes(part.id)
      ? missingCount(this._missingFaked().length)
      : "";
    return (part.id === "devices" ? this._acceptBadge() : "") + missing;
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
              esc(part.name)
            }${this._partBadges(part)}</button>`,
          )
          .join("")}</nav>`;
    if (open) return parts + this._partTabs(open);
    return parts;
  }

  /** The pages row of the open part, whatever owner its content has. */
  _partTabs(part) {
    // One page is already represented by the part itself.
    if ((part.pages ?? []).length === 1) return "";
    return `<nav>${(part.pages ?? [])
      .map(
        (page) =>
          `<button class="tab ${
            page.id === this._tab ? "on" : ""
          }" data-tab="${page.id}">${esc(page.name)}${
            contributionValue(page.badge, this._tree) ?? ""
          }</button>`,
      )
      .join("")}</nav>`;
  }

  _rows(part) {
    const tree = this._tree;
    let rows;
    if (part.contribution)
      rows = part.overviewRows
        ? (contributionValue(part.overviewRows, this._hass, tree) ?? [])
        : [];
    else if (part.id === "heating")
      rows = heatingRows(this._hass, tree, this._small);
    else if (part.id === "devices") rows = this._deviceRows();
    else if (part.id === "ventilation")
      rows = ventilationRows(this._hass, tree.ventilation, this._small);
    else if (part.id === "gateways") {
      rows = gatewayRows(this._hass, tree.gateways ?? [], this._wait.waiting);
      const scanned = this._scannedGateways();
      const wrong = scanned.flatMap((d) => problems(d).map(([label]) => label));
      if (wrong.length)
        rows.push(["Health", [...new Set(wrong)].join(", "), "warn"]);
      const isNew = scanned.filter((d) => d.status === "new");
      if (isNew.length) rows.push(["New gateways", String(isNew.length), "new"]);
    } else rows = [];
    const missing = part.id === "heating" ? this._missingFaked().length : 0;
    if (missing)
      rows.push(["Faked sensors not detected", String(missing), "bad"]);
    return rows;
  }

  /** The controllers, and what the scan of ramses_cc has found. */
  _deviceRows() {
    const rows = [["Controllers", String(this._tree.systems.length)]];
    if (!this._data) return rows;
    if (!this._data.scan_enabled) return [...rows, ["The device scan is off"]];
    const counts = this._counts();
    rows.push(["Devices found", String(counts.all)]);
    const toAccept = this._toAccept();
    if (toAccept) rows.push(["New devices", String(toAccept), "new"]);
    if (counts.problems)
      rows.push(["Problems", String(counts.problems), "warn"]);
    return rows;
  }

  /** The feature page a tab belongs to, with its part. */
  _contributionPage(tab) {
    const part = this._contributionPartOfTab(tab);
    const page = part?.pages?.find(({ id }) => id === tab);
    return part && page ? { part, page } : null;
  }

  /** The cache key of the card of a feature page. */
  _contributionCardKey({ part, page }) {
    return `${part.featureId}:${page.shared ?? page.id}`;
  }

  get _tabsSettled() {
    return !this._panelContributionLoading;
  }

  _ownPage(notes) {
    if (this._tab === "overview") return notes + this._overviewPage();
    if (this._tab === "gateways") return notes + this._gatewayPage();
    if (this._tab === "ventilation-cards")
      return notes + this._ventilationCardsBody();
    if (this._contributionPage(this._tab))
      return '<div id="feature-slot"><p class="empty">Loading…</p></div>';
    if (!this._tabsSettled && !this._visibleTabs().includes(this._tab))
      return '<div id="feature-slot"><p class="empty">Loading…</p></div>';
    return null;
  }

  /** A feature card keeps itself up to date, once it is there. */
  _keepsPage() {
    return (
      super._keepsPage() ||
      Boolean(
        this._contributionCards[this._contributionCardKeys[this._tab]]
          ?.isConnected,
      )
    );
  }

  /**
   * Put the card of the open feature page in its place. The card is kept:
   * it still has what the user picked when it is opened again.
   */
  async _mountContributionCard() {
    const tab = this._tab;
    const found = this._contributionPage(tab);
    const slot = this.shadowRoot.getElementById("feature-slot");
    if (!found || !slot) return;
    const loaded = await this._loadContributionCard(found);
    // Another page was opened meanwhile, or this one was drawn again.
    if (this.shadowRoot.getElementById("feature-slot") !== slot) return;
    if (!loaded) {
      slot.innerHTML = `<p class="empty">This page of the ${esc(
        found.part.name.toLowerCase(),
      )} could not be loaded.</p>`;
      return;
    }
    const key = this._contributionCardKey(found);
    let card = this._contributionCards[key];
    if (!card) {
      card = document.createElement(found.page.element);
      this._contributionCards[key] = card;
      this._contributionCardFeatures[key] = found.part.featureId;
    }
    const config = {
      ...(card.getDefaultConfig?.() ?? {}),
      ...(found.page.config ?? {}),
    };
    const configKey = JSON.stringify(config);
    if (this._contributionCardConfigs[key] !== configKey) {
      card.setConfig(config);
      this._contributionCardConfigs[key] = configKey;
    }
    this._contributionCardKeys[tab] = key;
    // Connect before hass: a card kept from before can then resume its own
    // local UI state instead of being restarted while still disconnected.
    slot.replaceChildren(card);
    card.hass = this._hass;
  }

  /** Import the module of a feature card once; whether the card is there. */
  async _loadContributionCard({ part, page }) {
    if (!customElements.get(page.element)) {
      this._contributionLoads[page.id] ??= ensureCustomElement(
        part.featureId,
        page,
      ).catch(() => false);
      await this._contributionLoads[page.id];
      if (!customElements.get(page.element))
        this._contributionLoads[page.id] = null;
    }
    // Cards can ask the feature list that the browser loaded with the page,
    // which is older than the switch.
    const { features } = window.ramsesExtras ?? {};
    if (features) features[part.featureId] = true;
    return Boolean(customElements.get(page.element));
  }

  _box(part) {
    const { systems } = this._tree;
    const rows = this._rows(part);
    const bad = rows.some(([, , look]) => look === "bad");
    // The picture has buttons of its own, so it cannot be in the button.
    return `<div class="box-place">
        <div class="behind" aria-hidden="true" inert>${
          (part.contribution && part.overviewBackground
            ? contributionValue(part.overviewBackground, this._hass)
            : undefined) ??
          CORE_BEHIND[part.id]?.(this._hass) ??
          ""
        }</div>
        <button class="box ${bad ? "bad" : ""}" data-tab="${part.tabs[0]}">
          <span class="box-head">${outline(part.icon, part.color)}<span>${
            esc(part.name)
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
        </button></div>`;
  }

  /** A feature that is on, and is only a card for the dashboards. */
  _cardBox({ id, name }) {
    const page = this._panelExamples.get(id);
    return `<div class="box-place" data-card-only="${esc(id)}">
        ${
          page
            ? `<div class="behind" aria-hidden="true" inert>${page(
                this._hass,
              )}</div>`
            : ""
        }
        <div class="box still">
          <span class="box-head">${outline(featureIcon(id))}<span>${esc(
            name,
          )}</span></span>
          <span class="box-row"><span>No settings here, just use the card</span></span>
          <span class="box-row"><span>On a Home Assistant dashboard: Add card, then ${esc(
            name,
          )}</span></span>
        </div></div>`;
  }

  _failedContributionBox(part) {
    return `<div class="box-place">
        <div class="box bad failed">
          <span class="box-head">${outline(part.icon, part.color)}<span>${
            esc(part.name)
          }</span></span>
          <span class="box-row"><span>Panel contribution</span><b class="bad">could not be loaded</b></span>
        </div></div>`;
  }

  _overviewPage() {
    if (this._treeError) return `<div class="error">${esc(this._treeError)}</div>`;
    if (!this._hass || !Array.isArray(this._tree?.systems))
      return `<p class="empty">Loading…</p>`;
    const parts = this._parts().filter((part) => part.id !== "overview");
    const failed = this._failedContributionParts();
    // Devices and gateways are operational; the other parts are what the
    // overview is really about.
    const some =
      parts.some((part) => !["devices", "gateways"].includes(part.id)) ||
      failed.length > 0;
    const cards = (this._tree.features ?? []).filter(
      ({ id, enabled }) => enabled && this._exampleManifest(id)?.card_only,
    );
    return `<div class="overview ${some ? "" : "alone"} ${
      this._perRow === PER_ROW[0] ? "" : `per-row per-${this._perRow}`
    }">${perRowSwitch("Cards", "data-per-row", PER_ROW, this._perRow)}
        <div class="boxes">${parts.map((part) => this._box(part)).join("")}${failed
          .map((part) => this._failedContributionBox(part))
          .join("")}${cards
          .map((feature) => this._cardBox(feature))
          .join("")}</div>
        ${this._moreFeatures(some, cards)}</div>${this._chooseDialog()}`;
  }

  /**
   * An example of each feature that is off, and how to turn it on. `cards`
   * are those that are on and have their example behind their box.
   */
  _moreFeatures(some, cards) {
    const features = this._tree.features ?? [];
    const on = features.filter((f) => f.enabled);
    if (on.some((f) => f.id === this._turningOn?.id)) this._turningOn = null;
    // They can be hidden once there is something else to see.
    const canHide = some || on.length > 0;
    const off = features.filter((f) => !f.enabled);
    const hidden = canHide && !this._examples;
    const seen = hidden ? cards : [...cards, ...off];
    if (seen.length) this._syncPanelExamples(seen);
    if (!off.length) return "";
    const order = (this._tree.panel_examples ?? []).map(
      ({ feature_id }) => feature_id,
    );
    const place = ({ id }) => {
      const index = order.indexOf(id);
      return index === -1 ? order.length : index;
    };
    off.sort((a, b) => place(a) - place(b));
    // Hidden: only the tick is left, to have them back.
    return `<section class="more">
          <div class="more-head"><h2>${
            some ? "More features" : "There is more to see"
          }</h2>${
            canHide
              ? `<label><input type="checkbox" id="examples" ${
                  hidden ? "" : "checked"
                }> Show examples</label>`
              : ""
          }</div>${
            hidden
              ? ""
              : `
          <p>${
            some
              ? ""
              : "Please turn on a feature to enjoy the full beauty of this page. "
          }These are examples, with made-up values.${
            canHide ? " Untick to hide them." : ""
          } <button class="link" id="choose-features">All features</button></p>
          <div class="examples">${off.map((f) => this._example(f)).join("")}</div>`
          }
        </section>`;
  }

  _example({ id, name, description }) {
    const manifest = this._exampleManifest(id);
    const page = this._panelExamples.get(id);
    const fan = Boolean(manifest?.requires_fan);
    const asks = Boolean(manifest?.turn_on_in_settings);
    // It is there once Ramses Extras has reloaded. Else it can be tried again.
    const since = Date.now() - (this._turningOn?.at ?? -Infinity);
    const busy = since < RELOAD_MS ? this._turningOn.id : null;
    let does = asks ? "Turn on in the settings" : "Turn on";
    if (busy === id) does = "Turning on…";
    return `<section class="example" data-example="${esc(id)}">
            <h3>${outline(featureIcon(id))}<span>${esc(name)}</span></h3>
            <p>${esc(description)}</p>
            ${
              page
                ? `<div class="example-page" aria-hidden="true" inert>${page(
                    this._hass,
                  )}</div>`
                : ""
            }
            <div class="example-foot">${
              fan && !this._tree.ventilation?.length ? "<span>Needs a fan</span>" : ""
            }<button class="assign-btn" data-turn-on="${esc(id)}" ${
              busy ? "disabled" : ""
            } aria-label="${esc(`${does}: ${name}`)}">${does}</button></div>
          </section>`;
  }

  /** Whether there are examples: kept in this browser. */
  _showExamples(show) {
    this._examples = show;
    keep(EXAMPLES_KEY, show ? "1" : "0");
    this._render();
  }

  _openDialog() {
    return super._openDialog() || this._choosing;
  }

  _noDialog() {
    super._noDialog();
    const asked = this._choosing;
    this._choosing = null;
    asked?.answer(null);
  }

  /** What to show of a feature that is being turned on: null to cancel. */
  _choose(id, parts) {
    // The page was left before there was an answer.
    if (this._gone || this._tab !== "overview") return Promise.resolve(null);
    this._noDialog();
    const { name } = this._tree.features.find((f) => f.id === id);
    return new Promise((answer) => {
      this._choosing = { name, parts, answer };
      this._render();
    });
  }

  _chooseDialog() {
    if (!this._choosing) return "";
    const { name, parts } = this._choosing;
    return `<div class="overlay" data-choose-cancel>
        <div class="dialog" role="dialog" aria-label="Turn on ${esc(name)}">
          <h2>Turn on ${esc(name)}</h2>
          <p class="muted">What do you want to see? You can change this
            later, in the settings.</p>
          ${parts
            .map(
              ({ name: part, label: text, on }) =>
                `<label class="tick"><input type="checkbox" data-part="${esc(
                  part,
                )}" ${on ? "checked" : ""}>${esc(text)}</label>`,
            )
            .join("")}
          <div class="dialog-actions">
            <button data-choose-cancel>Cancel</button>
            <button class="primary" id="chosen">Turn on</button>
          </div>
        </div>
      </div>`;
  }

  /** The ticks as they are now: turn it on with those. */
  _chosen() {
    const { parts, answer } = this._choosing;
    this._choosing = null;
    // It starts now, not when it was asked.
    this._turningOn.at = Date.now();
    this._render();
    answer(Object.fromEntries(parts.map(({ name, on }) => [name, on])));
  }

  _chooseFeatures() {
    this._setTab("settings", "features");
    // On a phone Back goes to the list, as when it was picked there.
    this._sectionOpened();
  }

  /** A button of an example. */
  async _turnOn(id) {
    if (this._exampleManifest(id)?.turn_on_in_settings) {
      this._chooseFeatures();
      return;
    }
    this._turningOn = { id, at: Date.now() };
    this._error = null;
    this._render();
    try {
      const done = await turnOn(this._hass, id, (parts) =>
        this._choose(id, parts),
      );
      if (done) {
        // The settings have another list of sections now.
        await this._settings.forget();
        this._settingsSaved();
      } else {
        this._turningOn = null;
        if (done === false) this._chooseFeatures();
      }
    } catch (err) {
      this._turningOn = null;
      const { name } = this._tree.features.find((f) => f.id === id);
      this._error = `${name}: ${err?.body?.message || errorText(err)}`;
    }
    this._render();
  }

  _bind() {
    super._bind();
    this.shadowRoot
      .getElementById("examples")
      ?.addEventListener("change", (e) => this._showExamples(e.target.checked));
    this.shadowRoot
      .getElementById("choose-features")
      ?.addEventListener("click", () => this._chooseFeatures());
    for (const b of this.shadowRoot.querySelectorAll("[data-per-row]"))
      b.addEventListener("click", () => {
        this._perRow = b.dataset.perRow;
        keep(PER_ROW_KEY, this._perRow);
        this._render();
      });
    for (const b of this.shadowRoot.querySelectorAll("[data-turn-on]"))
      b.addEventListener("click", () => this._turnOn(b.dataset.turnOn));
    for (const el of this.shadowRoot.querySelectorAll("[data-choose-cancel]"))
      el.addEventListener("click", (e) => {
        if (e.target === el) this._closeDialog();
      });
    for (const tick of this.shadowRoot.querySelectorAll("[data-part]"))
      tick.addEventListener("change", () => {
        const { parts } = this._choosing;
        parts.find(({ name }) => name === tick.dataset.part).on = tick.checked;
      });
    this.shadowRoot
      .getElementById("chosen")
      ?.addEventListener("click", () => this._chosen());
    this._mountContributionCard();
  }
}

const STYLE = `${EXAMPLE_STYLE}${DESCRIBED_STYLE}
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
    display: grid; gap: 16px; max-width: 1400px;
    margin: 0 auto;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  }
  /* As high as the highest in its row. */
  .box-place {
    display: grid; position: relative; min-width: 0;
    border-radius: var(--ha-card-border-radius, 12px);
    background: var(--card-background-color);
  }
  /* In the free space of the box; in a full one it starts below the title. */
  .behind {
    --size: 0.65;
    position: absolute; inset: calc(60px / var(--size)) 0 0; zoom: var(--size);
    display: flex; flex-direction: column; align-items: center;
    overflow: hidden; opacity: 0.1; border-radius: 0 0 12px 12px;
  }
  .behind > * {
    flex: none; width: 350px; margin: auto 0 0; padding-bottom: 14px;
  }
  .box {
    display: flex; flex-direction: column; padding: 4px 16px 8px;
    position: relative; min-width: 0; text-align: left; font-size: 15px;
    border-radius: var(--ha-card-border-radius, 12px);
    border: 1px solid var(--divider-color); background: none;
    color: var(--primary-text-color);
    /* Keeps the picture out of the letters. */
    text-shadow: 0 0 3px var(--card-background-color),
      0 0 3px var(--card-background-color), 0 0 6px var(--card-background-color);
  }
  .box:not(.still):hover { border-color: var(--primary-color); }
  .box.still { cursor: default; }
  .box.bad { border-color: var(--error-color, #db4437); }
  .box.failed:hover { border-color: var(--error-color, #db4437); }
  .overview { max-width: 1400px; margin: 0 auto; }
  .overview .phone-cols {
    display: flex; justify-content: flex-end; margin-bottom: 10px;
  }
  .overview.alone {
    display: flex; flex-wrap: wrap; align-items: flex-start; gap: 12px 20px;
  }
  .alone .phone-cols { flex: 1 0 100%; margin: 0; }
  .alone .boxes { flex: 1 1 280px; margin: 0; }
  .alone .more { flex: 4 1 min(100%, 480px); margin-top: 0; min-width: 0; }
  /* The features that are off: the real page, small and faint. */
  .more { margin-top: 28px; color: var(--secondary-text-color); }
  .more-head {
    display: flex; flex-wrap: wrap; align-items: center; gap: 4px 16px;
    justify-content: space-between; color: var(--primary-text-color);
  }
  .more h2 { margin: 0; font-size: 18px; font-weight: 500; }
  .more > p { margin: 4px 0 14px; }
  .more label { display: flex; align-items: center; gap: 8px; cursor: pointer; }
  .more .link {
    padding: 0; border: none; background: none; font: inherit;
    color: var(--primary-color); cursor: pointer;
  }
  .more .link:hover { text-decoration: underline; }
  .examples {
    display: grid; gap: 16px;
    grid-template-columns: repeat(auto-fill, minmax(min(100%, 230px), 1fr));
  }
  .example {
    display: flex; flex-direction: column; gap: 8px; min-width: 0;
    padding: 12px 14px; border: 2px dashed var(--divider-color);
    border-radius: var(--ha-card-border-radius, 12px);
  }
  .example h3 {
    display: flex; align-items: center; gap: 10px; margin: 0;
    font-size: 15px; font-weight: 500;
  }
  .example .outline { width: 20px; height: 20px; flex: none; }
  .example > p {
    margin: 0; font-size: 12px; line-height: 1.4; min-height: 2.8em;
  }
  .example-page {
    zoom: 0.55; height: 300px; overflow: hidden; opacity: 0.45;
    mask-image: linear-gradient(#000 70%, transparent);
    transition: opacity 0.2s;
  }
  .example:hover .example-page { opacity: 0.8; }
  .example-page .system { margin: 0; }
  .example-foot {
    display: flex; align-items: center; justify-content: flex-end; gap: 8px;
    margin-top: auto; font-size: 12px;
  }
  .example-foot span { margin-right: auto; }
  .example .assign-btn { flex-shrink: 1; opacity: 0.75; }
  .example:hover .assign-btn, .example .assign-btn:focus-visible { opacity: 1; }
  .example .assign-btn:disabled { cursor: progress; }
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
  .box-row b { font-weight: 600; text-align: right; }
  .box-row .good { color: var(--success-color, #43a047); }
  .box-row .warn { color: var(--warning-color, #ffa600); }
  .box-row .bad { color: var(--error-color, #db4437); }
  .box-row .new { color: var(--info-color, #039be5); }
  .sys-line {
    display: flex; justify-content: space-between; gap: 12px;
    padding: 9px 0 4px; border-top: 1px solid var(--divider-color);
  }
  .sys-line b { font-weight: 600; min-width: 0; }
  .sys-line span { flex: none; }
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
  .zone-line b { font-weight: 600; }
  .panel-ui-settings label {
    display: flex; align-items: center; gap: 12px; min-height: 56px;
    color: inherit; cursor: pointer; border-top: 1px solid var(--divider-color);
  }
  .panel-ui-settings label:first-of-type { border-top: 0; }
  .panel-ui-settings span { flex: 1; padding: 8px 0; }
  .panel-ui-settings small { display: block; font-size: 13px; color: var(--secondary-text-color); }
  .panel-ui-settings input { flex: none; width: 20px; height: 20px; }
  .panel-ui-settings select {
    flex: none; max-width: 50%; padding: 8px; font: inherit; font-size: 15px;
    cursor: pointer; border-radius: 6px; border: 1px solid var(--divider-color);
    background: var(--card-background-color); color: inherit;
  }
  /* A number of cards per row that was picked. */
  .per-1 { --per-row: 1; }
  .per-2 { --per-row: 2; }
  .per-3 { --per-row: 3; }
  .per-row :is(.boxes, .examples) {
    grid-template-columns: repeat(var(--per-row), minmax(0, 1fr));
  }
  /* Without any component the examples are the row, next to the boxes. */
  @media (min-width: 561px) {
    .per-row.alone .boxes {
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
    }
  }
  /* A phone in portrait: compact cards when there are two or three. */
  @media (max-width: 560px) {
    .alone .boxes { flex-basis: 100%; }
    .behind { --size: 0.55; }
    :is(.per-2, .per-3) :is(.boxes, .examples) { gap: 10px; }
    :is(.per-2, .per-3) .box { padding: 0 10px 4px; font-size: 13px; }
    :is(.per-2, .per-3) .box-head { gap: 8px; min-height: 46px; font-size: 15px; }
    :is(.per-2, .per-3) .box-head .outline { width: 20px; height: 20px; }
    :is(.per-2, .per-3) .box-head .outline:last-child { width: 14px; height: 14px; }
    :is(.per-2, .per-3) .box-row { flex-wrap: wrap; gap: 0 8px; padding: 7px 0; }
    :is(.per-2, .per-3) .box-row b { margin-left: auto; }
    :is(.per-2, .per-3) .example { padding: 10px; }
    :is(.per-2, .per-3) .example h3 { font-size: 13px; gap: 8px; }
    :is(.per-2, .per-3) .example-page { zoom: 0.4; }
    :is(.per-2, .per-3) .behind { --size: 0.48; }
    :is(.per-2, .per-3) .example-foot { flex-wrap: wrap; }
    .per-3 :is(.boxes, .examples) { gap: 8px; }
    .per-3 .box { padding: 0 8px 4px; font-size: 12px; }
    .per-3 .box-head { gap: 6px; font-size: 13px; }
    .per-3 .box-head .outline { width: 18px; height: 18px; }
    .per-3 .box-head .outline:last-child { display: none; }
    .per-3 .example { padding: 8px; }
    .per-3 .example h3 { font-size: 12px; gap: 6px; overflow-wrap: anywhere; }
    .per-3 .example > p { font-size: 11px; }
    .per-3 .example-page { zoom: 0.28; }
    .per-3 .behind { --size: 0.33; }
  }
`;

if (!customElements.get("ramses-extras-panel")) {
  customElements.define("ramses-extras-panel", RamsesExtrasPanel);
}
