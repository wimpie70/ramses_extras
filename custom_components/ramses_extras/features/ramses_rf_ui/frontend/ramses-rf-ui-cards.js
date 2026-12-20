/* global URL */
/**
 * RAMSES RF for Home Assistant dashboards. Loaded on every page.
 *
 * - Card `custom:ramses-rf-ui-home-card`: the panel's Home view on any
 *   dashboard. Options: `controller` (one controller id; default all),
 *   `show_other_devices` (default true), `title`.
 * - Dashboard strategy `custom:ramses-rf-ui`: Settings -> Dashboards ->
 *   Add dashboard -> "RAMSES RF UI". One view for all controllers, plus a
 *   view per controller when there is more than one.
 */

const CARD = "ramses-rf-ui-home-card";
const STRATEGY = "ramses-rf-ui";
const TREE_REFRESH_MS = 60000;

const { renderHome, HOME_STYLE, esc, openItem, bindHomeControls, homeBusy } =
  await import(
  new URL(
    `./ramses-rf-ui-home.js${new URL(import.meta.url).search}`,
    import.meta.url,
  ).href
);

/**
 * HA may set properties on the element before this module has defined
 * it (the module awaits an import). Those land as plain own properties
 * that hide the setters: take them over so the setters run.
 */
const adoptEarlyProps = (el, names) => {
  for (const name of names) {
    if (Object.prototype.hasOwnProperty.call(el, name)) {
      const value = el[name];
      delete el[name];
      el[name] = value;
    }
  }
};

/** The controller/zone/device tree, shared by all cards on a page. */
let treeCache = null;
let treePromise = null;
const loadTree = (hass, force = false) => {
  const fresh = treeCache && Date.now() - treeCache.at < TREE_REFRESH_MS;
  if (fresh && !force) return Promise.resolve(treeCache.tree);
  if (!treePromise) {
    treePromise = hass
      .callWS({ type: "ramses_extras/ramses_rf_ui/systems/tree" })
      .then((tree) => {
        treeCache = { tree, at: Date.now() };
        return tree;
      })
      .finally(() => {
        treePromise = null;
      });
  }
  return treePromise;
};

class RamsesRfUiHomeCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
    this._tree = null;
    this._error = null;
    this._queued = false;
    this._timer = null;
    this._selected = "all";
  }

  setConfig(config) {
    this._config = { show_other_devices: true, ...(config ?? {}) };
    this._render();
  }

  set hass(hass) {
    if (!hass) return;
    const first = !this._hass;
    this._hass = hass;
    if (first) this._fetch();
    else this._queue();
  }

  connectedCallback() {
    adoptEarlyProps(this, ["hass"]);
    this._timer = setInterval(() => this._fetch(), TREE_REFRESH_MS);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
  }

  async _fetch() {
    if (!this._hass) return;
    try {
      this._tree = await loadTree(this._hass);
      this._error = null;
    } catch (err) {
      this._error = err?.message || String(err);
    }
    this._render();
  }

  /** Redraw at most once a second as states change. */
  _queue() {
    if (this._queued) return;
    this._queued = true;
    setTimeout(() => {
      this._queued = false;
      // Don't close a mode/preset select under the user's mouse.
      if (homeBusy(this.shadowRoot)) this._queue();
      else this._render();
    }, 1000);
  }

  _visibleTree() {
    const tree = this._tree;
    if (!tree) return null;
    const { controller, show_other_devices: other } = this._config;
    return {
      systems: controller
        ? tree.systems.filter((s) => s.id === controller)
        : tree.systems,
      other_devices: other === false || controller ? [] : tree.other_devices,
    };
  }

  _render() {
    if (!this.shadowRoot) return;
    const title = this._config.title
      ? `<h1 class="card-title">${esc(this._config.title)}</h1>`
      : "";
    const body = this._hass
      ? renderHome(
          this._hass,
          this._visibleTree(),
          this._error,
          this._selected,
        )
      : "";
    this.shadowRoot.innerHTML = `<style>${HOME_STYLE}${CARD_STYLE}</style>
      <ha-card>${title}<div class="content">${body}</div></ha-card>`;
    bindHomeControls(this.shadowRoot, () => this._hass);
    this.shadowRoot.querySelectorAll("[data-system]").forEach((b) =>
      b.addEventListener("click", () => {
        this._selected = b.dataset.system;
        this._render();
      }),
    );
    this.shadowRoot.querySelectorAll("[data-more-info], [data-device]").forEach((el) =>
      el.addEventListener("click", (e) => {
        e.stopPropagation();
        openItem(this, this._hass, el);
      }),
    );
  }

  getCardSize() {
    return 8;
  }

  // Full width in a sections view.
  getGridOptions() {
    return { columns: "full", min_columns: 6 };
  }

  static getStubConfig() {
    return {};
  }
}

const CARD_STYLE = `
  :host {
    display: block;
    font-family: var(--ha-font-family-body, Roboto, sans-serif);
    color: var(--primary-text-color);
  }
  ha-card { overflow: hidden; }
  .card-title {
    margin: 0; padding: 16px 16px 0; font-size: 24px; font-weight: 400;
  }
  .content { padding: 12px; }
  .system { border: none; padding: 4px; margin-bottom: 8px; }
  .system + .system {
    border-top: 1px solid var(--divider-color); border-radius: 0;
    padding-top: 16px;
  }
`;

/** Dashboard strategy: a RAMSES RF UI dashboard, built from the tree. */
class RamsesRfUiDashboardStrategy extends HTMLElement {
  static async generate(config, hass) {
    let tree = { systems: [], other_devices: [] };
    try {
      tree = await loadTree(hass, true);
    } catch {
      // An empty dashboard still shows the card's own error.
    }
    const card = (extra = {}) => ({ type: `custom:${CARD}`, ...extra });
    const view = (title, path, cards, icon) => ({
      title,
      path,
      icon,
      type: "sections",
      max_columns: 4,
      sections: [{ type: "grid", cards }],
    });
    const views = [
      view("Home", "home", [card()], "ramses:logo"),
    ];
    if (tree.systems.length > 1) {
      for (const sys of tree.systems) {
        const climate = sys.entities.find((e) => e.startsWith("climate."));
        const name =
          hass.states[climate]?.attributes?.friendly_name || sys.id;
        views.push(
          view(
            name,
            sys.id.replace(/[^0-9a-z]/gi, "_"),
            [card({ controller: sys.id })],
          ),
        );
      }
    }
    return { title: config?.title || "RAMSES RF UI", views };
  }
}

if (!customElements.get(CARD)) {
  customElements.define(CARD, RamsesRfUiHomeCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: CARD,
    name: "RAMSES RF UI home",
    description:
      "Controllers, zones and their devices, with temperatures and heat demand.",
    preview: false,
  });
}

const STRATEGY_TAG = `ll-strategy-dashboard-${STRATEGY}`;
if (!customElements.get(STRATEGY_TAG)) {
  customElements.define(STRATEGY_TAG, RamsesRfUiDashboardStrategy);
  window.customStrategies = window.customStrategies || [];
  window.customStrategies.push({
    type: STRATEGY,
    strategyType: "dashboard",
    name: "RAMSES RF UI",
    description: "A dashboard of your RAMSES RF heating systems.",
  });
}
