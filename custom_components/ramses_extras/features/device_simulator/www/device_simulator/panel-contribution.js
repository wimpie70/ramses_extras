/**
 * Panel contribution of the Device Simulator feature.
 *
 * The simulator card already owns its internal tabs and heavy modules. The
 * unified panel only lazy-loads that card when the feature page is opened.
 */
export const panelContribution = {
  featureId: "device_simulator",
  parts: [
    {
      id: "simulator",
      name: "Simulator",
      color: "#90a4ae",
      icon: "M5 4l14 8-14 8z",
      pages: [
        {
          id: "device-simulator",
          name: "Simulator",
          element: "device-simulator-card",
          module: "device-simulator-card.js",
        },
      ],
    },
  ],
};
