/**
 * What the Heating Control feature says on the overview of the RAMSES RF UI:
 * the rows and the zones in the Heating box, and the badge of the Heating tab.
 *
 * The panel loads this module when the systems tree names it. It draws with
 * the helpers and the styles of the panel.
 */

const WATER_ICON = "M12 3s6 6.5 6 11a6 6 0 0 1-12 0c0-4.5 6-11 6-11z";

/**
 * @param {object} ui The helpers of the RAMSES RF UI: `esc`, `fmtTemp`,
 *   `heatingCount`, `isHeating`, `missingCount`, `outline`, `readings`,
 *   `statesOf`, `systemName`, `zoneNameNow`, and `icon`, that of the heating.
 */
export const createHeatingOverview = (ui) => {
  const {
    esc,
    fmtTemp,
    heatingCount,
    icon,
    isHeating,
    missingCount,
    outline,
    readings,
    statesOf,
    systemName,
    zoneNameNow,
  } = ui;

  /** A zone or the hot water, with its temperature. */
  const zoneLine = (name, { temperature }, path, look) =>
    `<span class="zone-line ${look}">${outline(path)}<span title="${esc(
      name,
    )}">${esc(name)}</span><b>${fmtTemp(temperature)}</b></span>`;

  return {
    /**
     * The rows of the Heating box, as [name, value, look].
     *
     * @param {number} missing Faked sensors that are not detected.
     */
    rows(hass, tree, small, missing) {
      const systems = tree.systems ?? [];
      const zones = systems.reduce((n, sys) => n + sys.zones.length, 0);
      const heating = systems.reduce(
        (n, sys) => n + heatingCount(hass, sys),
        0,
      );
      const water = systems
        .filter((sys) => sys.dhw)
        .map((sys) =>
          fmtTemp(readings(statesOf(hass, sys.dhw.entities)).temperature),
        );
      let rows;
      if (!systems.length) rows = [["No heating system found yet"]];
      // On a big screen the zones themselves are there.
      else if (!small) rows = [];
      else
        rows = [
          zones ? ["Zones heating", `${heating} of ${zones}`] : ["No zones yet"],
          ...(water.length ? [["Hot water", water.join(" / ")]] : []),
        ];
      if (missing)
        rows.push(["Faked sensors not detected", String(missing), "bad"]);
      return rows;
    },

    /** Every zone, by controller, for a big screen. */
    zones(hass, systems) {
      return systems
        .map((sys) => {
          const total = sys.zones.length;
          const lines = sys.zones.map((zone) => {
            const r = readings(statesOf(hass, zone.entities));
            const name = zoneNameNow(hass, zone) || `Zone ${zone.index}`;
            return zoneLine(name, r, icon, isHeating(r) ? "on" : "");
          });
          if (sys.dhw) {
            const r = readings(statesOf(hass, sys.dhw.entities));
            lines.push(zoneLine("Hot water", r, WATER_ICON, "water"));
          }
          return `<span class="sys-line"><b>${esc(
            systemName(hass, sys),
          )}</b><span>${
            total
              ? `${heatingCount(hass, sys)} of ${total} heating`
              : "No zones yet"
          }</span></span><span class="zone-lines">${lines.join("")}</span>`;
        })
        .join("");
    },

    /** The count in the Heating tab: the faked sensors not detected. */
    badge(missing) {
      return missingCount(missing);
    },
  };
};
