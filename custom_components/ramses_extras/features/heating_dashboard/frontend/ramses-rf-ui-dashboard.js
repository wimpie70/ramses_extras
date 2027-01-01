/* global URL */
/**
 * The dashboard strategy `custom:ramses-rf-ui`: Settings -> Dashboards ->
 * Add dashboard -> "RAMSES RF UI". One view for all controllers, plus a view
 * per controller when there is more than one. Loaded on every page, while its
 * switch is on.
 */

const load = (name) =>
  import(
    new URL(`./${name}${new URL(import.meta.url).search}`, import.meta.url)
      .href
  );

const { RamsesRfUiHomeCard, loadTree } = await load(
  "../../heating_card/frontend/ramses-rf-ui-home-card.js"
);
const { systemName } = await load(
  "../../ramses_rf_ui/frontend/ramses-rf-ui-home.js"
);

const STRATEGY = "ramses-rf-ui";
// What the views are made of: the same as the card, that can be off.
const VIEW = "ramses-rf-ui-dashboard-view";

/** Dashboard strategy: a RAMSES RF UI dashboard, built from the tree. */
class RamsesRfUiDashboardStrategy extends HTMLElement {
  static async generate(config, hass) {
    let tree = { systems: [], other_devices: [] };
    try {
      tree = await loadTree(hass, true);
    } catch {
      // An empty dashboard still shows the card's own error.
    }
    const card = (extra = {}) => ({ type: `custom:${VIEW}`, ...extra });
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

const STRATEGY_TAG = `ll-strategy-dashboard-${STRATEGY}`;
if (!customElements.get(STRATEGY_TAG)) {
  customElements.define(VIEW, class extends RamsesRfUiHomeCard {});
  customElements.define(STRATEGY_TAG, RamsesRfUiDashboardStrategy);
  window.customStrategies = window.customStrategies || [];
  window.customStrategies.push({
    type: STRATEGY,
    strategyType: "dashboard",
    name: "RAMSES RF UI",
    description: "A dashboard of your RAMSES RF heating systems.",
  });
}
