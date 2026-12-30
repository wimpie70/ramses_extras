/**
 * Panel contribution of the FAN Configuration feature.
 *
 * The heavy workspace module is imported only when its page is opened.
 */
export const createPanelContribution = ({ t }) => ({
  featureId: "sensor_control",
  parts: [
    {
      id: "fan",
      name: t("panel.part.name"),
      color: "#64b5f6",
      icon: "M4 14h16v6H4zM8 17h.01M12 17h.01M12 14v-4M8.5 7a5 5 0 0 1 7 0M6 4.5a8.5 8.5 0 0 1 12 0",
      settingsTab: "fan-configuration-settings",
      settingsSection: "feature_sensor_control",
      pages: [
        {
          id: "fan-configuration",
          name: t("panel.pages.configuration"),
          element: "ramses-fan-configuration",
          module: "ramses-fan-configuration.js",
        },
      ],
    },
  ],
});
