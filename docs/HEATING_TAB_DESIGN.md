# Heating tab: the shell serves it, features fill it

Status: design, draft. This change is documentation only. Nothing in the panel, the registry or the tree changes.

## Constraint

The heating tab keeps its functionality, its design and its pictures. Everything a user sees and does in heating stays as it is: the same tabs, the same rows, the same schedules, the same settings, and the same pictures in the guide. The Ventilation tab is only an example of how a tab can be composed. It is not a model to copy for the screen.

The work is therefore about where the code lives, not about what the screen shows. A step is only acceptable when the heating output stays identical.

## Today

- The panel (`ramses-extras-panel.js`) has a fixed `heating` part (`PARTS`, around line 215). `_parts()` adds it for the tab `home` (around line 868). Its overview rows come from `heatingRows()` (around line 370), and `_rows()` special-cases `heating` (around line 1203).
- `heating` is a reserved id: `CORE_PANEL_IDS` (around line 241) keeps feature contributions from taking it.
- The heating content is the systems tree of the shell (`ramses-rf-ui-home.js`, `ramses-rf-ui-home-card.js`). `heating_control` adds its schedules: the systems tree names their module (PR 465), and the card loads it only while the tick is on.
- Ventilation already works the other way round. `hvac_fan_card` declares `ventilation_card` (`extras_registry.py`, around line 394), control features declare `ventilation_control` and `ventilation_areas`, and the shell renders them without feature-specific names.
- A feature can already add a whole panel part with `createPanelContribution` (`feature-contributions.js`, around line 249). `ramses_debugger` does this: id, name, colour, icon, `visible`, `badge`, `overviewRows` and `pages`.

## Target

- The shell owns the Heating tab as a topology page: systems, controllers, zones and navigation. This is shared RF infrastructure.
- Features contribute their parts to the tab as declarations (data) and modules the shell loads.
- The shell does not hardcode feature names, labels or entities for those parts.
- The Heating tab keeps its id `heating`, as the reserved id of the shell.

## Proposed declaration (draft)

A feature declares its heating contribution in `FEATURE_DEFINITION`, next to `ventilation_card`:

```python
"heating_contribution": {
    "id": "schedules",
    "module": "schedules.js",
    "order": 10,
},
```

The registry validates it like `panel_contribution` (a plain `.js` file name, no path). The systems tree gives the list to the card and the panel. The shell loads each module with `importFeatureModule` and calls `createHeatingContribution({ t, ... })`. What it returns is `rows`, `cards` or `pages`, each as data. The schedules move from the `schedules` entry of the systems tree to this declaration, so the card receives the same module as before.

## Steps

Each step keeps the heating screens, design and pictures the same. Each has tests that compare the output with the current one, and no picture in the guide changes.

1. Registry and tree: accept `heating_contribution`, and give the list to the panel. Nothing is drawn from it yet. Tests: registry validation, the systems tree.
2. Shell: load the declared modules into the Heating tab, below the zones. With no declaration the tab is as before. The schedules move to this declaration. Tests: the card and dashboard with and without the schedules tick.
3. `heatingRows()` (the overview summary of heating) moves to `heating_control`, if it is only feature content. Tests: a snapshot of the overview rows.
4. The heating page code that is feature content (schedule entries, mode and preset text) moves in the same way, one part at a time.
5. When every part comes from a declaration, the `heating` part of the shell keeps only the topology. Its id stays reserved.

## Open questions for Willem

- The name of the declaration: `heating_contribution` (as above), or a name that follows `ventilation_card`?
- The summary rows of the Heating overview (counts of zones and heating zones): topology, so they stay in the shell?
- Does the schedules module come from the same declaration in step 2, or should the systems tree keep naming it until step 5?
- Is the Heating page itself (controllers and zones) agreed as shell-owned?

## Not in this change

No code, no behaviour change, no new tick, and no new settings. Those follow the steps above, each in its own pull request if they grow.
