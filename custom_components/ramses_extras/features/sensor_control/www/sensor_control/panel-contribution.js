/**
 * Settings contribution of the FAN Configuration feature.
 *
 * The heavy workspace module is imported only when its settings section is
 * opened. It is deliberately not a top-level panel tab: FAN Configuration is
 * configuration, while the main panel tabs are operational workspaces.
 */
export const createPanelContribution = ({ t }) => ({
  featureId: "sensor_control",
  parts: [
    {
      id: "fan",
      name: t("panel.part.name"),
      color: "#64b5f6",
      icon: "M4 14h16v6H4zM8 17h.01M12 17h.01M12 14v-4M8.5 7a5 5 0 0 1 7 0M6 4.5a8.5 8.5 0 0 1 12 0",
      settingsSection: "feature_sensor_control",
      settingsPage: {
        element: "ramses-fan-configuration",
        module: "ramses-fan-configuration.js",
        config: { embedded: true },
        absorbsSections: [
          "feature_temp_control",
          "feature_humidity_control",
          "feature_co2_control",
        ],
      },
      pages: [],
    },
  ],
});
