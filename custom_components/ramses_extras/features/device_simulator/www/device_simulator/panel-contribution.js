/**
 * Panel contribution of the Device Simulator feature.
 *
 * Every page lazily mounts its own thin section card. Those cards share the
 * feature-local simulator store, so simulator state and websocket
 * subscriptions survive navigation without duplicating backend traffic.
 */
const page = (tab, name) => ({
  id: `simulator-${tab}`,
  name,
  element: `device-simulator-${tab}-card`,
  module: `device-simulator-${tab}-card.js`,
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
