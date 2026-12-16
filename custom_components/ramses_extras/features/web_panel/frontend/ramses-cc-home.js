/* global history, alert */
/**
 * RAMSES RF home view: controller -> zones -> devices, with live values.
 *
 * Shared by the panel (Home tab) and the dashboard card
 * (custom:ramses-cc-home-card), so both look the same. The structure
 * comes from the websocket command <domain>/systems/tree; the values
 * from the entity states in `hass`.
 */

export const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );

// ---- Home: controller -> zones -> devices, with live values ---------

/** The state objects of a node's entities, by entity id. */
const statesOf = (hass, ids) =>
  (ids ?? []).map((id) => hass.states[id]).filter(Boolean);

const domainOf = (s) => s.entity_id.split(".")[0];
const dclass = (s) => s.attributes?.device_class;
const num = (v) => {
  const n = Number.parseFloat(v);
  return Number.isFinite(n) ? n : null;
};
/** Shown for a value that is missing, unknown or unavailable. */
const NONE = "--";
const isNone = (v) =>
  v === null ||
  v === undefined ||
  v === "" ||
  v === "unavailable" ||
  v === "unknown";
/** A state or attribute as text, "--" when it has no value. */
const shown = (v) => (isNone(v) ? NONE : words(v));
const fmtTemp = (v) => (isNone(v) ? NONE : `${v.toFixed(1)}°`);

/** Pick the readings a box shows from a node's entity states. */
const readings = (states) => {
  const out = {
    climate: null,
    waterHeater: null,
    temperature: null,
    setpoint: null,
    heatDemand: null,
    batteryLow: false,
    // "ok", "low" or "unknown", from the battery low binary sensor.
    battery: null,
    batteryLevel: null,
    hasBattery: false,
    windowOpen: false,
    extra: [],
  };
  for (const s of states) {
    const d = domainOf(s);
    const id = s.entity_id;
    if (d === "climate") out.climate = s;
    else if (d === "water_heater") out.waterHeater = s;
    else if (d === "sensor" && dclass(s) === "temperature") {
      if (out.temperature === null) out.temperature = num(s.state);
      else out.extra.push(s);
    } else if (id.includes("heat_demand") || id.includes("heat_request")) {
      const v = num(s.state);
      if (v !== null && out.heatDemand === null) {
        out.heatDemand =
          s.attributes?.unit_of_measurement === "%" ? v : v * 100;
      }
    } else if (dclass(s) === "battery") {
      out.hasBattery = true;
      if (d === "binary_sensor") {
        out.batteryLow = s.state === "on";
        out.battery =
          s.state === "on" ? "low" : s.state === "off" ? "ok" : "unknown";
        // ramses_cc has no battery level sensor: the level (0-1) is an
        // attribute of the battery low binary sensor.
        const level = num(s.attributes?.battery_level);
        if (level !== null && out.batteryLevel === null) {
          out.batteryLevel = level <= 1 ? level * 100 : level;
        }
      } else out.batteryLevel = num(s.state);
    } else if (
      ["window", "opening"].includes(dclass(s)) ||
      id.includes("window")
    ) {
      out.windowOpen = out.windowOpen || s.state === "on";
    } else if (d === "sensor" && num(s.state) !== null) {
      out.extra.push(s);
    }
  }
  const c = out.climate ?? out.waterHeater;
  if (c) {
    const a = c.attributes ?? {};
    if (num(a.current_temperature) !== null) {
      out.temperature = num(a.current_temperature);
    }
    if (num(a.temperature) !== null) out.setpoint = num(a.temperature);
    if (out.heatDemand === null && num(a.heat_demand) !== null) {
      out.heatDemand = num(a.heat_demand) * 100;
    }
  }
  return out;
};

/** "follow_schedule" -> "follow schedule". */
const words = (v) => String(v ?? "").replaceAll("_", " ");

const nameOf = (state, fallback) =>
  state?.attributes?.friendly_name || fallback;

const demandBar = (pct) => {
  if (pct === null) return "";
  const p = Math.max(0, Math.min(100, pct));
  return `<div class="demand" title="Heat demand ${p.toFixed(0)}%">
      <div class="demand-fill" style="width:${p}%"></div>
      <span>${p.toFixed(0)}%</span>
    </div>`;
};

const moreInfo = (state) =>
  state ? `data-more-info="${esc(state.entity_id)}"` : "";

/**
 * Click target of a device: its HA device page (admins), with its main
 * entity (temperature first, never the battery) as the fallback.
 */
const deviceTarget = (hass, states) => {
  const registryId = states
    .map((s) => hass.entities?.[s.entity_id]?.device_id)
    .find(Boolean);
  const main =
    states.find(
      (s) => domainOf(s) === "sensor" && dclass(s) === "temperature",
    ) ??
    states.find((s) => dclass(s) !== "battery") ??
    states[0];
  const device = registryId ? `data-device="${esc(registryId)}"` : "";
  return `${device} ${moreInfo(main)}`;
};

/**
 * Handle a click on an item of the home view: open the device page
 * for a device (admins), else the more-info dialog of the entity.
 *
 * @param {HTMLElement} host The element that fires the HA events.
 * @param {object} hass The Home Assistant object.
 * @param {HTMLElement} el The clicked item.
 */
export const openItem = (host, hass, el) => {
  const device = el.dataset.device;
  if (device && hass?.user?.is_admin) {
    history.pushState(null, "", `/config/devices/device/${device}`);
    window.dispatchEvent(new CustomEvent("location-changed"));
    return;
  }
  if (!el.dataset.moreInfo) return;
  host.dispatchEvent(
    new CustomEvent("hass-more-info", {
      detail: { entityId: el.dataset.moreInfo },
      bubbles: true,
      composed: true,
    }),
  );
};

/** Whether a zone is heating: as the integration reports it. */
const isHeating = (r) =>
  !isNone(r.climate?.state) && r.climate?.attributes?.hvac_action === "heating";

// mdi:battery
const BATTERY_PATH =
  "M16.67,4H15V2H9V4H7.33A1.33,1.33 0 0,0 6,5.33V20.67C6,21.4 6.6,22 " +
  "7.33,22H16.67A1.33,1.33 0 0,0 18,20.67V5.33C18,4.6 17.4,4 16.67,4Z";

const BATTERY_TITLE = {
  ok: "Battery normal",
  low: "Battery low",
  unknown: "Battery not reported",
};

/**
 * The battery as the integration reports it: green when normal, red
 * when low, grey when not reported; with the level when it is known.
 */
const batteryIcon = (r) => {
  const state = r.battery ?? (r.hasBattery ? "unknown" : null);
  if (!state) return "";
  const level =
    r.batteryLevel !== null && state !== "unknown"
      ? ` ${r.batteryLevel.toFixed(0)}%`
      : "";
  return `<span class="battery ${state}" title="${BATTERY_TITLE[state]}${level}">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="${BATTERY_PATH}"/></svg>${level}</span>`;
};

/**
 * @param {object} hass The Home Assistant object.
 * @param {object} dev The device node.
 * @param {string|null} edit "unassigned": can be put in a zone;
 *   "zoned": can be moved to another zone or taken out.
 */
const deviceRow = (hass, dev, edit = null) => {
  const assignable = edit !== null;
  const states = statesOf(hass, dev.entities);
  const r = readings(states);
  const bits = [];
  if (r.temperature !== null) bits.push(fmtTemp(r.temperature));
  if (r.heatDemand !== null) bits.push(`${r.heatDemand.toFixed(0)}%`);
  const hint = dev.suggested_zone;
  const assign =
    edit === "zoned"
      ? `<button class="icon-btn" data-assign="${esc(dev.id)}" title="Move to another zone or take out">✎</button>`
      : assignable
        ? `${
            hint
              ? `<span class="chip" title="The passive device scan saw it in this zone">seen in zone ${esc(
                  hint.index,
                )}</span>`
              : ""
          }<button class="assign-btn" data-assign="${esc(dev.id)}">Add to zone</button>`
        : "";
  return `<li ${deviceTarget(hass, states)} class="${states.length ? "click" : ""}" ${
    assignable
      ? `draggable="true" data-drag-device="${esc(dev.id)}" title="${
          edit === "zoned"
            ? "Drag onto another zone, or onto Other devices to take it out"
            : "Drag onto a zone"
        }"`
      : ""
  }>
      <span class="dtype ${dev.weak_signal ? "weak" : ""}" ${
        dev.weak_signal ? `title="Weak signal: ${esc(dev.weak_signal)}"` : ""
      }>${esc(dev.type || "?")}</span>
      <span class="mono">${esc(dev.id)}</span>
      ${dev.role === "sensor" ? '<span class="role">sensor</span>' : ""}
      <span class="spacer"></span>
      <span class="vals">${bits.join(" · ") || NONE}</span>
      ${batteryIcon(r)}
      ${assign}
    </li>`;
};

/**
 * @param {object} hass The Home Assistant object.
 * @param {object} zone The zone node.
 * @param {object} [opts] {edit: devices can be moved, controller: its
 *   controller id, arrange: the
 *   zone can be dragged or moved with arrows, first/last: its place}
 */
const zoneBox = (hass, zone, opts = {}) => {
  const r = readings(statesOf(hass, zone.entities));
  const c = r.climate;
  const unavailable = isNone(c?.state) && c !== null;
  const action = c?.attributes?.hvac_action;
  const heating = isHeating(r);
  // Shown only when the zone is overridden, not when it follows its
  // schedule: advanced, permanent, countdown or temporary override.
  const mode = c?.attributes?.mode?.mode;
  const overridden = !isNone(mode) && String(mode).endsWith("_override");
  const until = c?.attributes?.mode?.until;
  const arrange = opts.arrange
    ? `<div class="arrange-bar">
        <button class="icon-btn" data-zone-move="${esc(zone.id)}" data-step="-1"
          title="Earlier" ${opts.first ? "disabled" : ""}>◀</button>
        <span class="muted">drag or move</span>
        <button class="icon-btn" data-zone-move="${esc(zone.id)}" data-step="1"
          title="Later" ${opts.last ? "disabled" : ""}>▶</button>
      </div>`
    : "";
  // Only in edit mode: remove the zone, its devices become orphans.
  const del = opts.edit
    ? `<button class="icon-btn zone-del" data-delete-zone="${esc(opts.controller)}|${esc(zone.index)}"
        title="Delete this zone">🗑</button>`
    : "";
  return `<div class="zone ${heating ? "heating" : ""} ${
    unavailable ? "unavailable" : ""
  } ${opts.arrange ? "arranging" : ""}" data-drop-zone="${esc(zone.id)}" ${
    opts.arrange ? `draggable="true" data-drag-zone="${esc(zone.id)}"` : ""
  }>
      ${arrange}${del}
      <div class="zone-head ${c && !opts.arrange ? "click" : ""}" ${
        opts.arrange ? "" : moreInfo(c)
      }>
        <div>
          <div class="zone-name">${esc(nameOf(c, `Zone ${zone.index}`))}</div>
          <div class="muted">Zone ${esc(zone.index)}${
            isNone(c?.attributes?.heating_type)
              ? ""
              : ` · ${esc(words(c.attributes.heating_type))}`
          }</div>
        </div>
        <span class="badge ${heating ? "on" : ""}">${
          heating ? "🔥 heating" : unavailable ? NONE : esc(shown(action))
        }</span>
      </div>
      <div class="zone-temps">
        <span class="big">${fmtTemp(r.temperature)}</span>
        <span class="target" title="Setpoint">→ ${fmtTemp(r.setpoint)}</span>
        ${r.windowOpen ? '<span class="chip warn">window open</span>' : ""}
      </div>
      ${demandBar(r.heatDemand)}
      ${
        overridden
          ? `<div class="muted">Mode: ${esc(words(mode))}${
              until ? ` until ${esc(new Date(until).toLocaleString())}` : ""
            }</div>`
          : ""
      }
      <ul class="devs">${
        zone.devices.length
          ? zone.devices
              .map((d) => deviceRow(hass, d, opts.edit ? "zoned" : null))
              .join("")
          : '<li class="muted">No devices</li>'
      }</ul>
    </div>`;
};

const dhwBox = (hass, dhw) => {
  const r = readings(statesOf(hass, dhw.entities));
  const w = r.waterHeater;
  return `<div class="zone dhw">
      <div class="zone-head ${w ? "click" : ""}" ${moreInfo(w)}>
        <div>
          <div class="zone-name">${esc(nameOf(w, "Hot water"))}</div>
          <div class="muted">DHW</div>
        </div>
        <span class="badge">${esc(shown(w?.state))}</span>
      </div>
      <div class="zone-temps">
        <span class="big">${fmtTemp(r.temperature)}</span>
        <span class="target" title="Setpoint">→ ${fmtTemp(r.setpoint)}</span>
      </div>
      <ul class="devs">${dhw.devices.map((d) => deviceRow(hass, d)).join("")}</ul>
    </div>`;
};

const heatingCount = (hass, sys) =>
  sys.zones.filter((z) => {
    return isHeating(readings(statesOf(hass, z.entities)));
  }).length;

const systemName = (hass, sys) =>
  nameOf(
    statesOf(hass, sys.entities).find((x) => domainOf(x) === "climate"),
    sys.id,
  );

/** Chips to pick one controller, or all of them. */
const systemPicker = (hass, systems, selected) => {
  const chip = (id, label, extra) =>
    `<button class="filter ${selected === id ? "on" : ""}" data-system="${esc(
      id,
    )}">${label}${extra ? ` <span>${extra}</span>` : ""}</button>`;
  return `<div class="filters system-picker">${chip(
    "all",
    "All controllers",
    systems.length,
  )}${systems
    .map((sys) =>
      chip(
        sys.id,
        withId(systemName(hass, sys), sys.id),
        `🔥 ${heatingCount(hass, sys)}/${sys.zones.length}`,
      ),
    )
    .join("")}</div>`;
};

/** HA's own (translated) name of a climate state or attribute value. */
const label = (hass, stateObj, attr, value) => {
  try {
    const out = attr
      ? hass.formatEntityAttributeValue?.(stateObj, attr, value)
      : hass.formatEntityState?.(stateObj, value);
    if (out && out !== String(value)) return out;
  } catch {
    // older frontend: fall through
  }
  return words(value);
};

/**
 * A select for the controller's mode (hvac_mode) or preset
 * (preset_mode); changing it calls the climate action.
 */
const climateSelect = (hass, c, kind) => {
  const hvac = kind === "hvac";
  const current = hvac ? c?.state : c?.attributes?.preset_mode;
  const options =
    (hvac ? c?.attributes?.hvac_modes : c?.attributes?.preset_modes) ?? [];
  const title = hvac ? "Mode" : "Preset";
  if (!c || isNone(c.state) || !options.length) {
    return `<div class="stat"><span>${NONE}</span><small>${title}</small></div>`;
  }
  const opts = options
    .map(
      (o) =>
        `<option value="${esc(o)}" ${o === current ? "selected" : ""}>${esc(
          label(hass, c, hvac ? null : "preset_mode", o),
        )}</option>`,
    )
    .join("");
  const unknown = options.includes(current)
    ? ""
    : `<option selected disabled>${NONE}</option>`;
  return `<label class="stat">
      <select class="mode-select" data-climate="${esc(c.entity_id)}"
        data-kind="${kind}">${unknown}${opts}</select>
      <small>${title}</small></label>`;
};

/**
 * Wire the mode/preset selects of a rendered home view.
 *
 * @param {ParentNode} root The rendered home view.
 * @param {() => object} getHass Returns the current hass.
 */
export const bindHomeControls = (root, getHass) => {
  root.querySelectorAll("select[data-climate]").forEach((sel) => {
    // Don't open the controller's more-info dialog under the select.
    sel.addEventListener("click", (e) => e.stopPropagation());
    sel.addEventListener("focus", () => {
      sel.dataset.openedAt = String(Date.now());
    });
    sel.addEventListener("change", async () => {
      // Done choosing: let the view update again.
      sel.blur();
      const hvac = sel.dataset.kind === "hvac";
      sel.disabled = true;
      try {
        await getHass().callService(
          "climate",
          hvac ? "set_hvac_mode" : "set_preset_mode",
          {
            entity_id: sel.dataset.climate,
            [hvac ? "hvac_mode" : "preset_mode"]: sel.value,
          },
        );
      } catch (err) {
        alert(
          `Could not change the ${hvac ? "mode" : "preset"}: ${err?.message || err}`,
        );
      } finally {
        sel.disabled = false;
      }
    });
  });
};

/** True while the user has a select of the home view open. */
export const homeBusy = (root) => {
  const el = root?.activeElement;
  if (el?.tagName !== "SELECT") return false;
  // A select left focused (not open) must not freeze the view.
  return Date.now() - Number(el.dataset.openedAt || 0) < 15000;
};

/** A name, with the id after it unless the name already contains it. */
const withId = (name, id) =>
  String(name).includes(id)
    ? esc(name)
    : `${esc(name)} <small class="mono">${esc(id)}</small>`;

const systemCard = (hass, sys, opts = {}) => {
  const arranging = opts.arrange === sys.id;
  const edit = Boolean(opts.editable) && !arranging;
  const arrangeBtn =
    opts.editable && sys.zones.length > 1
      ? `<button class="assign-btn" data-arrange="${esc(arranging ? "" : sys.id)}">${
          arranging ? "Done" : "Arrange zones"
        }</button>`
      : "";
  const addBtn =
    edit && freeZoneIndexes(sys).length
      ? `<button class="assign-btn" data-add-zone="${esc(sys.id)}">Add zone</button>`
      : "";
  const r = readings(statesOf(hass, sys.entities));
  const c = r.climate;
  const heatingZones = heatingCount(hass, sys);
  const name = nameOf(c, "Controller");
  return `<section class="system">
      <div class="system-head ${c ? "click" : ""}" ${moreInfo(c)}>
        <span class="dtype big-type">${esc(sys.type || "CTL")}</span>
        <div class="system-title">
          <div class="system-name">${esc(name)}</div>
          ${name.includes(sys.id) ? "" : `<div class="muted mono">${esc(sys.id)}</div>`}
        </div>
        <div class="stats">
          ${climateSelect(hass, c, "hvac")}
          ${climateSelect(hass, c, "preset")}
          <div class="stat"><span>${heatingZones} / ${sys.zones.length}</span><small>Zones heating</small></div>
        </div>
      </div>
      ${
        arranging
          ? `<p class="muted hint">Drag the zones, or use ◀ ▶, to order them as you like.
          Only how they are shown changes, not the zone numbers. ${arrangeBtn}</p>`
          : arrangeBtn || addBtn
            ? `<div class="arrange-row">${addBtn}${arrangeBtn}</div>`
            : ""
      }
      ${
        sys.devices.length
          ? `<ul class="devs system-devs">${sys.devices
              .map((d) => deviceRow(hass, d))
              .join("")}</ul>`
          : ""
      }
      ${
        sys.zones.length || sys.dhw
          ? `<div class="zones">
        ${sys.zones
          .map((z, n) =>
            zoneBox(hass, z, {
              edit,
              controller: sys.id,
              arrange: arranging,
              first: n === 0,
              last: n === sys.zones.length - 1,
            }),
          )
          .join("")}
        ${sys.dhw ? dhwBox(hass, sys.dhw) : ""}
      </div>`
          : `<p class="muted no-zones">No zones yet.</p>`
      }
    </section>`;
};

/** When a gateway last received a packet, as a local time. */
const lastPacket = (value) => {
  if (isNone(value)) return null;
  const t = new Date(typeof value === "number" ? value * 1000 : value);
  return Number.isNaN(t.getTime()) ? null : t.toLocaleTimeString();
};

/** A gateway (HGI): how it is connected and its status, as ramses_cc reports it. */
const gatewayRow = (hass, gw) => {
  const states = statesOf(hass, gw.entities);
  // The "Gateway status" sensor is a problem sensor: on means a problem.
  const status = states.find((s) => domainOf(s) === "binary_sensor");
  const statusText =
    !status || isNone(status.state)
      ? NONE
      : status.state === "on"
        ? "problem"
        : "OK";
  const p = gw.pool;
  const bits = [];
  if (!isNone(p?.port_name)) bits.push(esc(p.port_name));
  if (!isNone(p?.pkts_received)) bits.push(`${esc(p.pkts_received)} packets`);
  const last = lastPacket(p?.last_pkt_time);
  if (last) bits.push(`last ${esc(last)}`);
  return `<li ${deviceTarget(hass, states)} class="${states.length ? "click" : ""}">
      <span class="dtype">${esc(gw.type || "HGI")}</span>
      <span class="mono">${esc(gw.id)}</span>
      ${
        isNone(gw.transport)
          ? ""
          : `<span class="chip" title="Connected through">${esc(
              String(gw.transport).toUpperCase(),
            )}</span>`
      }
      ${gw.active ? '<span class="chip on" title="RAMSES RF sends through this gateway">active</span>' : ""}
      ${
        p
          ? `<span class="chip ${p.connected ? "" : "warn"}">${
              p.connected ? "connected" : "not connected"
            }</span>`
          : ""
      }
      <span class="spacer"></span>
      <span class="vals">${bits.join(" · ")}</span>
      <span class="badge ${statusText === "problem" ? "bad" : ""}" title="Gateway status">${statusText}</span>
    </li>`;
};

// The device type a device id prefix usually is, for the type picker.
const TYPE_BY_PREFIX = {
  "00": "TR0",
  "03": "HCW",
  "04": "TRV",
  12: "DTS",
  13: "BDR",
  22: "DT2",
  34: "RND",
};

/**
 * Find a device of the tree that can be put in a zone: an unassigned
 * one, or one in a zone (then `from` is "<controller>|<index>").
 */
export const findZoneDevice = (tree, id) => {
  for (const sys of tree?.systems ?? []) {
    for (const z of sys.zones) {
      const dev = z.devices.find((d) => d.id === id);
      if (dev) return { dev, from: `${sys.id}|${z.index}` };
    }
  }
  const dev = (tree?.other_devices ?? []).find((d) => d.id === id);
  return dev ? { dev, from: null } : null;
};

/** The type to offer first for a device: its own, else by its id. */
export const defaultZoneType = (tree, dev) => {
  const types = (tree?.zone_device_types ?? []).map((t) => t.type);
  if (types.includes(dev?.type)) return dev.type;
  const byPrefix = TYPE_BY_PREFIX[String(dev?.id ?? "").slice(0, 2)];
  return types.includes(byPrefix) ? byPrefix : types[0];
};

/** The zone to offer first: the dropped one, else where the scan saw it. */
export const defaultZone = (tree, dev, from = null) => {
  if (from) return from;
  const hint = dev?.suggested_zone;
  if (hint) return `${hint.controller}|${hint.index}`;
  const sys = tree?.systems?.find((s) => s.zones.length);
  return sys ? `${sys.id}|${sys.zones[0].index}` : "";
};

/**
 * The dialog to put a device in a zone, as a device type; for a device
 * already in a zone, to move it or take it out.
 *
 * @param {object} hass The Home Assistant object.
 * @param {object} tree The systems tree.
 * @param {object} a {device, zone ("<controller>|<index>"), type, from
 *   (its zone, or null), busy, error}
 */
export const assignDialog = (hass, tree, a) => {
  const dev = findZoneDevice(tree, a?.device)?.dev;
  if (!dev) return "";
  const zoneOptions = tree.systems
    .map((sys) => {
      const opts = sys.zones
        .map((z) => {
          const value = `${sys.id}|${z.index}`;
          const c = statesOf(hass, z.entities).find(
            (x) => domainOf(x) === "climate",
          );
          const hasSensor = z.devices.some((d) => d.role === "sensor");
          return `<option value="${esc(value)}" ${
            value === a.zone ? "selected" : ""
          }>${esc(nameOf(c, `Zone ${z.index}`))} (zone ${esc(z.index)})${
            value === a.from
              ? " · its zone now"
              : hasSensor
                ? " · has a sensor"
                : ""
          }</option>`;
        })
        .join("");
      return opts
        ? `<optgroup label="${esc(systemName(hass, sys))} · ${esc(sys.id)}">${opts}</optgroup>`
        : "";
    })
    .join("");
  const types = tree.zone_device_types ?? [];
  const group = (role, label) =>
    `<optgroup label="${label}">${types
      .filter((t) => t.role === role)
      .map(
        (t) =>
          `<option value="${esc(t.type)}" ${t.type === a.type ? "selected" : ""}>${esc(
            t.type,
          )} · ${esc(t.name)}</option>`,
      )
      .join("")}</optgroup>`;
  const role = types.find((t) => t.type === a.type)?.role;
  return `<div class="overlay" data-assign-cancel>
      <div class="dialog" role="dialog" aria-label="${a.from ? "Move or take out" : "Add to zone"}">
        <h2>${a.from ? "Move" : "Add"} <span class="mono">${esc(dev.id)}</span>${
          a.from ? "" : " to a zone"
        }</h2>
        <label>Zone
          <select id="assign-zone" ${a.busy ? "disabled" : ""}>${zoneOptions}</select>
        </label>
        <label>Device type
          <select id="assign-type" ${a.busy ? "disabled" : ""}>
            ${group("sensor", "Zone sensor (measures the room)")}
            ${group("actuator", "Actuator (heats the zone)")}
          </select>
        </label>
        <p class="muted">${
          role === "sensor"
            ? "It becomes the zone's sensor. "
            : "It is added to the zone's actuators. "
        }The type is saved as its <span class="mono">_class</span>.${
          a.from
            ? " <b>Take out of zone</b> moves it to the orphans (orphans_heat), out of every zone."
            : ""
        } This changes the system schema, as Settings → System schema does,
          and RAMSES RF reloads to apply it.</p>
        ${a.error ? `<div class="error">${esc(a.error)}</div>` : ""}
        <div class="dialog-actions">
          ${
            a.from
              ? `<button class="danger" data-assign-remove ${a.busy ? "disabled" : ""}>Take out of zone</button>
          <span class="spacer"></span>`
              : ""
          }
          <button data-assign-cancel ${a.busy ? "disabled" : ""}>Cancel</button>
          <button class="primary" data-assign-save ${a.busy ? "disabled" : ""}>${
            a.busy ? "Saving…" : "Save"
          }</button>
        </div>
      </div>
    </div>`;
};

/** The heating zone numbers (00-0B) a controller has no zone for. */
export const freeZoneIndexes = (sys) => {
  const used = new Set((sys?.zones ?? []).map((z) => z.index));
  return Array.from({ length: 12 }, (_, n) =>
    n.toString(16).toUpperCase().padStart(2, "0"),
  ).filter((idx) => !used.has(idx));
};

/**
 * The dialog to add an empty zone to a controller, for a zone that was
 * not detected automatically.
 *
 * @param {object} hass The Home Assistant object.
 * @param {object} tree The systems tree.
 * @param {object} a {controller, index, class, busy, error}
 */
export const addZoneDialog = (hass, tree, a) => {
  const sys = tree.systems.find((s) => s.id === a?.controller);
  if (!sys) return "";
  const dis = a.busy ? "disabled" : "";
  const indexes = freeZoneIndexes(sys)
    .map(
      (idx) =>
        `<option value="${esc(idx)}" ${idx === a.index ? "selected" : ""}>Zone ${esc(idx)}</option>`,
    )
    .join("");
  const classes = (tree.zone_classes ?? [])
    .map(
      (c) =>
        `<option value="${esc(c.class)}" ${c.class === a.class ? "selected" : ""}>${esc(c.name)}</option>`,
    )
    .join("");
  return `<div class="overlay" data-addzone-cancel>
      <div class="dialog" role="dialog" aria-label="Add zone">
        <h2>Add a zone to <span class="mono">${esc(sys.id)}</span></h2>
        <label>Zone number
          <select id="addzone-index" ${dis}>${indexes}</select>
        </label>
        <label>Zone type
          <select id="addzone-class" ${dis}>
            <option value="" ${a.class ? "" : "selected"}>Not set (RAMSES RF decides)</option>
            ${classes}
          </select>
        </label>
        <p class="muted">For a zone that was not detected automatically.
          The zone starts empty; put its sensor and valves in it
          afterwards. This changes the system schema, as Settings →
          System schema does, and RAMSES RF reloads to apply it.</p>
        ${a.error ? `<div class="error">${esc(a.error)}</div>` : ""}
        <div class="dialog-actions">
          <span class="spacer"></span>
          <button data-addzone-cancel ${dis}>Cancel</button>
          <button class="primary" data-addzone-save ${dis}>${
            a.busy ? "Saving…" : "Add zone"
          }</button>
        </div>
      </div>
    </div>`;
};

/**
 * @param {object} hass The Home Assistant object.
 * @param {object} tree The systems tree.
 * @param {string|null} error An error to show instead.
 * @param {string} selected The controller shown, or "all".
 * @param {object} [opts] {editable: let admins put devices in zones,
 *   move them and order the zones; assign: the open add-to-zone
 *   dialog; addZone: the open add-zone dialog; arrange: the
 *   controller whose zones are being ordered}
 */
export const renderHome = (hass, tree, error, selected = "all", opts = {}) => {
  if (error) return `<div class="error">${esc(error)}</div>`;
  if (!hass || !Array.isArray(tree?.systems)) {
    return `<p class="empty">Loading…</p>`;
  }
  const others = tree.other_devices ?? [];
  const many = tree.systems.length > 1;
  const pick =
    many && tree.systems.some((s) => s.id === selected) ? selected : "all";
  const shown =
    pick === "all" ? tree.systems : tree.systems.filter((s) => s.id === pick);
  const parts = shown.map((s) => systemCard(hass, s, opts));
  if (many) parts.unshift(systemPicker(hass, tree.systems, pick));
  const canAssign =
    Boolean(opts.editable) && tree.systems.some((s) => s.zones.length);
  // Also empty when editable: a zone device dropped here is taken out.
  if ((others.length || canAssign) && pick === "all") {
    parts.push(`<section class="system" ${canAssign ? "data-drop-other" : ""}>
        <div class="system-head"><div class="system-name">Other devices</div></div>
        ${
          canAssign
            ? `<p class="muted hint">Drag a device onto its zone, or use Add to zone.
              Drop a zone's device here to take it out of its zone.</p>`
            : ""
        }
        <ul class="devs system-devs">${
          others.length
            ? others
                .map((d) => deviceRow(hass, d, canAssign ? "unassigned" : null))
                .join("")
            : '<li class="muted">None</li>'
        }</ul>
      </section>`);
  }
  const gateways = tree.gateways ?? [];
  if (gateways.length && pick === "all") {
    parts.push(`<section class="system">
        <div class="system-head"><div class="system-name">Gateways</div></div>
        <ul class="devs system-devs">${gateways.map((g) => gatewayRow(hass, g)).join("")}</ul>
      </section>`);
  }
  // Outside .home: its container query would hold a fixed overlay.
  const dialog = opts.assign
    ? assignDialog(hass, tree, opts.assign)
    : opts.addZone
      ? addZoneDialog(hass, tree, opts.addZone)
      : "";
  return parts.length
    ? `<div class="home">${parts.join("")}</div>${dialog}`
    : `<p class="empty">No heating system found yet. Configure one in
        Settings → System schema, or wait for the controller to be seen.</p>`;
};

/** Styles of the home view, also for use outside the panel. */
export const HOME_STYLE = `
  .spacer { flex: 1; }
  .mono { font-family: var(--ha-font-family-code, monospace); }
  .muted { color: var(--secondary-text-color); font-size: 12px; }
  .empty { color: var(--secondary-text-color); padding: 24px 0; }
  .error {
    margin-bottom: 12px; padding: 10px 12px; border-radius: 6px;
    background: var(--error-color, #db4437); color: #fff;
  }
  .chip {
    display: inline-block; font-size: 12px; padding: 1px 8px;
    margin: 1px 2px 1px 0; border-radius: 10px;
    background: var(--secondary-background-color);
  }
  .chip.warn { background: var(--warning-color, #ffa600); color: #000; }
  .filters { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 12px; }
  .filter {
    font: inherit; cursor: pointer; border-radius: 6px; padding: 4px 10px;
    border: 1px solid var(--divider-color);
    background: var(--card-background-color); color: var(--primary-text-color);
  }
  .filter.on { border-color: var(--primary-color); color: var(--primary-color); }
  .filter span {
    font-size: 12px; padding: 0 6px; border-radius: 10px;
    background: var(--secondary-background-color);
  }
  .click { cursor: pointer; }
  /* The view sizes itself from its own width (container queries), so it
     fits the panel, a dashboard column, a phone, a tablet or a big
     monitor alike. */
  .home { container: home / inline-size; }
  .system-picker { max-width: 2200px; margin: 0 auto 14px; }
  .system-picker .filter { text-transform: none; }
  .system-picker small { color: var(--secondary-text-color); }
  .system {
    margin: 0 auto 20px; max-width: 2200px; padding: 16px;
    background: var(--card-background-color);
    border-radius: var(--ha-card-border-radius, 12px);
    border: 1px solid var(--divider-color);
  }
  .system-head {
    display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
  }
  .system-title { flex: 1 1 160px; min-width: 0; }
  /* Mode, preset and count: beside the name, or on their own row when
     the card is narrow (phones). */
  .stats {
    display: flex; align-items: center; gap: 0; flex-wrap: wrap;
    margin-left: auto;
  }
  .system-name { font-size: 20px; }
  .stat {
    display: flex; flex-direction: column; align-items: flex-end;
    padding-left: 16px; border-left: 1px solid var(--divider-color);
  }
  .stat span { font-size: 18px; text-transform: capitalize; }
  .stat small { color: var(--secondary-text-color); font-size: 11px; }
  .mode-select {
    font: inherit; font-size: 15px; cursor: pointer; max-width: 160px;
    padding: 2px 4px; border-radius: 6px;
    border: 1px solid var(--divider-color);
    background: var(--card-background-color); color: var(--primary-text-color);
  }
  .mode-select:disabled { cursor: progress; }
  .dtype {
    font: 600 11px var(--ha-font-family-code, monospace);
    padding: 2px 6px; border-radius: 4px;
    background: var(--secondary-background-color);
    color: var(--secondary-text-color);
  }
  .big-type { font-size: 14px; padding: 8px 10px; }
  .zones {
    display: grid; gap: 12px; margin-top: 14px;
    grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  }

  .zone {
    display: flex; flex-direction: column; gap: 8px; padding: 12px;
    border-radius: 10px; border: 1px solid var(--divider-color);
    background: var(--primary-background-color);
    border-top: 4px solid var(--disabled-text-color, #bdbdbd);
  }
  .zone.heating { border-top-color: var(--state-climate-heat-color, #ff8100); }
  .zone.dhw { border-top-color: var(--info-color, #039be5); }
  .zone-del {
    float: right;
    margin: 2px 0 0 4px;
  }
  .zone-head {
    display: flex; justify-content: space-between; align-items: flex-start;
    gap: 8px;
  }
  .zone-name { font-size: 16px; font-weight: 500; }
  .badge {
    font-size: 12px; padding: 2px 8px; border-radius: 10px;
    white-space: nowrap; text-transform: capitalize;
    background: var(--secondary-background-color);
  }
  .badge.on {
    background: var(--state-climate-heat-color, #ff8100); color: #fff;
  }
  .zone-temps { display: flex; align-items: baseline; gap: 10px; }
  .zone-temps .big { font-size: 30px; font-weight: 300; }
  .zone-temps .target { color: var(--secondary-text-color); }
  .demand {
    position: relative; height: 16px; border-radius: 8px; overflow: hidden;
    background: var(--secondary-background-color);
  }
  .demand-fill {
    height: 100%; background: var(--state-climate-heat-color, #ff8100);
  }
  .demand span {
    position: absolute; inset: 0; font-size: 11px; line-height: 16px;
    text-align: center;
  }
  .devs {
    list-style: none; margin: 4px 0 0; padding: 0;
    border-top: 1px solid var(--divider-color);
  }
  .devs li {
    display: flex; align-items: center; gap: 6px; padding: 5px 0;
    font-size: 13px; border-bottom: 1px dashed var(--divider-color);
  }
  .devs li:last-child { border-bottom: none; }
  .devs li.click:hover { background: var(--secondary-background-color); }
  .devs .role { font-size: 11px; color: var(--secondary-text-color); }
  .devs .vals {
    color: var(--primary-text-color); white-space: nowrap; flex: none;
  }
  .devs li > .mono {
    min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .devs .dtype, .devs .role { flex: none; }
  .battery {
    flex: none; display: inline-flex; align-items: center; gap: 1px;
    font-size: 12px;
  }
  .battery svg { width: 15px; height: 15px; fill: currentColor; }
  .battery.ok { color: var(--success-color, #43a047); }
  .battery.low { color: var(--error-color, #db4437); }
  .battery.unknown { color: var(--disabled-text-color, #9e9e9e); }
  .system-devs { margin-top: 12px; }
  .no-zones { margin: 12px 0 0; }
  .hint { margin: 8px 0 0; }
  .chip.on { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .badge.bad { background: var(--error-color, #db4437); color: #fff; }
  .devs li .chip { flex: none; }
  [draggable="true"] { cursor: grab; }
  .assign-btn {
    flex: none; font: inherit; font-size: 12px; cursor: pointer;
    padding: 2px 8px; border-radius: 12px; border: 1px solid var(--primary-color);
    color: var(--primary-color); background: none;
  }
  .icon-btn {
    flex: none; font: inherit; font-size: 13px; line-height: 1; cursor: pointer;
    padding: 3px 6px; border-radius: 6px; border: 1px solid var(--divider-color);
    background: none; color: var(--secondary-text-color);
  }
  .icon-btn:hover { color: var(--primary-color); border-color: var(--primary-color); }
  .icon-btn:disabled { opacity: 0.35; cursor: default; }
  .arrange-row {
    display: flex; justify-content: flex-end; gap: 8px; margin-top: 8px;
  }
  .zone.arranging { cursor: grab; }
  .arrange-bar {
    display: flex; align-items: center; justify-content: space-between; gap: 6px;
  }
  .system.drop-target, .zone.drop-target {
    outline: 2px dashed var(--primary-color); outline-offset: 2px;
  }
  .overlay {
    position: fixed; inset: 0; z-index: 10; display: flex;
    align-items: center; justify-content: center; padding: 16px;
    background: rgba(0, 0, 0, 0.5);
  }
  .dialog {
    width: min(460px, 100%); max-height: 100%; overflow: auto;
    background: var(--card-background-color, #fff); color: var(--primary-text-color);
    border-radius: var(--ha-card-border-radius, 12px); padding: 20px;
    display: flex; flex-direction: column; gap: 12px;
  }
  .dialog h2 { margin: 0; font-size: 18px; font-weight: 500; }
  .dialog label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
  .dialog select {
    font: inherit; padding: 8px; border-radius: 6px;
    border: 1px solid var(--divider-color);
    background: var(--secondary-background-color); color: var(--primary-text-color);
  }
  .dialog-actions { display: flex; justify-content: flex-end; gap: 8px; }
  .dialog-actions button {
    font: inherit; padding: 6px 16px; border-radius: 18px; cursor: pointer;
    border: 1px solid var(--divider-color); background: none;
    color: var(--primary-text-color);
  }
  .dialog-actions .danger { border-color: var(--error-color, #db4437); color: var(--error-color, #db4437); }
  .dialog-actions .primary {
    background: var(--primary-color); border-color: var(--primary-color);
    color: var(--text-primary-color, #fff);
  }
  .dialog-actions button:disabled { opacity: 0.6; cursor: progress; }
  /* Weak signal: the device's type badge turns orange. */
  .dtype.weak { background: var(--warning-color, #ffa600); color: #000; }

  /* ---- Sizes: last, so they override the rules above. ---- */
  /* Phone (portrait) or a narrow dashboard column: one zone per row,
     mode/preset/count on their own row under the controller name. */
  @container home (max-width: 560px) {
    .system { padding: 10px; margin-bottom: 12px; }
    .system-name { font-size: 18px; }
    .stats { width: 100%; justify-content: space-between; margin-left: 0; }
    .stats .stat:first-child { padding-left: 0; border-left: none; }
    .zones { grid-template-columns: 1fr; gap: 10px; }
    .zone { padding: 10px; }
  }
  /* Small tablet, or a half-width dashboard column: two zones per row. */
  @container home (min-width: 561px) and (max-width: 900px) {
    .zones { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  /* Big monitors: larger text and wider zone boxes. */
  @container home (min-width: 1800px) {
    .zones { grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); }
    .zone-temps .big { font-size: 36px; }
    .zone-name { font-size: 18px; }
    .devs li { font-size: 14px; }
  }
  /* Phone in landscape (wide but short): compact boxes, more per row,
     so more zones fit on the screen without scrolling. */
  @media (orientation: landscape) and (max-height: 500px) {
    .system { padding: 8px 10px; margin-bottom: 10px; }
    .system-name { font-size: 16px; }
    .big-type { padding: 4px 6px; }
    .zones {
      grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
      gap: 8px; margin-top: 8px;
    }
    .zone { padding: 8px; gap: 4px; border-top-width: 3px; }
    .zone-name { font-size: 14px; }
    .zone-temps .big { font-size: 22px; }
    .demand { height: 10px; }
    .demand span { font-size: 9px; line-height: 10px; }
    .devs li { padding: 3px 0; font-size: 12px; }
  }
`;
