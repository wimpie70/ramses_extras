/** Overview example of the Floorplan Helper feature. */

export const createOverviewExample = () => () => `<svg class="ex-plan" viewBox="0 0 400 250">${[
  [10, 10, 220, 130, "warm", "Living room", "20.6°"],
  [230, 10, 160, 130, "", "Kitchen", "19.2°"],
  [10, 140, 140, 100, "", "Bedroom", "18.2°"],
  [150, 140, 100, 100, "warm", "Bathroom", "23.1°"],
  [250, 140, 140, 100, "", "Hall", "18.4°"],
]
  .map(
    ([x, y, w, h, look, name, value]) =>
      `<rect class="${look}" x="${x}" y="${y}" width="${w}" height="${h}"/><text
        x="${x + w / 2}" y="${y + h / 2 - 8}">${name}</text><text class="big"
        x="${x + w / 2}" y="${y + h / 2 + 20}">${value}</text>`,
  )
  .join("")}</svg>`;
