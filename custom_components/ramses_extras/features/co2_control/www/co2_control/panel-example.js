/** Overview example of the CO2 Control feature. */

export const createOverviewExample = ({
  fanWith,
  drives,
  hassOf,
  renderVentilation,
}) => {
  const tree = fanWith(
    [
      ["switch.co2_control", "on"],
      ["binary_sensor.co2_active", "on"],
      ["number.co2_threshold", 1000],
    ],
    drives("co2_control", "Too much CO2", "high"),
  );
  return (hass) => renderVentilation(hassOf(hass), tree);
};
