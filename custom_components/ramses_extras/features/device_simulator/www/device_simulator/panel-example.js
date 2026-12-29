/** Overview example of the Device Simulator feature. */

export const createOverviewExample = ({ card, table, dot }) => () =>
  card(
    "Device Simulator",
    `<div class="ex-tabs"><span>Profiles</span><b>Scenarios</b><span>Options</span
      ><span>Devices</span><span>Events</span></div>${table(
      ["Scenario", ""],
      [
        ["Manual device", "Select"],
        ["Load a profile", "Select"],
        ["Play back a log", `${dot("info")} running`],
      ],
    )}`,
  );
