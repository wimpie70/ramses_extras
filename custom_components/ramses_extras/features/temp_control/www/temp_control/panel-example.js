/** Overview example of the Temperature Control feature. */

export const createOverviewExample = ({
  fanWith,
  drives,
  hassOf,
  renderVentilation,
}) => {
  const tree = fanWith(
    [
      ["switch.temp_control", "on"],
      ["binary_sensor.temp_control_active", "on"],
      ["select.temp_control_desired_speed", "medium"],
    ],
    drives("temp_control", "Cooler outside", "medium"),
  );
  return (hass) => renderVentilation(hassOf(hass), tree);
};
