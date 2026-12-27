/* global URL */
/**
 * RAMSES RF for Home Assistant dashboards. Loaded on every page.
 *
 * - Card `custom:ramses-rf-ui-home-card`: the panel's Home view on any
 *   dashboard. Options: `controller` (one controller id; default all),
 *   `show_other_devices` (default true), `show_ventilation` (default
 *   true), `title`, `phone_columns` (zones
 *   per row on a phone-width card: 2, the default, or 1),
 *   `controller_buttons` (default true: with more controllers, buttons to
 *   pick one).
 * - Dashboard strategy `custom:ramses-rf-ui`: Settings -> Dashboards ->
 *   Add dashboard -> "RAMSES RF UI". One view for all controllers, plus a
 *   view per controller when there is more than one.
 */

const CARD = "ramses-rf-ui-home-card";
const STRATEGY = "ramses-rf-ui";
const TREE_REFRESH_MS = 60000;

const {
  renderHome,
  HOME_STYLE,
  adoptEarlyProps,
  esc,
  openItem,
  bindHomeControls,
  homeBusy,
  systemName,
  Drawer,
  PacketLights,
  ReloadWait,
  RELOAD_NOTE,
  RELOAD_RETRY_MS,
} =
  await import(
  new URL(
    `./ramses-rf-ui-home.js${new URL(import.meta.url).search}`,
    import.meta.url,
  ).href
);

/** The controller/zone/device tree, shared by all cards on a page. */
let treeCache = null;
let treePromise = null;
const loadTree = (hass, force = false) => {
  // Half the time of the timer: it runs a little before the tree is a full
  // period old, and that must be a real refresh.
  const fresh = treeCache && Date.now() - treeCache.at < TREE_REFRESH_MS / 2;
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
    this._retry = null;
    this._selected = "all";
    this._drawer = new Drawer(`${HOME_STYLE}${CARD_STYLE}`);
    this._lights = new PacketLights(this.shadowRoot);
    this._wait = new ReloadWait();
    // The browser tab is hidden, or shown again.
    this._onSeen = () => {
      if (document.hidden) {
        this._lights.stop();
        return;
      }
      this._startTimer();
      this._fetchAnew();
      this._refresh();
    };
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

  /** Set by Home Assistant: "panel" when the card is a whole view. */
  set layout(layout) {
    this.toggleAttribute("page", layout === "panel");
  }

  connectedCallback() {
    const again = Boolean(this._hass);
    adoptEarlyProps(this, ["hass", "layout"]);
    document.addEventListener("visibilitychange", this._onSeen);
    this._startTimer();
    // Back on the page: what changed meanwhile.
    if (again) this._fetchAnew();
  }

  _startTimer() {
    clearInterval(this._timer);
    this._timer = setInterval(() => this._poll(), TREE_REFRESH_MS);
  }

  /** Fetch by itself: not in a hidden browser tab, which nobody sees. */
  _poll() {
    if (!document.hidden) this._fetch();
  }

  /** Fetch after a pause: RAMSES RF gets its time to reload from now on. */
  _fetchAnew() {
    this._wait = new ReloadWait();
    this._fetch();
  }

  disconnectedCallback() {
    document.removeEventListener("visibilitychange", this._onSeen);
    clearInterval(this._timer);
    clearTimeout(this._retry);
    this._timer = null;
    this._lights.stop();
  }

  async _fetch() {
    if (!this._hass) return;
    try {
      this._tree = await loadTree(this._hass);
      this._error = null;
      this._wait.loaded();
    } catch (err) {
      this._error = this._wait.failed(err);
    }
    clearTimeout(this._retry);
    if (this._wait.waiting && this._timer)
      this._retry = setTimeout(() => this._poll(), RELOAD_RETRY_MS);
    this._refresh();
  }

  /** Redraw at most once a second as states change. */
  _queue() {
    if (this._queued) return;
    this._queued = true;
    setTimeout(() => {
      this._queued = false;
      this._refresh();
    }, 1000);
  }

  /** Redraw for new data: only when it looks different, and is seen. */
  _refresh() {
    if (document.hidden) return;
    // Don't close a mode/preset select under the user's mouse, or redraw
    // between the press and the release of a click.
    if (homeBusy(this.shadowRoot) || this._drawer.pressed) this._queue();
    else this._render(true);
  }

  _visibleTree() {
    const tree = this._tree;
    if (!tree) return null;
    const { controller, show_other_devices: other } = this._config;
    const rest = other !== false && !controller;
    const vent = this._config.show_ventilation !== false && !controller;
    return {
      systems: controller
        ? tree.systems.filter((s) => s.id === controller)
        : tree.systems,
      ventilation: vent ? tree.ventilation : [],
      gateways: rest ? tree.gateways : [],
      other_devices: rest ? tree.other_devices : [],
    };
  }

  _render(onlyIfNew = false) {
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
          {
            phoneColumns: Number(this._config.phone_columns) === 1 ? 1 : 2,
            reloading: this._wait.waiting,
            controllerButtons: this._config.controller_buttons !== false,
          },
        )
      : "";
    const note = this._wait.waiting ? RELOAD_NOTE : "";
    const html = `<ha-card>${title}<div class="content">${note}${body}</div></ha-card>`;
    const drawn = this._drawer.draw(this.shadowRoot, html, onlyIfNew);
    this._lights.update(this._hass);
    if (!drawn) return;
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
  :host(:not([page])) .system {
    border: none; padding: 4px; margin-bottom: 8px;
  }
  :host(:not([page])) .system + .system {
    border-top: 1px solid var(--divider-color); border-radius: 0;
    padding-top: 16px;
  }
  /* A whole view: as the Home tab of the panel, with its page padding and
     no card around it. Home Assistant takes the round corners of all
     cards in such a view away, and keeps them to restore. */
  :host([page]) ha-card {
    --ha-card-border-radius: var(--restore-card-border-radius, 12px);
    background: none; border: none; box-shadow: none; overflow: visible;
  }
  :host([page]) .content { padding: 16px; }
  @media (max-width: 600px) {
    :host([page]) .content { padding: 10px; }
  }
  @media (orientation: landscape) and (max-height: 500px) {
    :host([page]) .content { padding: 8px 10px; }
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
    // A panel view: the card over the whole page. In a sections view the one
    // section would be a single column, as wide as a phone on any screen.
    const view = (title, path, viewCard, icon) => ({
      title,
      path,
      icon,
      type: "panel",
      cards: [viewCard],
    });
    // The tabs of the dashboard pick the controller.
    const views = [
      view("Home", "home", card({ controller_buttons: false }), "ramses:logo"),
    ];
    if (tree.systems.length > 1) {
      for (const sys of tree.systems) {
        views.push(
          view(
            systemName(hass, sys),
            sys.id.replace(/[^0-9a-z]/gi, "_"),
            card({ controller: sys.id }),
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
