/**
 * Reusable fixtures and small artwork helpers for overview illustrations.
 *
 * These helpers are shell infrastructure: they create the made-up house and
 * provide drawing primitives. They deliberately do not know which features
 * exist; feature-owned example modules choose and compose what they need.
 */

/** Create one isolated made-up house for overview examples and backgrounds. */
export const createExampleSupport = (
  renderHome,
  renderVentilation,
  controlDefinitions = [],
) => {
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

  const heatingTree = {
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
          zone(
            "00",
            "Living room",
            "heating",
            20.6,
            21,
            valve("04:000001", "Radiator", 20.9, 48, 0.8),
          ),
          zone(
            "01",
            "Bedroom",
            "idle",
            18.2,
            18,
            valve("04:000002", "Radiator", 18.4, 0, 0.7),
          ),
        ],
      },
    ],
  };

  const exampleId = (template) => template?.replace("{slug}", "example");
  const exampleControlRows = () =>
    controlDefinitions.map((control) => ({
      feature_id: control.feature_id,
      label: control.label,
      boost_label: control.boost_label,
      switch_prefix: exampleId(control.switch_template),
      active_prefix: exampleId(control.active_template),
      trigger_prefixes: (control.trigger_templates ?? []).map(exampleId),
      knob_prefixes: (control.knob_templates ?? []).map(exampleId),
      knob_kind: control.knob_kind,
    }));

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

  const hassOf = (hass) => ({
    states,
    devices,
    entities: {},
    services: {},
    locale: hass.locale,
  });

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

  return {
    states,
    devices,
    named,
    put,
    hassOf,
    heatingTree,
    heating: (hass) => renderHome(hassOf(hass), heatingTree),
    fanWith,
    drives,
    renderHome,
    renderVentilation,
    card,
    table,
    dot,
    fanCard,
    deviceStatus,
    gateways,
  };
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
