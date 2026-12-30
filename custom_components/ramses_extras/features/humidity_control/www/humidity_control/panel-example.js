/** Overview example of the Humidity Control feature. */

export const createOverviewExample = ({
  fanWith,
  drives,
  hassOf,
  renderVentilation,
}) => {
  const tree = fanWith(
    [
      ["switch.dehumidify", "on"],
      ["binary_sensor.dehumidifying_active", "on"],
      ["number.relative_humidity_minimum", 40],
      ["number.relative_humidity_maximum", 60],
    ],
    drives("humidity_control", "Bathroom is humid", "high"),
  );
  return (hass) => renderVentilation(hassOf(hass), tree);
};
