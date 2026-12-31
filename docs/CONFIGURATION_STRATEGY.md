# Ramses Extras Configuration Strategy

## Purpose

This document defines the intended long-term configuration strategy for `ramses_extras`.

It is meant to keep the growing feature set maintainable while still being:

- usable for normal Home Assistant users
- debuggable for advanced users and maintainers
- consistent with the feature-centric architecture
- suitable for future features such as remote binding and zones

This document also records the concrete framework and feature work that is needed so the idea does not get lost while implementation happens in slices.

## Why this is needed

`ramses_extras` is growing from simple feature toggles toward a richer model with:

- feature/device enablement
- per-device feature settings
- future REM -> FAN bindings
- future FAN zone definitions
- future custom hardware mappings
- future richer debugging and support needs

The current config model works for basic feature selection, but it will become hard to maintain if every new feature grows its own ad hoc options flow structure.

## Core decision

The target direction is a hybrid model:

- the unified panel is the primary way users edit rich configuration
- the Home Assistant config flow remains the initial setup and fallback surface
- the backend keeps one structured internal config model
- config should be exportable as strict YAML generated from the structured model
- import should use the same validated/versioned pipeline and never bypass structured validation
- each feature owns its own config section within the shared model

This means YAML should not be the only primary configuration path, but it should become a first-class debugging and sharing format.

## Design goals

- Keep Home Assistant UX approachable.
- Keep feature boundaries clear.
- Allow one installation to describe its full setup in one structured snapshot.
- Make user feedback easier by allowing a complete setup to be shared.
- Support discovery-based prefilling from `ramses_cc` without silently treating discovery as policy.
- Reuse one validation/migration pipeline regardless of whether config came from UI or import.

## Non-goals for the first implementation

- Replacing Home Assistant config flows with raw YAML files.
- Allowing arbitrary manual file edits to become the only supported path.
- Building a full visual config editor for every feature before the shared model exists.
- Solving all migrations before the first typed model exists.

## Recommended model

## 1. One internal shared config model

The backend should hold a single structured integration config model.

That model should contain:

- integration-wide metadata
- discovered device references
- feature/device enablement
- per-feature config sections
- future export/import metadata such as schema version

Suggested high-level shape:

```yaml
ramses_extras:
  schema_version: 1
  devices:
    fans:
      - device_id: 32:153289
        label: Main Ventilation
    remotes:
      - device_id: 37:169161
        label: Kitchen Remote
  features:
    default:
      enabled_devices:
        - 32:153289
    humidity_control:
      devices:
        32:153289:
          enabled: true
    remote_binding:
      FANs:
        32:153289:
          REMs:
            - rem_id: 37:169161
              role: primary
    zones:
      FANs:
        32:153289:
          - zone_id: bathroom
            source_type: orcon_native
```

This is a conceptual shape, not yet the final schema.

## 2. Feature-owned sections

Each feature should own its own section under the shared config model.

This keeps feature separation intact:

- the framework owns structure and persistence
- each feature owns validation and semantics for its section
- features can reference shared device identities without duplicating all device metadata

This should avoid a giant flat dictionary of unrelated keys.

## 3. Multiple editors for the same model

There should be one canonical model but multiple ways to interact with it:

- config flow / options flow
- future frontend config screens
- strict YAML export generated from the canonical model
- later validated YAML import
- future debugger/config inspection tools

The editor should not define the model. The model should define the editor behavior.

## FAN-oriented configuration grouping

Remote binding and zones should not become isolated top-level user concepts disconnected from existing FAN-related configuration.

The preferred direction is:

- keep feature-owned config sections in the shared model
- group FAN-related editing under a FAN-oriented configuration area in the UI
- evolve the current `sensor_control` UX toward a broader FAN-configuration concept if that gives a clearer user experience

That means there are two separate concerns:

- storage ownership, which stays feature-specific
- editor grouping, which can be FAN-oriented

Near-term guidance:

- keep `sensor_control` as the existing anchor in the codebase for FAN-related configuration flows
- the UI/documentation name has been updated to `FAN Configuration` (completed March 2026)
- avoid forcing remote binding and zones to become independent `AVAILABLE_FEATURES` entries unless the runtime architecture truly requires that later
- prefer FAN/REM-aware naming in the model where it improves clarity, such as `rem_id` instead of a more generic `remote_id`

## Why not YAML-only

YAML-only has real benefits:

- easy to share
- easy to inspect
- good for debugging
- good for reproducing setups

But it also has important costs:

- custom parsing and migration burden
- more fragile user input
- poorer UX for most Home Assistant users
- more risk of partial invalid state after edits
- more support burden for hand-edited mistakes

Because of that, YAML should be a support/debug format first, not the initial primary authoring path.

## Why not config-flow-only

Config-flow-only also has limits once configuration becomes richer:

- hard to inspect the full setup at once
- hard to share complete config in bug reports
- hard to bulk-edit repeated structures like zones
- hard to compare one setup with another

That is why the hybrid model is preferred.

## Discovery and prefilling

Discovery from `ramses_cc` should be used as input for config creation, not as silent persisted policy.

Discovery can help with:

- known FAN devices
- known REM-capable devices
- known sensors/entities
- labels and friendly defaults
- suggested bindings and candidate zone devices

But explicit Extras configuration should remain the source of policy for:

- which REM belongs to which FAN
- which zones exist in Extras
- which actuator mapping is used
- which optional features are enabled

Discovery guidance:

- discovered devices/entities should normally be recomputed from `ramses_cc` and Home Assistant at runtime
- discovery results should be treated as hints until the user explicitly accepts them into config
- discovered candidates are not the only valid option, because users may intentionally configure external/manual devices or entities that are not discovered automatically
- once the user accepts a mapping or creates feature config based on a discovered item, that explicit config should be persisted

## Current framework state

## What already exists

The current framework already provides useful pieces:

- `AVAILABLE_FEATURES` registry in `custom_components/ramses_extras/const.py`
- feature/device enablement matrix support in config flow helpers
- basic per-feature config helper patterns in `framework/helpers/config/core.py`
- validation utilities in `framework/helpers/config/validation.py`
- **feature-level import validation registry in `framework/helpers/config/import_validation.py`**
- dynamic discovery of feature-specific config flow implementations in `framework/helpers/config_flow.py`
- central options flow structure in `custom_components/ramses_extras/config_flow.py`

These give a solid starting point.

## What is missing

The current framework still lacks the main pieces needed for the hybrid model:

- a typed shared config model
- a stable storage layout for feature-owned structured sections
- config schema versioning and migrations for structured feature sections
- a unified import/export layer (validation framework exists, needs integration)
- shared device-reference helpers for feature config sections
- debugger/config inspection support for the full structured config

## Framework work needed

## 1. Define a canonical config data model

Needed work:

- define integration-level config objects
- define shared device reference objects
- define feature section container rules
- add `schema_version`
- define how config entry data/options map into this model

This should become the backbone for all future config work.

## 2. Add structured persistence helpers

The current config helpers mainly work like generic key/value dictionaries.

Needed work:

- shared structured config storage for feature-owned sections
- section-level merge/update helpers
- immutable or copy-safe update patterns
- clear distinction between persisted config and runtime cached state
- helper lookups for relationships such as `find_areas_for_zone()` and `find_entities_for_zone()`

## 3. Section-aware validation

The framework now provides a **feature-level validation registry** where each feature can register its own config validator. This keeps validation logic co-located with the feature that owns the config section.

Implemented:
- `register_config_validator(feature_id, validator)` in `framework/helpers/config/import_validation.py`
- Per-feature validators for `zones`, `remote_binding`, `sensor_control`
- Detailed validation results: `{"valid": bool, "framework_errors": [], "feature_errors": {}}`
- Pre-save validation in config flow with per-feature error reporting

Validation rules enforced:
- Nested object validation for feature sections
- Cross-reference validation (e.g., entity IDs exist in Home Assistant)
- Uniqueness constraints (e.g., REM IDs not assigned to multiple FANs)
- Per-FAN zone uniqueness rules
- Zone actuator safety validation (`min_position`, `max_position`)
- Type validation for zone types, REM roles, etc.

## 4. Add schema migration support

Needed work:

- config schema version storage
- migration functions for structured sections
- one centralized migration helper module/file for legacy normalization and section reshaping
- feature-owned migration hooks when a section evolves

This matters early so the model can grow safely.

## 5. Add import/export services or WebSocket support

Needed work:

- export current structured config as strict YAML generated from the canonical model
- redact security-sensitive and runtime-only fields from export
- later allow validated import of YAML payloads after migrations are proven
- expose these through debugger or WebSocket tooling

This is one of the main benefits of the hybrid strategy.

## 6. Add config inspection/debugger support

Needed work:

- expose effective structured config in diagnostics/debugger
- optionally show discovered-vs-explicit data
- show validation or migration warnings

This will make support much easier.

## Feature work needed

## Remote binding feature

Needed work:

- define the `remote_binding` config section schema
- store FAN -> REM bindings in structured feature config, not ad hoc keys
- use shared discovered device references for candidate selection
- support future YAML export/import for bindings
- surface unmatched observed REM traffic and binding health in diagnostics

## Zones feature

Needed work:

- define the `zones` config section schema
- support multiple zone entries per FAN
- support source-specific nested structures for ORCON and custom actuators
- make `zone_id` the shared source-of-truth link between zones and area-like sensor config
- use shared device/entity references instead of free-form duplication where possible
- support actuator safety limits such as `min_position` and `max_position`
- support frontend editing first, export later

## Sensor-oriented features

Needed work:

- align sensor selection features with the shared config model
- avoid every feature inventing its own device/entity storage conventions
- make zones reusable as structured sources for humidity/CO2 and future logic

## Debugger feature

Needed work:

- expose config export or config snapshot views
- expose structured config diagnostics separately from live runtime state
- optionally show discovery suggestions and unresolved mappings

## Card features (multiple cards per feature)

Some features may expose multiple frontend cards (e.g. debugger).

Recommended direction:

- support **multiple card configs per feature** (keyed by `card_id`)
- treat card configs as feature-owned definitions
- keep install/remove logic and registry storage compatible with more than one card

## Config flow and frontend direction

## Unified settings surface inventory

Inventory for https://github.com/wimpie70/ramses_extras/issues/453.
The classes below are deliberately separate: config-entry options are user
configuration, device/feature-matrix state is enablement, entity-backed
values are runtime-editable mirrors, runtime control state is transient, and
appliance parameters belong to the device integration unless a feature owns
an explicit mirror.

| Surface | Where the truth lives | Unified panel state | Next step |
| --- | --- | --- | --- |
| Integration advanced settings | Flat config-entry options | Exposed directly as rows | Keep as-is |
| RAMSES RF UI panel preferences | Browser `localStorage`; the section placement/icon are panel metadata of `ramses_rf_ui` | Exposed in the gear's User Interface section, outside the backend dirty/save model | Keep browser-local; do not turn them into config-entry options |
| Feature and Heating visibility switches | `enabled_features`, matrix-related feature state and flat config-entry options | Exposed directly as rows | Keep as-is |
| Humidity Control | Per-device config-entry options plus device/feature matrix; overrun also has number/select entity mirrors | Exposed per compatible fan; scalar saves reload the entry so mirrors and automations use the saved values | Longer term, make the entity mirror ownership explicit or remove duplication |
| Temperature Control | Per-device config-entry options plus device/feature matrix; desired speed also has a select entity mirror | Exposed per compatible fan; scalar saves reload the entry | Longer term, make the entity mirror ownership explicit or remove duplication |
| CO2 Control | Per-device config-entry options plus device/feature matrix; thresholds and hysteresis also have number entity mirrors | Exposed per compatible fan; scalar saves reload the entry | Longer term, make the entity mirror ownership explicit or remove duplication |
| FAN Configuration (`sensor_control`) | Nested canonical config-entry options for sources, derived-sensor inputs, area sensors, aggregation, zones and remote bindings | Exposed under the settings gear through its embedded fan-centric workspace; fan-scoped Temperature/Humidity/CO2 settings are absorbed into its Controls tab and 2411 device parameters are available as direct device writes | Do not flatten the structured collections into scalar rows. Keep backend schemas, validation and writes authoritative while the workspace evolves |
| HVAC Fan Card | No integration-level configuration; runtime/appliance controls are entities or RAMSES RF/device state | Informational options-flow surface remains | No migration needed |
| Ramses Debugger | Flat config-entry options | Exposed directly as rows | Keep as-is |
| Heating Control | Flat visibility options | Exposed directly as rows | Real heating-control ownership remains in https://github.com/wimpie70/ramses_extras/issues/450 |
| Floorplan Helper | Editor choice in config-entry options; spatial plan and marker layout belong to the selected editor/plan | Embedded feature-owned options-flow editor remains | Expose the scalar editor choice later if useful; do not copy plan contents into integration options |
| Hello World | No meaningful configuration beyond feature enablement | Informational/options-flow surface remains | No migration needed |
| Device Status Card | No meaningful configuration beyond feature enablement | No feature settings section is needed | No migration needed |
| Device Simulator | Runtime simulation/scenario state and feature-owned websocket editors, not static config-entry options | Feature enablement/warning is exposed; simulator operation stays in its own panel | Do not write runtime simulation state as settings |

The concrete FAN Configuration migration path is therefore deliberate: the
fan-centric workspace is the single configuration entry point. Its structured
collections still use backend-owned options-flow schemas and writes, while
fan-scoped Temperature/Humidity/CO2 settings reuse the backend-described
per-device settings and nested save API in the workspace's Controls tab. The
separate control entries are hidden from the gear navigation through the
panel-contribution `absorbsSections` contract rather than duplicated. Device
parameters (2411) are runtime appliance writes, not config-entry settings;
they are exposed as direct-update rows and must not be folded into the
settings dirty/save model. The remaining structured collections should not
be forced through the scalar per-device settings mechanism, because sources,
areas, zones and remote bindings are repeated structured objects.

## Near-term UI direction

The near-term editor should remain config-flow/options-flow based, because it is the fastest path that fits Home Assistant conventions.

But the flows should evolve toward editing structured feature sections instead of pushing many unrelated loose keys into config entry data/options.

## Longer-term frontend direction

Once the shared model is stable, a richer frontend editor becomes much more realistic.

A future frontend editor could:

- show the complete setup in a more navigable way
- edit per-feature sections with better UX for repeated structures
- prefill from discovered devices/entities
- export the structured config for support

This should come after the model is stable, not before.

## Proposed phased plan

### Phase 1 - establish the model

- define the shared structured config shape
- define per-feature section boundaries
- decide where the persisted canonical form lives in config entry data/options
- add schema versioning scaffolding

### Phase 2 - framework enablement

- extend config helpers for structured sections
- add nested validation and migration support
- add runtime access helpers for feature sections
- add shared device-reference helpers

### Phase 3 - first consumers

- completed for `sensor_control`: runtime readers and config-flow summaries now read the canonical shared model with legacy compatibility
- completed for `sensor_control`: config-flow persistence now writes canonical `ramses_extras.features.sensor_control` while temporarily mirroring legacy top-level `sensor_control`
- completed for `sensor_control`: focused tests cover canonical-read compatibility and dual-write persistence for config-flow edits
- migrate remote binding plan to the shared model
- migrate zones plan to the shared model
- align sensor-related feature config where needed

### Phase 4 - support/debug tooling

- add strict YAML config export
- add debugger visibility for structured config
- add diagnostics for explicit vs discovered mappings

### Phase 5 - optional advanced editing

- add validated YAML import
- add richer frontend editing if justified

## Tracking checklist

## Framework

- [x] define canonical structured config shape
- [x] define section ownership rules
- [x] define shared device reference rules
- [x] add schema versioning (`CONFIG_SCHEMA_VERSION = 1` in `model.py`)
- [x] add migration hooks (`migration.py` with `migrate_to_canonical_config()`, `migrate_feature_section()`)
- [x] extend validation for nested/cross-section data
- [x] add import/export helpers (`export_config_to_yaml()`, `register_config_validator()`)
- [x] add debugger config visibility

## Export rules

- [x] export the effective canonical config shape as strict YAML
- [x] exclude security-sensitive values such as passwords
- [x] exclude transient runtime-only data such as caches, last-seen timestamps, transport snapshots, and inferred discovery hints that were never explicitly accepted into config
- [x] keep the export stable enough for support, diffing, and future import

## Remote binding

- [x] define `remote_binding` section schema (in `FAN_CONFIGURATION_SCHEMA_DRAFT.md`)
- [x] add structured storage helpers (`get_remote_binding_rems()`, `set_fan_section()` in `model.py`)
- [x] align config flow with shared model
- [x] add diagnostics/export shape (`export_config_to_yaml()`, validators in `remote_binding_yaml.py`)

## Zones

- [x] define `zones` section schema (in `FAN_CONFIGURATION_SCHEMA_DRAFT.md`)
- [x] define adapter-specific nested config shapes (`zone_adapters.py`)
- [x] align config flow with shared model
- [x] add diagnostics/export shape (`export_config_to_yaml()`, validators in `zones_yaml.py`)

## Decisions made

- The first export format should be strict YAML generated from the structured model.
- YAML import should remain validated through schema versioning, migrations, and feature validators.
- Remote binding and zones are edited under a FAN-oriented configuration area, by evolving the `sensor_control` UX to the broader `FAN Configuration` concept (completed March 2026).
- During the transition, `sensor_control` should follow Option C: config flows persist canonical `ramses_extras.features.sensor_control` while mirroring legacy top-level `sensor_control` until legacy storage is retired.
- Shared discovery results from `ramses_cc` should be treated as hints and not persisted unless explicitly accepted into config.
- Security-sensitive values such as passwords must be excluded from export, along with other runtime-only/transient state.
- Discovery candidates are not the only valid source of configuration, because external/manual devices and entities must also remain possible.
- `zone_id` should be a shared source-of-truth link so areas/entities can be found from a zone consistently.
- Zone valves should support safety limits such as minimum and maximum position to help protect the FAN.

## Status

**Last Updated:** December 2026

The hybrid configuration strategy has been largely implemented:

- **Phase 1 (Model establishment):** ✅ Complete
- **Phase 2 (Framework enablement):** ✅ Complete - all core helpers in `framework/helpers/config/`
- **Phase 3 (First consumers):** ✅ `sensor_control` migrated, `remote_binding` and `zones` implemented
- **Phase 4 (Support/debug tooling):** ✅ YAML export, debugger visibility, validation framework complete
- **Phase 5 (Advanced editing):** 🔄 In progress - validated YAML import ready; the first unified-panel settings editing slice landed in PR 443, with richer/device-scoped editors and full migration still open

### Key implementation locations

| Component | Location |
|-----------|----------|
| Config model | `framework/helpers/config/model.py` |
| Migration | `framework/helpers/config/migration.py` |
| Validation | `framework/helpers/config/validation.py`, `import_validation.py` |
| Export | `framework/helpers/config/export.py` |
| Settings metadata/store | `framework/helpers/config/settings.py`, `settings_store.py` |
| Zones | `framework/helpers/zones.py`, `zone_adapters.py`, `zone_coordinator.py` |
| Remote binding | `features/sensor_control/remote_binding_yaml.py` |
| Zone config | `features/sensor_control/zones_yaml.py` |

## Relationship to other docs

This document should inform:

- `docs/archive/REMOTE_BINDING_IMPLEMENTATION_PLAN.md`
- `docs/FAN_CONFIGURATION_SCHEMA_DRAFT.md`
- `docs/archive/ZONES_IMPLEMENTATION_PLAN.md`
- `docs/FAN_CONTROL_ARCHITECTURE.md`

The fan-control architecture remains the source of truth for control policy.
This document is the source of truth for how richer configuration should be modeled and maintained.
