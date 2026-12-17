# Humidity Control Spike + Zone Flow Diagram

## Intent

Extend humidity control beyond whole-house balancing so that additional configured
`area_sensors` can trigger temporary high ventilation on sudden local moisture
spikes such as showers.

This design keeps the existing feature boundaries:

- **`sensor_control`** keeps the existing primary indoor/outdoor mappings and
  adds additional `area_sensors` for local spike detection
- **default feature** creates and exposes derived absolute humidity sensors
- **`humidity_control`** makes automation decisions and sends fan commands
- **HVAC fan card** displays the effective sources and active trigger reason

## Key decisions

- spike triggering uses **absolute humidity only**
- an `area_sensor` must provide either:
  - temperature + relative humidity for derivation
  - or a direct absolute humidity entity
- no RH-only fallback path
- matching state changes remain the **primary** way spike control is re-evaluated
- the interval timer acts only as a fallback safety recheck
- when the fallback recheck fires, the automation **recalculates current conditions**
  instead of restoring a cached previous fan state
- when **Balance** is enabled, additional configured `area_sensors` may trigger `fan_high`
- manual-mode overrule logic is deferred for future work
- visibility is included from the start: active area sensor and values should be visible
- future real ventilation zones must remain possible without reworking the model

## High-level data flow

```mermaid
flowchart LR
    A[Internal + external HA sensors] --> B[Sensor Control config + resolver]
    B --> C[Default feature absolute humidity entities]
    B --> D[HVAC Fan Card source metadata]
    C --> E[Humidity Control automation]
    B --> E
    E --> F[Fan commands]
    E --> G[Diagnostic/status entities]
    G --> D
```

## Source model

Each FAN may have:

- **primary balance inputs**
  - indoor absolute humidity
  - outdoor absolute humidity
  - indoor RH

- **additional `area_sensors`**
  - bathroom
  - shower room
  - utility room
  - future true ventilation zone

Each `area_sensor` must be able to expose an **absolute humidity** value.

The primary indoor/outdoor absolute humidity replacement remains separate and
continues to use the existing `abs_humidity_inputs` config model.

## Runtime decision overview

```mermaid
flowchart TD
    START[Humidity-related state change or fallback timer recheck] --> SWITCH{Balance switch ON?}

    SWITCH -->|NO| OFFPATH[Do not run balance/spike override logic<br/>Leave current conservative/manual path unchanged]

    SWITCH -->|YES| LOAD[Load effective primary metrics<br/>Load all configured area_sensors]
    LOAD --> VALID{Any valid area_sensor spikes?}

    VALID -->|YES| SPIKECMP{One or more area sensors still above recovery target and outdoor air still helps?}
    VALID -->|NO| BALANCE[Run normal balance logic]

    SPIKECMP -->|YES| HIGH[Set fan HIGH<br/>Mark active mode = spike_boost<br/>Store active trigger list + values<br/>Start/extend fallback timer]
    SPIKECMP -->|NO| BALANCE

    HIGH --> TIMER[Fallback timer recheck]
    TIMER --> RECALC[Recalculate current situation]
    RECALC --> LOAD

    BALANCE --> RHMAX{Indoor RH > Max?}
    RHMAX -->|YES| DRYER{Indoor abs > Outdoor abs + Offset?}
    RHMAX -->|NO| RHMIN{Indoor RH < Min?}

    DRYER -->|YES| BALHIGH[Set fan HIGH<br/>Mode = balance]
    DRYER -->|NO| BALLOW1[Set fan LOW<br/>Mode = idle]

    RHMIN -->|YES| WETTER{Indoor abs < Outdoor abs - Offset?}
    RHMIN -->|NO| BALLOW2[Set fan LOW<br/>Mode = idle]

    WETTER -->|YES| BALHIGH2[Set fan HIGH<br/>Mode = balance]
    WETTER -->|NO| BALLOW3[Set fan LOW<br/>Mode = idle]
```

## Post-boost overrun

When a boost (spike or balance) ends because humidity is back in range, the fan
can keep running at a reduced, configurable speed for a configurable time
instead of stepping aside immediately — similar to the built-in overrun of
e.g. Orcon humidity control.

- configured **per area** in the sensor_control area editor
  (`overrun_minutes`: -1 = inherit, 0 = no overrun, 1-120; `overrun_speed`:
  inherit/low/medium), falling back to the device-level entities
  `number.overrun_minutes_{device_id}` (0 = disabled, default) and
  `select.overrun_speed_{device_id}` (`low`/`medium`, default `medium`) when
  the area has no override or the trigger has no real area
- each boost trigger gets its own overrun: a separate arbiter demand slot
  (`source_id = humidity_overrun:<area_id>`) with its own expiry timer, so
  multiple areas overrun independently and the arbiter resolves them by its
  normal highest-speed-wins rule — no arbiter changes needed
- demands have no TTL in the arbiter: the feature owns lifetimes and clears
  each demand when its timer expires; when the final overrun ends, conditions
  are re-evaluated immediately (a still-humid room re-boosts)
- a veto always wins: no overrun starts and all running overruns are cancelled
  when ventilating would make humidity worse
- the triggering zone demands stay registered for the duration of the overrun,
  so future zone valves would remain open for the triggering room; as each
  area overrun expires its zone demand is dropped
- `binary_sensor.dehumidifying_active` stays on with `control_mode = overrun`
  and `overrun_speed` (highest active speed) while any overrun runs
- switching Balance off cancels all overruns; setting the device-level minutes
  to 0 mid-overrun ends the fallback overruns (area overrides are unaffected)

## Responsibilities by feature

### `sensor_control`

- keeps the existing primary indoor/outdoor effective humidity mappings
- defines additional `area_sensors` for a FAN device
- stores area-sensor metadata such as label/type
- may optionally store a future real `zone_id` link
- stores which entities supply:
  - temperature
  - humidity
  - or direct absolute humidity
- exposes these through resolver/websocket output
- does **not** run timing or automation

### default feature

- creates visible absolute humidity entities for configured `area_sensors` when
  temp+RH inputs are used
- uses a direct abs entity as-is when an `area_sensor` already provides one
- derives abs humidity from temp + RH where needed
- acts as the entity-level source of truth for those values

### `humidity_control`

- evaluates normal balance conditions
- evaluates `area_sensor` moisture spikes
- decides when `fan_high` is required
- maintains fallback timer/recheck state
- recalculates at fallback timeout instead of restoring previous state
- exposes active trigger list, mode, and values for diagnostics/UI

### HVAC fan card

- does not list every area sensor on the main card by default
- shows active trigger area sensor list + relevant values when spike control is active
- in settings / Sensor Sources panel, lists all configured sensor-control
  `area_sensors`
- shows whether each area sensor is direct-abs or derived

## Proposed observable outputs

When spike control is active, the backend/UI should make it obvious why.

Suggested observable state:

- active control mode:
  - `idle`
  - `balance`
  - `spike_boost`
- active area-sensor label / id list
- active area-sensor absolute humidity
- area-sensor delta / rise summary
- outdoor absolute humidity used in comparison
- timer/cooldown remaining

## Future zone support

The current `area_sensors` model should be treated as compatible with future
real zone support.

That means:

- an `area_sensor` may later map to a real ventilation zone
- area-sensor metadata should allow future `zone_id`
- automation should already think in terms of "area sensor requiring action"
  rather than hardcoding only indoor/outdoor logic

## Suggested implementation sequence

```mermaid
flowchart TD
    P1[Define area_sensors config model in sensor_control] --> P2[Expose area-sensor metadata via resolver/websocket]
    P2 --> P3[Create visible per-area-sensor abs humidity entities in default feature]
    P3 --> P4[Add spike detection + timer/cooldown logic in humidity_control]
    P4 --> P5[Expose active area-sensor diagnostics]
    P5 --> P6[Update HVAC fan card settings/source panel + active trigger display]
    P6 --> P7[Add tests + run local CI]
```

## Notes

- The current `switch.dehumidify_{device}` entity should continue to be treated as **Balance**.
- The first implementation should stay conservative about manual fan overrides when Balance is off.
- Recalculation on timeout is preferred over state restore because the environment may have changed during the boost window.
