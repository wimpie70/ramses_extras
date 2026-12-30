/**
 * Panel contribution of the Device Simulator feature.
 *
 * The simulator is one stateful workspace. Its pages share one card instance;
 * the card only hides its own standalone tab bar while the panel provides
 * the navigation.
 */
const page = (tab, name) => ({
  id: `simulator-${tab}`,
  name,
  element: "device-simulator-card",
  module: "device-simulator-card.js",
  shared: "workspace",
  config: { simulator_tab: tab, hide_tabs: true },
});

export const panelContribution = {
  featureId: "device_simulator",
  parts: [
    {
      id: "simulator",
      name: "Simulator",
      color: "#90a4ae",
      icon: "M5 4l14 8-14 8z",
      pages: [
        page("profiles", "Profiles"),
        page("scenarios", "Scenarios"),
        page("options", "Options"),
        page("devices", "Devices"),
        page("events", "Events"),
      ],
    },
  ],
};
