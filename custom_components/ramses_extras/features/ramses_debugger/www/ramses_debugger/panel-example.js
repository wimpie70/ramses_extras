/** Overview example of the Ramses Debugger feature. */

const LOG = [
  ["18:00:07", "INFO", "ramses_cc", "Gateway connected"],
  ["18:00:12", "INFO", "ramses_extras", "2 zones found"],
  ["18:01:30", "WARNING", "ramses_cc", "Weak signal: 04:000002"],
  ["18:02:04", "INFO", "ramses_cc", "Zone 00 is heating"],
  ["18:03:41", "ERROR", "ramses_cc", "No answer from 13:000003"],
];

/** The miniature log used both as example and as overview background. */
export const logArtwork = () =>
  `<pre class="ex-log">${LOG.map(
    ([time, level, source, text]) =>
      `<span class="ex-${level.toLowerCase()}">${time} ${level} <i>[${source}]</i> ${text}</span>`,
  ).join("\n")}</pre>`;

export const createOverviewExample = () => logArtwork;
