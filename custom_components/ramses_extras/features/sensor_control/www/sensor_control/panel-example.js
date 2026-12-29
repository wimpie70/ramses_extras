/** Overview example of the FAN Configuration feature. */

export const createOverviewExample = ({ card, table }) => () =>
  card(
    "FAN Map",
    table(
      ["Area", "Reads", "Now"],
      [
        ["Living room", "sensor.living_temperature", "21.4 °C"],
        ["", "sensor.living_co2", "640 ppm"],
        ["Bathroom", "sensor.bathroom_temperature", "23.1 °C"],
        ["", "sensor.bathroom_humidity", "68 %"],
        ["Outdoor", "sensor.garden_temperature", "7.2 °C"],
      ],
    ),
  );
