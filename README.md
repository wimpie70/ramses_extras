# Ramses Extras

[![CI](https://github.com/wimpie70/ramses_extras/actions/workflows/check-lint.yml/badge.svg)](https://github.com/wimpie70/ramses_extras/actions/workflows/check-lint.yml)
[![Quality](https://github.com/wimpie70/ramses_extras/actions/workflows/check-type.yml/badge.svg)](https://github.com/wimpie70/ramses_extras/actions/workflows/check-type.yml)
[![Tests](https://github.com/wimpie70/ramses_extras/actions/workflows/tests.yml/badge.svg)](https://github.com/wimpie70/ramses_extras/actions/workflows/tests.yml)
[![Integration](https://github.com/wimpie70/ramses_extras/actions/workflows/hassfest.yml/badge.svg)](https://github.com/wimpie70/ramses_extras/actions/workflows/hassfest.yml)
[![HACS](https://github.com/wimpie70/ramses_extras/actions/workflows/hacs-validate.yml/badge.svg)](https://github.com/wimpie70/ramses_extras/actions/workflows/hacs-validate.yml)
[![CodeQL](https://github.com/wimpie70/ramses_extras/workflows/CodeQL/badge.svg)](https://github.com/wimpie70/ramses_extras/security/code-scanning)
[![codecov](https://codecov.io/gh/wimpie70/ramses_extras/graph/badge.svg?token=3O1T9U8H49)](https://codecov.io/gh/wimpie70/ramses_extras)
[![Python 3.14](https://img.shields.io/badge/python-3.14-blue.svg)](https://python.org)
[![Home Assistant >=2026.12.2](https://img.shields.io/badge/home%20assistant-%3E%3D2026.12.2-green.svg)](https://home-assistant.io)

## ⚠️ **Disclaimer**

**Use of Ramses Extras is at your own risk.** This integration modifies ventilation system behavior and interacts with hardware devices. While extensively tested, users should:

- Understand their ventilation system before enabling automation
- Monitor system behavior after installation
- Have a basic understanding of Home Assistant configuration
- Keep device firmware updated

The authors are not responsible for any damage to equipment, property, or health effects resulting from the use of this software.

**Ramses Extras** is a Home Assistant integration that extends the Ramses RF ([ramses_cc](https://github.com/ramses-rf/ramses_cc)) integration with additional features, entities, automation, and UI components. Built on a modular framework for easy extension and maintenance.

## 🎯 **What is Ramses Extras?**

Ramses Extras provides additional features, entities, automation, and UI components for the Ramses RF (ramses_cc) integration.

- **Modular Features**: Easy to enable/disable features based on user needs
- **Automatic Cleanup**: Features manage their own entities, cards, and services
- **Custom Cards**: JavaScript cards available as custom card types in dashboards
- **Framework Foundation**: Reusable components for easy feature development

Ramses Extras registers Lovelace cards via a single, versioned bootstrap resource:

- **Lovelace resource URL**: `/local/ramses_extras/helpers/main.js?v={version}`
- **Purpose**: loads card/editor modules on-demand using dynamic imports

If you upgraded from an older version that used `/local/ramses_extras/vX.Y.Z/...`, remove that legacy resource entry from:

- **Settings → Dashboards → Resources**

Then add the new bootstrap resource URL (type: `module`).

Also restart HA and your hard-reload your browser

Frontend cards and editors are **theme-adaptive** and use Home Assistant theme variables (e.g., `--primary-text-color`, `--ha-card-background`, `--divider-color`) instead of hardcoded colors.

## ✨ **Current Features**

note: the following are tested with an Orcon WTW

- **Hello World** - template feature, example to develop new features
- **HVAC Fan Card** – advanced Lovelace card for FAN monitoring and control
- **Humidity Control** – advanced humidity-based automation and entities
- **CO2 Control** – CO2-based ventilation automation with high priority
- **Temp Control** – temperature-based bypass management (free cooling & heating retention)
- **FAN Configuration (Sensor Control)** – central sensor mapping for Humidity Control + CO2 Control + Temp Control + HVAC Fan Card
- **Ramses Debugger** – advanced debugging tools for Ramses RF protocol analysis
- **RAMSES RF UI** – sidebar panel with all components (heating, ventilation, gateways, devices, debugger) and all settings in one place; always on, the features are switched on in it
- **Heating Configuration** – the heating in that panel (controllers, zones, hot water), with a dashboard card and a dashboard
- **Device Status Card** – fleet overview card of all RAMSES devices with online status and signal, for dashboards
- **Default feature** - Common/reusable websockets, entities, etc to be used by other features

### **✅ HVAC Fan Card**

**Advanced Lovelace card for ventilation system control:**

- **Visual Airflow Diagrams**: Real-time system status visualization
- **Control Interface**: Fan speed, timer, and bypass controls
- **Parameter Editing**: Configuration of system parameters
- **Status Display**: Temperature, humidity, efficiency, and CO₂ monitoring
- **Template System**: Modular JavaScript templates for dynamic content
- **Responsive Design**: Works across different device sizes

![HVAC Fan Card Screenshot 1](docs/hvac_fan_card_1.png)
![HVAC Fan Card Screenshot 2](docs/hvac_fan_card_2.png)

The card uses `ramses_extras/get_entity_mappings` to resolve entities and
Sensor Control's resolver metadata to populate a **Sensor Sources** panel. When
absolute humidity is configured via Sensor Control, the card marks the indoor
and outdoor absolute humidity metrics as **derived** and shows them alongside
temperature, humidity, and CO₂ sources.

### **✅ Humidity Control**

**Intelligent humidity-based ventilation automation:**

- **Smart Decision Logic**: Analyzes indoor vs outdoor absolute humidity to optimize ventilation
- **Dynamic Fan Control**: Automatically adjusts fan speeds based on moisture conditions
- **Comprehensive Entities**:
  - Absolute humidity sensors (indoor/outdoor)
  - Humidity thresholds (min/max configuration)
  - Dehumidification switches and status indicators
  - Offset adjustments for fine-tuning
- **Bilingual Support**: English and Dutch translations
- **Full Test Coverage**: Comprehensive test suite with validation

### **✅ CO2 Control**

**CO2-based ventilation automation with high priority:**

- **High Priority Control**: Takes precedence over humidity control for air quality
- **Zone-Based Monitoring**: CO2 sensors per zone for targeted ventilation
- **Comprehensive Entities**:
  - CO2 threshold sensors (min/max configuration)
  - CO2 demand indicators and status entities
  - Zone-specific CO2 monitoring
- **Integration with Arbiter**: Publishes demand to shared fan-speed arbiter
- **Flexible Sensor Sources**: Uses FAN Configuration mappings for CO2 inputs

### **✅ Temp Control (Bypass)**

**Temperature-based bypass management for free cooling and heating retention:**

- **Bypass State Machine**: `idle` → `cooling` (bypass open) / `heating_retention` (bypass close) / `idle` (bypass auto), with hysteresis and min-interval stability
- **Free Cooling**: When indoor is too warm and outdoor air is cooler, opens the bypass to bring in fresh cool air
- **Heating Retention**: When indoor is too cold, closes the bypass to retain warmth
- **Multi-Zone Per-Area Comfort**: When sensor_control areas are configured with temperature entities, each area is evaluated independently — cooling has priority; zone demands are published via `ZoneDemandRegistry` so the ZoneCoordinator opens valves for areas that need actuation
- **Per-Area Comfort Temperature**: Each area can have its own `comfort_temperature_entity` (any HA `input_number`/`number`/`sensor`/`climate`), with fallback to the FAN global comfort parameter (param 75)
- **Fan Speed Coordination**: Sets a speed demand via the FanSpeedArbiter during cooling; conflicts with humidity_control / co2_control resolved centrally
- **Manual Override Safety Net** (3 layers):
  1. Card button handlers turn off temp_control before sending manual commands
  2. Arbiter `is_manual_override_active` — temp_control skips processing; pressing Auto resumes
  3. State-based: detects external bypass changes and turns off temp_control
- **HVAC Fan Card Integration**: New "Temp control" button in the bypass row, top-right status indicator (Off/On/Cooling/Heating retention)
- **Config Flow**: Per-device enable + threshold/hysteresis parameters + default desired speed selector

### **✅ FAN Configuration (Sensor Control)**

**Central sensor source management and override system:**

- **Flexible Source Selection**: Configure external entities for any sensor metric
- **Supported Metrics**: Indoor/outdoor temperature, humidity, CO₂, and absolute humidity
- **Fail-Closed Behavior**: Invalid external entities safely disable rather than fallback
- **Source Types**: Internal (default), external entities, derived (absolute humidity), or disabled
- **Visual Indicators**: HVAC fan card shows sensor source status with color-coded indicators
- **WebSocket Integration**: Real-time sensor mapping updates via `ramses_extras/get_entity_mappings`
- **Automation Integration**: Humidity Control and CO2 Control automatically use effective sensor mappings
- **Per-Device Configuration**: Different sensor sources for each FAN/CO2 device
- **FAN Map Card**: Visual observability and configuration card included in FAN Configuration for monitoring and testing zone configurations

For **absolute humidity**, Sensor Control does not expose a direct entity itself.
Instead it drives the default feature's resolver-aware sensors:

- `sensor.indoor_absolute_humidity_{device_id}`
- `sensor.outdoor_absolute_humidity_{device_id}`

Every fan has these two sensors and `sensor.fan_control_mode_{device_id}` by
itself. They used to be created only for the fans picked under **Feature:
Default** in the options; that entry is gone, so a fan that was never picked
gets these three diagnostic sensors after the update.

The absolute humidity sensors are calculated as follows:

- If `abs_humidity_inputs` are configured for a device/side, the sensor derives
  absolute humidity either from:
  - an external temperature + relative humidity pair, or
  - a direct external absolute humidity sensor.
- If no `abs_humidity_inputs` are configured, they fall back to the internal
  ramses_cc temperature/humidity values.

This makes the default absolute humidity sensors the **single source of truth**
for:

- the Humidity Control automation logic,
- the CO2 Control automation logic, and
- the HVAC Fan Card graphs and status.

FAN Configuration itself does not create new sensors. Instead, it rewires _which_
entities other features use for each metric:

- Humidity Control reads indoor/outdoor temperature and humidity via
  `SensorControlResolver`, so changing mappings in the FAN Configuration UI
  immediately affects the automation inputs.
- CO2 Control reads CO2 sensor mappings via the same resolver.
- The HVAC Fan Card resolves entities through the same resolver and shows the
  effective source (internal vs external vs derived vs disabled) using
  color-coded indicators.

The FAN Configuration configuration flow provides:

- A **global overview** page that summarizes only non-internal mappings per
  device, including absolute humidity inputs, so you can quickly see which
  metrics are overridden.
- A **per-device group menu** that shows the current non-internal mappings for
  the selected device before you dive into a specific group (indoor, outdoor,
  CO₂, absolute humidity).
- A **Finish** option in the per-device menu that saves all changes as you go
  and returns to the main Ramses Extras options menu.

CO₂ support today focuses on using a dedicated CO₂ device as an external input
for a FAN. The CO₂ device has a preview-only configuration screen; the real
mappings are configured on the FAN device under the **CO₂** group.

This is especially useful when you have multiple FANs with different hardware
capabilities:

- One FAN may have a full set of built-in sensors.
- Another FAN may be missing one or more sensors, or its internal sensors may
  not represent the rooms you actually care about.

With FAN Configuration you can still give **both** FANs the same
features/automations and UI:

- The first FAN uses its internal sensors.
- The second FAN can point individual metrics to external HA sensors located in
  better positions (or on other devices).

CO2 Control uses these mappings to provide high-priority air quality control,
taking precedence over humidity control when CO2 levels exceed configured
thresholds.

### **✅ Ramses Debugger**

This feature works best with a dedicated dashboard page.

**Advanced debugging tools for Ramses RF protocol analysis:**

- **Traffic Analyzer**: Real-time monitoring and analysis of Ramses RF message traffic
- **Log Explorer**: Search and analyze Home Assistant and packet logs with advanced filtering
- **Packet Log Explorer**: Deep dive into packet-level communication details
- **Cross-Filtering**: Navigate between traffic data and log entries seamlessly
- **Message Viewer**: Unified view of messages from multiple sources with filtering and sorting

![Traffic Analyzer](docs/TrafficAnalyser.png)
![HA Log Explorer](docs/HALogExplorer.png)
![Packet Log Explorer](docs/PacketLogExplorer.png)

The debugger provides comprehensive tools for troubleshooting Ramses RF communication:

- Real-time traffic monitoring with device pair filtering
- Advanced log search with context extraction and traceback highlighting
- Packet-level analysis with parsed payload display
- Cross-referencing between traffic events and log entries

Home Assistant OS writes no `home-assistant.log`, unless you turn that on. The
Log Explorer then reads the log from the Supervisor. From its last 10,000 lines
it shows what `ramses_cc`, its library and Ramses Extras wrote, and errors of
Home Assistant that went through them. Tick **Home Assistant restarts** to also
see when Home Assistant stopped and started. This is only for Home Assistant
administrators, the same as the log page of Home Assistant.

To have the log file again, run these in the terminal of Home Assistant. The
second one restarts it. The Log Explorer then shows the whole file:

```
ha core options --duplicate-log-file=true
ha core rebuild
```

### **✅ RAMSES RF UI**

**An app-like view of `ramses_cc`, in the sidebar and on any dashboard.**

The panel, **RAMSES RF UI** in the sidebar, has all components in one place, and
the settings behind a gear. A component is only there when you have it: heating and
ventilation with devices, the debugger with its feature on. The devices and the
gateways are always there. On a big screen each one is a tab. On a phone or a tablet
the boxes of the overview are the way in, with ← to go back.

Every feature of Ramses Extras has its part in it. All of them are off until you turn
them on, and the overview has a faint example of each one that is off:

- **Heating Configuration**: the heating, described below.
- **Ventilation**: the HVAC Fan Card, Humidity Control, CO₂ Control, Temp Control and
  FAN Configuration. Their boxes show the fan; their settings are under the gear, in a
  section for each feature.
- **Debugger**: the Ramses Debugger, described under its own heading.
- **Device Status Card**: a card for dashboards, with nothing to set in the panel.

Devices, gateways and the settings of the panel itself are always there. Turn a feature on
with its button on the overview, or with its tick under _Enable/Disable Features_ in the
settings.

- **Overview**: a box for each component. A box with a problem has a red edge. Tap
  it to open the component.
  - _Heating_: zones heating, hot water, and faked sensors that are not detected. On
    a big screen also every zone with its temperature, by
    controller, with an orange flame when it is heating.
  - _Ventilation_: the speed and air of the fan. With several fans: how many, and
    the worst CO₂ and humidity.
  - _Devices_: how many controllers there are and how many devices the scan found,
    the new ones to accept, and those with a problem.
  - _Gateways_, on a phone or a tablet: how many, whether they are connected, their
    health problems, and new ones to accept.
  - _Debugger_: errors, warnings and messages.
- **Heating**: each controller with its zones and their devices, live from the entity
  states. Per zone: the heating status as `ramses_cc` reports it, temperature and
  setpoint, heat demand, override mode and end time, window
  open. Per device: its name (the schema `_name` if set, else its Home Assistant
  name) before the id, temperature, demand and a
  battery icon (green normal, red low, grey not reported); a weak signal
  shows as an orange type badge.
  The mode and preset of a controller are only shown here; change them on the
  dashboard card. With several controllers, a picker selects one. Missing values
  show as `--`. A click opens the device in Home Assistant.

  It also edits the zones:
  - **Put a device in a zone**: drag a device from _Other devices_ onto its
    zone, or use **Add to zone**, which suggests the zone the passive device
    scan saw it in. You pick the device type (thermostat, radiator valve,
    relay, ...): a thermostat becomes the zone's sensor, a valve or relay
    one of its actuators.
  - **Move or take out**: drag a zone's device onto another zone, or onto
    _Other devices_ to take it out of its zone (it goes to `orphans_heat`);
    the zone's **Edit device** button does the same, also on a phone: pick
    the device in its dialog, and the name, zone and type follow it.
    A zone of another controller works too: the comment of the device in the
    schema, which `ramses_cc` places it by, then names the new controller.
  - The dialog has a **Controller** list (accepted controllers only), and the
    zones follow it. It starts on the controller the device is in, or where
    the scan saw it, else on `main_tcs`.
  - These are saved in the `ramses_cc` system schema, as ⚙ _→ System
    schema_ does (validated, the device's `_class` set, out of every other
    zone and orphan list), and `ramses_cc` reloads to apply them.
  - **Add a zone**: for a zone the system did not detect, use **Add zone**
    on the controller. Pick a free zone number (00-0B) and, optionally, a
    name and a class; leaving the class unset creates an empty zone, which
    `ramses_cc` accepts. The controller must already be in the schema.
  - **Rename a zone**: the **Rename** button on a zone sets its name
    (`_name` in the schema), also for a zone with no devices, whether
    `ramses_cc` detected it or you added it (`zones/rename`). A blank name
    removes the `_name`, so the zone goes back to the name read from the
    controller, as for a device.
  - **Gateway actions**: **Discover known devices**, **Force update** and
    **Sync topology** on the Gateways card run the `ramses_cc` actions of the
    same name, which Home Assistant has as buttons on each gateway. They act
    on the whole system, so they are shown once.
  - **Name a device**: a controller (**Rename**), a gateway (✎) or any
    other device (its zone's **Edit device**, or **Add to zone** for one in
    no zone, then the Name box in the dialog and **Save name**) gets
    its name as `_name` on its entry in the schema, which `ramses_cc` uses
    as the device's name (`devices/name`). The panel then shows it instead of
    the Home Assistant name. It is better to rename the entity in Home
    Assistant than to set the name here; a blank name removes it. The name
    box starts from the schema name (the Home Assistant name is shown greyed),
    and a note under it says that saving overwrites the entity name (rename it in
    Home Assistant and regenerate the entity ids instead). Zones work the same
    way. **Save name** saves only the name and leaves the dialog open, so the
    zone or type can be changed next with **Save**.
  - **Delete a zone**: the **Delete** button on a zone (next to **Rename**),
    after a confirmation.
    Its devices are not lost: they go to `orphans_heat`, as when taken out
    of a zone, and can be put in another zone again. The zone's own device
    stays in Home Assistant until you delete it there.
  - **Faked sensors**: **Add faked sensor** on a controller adds a virtual
    room sensor (as a `THM`, `DTS`, `DT2` or `RND` thermostat: you pick
    which) or hot water sensor (`DHW`) that takes its temperature from a
    Home Assistant sensor, which you search by its name or entity id.
    **Bind** binds it to the
    controller that is waiting for a sensor, and puts it in the zone that
    controller answered for. Its temperature is sent when it changes and at least every 15
    minutes, whatever features are on, and not while the Home Assistant
    sensor is unavailable. The
    device has a **faked** mark: blue while it sends, orange while it does
    not. Click it, in Heating or in Devices, to change or remove the sensor.
    After the system schema was cleared, **Restore faked** on the
    device puts the sensor back in its zone, with the Home Assistant sensor
    it had: no need to bind it again. It is there as soon as the controller
    reports the sensor. When its zone is back in the schema for 5 minutes
    without it, the zone gets a red edge and a heads-up on the controller,
    in Heating and in Devices, asks you to power cycle the
    controller. A red number on these two tabs and on the controller's
    button in Heating counts these sensors. The heads-up goes away when the
    sensor is detected, or with **I have power cycled my controller**, which
    is saved. One that is not reported for a month is **lost**: an alert
    says so, and **Forget** gets rid of it. The search finds it by the name it
    had. An alert says where to find what it asks for, unless you are already
    there. Binding, sending and removing are the `ramses_cc` actions
    `bind_device`, `put_room_temp`, `put_dhw_temp` and `remove_device`. The
    gateway must be an evofw3 type: a Honeywell HGI80 cannot do this.
    Faking works only for RF2 zones, not in a zone with an RF3 device.
    Removing a faked sensor does not unbind it on the controller.
  - **M mark**: a device changed by hand in the panel (put in a zone,
    moved, taken out, orphaned by a deleted zone, or its owner edited)
    shows an orange **M**. Hover over it to see what was changed: the
    zone, type, name or owner, before → now. Devices that only follow a
    gateway's new owner are not marked.
    A zone has no M: a zone name set with `_name` is marked by the tag icon
    after the name, as for a controller, gateway or device, unless Home
    Assistant has the same name. The marks are kept by Ramses Extras, not in the
    schema: ramses_cc's `_skipped` trait would put the device on its block
    list.
    A mark goes away by itself when it no longer says anything: a device
    in the zone auto-detect inferred (a device moved by hand keeps its
    mark until it is put back in that zone), and a device in no zone that
    was never taken out of one (only its owner was set).
  - **Schema only**: these edits change the `ramses_cc` system schema,
    like ⚙ _→ System schema_. Nothing is sent to the controller or
    the devices, so a zone added here does not exist on the controller,
    and a moved or removed device keeps its physical binding. `ramses_cc`
    may later place a device again from what it learns from the traffic.
  - **Show learned**: only the schema is shown. The **Show learned (not in
    schema)** switch also shows the zones and devices `ramses_rf` knows at
    runtime but the schema lacks, with a dashed **learned** badge. A zone you
    deleted from the schema comes back there, because the controller still
    has it: a sign that the schema and the system differ. They cannot be
    edited, only shown. The choice is kept in the browser.
  - **Order the devices of a zone**: the ⇅ on the line between two devices of
    the same type, such as two valves, swaps them. The zone's sensor always
    comes first. Only the display order changes, for every browser and the
    dashboard card, not the schema, so `ramses_cc` does not reload.
  - **Main controller**: with several controllers, the one marked **main**
    is the one `ramses_cc` puts the devices it accepts under. **Make main
    controller** (edit mode) sets it as `main_tcs` in the schema, after a
    confirmation.
  - **Arrange zones**: order the zones of a controller by dragging them or
    with ◀ ▶. Only the display order changes, for every browser and the
    dashboard card, not the zone numbers or the schema.

- **Ventilation**, when there is a fan: its speed, air and areas, and its fan
  card when the HVAC Fan Card feature is on.
- **Gateways**: the gateways (HGI) with their name, connection (USB, MQTT, ...),
  the active one, whether they are connected, and their status, which beats like a
  heart when a gateway receives a packet. On a big screen they are in a bar above
  the tabs, on every page and always in view, also when you scroll. On a phone or a
  tablet they have their own box and page. All that is done with a gateway is done
  there: **Accept** or **Discard** a new one, ✎ to name it, and under **Actions** its
  owner, **Disable** and **Remove**, and the gateway actions (Discover known devices,
  Force update, Sync topology). A health problem, such as a weak signal, is under the
  line of the gateway.
- **Debugger**: the three cards of the Ramses Debugger: log, traffic and packet log.
  Errors and warnings are those of RAMSES RF and Ramses Extras in the log of Home
  Assistant.
- **Devices**: the devices of all components, found by the `ramses_cc` passive device
  scan, with their Home Assistant names, status, RSSI and last seen; accept,
  discard, enable, disable and remove them (through the `ramses_cc` services).
  **Accept** and **Discard** of a new device are next to its status. **Not mine**
  on a new controller, a neighbour's, discards it together with the new devices
  heard with it, after showing which. When more of them are heard later, a note
  offers to discard those too. The button is off until all of them are done.
  A discarded device can still be accepted, with **Accept** under the
  **Discarded** filter. One that never sent anything, such as what is left of a
  faked sensor, has no **Accept** until it does: it would be added as a real one.
  The row says how to take it off the list instead. A heating device can only be accepted when the controller
  it was heard with is in the schema; `ramses_cc` would put it under the main
  controller otherwise. After a restart, one of another controller than the main
  one also waits until it is heard with that controller again. A device of the
  schema's own owner that `ramses_cc` has
  no record of shows as accepted; it has no **Disable**, as `ramses_cc` cannot
  disable it.
  A blue bell on the tab gives the number of new devices to accept. The gateways
  are not in this list. The accept order is the gateway first, then a controller,
  then its devices.
  The filter **Problems** has the devices with a health problem. A weak-signal warning
  can be **suppressed** (no future warnings) or **dismissed** (warn again if the
  signal degrades again), as in `ramses_cc` _Review device health_. A device that is
  silent (**lost** or **orphaned**) has its **Last seen** in orange, and can be
  **kept**: it stays in the schema, and is reported again only when it is still
  silent after 7 more days. This needs a `ramses_cc` that can keep a silent device;
  without it there is no **Keep** button.
  The zone ids `ramses_cc` keeps review notes under (`<controller>_<zone>`)
  are not devices and are not listed. A zone whose schema `_name` differs from
  the controller's name shows that in its box in Heating; in edit mode a **Use
  controller name** button puts the controller's name in the schema.
  New devices come first in the table; all are in order of type and name.
  **Bound to** shows the controller and zone the radio scan saw for a new device,
  and those of the schema once it is accepted (in grey, after "seen:", what the
  scan saw when the schema has none). A controller has no parent, so its own is
  always –. A faked sensor shows the zone it was **last seen in**, until the
  controller says where it is. The **RSSI** is green, orange (weak) or red (very weak).
  Accepting goes in order: a controller can only be accepted once a gateway
  (HGI) is, and heating devices (TRV, thermostats, relays) once a controller
  is; until then their Accept button is off and says what to accept first.
  Accepting a controller keeps the other new devices in the list. Accepting a
  gateway, or a device of another owner, reloads `ramses_cc`: the list is then
  empty until the devices are heard again.
  The **Owner** column shows the `_owner` of a device in the schema. Only a
  gateway (HGI) can be given any owner name: a field when it is accepted, a ✎
  button afterwards. Giving a gateway an owner also sets the schema's own owner
  when it has none, as `ramses_cc` does when it adopts a gateway; it counted as
  `me` until then, so the devices of `me` get the new name too. Changing the
  owner of a gateway that had one changes only that gateway, unless you also
  make it the schema's own owner (see below). Any other
  device takes the owner of an accepted gateway, by default the first one's;
  with gateways of different owners there is a dropdown to choose from. The
  dropdown also shows for a device in the schema, a controller too, whose owner is
  missing or is not one of these; the owner it has stays in the list. After
  that a note says that `ramses_cc` updates the status later: press **Sync
  topology** on the gateway twice, or wait, and do not press Accept. **Dismiss**
  hides the note, which is needed when `ramses_cc` never corrects the status; it
  shows again when another device needs it. An
  owner that is not the schema's own marks the device as another owner's, and
  `ramses_cc` then blocks it.
  The panel asks first when a gateway would get an owner other than the
  schema's own: `ramses_cc` then leaves that gateway out of its pool, and if it
  is the only one there is no radio and the scan sees no devices. It offers to
  set the schema's own owner to the same name (the devices with the old own
  owner follow), or to keep it and go on anyway.
  If a gateway already has another owner than the schema's own, a note at the
  top of Heating and of this tab says that `ramses_cc` does not use it. **Use this
  gateway as mine** gives only that gateway the schema's own owner. When it is a
  neighbour's, **Dismiss** hides the note in this browser, until the gateway gets
  another owner. The note is red, and cannot be dismissed, only when there is no
  other gateway, because no device is detected then. **Use "…" for the whole
  schema** makes the gateway's owner the schema's own; it is only offered when
  no device has the schema's own owner and other devices have the gateway's.
  There is no note for a gateway you took out of the pool yourself.
  While there are new devices to accept, a note at the top of the tab reminds
  you to check that a device is detected as bound to the right controller;
  otherwise you change it by hand in the settings, under System schema. Better to
  wait until the schema is detected automatically.
- **Settings** (the gear at the top right; press it again to close them and return
  to the tab before): the options of **Ramses Extras** (features on and off, the
  advanced settings, and those of each feature) and of `ramses_cc`, as a list of
  sections in groups, with the open one next to it: _Extras Configuration_, and one
  for each component that has settings. In the debugger the gear opens only the
  settings of the debugger. The list says how each
  stands: how the gateway is connected, whether the device scan and the packet log
  are on, how many devices are new or have a problem. Leaving a section with
  changes that are not saved asks first: save, discard or keep editing. On a phone
  the list comes first; ← or the browser's Back button returns to it.
  - Every setting is a row: its name and help, and the field next to it. On a phone the
    help is behind an ⓘ.
  - For the features, the advanced settings, Heating Configuration and the Ramses Debugger a
    bar lists what is changed in all of them, by section, from what to what, and saves
    it in one go. × leaves one change, or a whole section, as it was. A value that
    cannot be is red at once. **Undo** after saving puts back what it was. When a feature
    is turned off, the bar says which of its changes are not saved.
  - Settings that are used less are in groups that open in place.
  - The other sections have their own **Save**, grey until something is changed.
- **Open on**, in the settings, is what you see first: the overview, one of the
  components you have, or the page you used last. It is the overview until you pick
  something else, and when that component is no longer there. It is kept in the
  browser, so each phone or computer has its own.

Each tab has its own browser history entry (`#overview`, `#home` for the heating,
`#ventilation`, `#devices`, `#settings`, ...), so the browser Back button returns to
the tab before instead of leaving the panel.

**Dashboard**: the view of the heating is also a card, `custom:ramses-rf-ui-home-card`
(options `controller`, `show_other_devices`, `title`, `phone_columns`,
`show_schedules`), and
a dashboard,
_Settings → Dashboards → Add dashboard → RAMSES RF_ (strategy
`custom:ramses-rf-ui`), with a view per controller when there are several.

**Schedules and setpoints**, on the card and the dashboard:

- **Schedules**: the schedules of all zones and the hot water under each other,
  coloured by temperature. Pick a day, or drag the line to see another time. A press on
  the title folds them, in this browser. Each controller
  has its own line and day.
- Each zone shows its own day and what comes next, under its name. A tap on it opens its 7 days: drag a part
  up or down for the temperature, a line sideways for the time, or say it in words
  ("weekdays 21 from 6:30 to 8, else 17", or "20 all day"; the **?** has examples). Copy a day to other days of the room, or the
  week to other rooms; press a ticked one again to take the copy back.
- Nothing changes until **Send to controller**. The controller keeps the schedules; if
  somebody else changed one there, you see that when you open it, and are asked which one to
  keep before anything is sent.
- A tap on the setpoint of a zone changes it until the next change, for 1 or 3 hours, or for
  good, or goes back to the schedule. For the hot water it turns it on or off that way.
- The schedules are read when the card or dashboard is opened, again every hour while it is
  shown, and after a change is sent. That goes over the radio: the first time takes a while,
  after that only what was changed is read. **Read again** does it at once. A zone without a
  radiator valve (`04:`) is not read.
- After 30 failed reads in a row the card says so, once for each controller, until you
  dismiss it.
- It works with the current `ramses_cc`. Controllers that do not answer the gateway about
  schedules need a `ramses_cc` release after 0.62.0, with the `ramses_rf` fix for that.

All of this is a tick of **Heating Configuration** in the settings: _Schedules and setpoints
on the card and dashboard_. `show_schedules: false` leaves it out of one card.

In the code, the card is in `features/heating_card` and the dashboard in
`features/heating_dashboard`; the schedules, and what the overview says about the heating,
are in `features/heating_control`. The RF UI draws with shared code and serves the files.

The layout adapts to phones (portrait and landscape), tablets and large
monitors, and follows the Home Assistant theme (light, dark). On a phone in
portrait the zones are shown two per row; **Zones per row** at the top of
Heating (shown only at phone width, kept per browser) switches to one
per row, as does `phone_columns: 1` on the card. The overview has **Cards per
row** on every screen: 1, 2 or 3, or as many as fit (Auto).

The panel refreshes by itself every 30 seconds, and at once with a click on ⟳,
which turns at each refresh. The list next to it changes how often, from 5
seconds to 10 minutes (kept per browser). A refresh leaves the tabs and the
device list where they are scrolled to. Nothing refreshes where it is not seen,
in a hidden browser tab (the dashboard card neither) or, on a phone or a tablet,
while the settings are open, apart from the minute after a save; it does at once
when you are back. On a big screen it goes on in the settings, because the gateways
are in view there.

**Enabling**: nothing to do. The panel is part of Ramses Extras: it is in the sidebar
once `ramses_cc` is set up, and has no switch. What is in it are features, all off at
first: turn on what you have, on the overview, with _Enable/Disable Features_ in the
settings of the panel, or in _Ramses Extras → Configure_. The heating is the feature
**Heating Configuration**. While it is off:

- the Heating tab, the dashboard card and the dashboard are not there;
- everything else is, and faked sensors go on sending their temperature.

The overview has a faint example of each feature that is off: what it looks like, with
made-up values, and a button to turn it on. Heating Configuration then asks what
you want to see of it. The Device Simulator opens the settings instead, as it asks for a confirmation.
Once a feature is on or there is a fan, **Show examples** hides them all when unticked,
and the tick stays on the overview to have them back. The settings have the same tick, and
it is kept in the browser. The boxes of what is on have the same kind of picture faint
behind them: only to look at, also with made-up values. The Ramses Device Status Card is
only a card for dashboards: its box says so, and has nothing to open or to set.

The Heating page is for setting up the heating: zones, their devices, names, order and
faked sensors. The mode and the preset of a controller are only shown there. They are
changed on the dashboard card or the dashboard, as are the setpoints and the schedules.

Heating Configuration has three switches of its own: the Heating page of the panel, the card
for Home Assistant dashboards, and the Home Assistant dashboard. All three are on as long
as you do not change them. In the settings of the panel they are right below **Heating
Configuration** while it is ticked, and **Turn on** on the overview asks for them. Changes apply
without a restart; load a page that is open in the browser again after one.

In older versions the RAMSES RF UI was a feature that could be off: who had it on has
Heating Configuration on after the update, for the others it is off. The card and the dashboard
had one switch together then: if it was off, both are off after the update.

The panel is only for Home Assistant administrators. Anyone can see the card and the
dashboard, but the gateways on them are only there for administrators. Other users do not
get them from Home Assistant either, nor what only the panel uses, such as the list of
features.

A standard `ramses_cc` is all it needs; Devices uses its passive device scan
(`ramses_cc` _Advanced features_).

### **🏛️ Framework Foundation**

**Reusable architecture for easy feature development:**

- **Feature-Centric Architecture**: Each feature is self-contained and modular
- **Base Classes**: Common functionality for entities, automation, and services
- **Template Systems**: Multiple template approaches (JavaScript, Python, Entity, Translation)
- **Validation Framework**: Type safety and consistency checking
- **Entity Registry**: Centralized entity management and naming

## 📋 **Quick Start**

### **Installation**

#### **HACS (Recommended)**

1. Add this repository to HACS as a custom repository
2. Search for "Ramses Extras" and install
3. Restart Home Assistant
4. Configure through **Settings → Devices & Services → Ramses Extras**

#### **Manual Installation**

1. Copy the `custom_components/ramses_extras` directory to your Home Assistant `config/custom_components` directory
2. Restart Home Assistant
3. Configure through **Settings → Devices & Services**

### **Configuration**

#### **⚠️ IMPORTANT: Ramses CC Configuration Required**

For full functionality of Ramses Extras features (especially the HVAC Fan Card), you must configure these settings in **ramses_cc**:

1. **Enable Message Events** (required for real-time updates):
   - Go to **Settings → Devices & Services → Ramses CC**
   - Click **Configure** → **Advanced Features**
   - Enable **Message Events**
   - Set **Message Events Regex** to: `31DA|10D0`
   - This enables real-time 31DA (HVAC data) and 10D0 (filter info) messages

2. **Enable Send Packet Service** (required for fan control commands):
   - In the same **Advanced Features** section
   - Enable **Send Packet Service**

> **Why this matters**: Without these settings, the HVAC Fan Card will only show static entity states and won't receive real-time updates or allow control commands.

#### **Ramses RF - bound REM**

When using FAN related features, make sure Ramses RF has the 'bound' trait defined for your FAN.
example:

```
"37:168270":
  class: REM
"32:153289":
  bound: "37:168270"
  class: FAN
```

#### **Ramses Extras**

1. Go to **Settings → Devices & Services**
2. Click **"Add Integration"**
3. Search for **"Ramses Extras"**
4. Select which features to enable:
   - ✅ **Humidity Control** (works together with the hvac Fan Card)
   - ✅ **CO2 Control** (high priority air quality control)
   - ✅ **Temp Control** (temperature-based bypass management)
   - ✅ **FAN Configuration (Sensor Control)** (shared sensor mapping for Humidity Control + CO2 Control + Temp Control + HVAC Fan Card)
   - ✅ **Ramses Debugger** (advanced debugging tools for protocol analysis)
   - 🟡 **HVAC Fan Card**

   The RAMSES RF UI in the sidebar is always there and has no switch. Features can also be
   turned on or off there later.

### **Basic Usage**

After enabling a feature Ramses Extras will automatically create the associated tools, depending on the device type.

- **New Entities**: Sensors, switches, numbers, input boolean, ... eg: `sensor.indoor_absolute_humidity_{device_id}`
- **New Automations**: For now, only hardcoded python scripts are supported. (more control than the yaml automations)
- **New Cards**: javascript cards, available as a card type when edititing a dashboard
- **New Services**: extra service calls, to send commands
- **New Panel**: RAMSES RF UI in the sidebar, with the features that are on, their settings, the devices and the gateways. See the RAMSES RF UI section above.
- **New Websocket**: For use by javascript to get info from Ramses Extras (or Ramses RF) like `get_bound_rem`

## 🏗️ **Architecture**

Ramses Extras uses a **feature-centric architecture** built on a **framework foundation**. For detailed architecture information, see the [Wiki](https://github.com/wimpie70/ramses_extras/wiki).

## 🔧 **Requirements**

- **Home Assistant**: >=2026.12.2 or later (the floor of `ramses_cc` itself, a hard dependency)
- **Ramses RF** (ramses_cc): v0.61.7 or later (currently a pre-release): https://github.com/ramses-rf/ramses_cc. The RAMSES RF UI panel relies on the owner model, scan evidence and accept-flow fixes that v0.61.7 brings (upstream PRs [1483](https://github.com/ramses-rf/ramses_cc/pull/1483), [1495](https://github.com/ramses-rf/ramses_cc/pull/1495), [1497](https://github.com/ramses-rf/ramses_cc/pull/1497) and [1498](https://github.com/ramses-rf/ramses_cc/pull/1498))
- **Python**: 3.14

## 🤝 **Contributing**

We welcome contributions! Please see [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines and the [Wiki](https://github.com/wimpie70/ramses_extras/wiki) for detailed development patterns.

### **Quick Start**

- 📖 Read the [Wiki Architecture Guide](https://github.com/wimpie70/ramses_extras/wiki)
- 🛠️ Write your code
- 🧪 Write tests for new features
- 🧪 For ha-sim end-to-end testing, see [docs/HA_SIM_TEST_TOOL.md](docs/HA_SIM_TEST_TOOL.md)

## 📜 **License**

This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for details.

## 🙏 **Acknowledgments**

- **Ramses RF Community**: For the RF library
- **Home Assistant**: For the fantastic automation platform
- **Contributors**: Everyone who has contributed to this project

## 🆘 **Support & Issues**

- 🐛 **Bug Reports**: [GitHub Issues](https://github.com/wimpie70/ramses_extras/issues)
- 💬 **Feature Requests**: [GitHub Discussions](https://github.com/wimpie70/ramses_extras/discussions)
- 📚 **Troubleshooting**: See [Wiki Troubleshooting Guide](https://github.com/wimpie70/ramses_extras/wiki)

---
