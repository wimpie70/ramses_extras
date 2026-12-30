# Unified Dashboard Strategy

Status: **living roadmap** — updated: 2026-12-30, after feature-owned
panel contributions, the first unified settings slice, the R182 regression
recipe, and debugger downloads landed.
Started 2026-12-25, after the arrival of
Tchirana's rf_ui PR stack. The first unified-dashboard milestone is now
merged; checkboxes track agreed/executed steps as they happen, and the
unchecked items remain open for discussion. This document lives in the
repo so contributors (especially Tchirana) can comment on direction before
writing code, and so the reasoning does not get buried across issue
threads.

## Vision

One dashboard inside Home Assistant where a user sees and manages their
whole RAMSES system — heat and HVAC — instead of today's scattered
configuration surface:

- the RAMSES RF UI panel grows from a heating-schema tool into **the**
  extras dashboard
- configuration happens in the panel itself (JS-driven UI), not through
  nested HA config flows, which are too rigid for the shapes we need
  (drag-drop topology, device pickers, live feedback)
- the existing Lovelace cards (HVAC fan card, device status card, …)
  **keep working** — the dashboard is an addition, not a migration that
  breaks anyone's setup

## Background: two kinds of "virtual device"

A key architectural fact that shapes everything below — we already have
two different virtual-device models, and they are *not* redundant:

| | config-space virtuals (HVAC, existing) | schema-space fakes (heat, new) |
|---|---|---|
| examples | external temp/humidity sensors, areas, DIY valves with zones | faked thermostat / DHW sensor |
| defined in | extras config — invisible in the ramses schema | ramses schema — visible everywhere |
| control executed by | extras automation logic in Python | the appliance's own firmware |
| ceiling | multi-sensor areas, valve logic, schedules — things no fan understands | exactly one sensor feeding one zone |
| multi-device aggregation | software arbiter — highest/weighted demand computed in Python, complexity grows per case | **hardware-native**: multiple sensors report, the appliance itself applies max/cumulative logic (demonstrated on Orcon: several RF CO2 sensors, fan follows the highest demand) |

Consequences:

- **The backends cannot converge** — an Orcon has no concept of an area
  or a DIY valve network, so software control loops are permanently
  necessary. RF-injection only ever covers the simple single-sensor
  slice.
- **What can and should converge is the surface** — one UI where both
  kinds are visible and managed, regardless of which layer implements
  them.
- The real asymmetry today: schema-space fakes appear in topology views
  automatically; config-space HVAC constructs are invisible there.

Related existing docs: `CONFIGURATION_STRATEGY.md` (structured config
model — this strategy refines its "config flow is the main way" into
"the dashboard is the main way", keeping the same backend model ideas),
`FAN_CONTROL_ARCHITECTURE.md`, `RAMSES_RF_UI.md`.

## Design principles

1. **Converge the surface, not the backends.** Heat faking and HVAC
   control loops stay different implementation layers; the user should
   not need to know or care which serves a feature.
2. **The panel is the primary config UI.** HA config flow remains for
   initial setup and feature toggles, but rich configuration moves into
   the dashboard. No divergent duplicate paths: each thing is configured
   in exactly one place.
3. **rf_ui owns the shell plus topology/identity/binding; features own
   their behaviour and UI contributions.** Schema, device placement,
   ownership, faked-device registration, navigation and lifecycle are
   shell concerns. Feature tabs, examples, settings presentation,
   translations, control rows, automation logic, arbiters and cards are
   contributed by the owning feature through a registry, not hardcoded in
   the shell.
4. **No breaking change for existing card users.** Cards keep working
   as standalone Lovelace cards even where the dashboard embeds
   equivalent views.
5. **Upstream dependencies are explicit.** Anything requiring ramses_cc
   / ramses_rf support is tracked as such, with links, not assumed.
6. **The dashboard writes the same structured config everything else
   reads.** Extras already has a full-config save/export/import
   mechanism (`framework/helpers/config/`: `build_exportable_config` /
   `export_config_to_yaml`, validated import). The dashboard is a
   frontend over **that** model — it must never invent parallel
   persistence. Litmus test: anything configured in the panel must
   survive an export → import round-trip unchanged. This is also how
   the advanced-settings export stays meaningful as config moves into
   the panel.
7. **Sensors are shared resources, not per-domain property.** One
   physical or virtual sensor can serve heat and HVAC at the same time
   — e.g. a temperature sensor feeding a faked zone thermostat *and*
   appearing in a ventilation area definition; a humidity sensor driving
   a control loop *and* being displayed in the heat topology. It exists
   as **one underlying object** (one HA entity, one state), shown in
   every tab/view where it plays a role — never forked into parallel
   per-feature copies — with **consumer awareness** so everything that
   depends on it across both domains is discoverable. This is the
   user-visible expression of the two virtual-device layers converging.

## Workstreams

### A. rf_ui foundation — landed

The December review/merge queue has landed:

- PR 417 — faked room/DHW sensors (foundation of the stack), merged
  https://github.com/wimpie70/ramses_extras/pull/417
- PR 419 — power-cycle heads-up for lost faked sensors, merged
  https://github.com/wimpie70/ramses_extras/pull/419
- PR 420 — accept-controller fix, merged
  https://github.com/wimpie70/ramses_extras/pull/420
- PR 421 — panel refresh interval, merged
  https://github.com/wimpie70/ramses_extras/pull/421
- issue 416 — four ventilation/device fixes, closed by PR 429
  https://github.com/wimpie70/ramses_extras/issues/416

Known hard limitation to document/user-guide: **faked sensors only work
in RF2 zones** — RAMSES-III is encrypted and out of scope (see ramses_rf
issue https://github.com/ramses-rf/ramses_rf/issues/332). Already
documented in PR 417 itself.

### B. The unified dashboard

Landed in PR 442: the unified panel is the only Ramses Extras sidebar
panel and is always present for administrators. The old RAMSES RF UI
feature switch is gone; Heating Control is the optional feature, with
independent switches for its panel page, dashboard card and ready-made
dashboard. The overview carries feature examples and embedded settings,
and the dashboard card/strategy share the same heating view code.
Non-administrators can use the dashboard card/dashboard, but receive only
the reduced tree those views need.

- **HVAC tab in the panel** — landed: one card per fan with its
  remotes/sensors, readings the heat home leaves out. It only shows when
  ventilation devices exist. This was the first expansion of the panel
  beyond heat.
- **Config-space constructs in the topology view** — areas, virtual
  sensors, DIY valves should appear in the device tree even though they
  are not in the ramses schema (the tree already merges non-schema
  annotations — `manual` markers, ownership — the pattern exists).
- **Admin levels** — the first boundary landed in PR 442: the panel is
  `require_admin`; cards/dashboards remain available to normal users but
  without gateways or panel-only tree data. Open question: is that the
  final boundary, or should a richer non-admin/read-only panel exist?
- **JS-config migration path** — inventory of what is configured
  where today (config flow / feature yaml / panel), then move one
  feature as the pilot. Candidate order TBD — pick something small and
  self-contained first to prove the pattern. Whatever moves must write
  into the same structured config model the existing save/export/import
  machinery round-trips (design principle 6) — including a check that
  export/import still validates after panel-made changes.
- **Sensor-consumers view** — a place in the dashboard where one
  sensor shows everything it feeds, across heat and HVAC (faked-zone
  bindings, area definitions, control loops). Both a UI piece and a
  data-model question: today consumers are scattered across feature
  configs and the ramses schema.
- **Refresh model** — tabs must not refresh all the time:
  1. never when invisible — neither when the browser tab is hidden
     (`document.visibilityState`) nor when the panel is not the active
     HA view (`disconnectedCallback`); per-client by construction, so
     nothing happens server-side when no browser has it open;
  2. only the visible tab within the panel fetches its data;
  3. push over poll where possible — the ws connection already exists:
     backend invalidation events on schema writes, entity state
     subscriptions for readings; polling only as fallback;
  4. RF airtime is a budget — passive dashboard reads must never
     trigger active interrogation of devices.
  Note: PR 421 implements the visibility-aware part of this (no
  loading, drawing or polling in hidden browser tabs or on the
  settings tab, catch-up on return, configurable interval) — what
  remains for later is the push-over-poll direction.
- Dashboard views and standalone cards share code where practical —
  answered for heating in PR 442 by one shared home-card implementation
  plus a thin dashboard-view subclass. Apply the same pattern feature by
  feature rather than maintaining parallel renderers.

Feature placement in the dashboard, as currently envisioned: the
**ramses_debugger** belongs in it (a natural tab — debugging belongs
next to the system view) and is the pilot for feature-owned panel
contributions; the **floorplan helper** joins at a later stage (work in
progress, its own direction); the **device simulator** has its
own lazily mounted tab when enabled through the same contribution
registry. It is a development and testing tool, but precisely because it
changes gateway communication, users must remain aware that it is
active.

### C. HVAC-side faking (mostly upstream-dependent)

Community evidence (Tweakers GoT forums, Dec 2026 research): **real
demand exists and people already do this the hard way** — users bind
fake CO2 sensors by hand-crafted `bind_device` YAML (offering `1298` /
`31E0` / `21E0` / `10E0` / `1FC9`), one report of three faked sensors in
three bedrooms driving stepless fan control; the Homey ecosystem has the
same as a headline feature ("Homey behaves as a real CO2 sensor on the
RAMSES bus"). Users struggle with binding parameters today — the
product opportunity is not making it possible but making it accessible.

**But the value splits per fan architecture — this shapes everything:**

- **Sensor-driven fans (Orcon-style auto mode)**: the fan reacts to the
  injected CO2/humidity *values* with its own vendor-tuned control.
  Faking delegates control to firmware: stepless, hardware-native
  max-of-sensors aggregation across rooms, sane degradation when HA is
  down. **This is where faking genuinely wins over software loops.**
- **Demand-driven fans (Itho-style)**: the fan *ignores* raw CO2 value
  messages (`1298` is "puur ter informatie"); it reacts only to `31E0`
  vent-demand percentages, with the control logic living in the remote.
  Faking values is pointless there — you would carry the control loop
  yourself either way, which is **exactly what extras' control features
  already do**. No upstream work needed, nothing to build.

Consequences: HVAC faking is scoped to sensor-driven architectures only;
demand-driven fans stay with the existing control features. Any UI for
this must know which kind of fan it is looking at.

- ramses_cc/ramses_rf feature request: inject-as-sensor for CO2 /
  humidity values (HVAC equivalent of `put_room_temp`/`put_dhw_temp`).
  Does not exist today; README advertises emulation for remotes only.
  Include the working Orcon `bind_device` parameter set from the GoT
  thread as a starting point.
- Research: confirm which fan families are sensor-driven vs
  demand-driven (Orcon, Itho, Vasco, ClimaRad, Nuaire) — community
  knowledge + real-hardware testing (wimpie70 has hardware, Tchirana
  does not).
- Only then: panel/UI design for HVAC fakes — a small slice for
  sensor-driven fans, **not** a replacement for the software control
  loops, which remain the answer for demand-driven hardware and for
  anything fans cannot express (areas, DIY valves, schedules).

### D. Collaboration

Keep it lightweight: we split tasks and keep track of who does what —
this document's checkboxes carry an owner once work starts. No formal
governance needed at this size. I'm a big favour of minimal 2 people who
review code before merging. That's what works on Ramses RF as well:
today I do a lot of PR's there, but there's always Egbert who does the
final checks.
But I'm always open for new ideas and also on input on the roadmap.

## Explicit non-goals (for now)

- RAMSES-III / encrypted protocol support — impossible today, upstream
  territory, no need to design around it in _extras.
- Replacing the software control loops (`humidity_control`,
  `co2_control`) — they express things hardware-native control never can.
- Migrating users off existing cards.

## Open questions (unassigned)

1. Admin levels: is the landed boundary — admin-only panel, reduced
   non-admin cards/dashboards — sufficient, or do we need a richer
   read-only panel for normal users?
2. Which settings surface pilots the first rich/device-scoped editor after
   the initial backend-described settings rows?
3. How do fan parameter settings (2411 params / fan config) fit —
   appliance settings are a third concern next to topology and control:
   a per-device settings view in the dashboard?
4. Translations: feature-owned panel contribution translations now exist,
   but shell-wide dashboard i18n is still unresolved — English-only is not
   an option for a community that is largely Dutch. How do shared panel
   strings get translated (HA translation machinery does not cover custom
   panel JS), and who maintains them? Much harder to retrofit, so decide
   early.
5. Contribution levels: when is a summary genuinely shell/topology-owned
   (for example the ventilation summary) and when should a feature
   contribute a nested section or detailed card below it (for example
   the HVAC fan card)? The same question applies to overview examples
   and enabled-feature overview blocks: the contribution contract may
   need levels or placement types rather than only whole top-level tabs.

## Proposed roadmap

Sequencing proposal — open for discussion, nothing here is a commitment.
Logic: land what exists first, validate in the real world, then expand
the panel domain by domain, then migrate config. Upstream items run on
their own clock and gate what depends on them.

task-Owners: **W** = wimpie70, **T** = Tchirana, **E** = Egbert/upstream,
**open** = unassigned or to be discussed. "Depends on" lists the steps
that must finish first — everything without a dependency can start in
parallel. PR references carry a status suffix once they progress:
**(M)** = merged, **(P)** = published in a release — no suffix means
still open.

### Phase 1 — land and stabilize the faking stack (next release)

| step | task | owner | depends on | issue | PR |
|---|---|---|---|---|---|
| 1a | [x] Review and merge PR 417 (the big one — the gating review of the whole stack) | W | — | — | #417 (M) |
| 1b | [x] Merge PR 419, then 420 | W | 1a | #418 | #419 (M), #420 (M) |
| 1c | [x] Merge PR 421 (visibility-aware refresh) | W+T | — (independent) | — | #421 (M) |
| 1d | [x] Ventilation/device fixes of issue 416 land — W builds directly on T's `91d4329d` foundation | W | 1a, 1b | #416, #425 | #429 (M) |
| 1f | [ ] Real-world validation of faking on real controllers before building further on it | W + early adopters | 1a, 1b | — | — |
| 1g | [x] upstream: ramses_cc PR 1514 (suppress_reload — affects rf_ui schema editing), PR 1512, ramses_rf PR 1436 | E | — (Egbert's queue, not ours) | — | ramses-rf/ramses_cc#1514 (M), ramses-rf/ramses_cc#1512 (M), ramses-rf/ramses_rf#1436 (M) |

### Phase 2 — the panel becomes the dashboard

| step | task | owner | depends on | issue | PR |
|---|---|---|---|---|---|
| 2a | [x] Ventilation + Gateways tabs — split `Home` into `Heat`, `Ventilation` (block overview + responsive `<hvac-fan-card>` zoom when card enabled), and bus-wide `Gateways` | W | 1d | #416, #425 | #429 (M) — merged with 426's settings-gear; adds inline fan-cards view toggle, later composed into T's unified overview |
| 2b | [ ] Push-over-poll refresh model — backend invalidation / entity subscriptions (visibility-aware polling lands in 421). Parked for now: the first extras-only slice is schema invalidation from HA config-entry change signals; full discovery push needs an upstream ramses_cc signal/API (ramses-rf/ramses_cc issue 1519); keep slow polling as fallback | open | 1c | — | — |
| 2c | [ ] Admin levels — first boundary landed in PR 442 (admin-only panel, reduced non-admin card/dashboard tree); sensitive simulator websocket/service access is now admin-enforced as part of issue 410; decide whether a richer non-admin/read-only panel is still needed | open (design first) | — | issue 410 | #442 (M), PR 452 (M) — partial answers |
| 2d | [ ] Config-space constructs in topology view — areas, virtual sensors, DIY valves next to schema devices | open | — | — | — |
| 2e | [ ] Translations/i18n for the panel — feature-owned contribution translations landed with PR 447; shell-wide/shared-panel i18n machinery still needs a decision before strings accumulate | open | — | — | PR 447 (M) — partial answer |
| 2f | [x] Ventilation control interaction — enrich Airflow & comfort (CO2 bound-device fallback, comfort temp `param_75`, filter remaining/dirty, override timer) and make Areas & control operational: dehumidify/CO2/temp control toggles + active badges + key knobs (RH min/max, CO2 threshold, desired speed). Scope grown in review: trigger-aware area highlighting (overrun slots + status-entity trigger attrs), area enable/disable toggles (admin-gated `set_area_enabled` WS), disabled areas greyed in edit mode, panel survives config-entry reloads. Deep 2411/params editing deliberately stays in the `<hvac-fan-card>` zoom — no duplicate maintenance. Non-admin read-only rendering deferred to 2c | W | 2a | #425 | #432 (M) |
| 2g | [x] Overview landing page — T's vision (issue-425 discussion): overview dash as default landing, one mini-block per activated component, last-used view remembered per device (browser-local storage, not server state), card dash on phone / tabs on desktop. Ventilation block adapts to fan count: single fan shows mini-stats (speed, indoor temp/humidity, CO2); multiple fans collapse to count + worst-case rollup. Gateways get their own always-present block (count + health rollup) | T | 2a | #425 | #434 (M), #442 (M) — first iteration behind a config tick, then the unified panel became the only always-on panel; multi-fan worst-case rollup as proposed |
| 2h | [x] Debugger as own tab — warning/error count badge on the tab. Constraint: inactive tabs are silent (no traffic), so the badge needs a cheap always-on counter — backend counts warn/error lines and exposes the tally in the lightweight tree payload the panel already fetches | W | 2a | issue 438 closed | #434 (M) — overview box carries the error/warning counts at zero traffic cost (fulfils the badge intent); Log tab reads from the Supervisor on HA OS via #441; diagnostics + raw log download landed in PR 454 (M) |
| 2i | [x] Settings grouping — first unified settings slice landed: grouped settings navigation, feature-owned `settings_contribution` metadata, backend-described rows, validation/dirty-state save/undo for the first sections, and fallback options-flow forms elsewhere. Broader settings UX/migration remains in issue 437 and remaining settings inventory in issue 453 | T | 2a | issues 437, 453 | PR 443 (M) |
| 2j | [ ] Promote the unified UI — after the vision rows land: readmes/wiki adjustments, deprecate the standalone-cards-as-primary-entry framing | T | 2g, 2h, 2k | — | #442 (M) — README and user documentation landed with the implementation; release notes, wiki and forum promotion remain |
| 2k | [x] Unified always-on panel shell — one admin-only `ramses-rf` panel; RAMSES RF UI itself always on; Heating Control optional with independent page/card/dashboard switches; overview examples + embedded settings; split dynamically loaded card/dashboard modules; reduced non-admin tree | T | 2g, 2h | — | #442 (M) — merged 2026-12-28; validated in ha-sim with R180 lifecycle coverage |
| 2l | [x] Device Simulator tab — lazily mount the existing simulator card in the unified panel when the feature is enabled, so users remain aware that simulation changes gateway communication | T | 2k, 2n | — | PR 447 (M) — shell-owned simulator section navigation reuses one shared simulator card instance |
| 2m | [ ] Heating migration maintenance — keep the upward `heating_control_dashboard` compatibility migration for several releases (not only the next one) and wire the existing pre-migration config backup around it for consistency | W | 2k | — | — |
| 2n | [x] Feature-owned panel contributions — ownership contract, reusable contribution loader, backend manifest/registry, enabled-feature filtering, lazy error-isolated panel modules, debugger pilot, feature translations, overview examples, settings metadata, ventilation rows/areas/cards, heating visibility/assets and ownership guardrails. The future real heating-control implementation is designed separately in https://github.com/wimpie70/ramses_extras/issues/450 | W | 2k | issue 445 closed | PR 447 (M) |

### Phase 3 — unified configuration

| step | task | owner | depends on | issue | PR |
|---|---|---|---|---|---|
| 3a | [ ] JS-config pilot — first backend-described settings rows landed in PR 443, but the pilot is not complete until export/import round-trip fidelity is explicitly confirmed; richer/device-scoped editors continue in issues 437/453 | open | 2a (panel direction settled) | issues 437, 453 | PR 443 (M) — partial answer |
| 3b | [ ] Sensor-consumers view — needs data-model work tracking consumers across feature configs and the schema | open | — (design can start early) | — | — |
| 3c | [ ] Per-device settings view — fan parameters (2411) and friends | open | 2a | — | — |

### Track C — HVAC faking (opportunistic, upstream-gated)

Runs parallel to all phases, mostly waiting on upstream:

| step | task | owner | depends on | issue | PR |
|---|---|---|---|---|---|
| Ca | [ ] File ramses_cc/ramses_rf feature request (inject-as-sensor for CO2/humidity) — file early, upstream lead time is long | W | — | to file | — |
| Cb | [ ] Fan-architecture inventory: which families are sensor-driven vs demand-driven | W (hardware) + community | — | — | — |
| Cc | [ ] Build the sensor-driven slice in the panel | open | Ca lands upstream, Cb | — | — |

### Release anchoring

0.28.0 shipped before the unified panel shell. The next release will be
the first one with PR 442 plus the follow-on ownership, settings and
debugger-download work in it, so it deserves a careful stabilization
window — no dates, order matters more than speed.

**Before the next release ships: production validation** (carried out of
issue 425 step 5c) — deploy current master to the production HA instance
and validate the full device mix there, including the faked REM + DIS
setup and the unified panel upgrade/migration path. Everything else in
0.28+ was validated on dev hardware; prod is the one environment that has
not seen the panel work.
