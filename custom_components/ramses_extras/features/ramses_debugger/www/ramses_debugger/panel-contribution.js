/**
 * Panel contribution of the Ramses Debugger feature.
 *
 * This module is intentionally small: it declares what the unified panel may
 * compose. The heavier explorer/analyser card modules are imported only when
 * their page is opened.
 */

/** The problems in the log, and how many messages were heard. */
const debuggerRows = (hass, { errors, warnings, messages }) => {
  const rows = [];
  const add = (name, n, look) => {
    if (n === null || n === undefined) return;
    const text = new Intl.NumberFormat(hass.locale?.language).format(n);
    rows.push([name, text, n ? look : ""]);
  };
  add("Errors", errors, "bad");
  add("Warnings", warnings, "warn");
  add("Messages", messages, "");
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

export const panelContribution = {
  featureId: "ramses_debugger",
  parts: [
    {
      id: "debugger",
      name: "Debugger",
      color: "#b39ddb",
      icon: "M4 5h16v14H4zM7 9l3 3-3 3M13 15h4",
      visible: (tree) => Boolean(tree?.debugger),
      badge,
      overviewRows: (hass, tree) => debuggerRows(hass, tree?.debugger ?? {}),
      settingsTab: "debugger-settings",
      settingsSection: "feature_ramses_debugger",
      pages: [
        {
          id: "log",
          name: "Log",
          element: "ramses-log-explorer",
          module: "ramses-log-explorer.js",
          badge,
        },
        {
          id: "traffic",
          name: "Traffic",
          element: "ramses-traffic-analyser",
          module: "ramses-traffic-analyser.js",
        },
        {
          id: "packet-log",
          name: "Packet log",
          element: "ramses-packet-log-explorer",
          module: "ramses-packet-log-explorer.js",
        },
      ],
    },
  ],
};
