import { logArtwork } from "./panel-example.js";

/**
 * Panel contribution of the Ramses Debugger feature.
 *
 * This module is intentionally small: it declares what the unified panel may
 * compose. The heavier explorer/analyser card modules are imported only when
 * their page is opened.
 */

/** The problems in the log, and how many messages were heard. */
const debuggerRows = (t, hass, { errors, warnings, messages }) => {
  const rows = [];
  const add = (name, n, look) => {
    if (n === null || n === undefined) return;
    const text = new Intl.NumberFormat(hass.locale?.language).format(n);
    rows.push([name, text, n ? look : ""]);
  };
  add(t("panel.rows.errors"), errors, "bad");
  add(t("panel.rows.warnings"), warnings, "warn");
  add(t("panel.rows.messages"), messages, "");
  return rows;
};

/** The count in the corner of the debugger's tab: errors, else warnings. */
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

const badge = (tree) =>
  tree?.debugger ? debuggerBadge(tree.debugger) : "";

export const createPanelContribution = ({ t }) => ({
  featureId: "ramses_debugger",
  parts: [
    {
      id: "debugger",
      name: t("panel.part.name"),
      color: "#b39ddb",
      icon: "M4 5h16v14H4zM7 9l3 3-3 3M13 15h4",
      visible: (tree) => Boolean(tree?.debugger),
      badge,
      overviewRows: (hass, tree) => debuggerRows(t, hass, tree?.debugger ?? {}),
      overviewBackground: logArtwork,
      settingsTab: "debugger-settings",
      settingsSection: "feature_ramses_debugger",
      pages: [
        {
          id: "log",
          name: t("panel.pages.log"),
          element: "ramses-log-explorer",
          module: "ramses-log-explorer.js",
          badge,
        },
        {
          id: "traffic",
          name: t("panel.pages.traffic"),
          element: "ramses-traffic-analyser",
          module: "ramses-traffic-analyser.js",
        },
        {
          id: "packet-log",
          name: t("panel.pages.packet_log"),
          element: "ramses-packet-log-explorer",
          module: "ramses-packet-log-explorer.js",
        },
        {
          id: "downloads",
          name: t("panel.pages.downloads"),
          element: "ramses-debug-downloads",
          module: "ramses-debug-downloads.js",
        },
      ],
    },
  ],
});
