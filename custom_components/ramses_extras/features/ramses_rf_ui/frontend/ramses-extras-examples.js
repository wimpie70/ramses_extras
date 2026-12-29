/* global URL */
/**
 * What the features of Ramses Extras look like: for who has them off, and
 * faint behind the boxes of the overview. The heating and the ventilation are
 * drawn as on their own pages, the cards by hand, all with the values of a
 * house that does not exist.
 */

// The same ?v= as this file, so the browser never mixes versions.
const { renderHome, renderVentilation } = await import(
  new URL(
    `./ramses-rf-ui-home.js${new URL(import.meta.url).search}`,
    import.meta.url,
  ).href
);

const states = {};
// Their names in Home Assistant: a name in the schema would get a mark.
const devices = {};
const named = (id, name) => {
  devices[id] = { identifiers: [["ramses_cc", id]], name };
  return id;
};
const put = (entity_id, state, attributes = {}) => {
  states[entity_id] = { entity_id, state: String(state), attributes };
  return entity_id;
};

const valve = (id, name, temperature, demand, battery) => {
  const slug = id.replace(":", "_");
  return {
    id: named(id, name),
    type: "TRV",
    entities: [
      put(`sensor.${slug}_temperature`, temperature, {
        device_class: "temperature",
      }),
      put(`sensor.${slug}_heat_demand`, demand, { unit_of_measurement: "%" }),
      put(`binary_sensor.${slug}_battery_low`, "off", {
        device_class: "battery",
        battery_level: battery,
      }),
    ],
  };
};
const zone = (index, name, action, temperature, setpoint, device) => ({
  id: `01:000000_${index}`,
  index,
  name,
  devices: [device],
  entities: [
    put(`climate.example_${index}`, "heat", {
      friendly_name: name,
      hvac_action: action,
      current_temperature: temperature,
      temperature: setpoint,
    }),
  ],
});

const HEATING = {
  systems: [
    {
      id: "01:000000",
      type: "CTL",
      entities: [
        put("climate.example", "heat", {
          friendly_name: "My home",
          hvac_modes: ["off", "heat"],
          preset_modes: ["none", "eco"],
          preset_mode: "none",
        }),
      ],
      devices: [],
      dhw: null,
      zones: [
        zone("00", "Living room", "heating", 20.6, 21,
          valve("04:000001", "Radiator", 20.9, 48, 0.8)),
        zone("01", "Bedroom", "idle", 18.2, 18,
          valve("04:000002", "Radiator", 18.4, 0, 0.7)),
      ],
    },
  ],
};

const exampleControlRows = () => [
  {
    feature_id: "humidity_control",
    label: "Dehumidify",
    boost_label: "Humidity boost",
    switch_prefix: "switch.dehumidify_example",
    active_prefix: "binary_sensor.dehumidifying_active_example",
    trigger_prefixes: ["binary_sensor.dehumidifying_active_example"],
    knob_prefixes: [
      "number.relative_humidity_minimum_example",
      "number.relative_humidity_maximum_example",
    ],
    knob_kind: "pct-range",
  },
  {
    feature_id: "co2_control",
    label: "CO2 control",
    boost_label: "CO2 boost",
    switch_prefix: "switch.co2_control_example",
    active_prefix: "binary_sensor.co2_active_example",
    trigger_prefixes: ["sensor.co2_zone_status_example"],
    knob_prefixes: ["number.co2_threshold_example"],
    knob_kind: "ppm",
  },
  {
    feature_id: "temp_control",
    label: "Temp control",
    boost_label: "Temperature boost",
    switch_prefix: "switch.temp_control_example",
    active_prefix: "binary_sensor.temp_control_active_example",
    trigger_prefixes: ["sensor.temp_control_status_example"],
    knob_prefixes: ["select.temp_control_desired_speed_example"],
    knob_kind: "select",
  },
];

/** A fan with areas, and what a feature adds to it. */
const fanWith = (own, control) => ({
  ventilation: [
    {
      id: named("32:000000", "Ventilation unit"),
      type: "FAN",
      remotes: [],
      sensors: [],
      areas: [
        ["Bathroom", 23.1, 68],
        ["Living room", 21.4, 48],
      ].map(([area, temperature, humidity], n) => ({
        area_id: `example_${n}`,
        label: area,
        temperature_entity: put(`sensor.example_${n}_temperature`, temperature),
        humidity_entity: put(`sensor.example_${n}_humidity`, humidity),
      })),
      control,
      control_rows: exampleControlRows(),
      entities: [
        put("sensor.example_fan_mode", "medium"),
        ...[
          ["supply_temp", 19.8],
          ["exhaust_temp", 9.4],
          ["indoor_temp", 21.4],
          ["outdoor_temp", 7.2],
          ["indoor_humidity", 52],
          ["co2_level", 1140],
        ].map(([name, value]) => put(`sensor.example_${name}`, value)),
        ...own.map(([entity, value]) => put(`${entity}_example`, value)),
      ],
    },
  ],
});
const drives = (feature_id, reason, resolved_command) => ({
  winning_demand: { feature_id, reason, source_id: "example_0" },
  active_demands: [{ feature_id, source_id: "example_0" }],
  resolved_command,
});
const HUMIDITY = fanWith(
  [
    ["switch.dehumidify", "on"],
    ["binary_sensor.dehumidifying_active", "on"],
    ["number.relative_humidity_minimum", 40],
    ["number.relative_humidity_maximum", 60],
  ],
  drives("humidity_control", "Bathroom is humid", "high"),
);
const CO2 = fanWith(
  [
    ["switch.co2_control", "on"],
    ["binary_sensor.co2_active", "on"],
    ["number.co2_threshold", 1000],
  ],
  drives("co2_control", "Too much CO2", "high"),
);
const TEMPERATURE = fanWith(
  [
    ["switch.temp_control", "on"],
    ["binary_sensor.temp_control_active", "on"],
    ["select.temp_control_desired_speed", "medium"],
  ],
  drives("temp_control", "Cooler outside", "medium"),
);

const LOG = [
  ["18:00:07", "INFO", "ramses_cc", "Gateway connected"],
  ["18:00:12", "INFO", "ramses_extras", "2 zones found"],
  ["18:01:30", "WARNING", "ramses_cc", "Weak signal: 04:000002"],
  ["18:02:04", "INFO", "ramses_cc", "Zone 00 is heating"],
  ["18:03:41", "ERROR", "ramses_cc", "No answer from 13:000003"],
];

const hassOf = (hass) => ({
  states,
  devices,
  entities: {},
  services: {},
  locale: hass.locale,
});

const ventilation = (tree) => (hass) => renderVentilation(hassOf(hass), tree);

const log = () =>
  `<pre class="ex-log">${LOG.map(
    ([time, level, source, text]) =>
      `<span class="ex-${level.toLowerCase()}">${time} ${level} <i>[${source}]</i> ${text}</span>`,
  ).join("\n")}</pre>`;

/** The card of a feature: a title, and what is in it. */
const card = (title, html) =>
  `<section class="system"><div class="system-name">${title}</div>${html}</section>`;
const table = (heads, rows) =>
  `<table class="ex-table"><tr>${heads
    .map((head) => `<th>${head}</th>`)
    .join("")}</tr>${rows
    .map((row) => `<tr>${row.map((cell) => `<td>${cell}</td>`).join("")}</tr>`)
    .join("")}</table>`;
const dot = (look) => `<i class="ex-dot ex-${look}"></i>`;

const fanCard = () => `<section class="system">
    <div class="ex-air">
      <div>9.2 °C ☁️<small>78% → 6.9 g/m³</small></div>
      <svg viewBox="170 120 460 440"><path class="ex-shell"
          d="M297 132H503L620 340 503 548H297L180 340z"/><path class="ex-cold"
          d="M250 150Q400 250 400 340T550 530"/><path class="ex-warm"
          d="M550 150Q400 250 400 340T250 530"/></svg>
      <div>🏠 21.4 °C<small>52% → 9.7 g/m³</small></div>
      <div>9.4 °C</div><b>AUTO<small>45% · 38 L/s</small></b><div>19.8 °C</div>
    </div>
    <div class="ex-keys">${[
      ["🏠", "Away"],
      ["🌀", "Auto"],
      ["⚡", "Dehumidify"],
      ["🌀", "Low"],
      ["🌀", "Medium"],
      ["🌀", "High"],
    ]
      .map(([icon, name]) => `<span>${icon}<small>${name}</small></span>`)
      .join("")}</div>
  </section>`;

const fanMap = () =>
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

const deviceStatus = () =>
  card(
    "Device status",
    table(
      ["Device", "Type", "Status", "RSSI", "Last seen"],
      [
        ["Main controller", "CTL", `${dot("info")} online`, "-61", "20 s"],
        ["Living room", "TRV", `${dot("info")} online`, "-68", "2 min"],
        ["Bedroom", "TRV", `${dot("warning")} weak`, "-89", "6 min"],
        ["Ventilation unit", "FAN", `${dot("info")} online`, "-72", "1 min"],
        ["Garage", "THM", `${dot("error")} offline`, "–", "3 d"],
      ],
    ),
  );

const gateways = () =>
  card(
    "Gateways",
    table(
      ["Gateway", "Link", "Status", "Last"],
      [
        ["Attic", "USB", `${dot("info")} connected`, "2 s"],
        ["Garage", "MQTT", `${dot("info")} connected`, "5 s"],
      ],
    ),
  );

const simulator = () =>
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

const helloWorld = () =>
  card(
    "Hello World",
    `<div class="ex-hello"><span class="chip on">Turn off</span>
      <p>${dot("info")} The switch is on</p>
      <p>${dot("info")} The binary sensor follows it</p></div>`,
  );

const floorplan = () => `<svg class="ex-plan" viewBox="0 0 400 250">${[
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

/**
 * By the id of the feature, in the order they are shown: its page, whether it
 * is only of use with a fan, and whether it asks something when it is turned
 * on, so that this is done in the settings.
 */
export const EXAMPLES = {
  heating_control: { page: (hass) => renderHome(hassOf(hass), HEATING) },
  hvac_fan_card: { page: fanCard, fan: true },
  humidity_control: { page: ventilation(HUMIDITY), fan: true },
  co2_control: { page: ventilation(CO2), fan: true },
  temp_control: { page: ventilation(TEMPERATURE), fan: true },
  sensor_control: { page: fanMap, fan: true },
  device_status_card: { page: deviceStatus },
  floorplan_helper: { page: floorplan },
  ramses_debugger: { page: log },
  device_simulator: { page: simulator, asks: true },
  hello_world: { page: helloWorld },
};

/** What is faint behind each box of the overview, by its id. */
export const BEHIND = {
  devices: deviceStatus,
  heating: EXAMPLES.heating_control.page,
  ventilation: fanCard,
  gateways,
  debugger: log,
};

export const EXAMPLE_STYLE = `
  .ex-log {
    margin: 0; font-size: 15px; line-height: 2; color: var(--primary-text-color);
  }
  .ex-log i { font-style: normal; color: var(--success-color, #43a047); }
  .ex-warning { color: var(--warning-color, #ffa600); }
  .ex-error { color: var(--error-color, #db4437); }
  .ex-table { width: 100%; margin-top: 10px; border-collapse: collapse; }
  .ex-table :is(th, td) {
    padding: 7px 6px; text-align: left; font-size: 14px; white-space: nowrap;
    border-bottom: 1px solid var(--divider-color);
  }
  .ex-table th { color: var(--secondary-text-color); font-weight: 500; }
  .ex-dot {
    display: inline-block; width: 10px; height: 10px; border-radius: 50%;
    background: var(--success-color, #43a047);
  }
  .ex-dot:is(.ex-warning, .ex-error) { background: currentColor; }
  .ex-tabs { display: flex; gap: 14px; margin-top: 12px; }
  .ex-tabs b { color: var(--primary-color); }
  .ex-hello { padding-top: 18px; text-align: center; }
  .ex-hello .chip { font-size: 17px; padding: 8px 22px; }
  .ex-air {
    display: grid; grid-template-columns: 1fr 1.1fr 1fr; gap: 6px 10px;
    align-items: center; text-align: center;
  }
  .ex-air small { display: block; font-size: 12px; opacity: 0.8; }
  .ex-air svg { width: 100%; max-height: 150px; }
  .ex-air path { fill: none; stroke-width: 26; stroke-linecap: round; }
  .ex-air .ex-shell { fill: #9e9e9e; stroke: #757575; stroke-width: 14; }
  .ex-air .ex-cold { stroke: #3f51f5; }
  .ex-air .ex-warm { stroke: #e53935; }
  .ex-keys {
    display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px;
    margin-top: 12px;
  }
  .ex-keys span {
    padding: 8px 4px; text-align: center; font-size: 20px; border-radius: 10px;
    border: 1px solid var(--divider-color);
  }
  .ex-keys small { display: block; font-size: 13px; }
  .ex-plan { display: block; width: 100%; }
  .ex-plan rect {
    fill: var(--card-background-color); stroke-width: 3;
    stroke: var(--secondary-text-color);
  }
  .ex-plan rect.warm {
    fill: color-mix(in srgb, #ff8100 35%, var(--card-background-color));
  }
  .ex-plan text {
    text-anchor: middle; font-size: 15px; fill: var(--primary-text-color);
  }
  .ex-plan text.big { font-size: 24px; }
`;
