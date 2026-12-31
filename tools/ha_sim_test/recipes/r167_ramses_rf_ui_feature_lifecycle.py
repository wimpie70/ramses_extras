"""Recipe R167: ramses_rf_ui feature lifecycle on the sim (PR 358).

End-to-end coverage of the ``ramses_rf_ui`` feature against the mixed
profile (controller ``01:150000`` with zones ``03``-``08``, DHW, and
FAN/REM/CO2 HVAC devices):

- Enabling the feature through the real options flow (the same REST
  endpoints the UI uses) registers the admin-only sidebar panel,
  serves the frontend from its static path, and brings the feature's
  websocket commands up.
- ``systems/tree`` returns the sim's heating system: the controller,
  six zones each with sensor + actuator members, DHW, the gateway,
  and the HVAC devices as ``ventilation`` systems, out of ``other_devices``.
- ``zones/order`` persists the display order to ``.storage`` and
  ``systems/tree`` reflects it (the original order is restored).
- ``zones/add`` / ``zones/delete`` create and remove a zone in the
  ramses_cc schema — each save triggers a ramses_cc reload, so the
  stored schema is checked after the reload too.  The first write is
  additionally checked for *reload evidence* (ramses_cc issue 1513):
  a canary entity must leave the state machine / go unavailable —
  the stored-options checks alone cannot tell a real reload from one
  swallowed by a stale ``suppress_reload`` credit.
- ``zones/assign`` moves a TRV between zones and back; ``zones/remove``
  puts a device in ``orphans_heat`` and a re-assign puts it back.
- Devices and zones changed by hand get a ``manual`` marker in the
  next ``systems/tree`` (persisted in the layout store).
- ``discovery/devices`` carries no child ids (``01:234567_06`` review
  notes are not devices), every entry has ``in_schema``/``schema_owner``,
  and the accept-gate payload is a pair of booleans.
- ``devices/owner`` refuses unknown owners, tags a foreign gateway,
  and round-trips that now-valid owner onto a device and back
  and back; ``systems/main`` accepts the sim controller as ``main_tcs``.
- Invalid requests are refused with the right error codes
  (``zone_exists``, ``not_found``) — including ``devices/owner`` and
  ``systems/main`` on unknown ids, and ``zones/use_name`` when no
  name mismatch exists (its positive path needs an engineered mismatch,
  which belongs to the playback recipe).
- Disabling the feature removes the sidebar panel and makes every
  feature command answer ``not_loaded`` — ``_coordinator_for`` gates
  on the layout object, which only exists while the feature runs.

The recipe restores what it changes: zone order, device placement and
the feature's enabled state all end as they started.

Timing notes: HA's ``core.config_entries`` save is debounced, so each
schema write is verified by *polling* the stored options until the
expected content lands — a single read can still see the previous
snapshot.  Feature enablement is awaited via ``get_panels``: the
feature's websocket commands are registered by module discovery even
while the feature is off, so they cannot be used as a readiness probe.

Note: the ramses_rf_ui code is not merged yet — this recipe requires the
feature deployed on ha-sim (rsync a checkout of the PR into
``custom_components/ramses_extras/``, or install it via Integration
Tester).  Without it the first check fails and the recipe stops.
"""

from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

from ..base import Recipe, RecipeContext
from ..const import CTL, DHW, FAN, HGI, HGI_2, TRV
from ..helpers import (
    entity_state,
    get_current_instance,
    get_schema,
    is_ha_ready,
    is_ramses_cc_loaded,
    load_profile_yaml,
    wait_for,
    wait_for_async,
    wait_for_entity_reload_cycle,
    ws_send,
)
from ..profile import mixed_yaml

_FEATURE_DIR = (
    "/config/custom_components/ramses_extras/features/ramses_rf_ui/__init__.py"
)
_WS_TREE = "ramses_extras/ramses_rf_ui/systems/tree"
_WS_ORDER = "ramses_extras/ramses_rf_ui/zones/order"
_WS_DEV_ORDER = "ramses_extras/ramses_rf_ui/zones/device_order"
_WS_ADD = "ramses_extras/ramses_rf_ui/zones/add"
_WS_DELETE = "ramses_extras/ramses_rf_ui/zones/delete"
_WS_ASSIGN = "ramses_extras/ramses_rf_ui/zones/assign"
_WS_REMOVE = "ramses_extras/ramses_rf_ui/zones/remove"
_WS_WEAK = "ramses_extras/ramses_rf_ui/health/weak_signal"
_WS_DISCOVERY = "ramses_extras/ramses_rf_ui/discovery/devices"
_WS_OWNER = "ramses_extras/ramses_rf_ui/devices/owner"
FAR_GW = "18:199999"  # injected foreign gateway — no sim traffic uses it
FOREIGN_OWNER = "neighbor"
_WS_MAIN_TCS = "ramses_extras/ramses_rf_ui/systems/main"
_WS_USE_NAME = "ramses_extras/ramses_rf_ui/zones/use_name"

_PANEL_PATH = "ramses-rf"  # PANEL_URL_PATH in the feature's const.py
_STATIC_URL = "/api/ramses_extras/features/ramses_rf_ui/frontend"
_LAYOUT_FILE = "ramses_extras_ramses_rf_ui"  # layout.py STORE_KEY

_TRV_2 = "04:150005"  # zone 05 actuator — used for remove/orphan tests
_FREE_ZONE = "02"  # sim zones are 03-08; 02 is free


def _ha_post(token: str, path: str, data: dict) -> dict:
    """POST to the HA REST API and return the decoded response."""
    ha_url = get_current_instance().ha_url
    req = urllib.request.Request(
        f"{ha_url}{path}",
        data=json.dumps(data).encode(),
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    try:
        resp = urllib.request.urlopen(req, timeout=30)
        content = resp.read()
        return json.loads(content) if content else {}
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode()[:200]}") from e


def _ha_get(token: str, path: str) -> tuple[int, bytes]:
    """GET a HA URL; return (status, body) — never raises on 4xx/5xx."""
    ha_url = get_current_instance().ha_url
    req = urllib.request.Request(
        f"{ha_url}{path}",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        resp = urllib.request.urlopen(req, timeout=15)
        return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _config_entry(container: str, domain: str) -> dict | None:
    """Return the config entry for *domain* from .storage, else None."""
    result = subprocess.run(
        [
            "docker",
            "exec",
            container,
            "cat",
            "/config/.storage/core.config_entries",
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return None
    for entry in json.loads(result.stdout)["data"]["entries"]:
        if entry["domain"] == domain:
            return entry
    return None


def _enabled_features(entry: dict | None) -> set[str]:
    """Return the truthy feature keys of a ramses_extras config entry."""
    if not entry:
        return set()
    features = (entry.get("data") or {}).get("enabled_features") or {}
    return {k for k, v in features.items() if v and k != "default"}


def _set_features(token: str, entry_id: str, features: list[str]) -> dict:
    """Drive the extras options flow to select *features*; returns the
    last flow response (a menu once the confirm step applied)."""
    flow = _ha_post(
        token,
        "/api/config/config_entries/options/flow",
        {"handler": entry_id},
    )
    flow_id = flow["flow_id"]
    step = _ha_post(
        token,
        f"/api/config/config_entries/options/flow/{flow_id}",
        {"next_step_id": "features"},
    )
    if step.get("step_id") != "features":
        raise RuntimeError(f"expected 'features' step, got {step}")
    step = _ha_post(
        token,
        f"/api/config/config_entries/options/flow/{flow_id}",
        {"features": features},
    )
    # The features step stages the selection; the confirm step applies
    # it on an empty submit and returns to the main menu.
    for _ in range(4):
        if step.get("type") == "menu" or step.get("type") == "create_entry":
            return step
        if step.get("step_id") in ("confirm", "device_simulator_warning"):
            step = _ha_post(
                token,
                f"/api/config/config_entries/options/flow/{flow_id}",
                {},
            )
            continue
        raise RuntimeError(f"unexpected options flow step: {step}")
    raise RuntimeError(f"options flow did not finish: {step}")


def _zones(tree: dict, controller: str) -> list[dict]:
    """Return the zone nodes of *controller* from a systems/tree result."""
    for system in tree.get("systems", []):
        if system.get("id") == controller:
            return system.get("zones", [])
    return []


def _zone(tree: dict, controller: str, index: str) -> dict:
    for zone in _zones(tree, controller):
        if zone.get("index") == index:
            return zone
    return {}


class R167RamsesRfUiFeatureLifecycle(Recipe):
    id = "R167"
    seq = 1670
    title = "ramses_rf_ui feature lifecycle on the sim (PR 358)"
    tags = ("ramses_rf_ui", "frontend", "schema", "options-flow")

    async def _ws(self, ctx: RecipeContext, msg: dict) -> dict:
        """ws_send with an auto-refreshed token (reloads drop tokens)."""
        return await ws_send(ctx.token, msg, refresh_token=lambda: ctx.refresh_token())

    async def _ws_error(self, ctx: RecipeContext, msg: dict) -> str:
        """Return the error text of a refused command, or '' on success."""
        try:
            await self._ws(ctx, msg)
        except RuntimeError as e:
            return str(e)
        return ""

    async def _tree(self, ctx: RecipeContext) -> dict:
        return await self._ws(ctx, {"type": _WS_TREE})

    def _layout_file(self) -> Path:
        return Path(get_current_instance().storage_path) / _LAYOUT_FILE

    async def run(self, ctx: RecipeContext) -> None:
        ctx.log_section("Recipe 167: ramses_rf_ui feature lifecycle")
        inst = get_current_instance()

        # --- 1. Preconditions ---------------------------------------------
        deployed = (
            subprocess.run(
                ["docker", "exec", inst.name, "test", "-f", _FEATURE_DIR],
                capture_output=True,
            ).returncode
            == 0
        )
        ctx.check(
            "ramses_rf_ui feature deployed on ha-sim",
            deployed,
            "deploy the PR 358 checkout to custom_components first",
        )
        if not deployed:
            return

        # --- 1b. Baseline: the mixed profile -----------------------------
        # Parallel dispatch can seat this recipe after others that leave a
        # fresh-start schema; do not assume the mixed baseline, verify it
        # and reload only when wrong.
        # The baseline carries an injected foreign gateway whose owner is
        # never the schema's own: owner_choices then offers "neighbor" as
        # a valid device owner, so the owner round-trip below exercises
        # the real multi-dwelling flow deterministically — the sim's scan
        # noise has no foreign gateways (the known_list is enforced) and
        # residue from parallel runs is not a thing to rely on.
        want_zones = {"03", "04", "05", "06", "07", "08"}
        have = set(((get_schema().get(CTL) or {}).get("zones") or {}).keys())
        have_foreign = isinstance(get_schema().get(FAR_GW), dict)
        if not want_zones <= have or not have_foreign:
            print(
                f"  mixed baseline missing (zones: {sorted(have) or 'none'},"
                f" foreign gateway: {have_foreign}) — reloading mixed..."
            )
            await load_profile_yaml(
                ctx.token,
                mixed_yaml(
                    schema_override={FAR_GW: {"_class": "HGI", "_owner": FOREIGN_OWNER}}
                ),
                refresh_token=lambda: ctx.refresh_token(),
            )

            async def _baseline_ready() -> bool:
                zones = (get_schema().get(CTL) or {}).get("zones") or {}
                return want_zones <= set(zones) and isinstance(
                    get_schema().get(FAR_GW), dict
                )

            if not await wait_for_async(
                _baseline_ready, timeout=90, msg="for mixed baseline"
            ):
                ctx.check(
                    "mixed baseline restored",
                    False,
                    "zones: "
                    f"{sorted((get_schema().get(CTL) or {}).get('zones') or {})}",
                )
                return

        extras_entry = _config_entry(inst.name, "ramses_extras")
        original_features = _enabled_features(extras_entry)
        was_enabled = "ramses_rf_ui" in original_features
        ctx.check(
            "ramses_extras config entry found",
            extras_entry is not None,
            f"enabled={sorted(original_features)}",
        )
        if extras_entry is None:
            return
        extras_entry_id = extras_entry["entry_id"]

        async def _panel_up() -> bool:
            try:
                panels = await self._ws(ctx, {"type": "get_panels"})
            except RuntimeError:
                return False
            return _PANEL_PATH in panels

        # --- 2. Enable via the options flow --------------------------------
        # async_update_entry fires the extras update listener, which
        # reloads the config entry when enabled_features changed — the
        # feature, panel, static path and WS commands all come up without
        # a container restart.
        #
        # Wait on get_panels, not on the feature's own WS commands: those
        # are registered by module discovery at extras setup and answer
        # whether the feature runs or not.  The sidebar panel only exists
        # once create_ramses_rf_ui_feature has run — which also implies the
        # layout object and static path are ready.
        if not was_enabled:
            print("  Enabling ramses_rf_ui via the options flow...")
            try:
                _set_features(
                    ctx.token,
                    extras_entry_id,
                    sorted(original_features | {"ramses_rf_ui"}),
                )
            except RuntimeError as e:
                ctx.check("options flow enables ramses_rf_ui", False, str(e)[:150])
                return
            ctx.refresh_token()

        ctx.check(
            "sidebar panel registered after enable",
            await wait_for_async(
                _panel_up,
                timeout=120,
                floor=60,
                msg="for extras reload + panel",
            ),
            "ramses-rf not in get_panels",
        )

        # --- 3. Sidebar panel and static path -------------------------------
        panels = await self._ws(ctx, {"type": "get_panels"})
        panel = panels.get(_PANEL_PATH)
        if panel:
            ctx.check(
                "sidebar panel is admin-only",
                panel.get("require_admin") is True,
                f"panel={ {k: panel.get(k) for k in ('require_admin', 'title')} }",
            )

        status, body = _ha_get(ctx.token, f"{_STATIC_URL}/ramses-rf-ui-panel.js")
        ctx.check(
            "frontend served from static path",
            status == 200 and len(body) > 1000,
            f"HTTP {status}, {len(body)} bytes",
        )

        # --- 4. systems/tree structure --------------------------------------
        tree = await self._tree(ctx)
        systems = {s.get("id"): s for s in tree.get("systems", [])}
        system = systems.get(CTL)
        ctx.check(
            "systems/tree returns the sim controller as a system",
            system is not None,
            f"systems={sorted(systems)}",
        )

        zones = _zones(tree, CTL)
        indexes = [z.get("index") for z in zones]
        expected_indexes = [f"{i:02d}" for i in range(3, 9)]
        # Subset check: leftover zones from earlier recipes (e.g. "00")
        # may still be in the schema.
        ctx.check(
            "all six sim zones present",
            set(expected_indexes) <= set(indexes),
            f"zones={sorted(indexes)}",
        )

        zone03 = _zone(tree, CTL, "03")
        members = {m.get("role"): m.get("id") for m in zone03.get("devices", [])}
        ctx.check(
            "zone 03 has its sim sensor and TRV actuator",
            members.get("sensor") == "01:150003" and members.get("actuator") == TRV,
            f"members={members}",
        )

        dhw_devices = (system or {}).get("dhw", {}).get("devices", [])
        ctx.check(
            "DHW shows its sensor device",
            any(d.get("id") == DHW and d.get("role") == "sensor" for d in dhw_devices),
            f"dhw_devices={dhw_devices}",
        )

        gateways = {g.get("id") for g in tree.get("gateways", [])}
        ctx.check(
            "sim gateway listed",
            HGI in gateways,
            f"gateways={sorted(gateways)}",
        )

        other_ids = {d.get("id") for d in tree.get("other_devices", [])}
        vent_ids = {f.get("id") for f in tree.get("ventilation", [])}
        ctx.check(
            "FAN is a ventilation system, not an other device",
            FAN in vent_ids and FAN not in other_ids,
            f"ventilation={sorted(vent_ids)}, other={sorted(other_ids)}",
        )

        ctx.check(
            "zone classes and device types advertised",
            bool(tree.get("zone_classes")) and bool(tree.get("zone_device_types")),
            f"classes={len(tree.get('zone_classes') or [])}, "
            f"types={len(tree.get('zone_device_types') or [])}",
        )

        # --- 4b. discovery/devices shape + invariants (read-only) ------------
        ctx.log_section("Recipe 167: discovery/devices invariants")
        try:
            discovery = await self._ws(ctx, {"type": _WS_DISCOVERY})
        except RuntimeError as e:
            discovery = {}
            ctx.check("discovery/devices answers", False, str(e)[:120])
        if discovery:
            devices = discovery.get("devices") or []
            ctx.check(
                "discovery/devices advertises scan state and owner",
                isinstance(discovery.get("scan_enabled"), bool)
                and isinstance(discovery.get("owner"), str)
                and bool(discovery.get("owner")),
                f"scan_enabled={discovery.get('scan_enabled')}, "
                f"owner={discovery.get('owner')}, devices={len(devices)}",
            )
            # Child-id invariant: review-note ids (01:234567_06) are not
            # devices and must never reach the panel's device list.
            child_ids = [
                d.get("device_id") for d in devices if "_" in str(d.get("device_id"))
            ]
            ctx.check(
                "no child ids in discovery/devices",
                not child_ids,
                f"child_ids={child_ids}",
            )
            ctx.check(
                "every device carries in_schema/schema_owner",
                all(
                    isinstance(d.get("in_schema"), bool) and "schema_owner" in d
                    for d in devices
                ),
                f"sample={devices[:1]}",
            )
            accepted = discovery.get("accepted") or {}
            ctx.check(
                "accept-gate payload shape (hgi/controller booleans)",
                isinstance(accepted.get("hgi"), bool)
                and isinstance(accepted.get("controller"), bool),
                f"accepted={accepted}",
            )

        # --- 5. zones/order → layout store + tree order ----------------------
        original_order = indexes  # zones are index-sorted by default
        new_order = list(reversed(original_order))
        try:
            result = await self._ws(
                ctx,
                {
                    "type": _WS_ORDER,
                    "controller_id": CTL,
                    "order": new_order,
                },
            )
            ctx.check(
                "zones/order accepted",
                result.get("order") == new_order,
                f"result={result}",
            )
        except RuntimeError as e:
            ctx.check("zones/order accepted", False, str(e)[:120])
            new_order = []

        if new_order:
            layout_file = self._layout_file()
            saved = wait_for(
                lambda: (
                    layout_file.exists()
                    and new_order
                    == json.loads(layout_file.read_text())
                    .get("data", {})
                    .get("zone_order", {})
                    .get(CTL)
                ),
                timeout=10,
                msg="for the layout store write",
            )
            ctx.check(
                "zone order persisted to .storage",
                saved,
                f"{layout_file}",
            )
            tree = await self._tree(ctx)
            ctx.check(
                "systems/tree reflects saved zone order",
                [z.get("index") for z in _zones(tree, CTL)] == new_order,
                f"order={[z.get('index') for z in _zones(tree, CTL)]}",
            )
            # Restore the original order.
            try:
                await self._ws(
                    ctx,
                    {
                        "type": _WS_ORDER,
                        "controller_id": CTL,
                        "order": original_order,
                    },
                )
            except RuntimeError:
                pass

        # --- 6. zones/add + zones/delete ------------------------------------
        ctx.log_section("Recipe 167: schema writes (zone add/delete)")

        # Reload-evidence probe (ramses_cc issue 1513): a schema write is
        # an external options change and MUST be followed by a real
        # ramses_cc reload — the running system, not just the stored
        # options.  When a stale ``suppress_reload`` credit (leaked by a
        # startup write before the listener was registered) swallows the
        # reload, only this entity-level check notices: the canary never
        # leaves the state machine.  Probe must be available pre-write for
        # the check to discriminate.
        canary = f"sensor.{CTL.replace(':', '_')}_03_heat_demand"
        canary_pre = entity_state(ctx.token, canary)

        try:
            result = await self._ws(
                ctx,
                {
                    "type": _WS_ADD,
                    "controller_id": CTL,
                    "zone_idx": _FREE_ZONE,
                    "zone_class": "radiator_valve",
                },
            )
            zones_now = result.get("schema", {}).get(CTL, {}).get("zones", {})
            ctx.check(
                "zones/add creates a zone in the schema",
                _FREE_ZONE in zones_now,
                f"zones={sorted(zones_now)}",
            )
        except RuntimeError as e:
            ctx.check("zones/add creates a zone in the schema", False, str(e)[:120])

        # Issue 1513 regression check: the write above MUST cause a real
        # reload — the canary entity leaves the state machine or goes
        # unavailable during unload.  Schema-in-.storage checks below pass
        # even when the reload is swallowed, so they cannot catch this.
        # "unknown" is a valid pre-state: the entity exists, so its
        # disappearance still discriminates.  Only skip when the entity
        # is missing/unreadable or already unavailable.
        if canary_pre not in (None, "unavailable", "err"):
            ctx.check(
                "zones/add is followed by a real ramses_cc reload (issue 1513)",
                wait_for_entity_reload_cycle(ctx.token, canary, timeout=25),
                f"canary={canary} pre-write state={canary_pre}",
            )
        else:
            print(
                f"  note: reload-evidence check skipped, canary {canary} "
                f"not available pre-write (state={canary_pre})"
            )

        # Each schema save triggers a ramses_cc reload.  The .storage
        # flush is debounced too, so poll the stored options until the
        # expected content lands rather than reading once.
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        ctx.check(
            "new zone in ramses_cc schema after reload",
            wait_for(
                lambda: _FREE_ZONE in get_schema().get(CTL, {}).get("zones", {}),
                timeout=30,
                msg="for zone 02 to reach .storage",
            ),
            f"zones={sorted(get_schema().get(CTL, {}).get('zones', {}))}",
        )

        try:
            await self._ws(
                ctx,
                {
                    "type": _WS_DELETE,
                    "controller_id": CTL,
                    "zone_idx": _FREE_ZONE,
                },
            )
            deleted = True
        except RuntimeError as e:
            deleted = False
            ctx.check("zones/delete removes the zone", False, str(e)[:120])
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        ctx.check(
            "zone gone from ramses_cc schema after delete",
            deleted
            and wait_for(
                lambda: _FREE_ZONE not in get_schema().get(CTL, {}).get("zones", {}),
                timeout=30,
                msg="for zone 02 to leave .storage",
            ),
            f"zones={sorted(get_schema().get(CTL, {}).get('zones', {}))}",
        )

        # --- 7. zones/assign + zones/remove ----------------------------------
        ctx.log_section("Recipe 167: device moves (assign/remove)")
        try:
            result = await self._ws(
                ctx,
                {
                    "type": _WS_ASSIGN,
                    "device_id": TRV,
                    "device_type": "TRV",
                    "controller_id": CTL,
                    "zone_idx": "04",
                },
            )
            zone04 = (
                result.get("schema", {}).get(CTL, {}).get("zones", {}).get("04", {})
            )
            ctx.check(
                "zones/assign moves the TRV to zone 04",
                TRV in (zone04.get("actuators") or [])
                and TRV
                not in (
                    result.get("schema", {})
                    .get(CTL, {})
                    .get("zones", {})
                    .get("03", {})
                    .get("actuators")
                    or []
                ),
                f"zone04={zone04}",
            )
        except RuntimeError as e:
            ctx.check("zones/assign moves the TRV to zone 04", False, str(e)[:120])
        ctx.wait_for_ramses_cc_reload(timeout=30)

        # The hand-moved device gets a `manual` marker in the tree.
        tree = await self._tree(ctx)
        zone04_devs = _zone(tree, CTL, "04").get("devices", [])
        trv_node = next((d for d in zone04_devs if d.get("id") == TRV), {})
        ctx.check(
            "hand-moved device marked manual in systems/tree",
            trv_node.get("manual") is True,
            f"node={trv_node}",
        )
        # …and the change list records what the hand move changed: the
        # zone, from its origin to where it is now (402).
        zone_change = next(
            (
                c
                for c in (trv_node.get("changes") or [])
                if isinstance(c, dict) and c.get("field") == "zone"
            ),
            {},
        )
        ctx.check(
            "manual change list records the zone move",
            str(zone_change.get("from") or "").endswith("_03")
            and str(zone_change.get("to") or "").endswith("_04"),
            f"changes={trv_node.get('changes')}",
        )

        # While zone 04 holds two actuators, exercise the device display
        # order: reversed must be reflected in the tree.  sort_devices
        # only orders schema actuators (sensor first, learned last), so
        # this two-actuator window is the only observable moment — and
        # layout writes never touch the schema, so no reloads here.
        original_dev_order = [
            d.get("id")
            for d in zone04_devs
            if d.get("role") == "actuator" and not d.get("learned")
        ]
        reversed_dev_order = list(reversed(original_dev_order))
        if len(reversed_dev_order) >= 2:
            try:
                result = await self._ws(
                    ctx,
                    {
                        "type": _WS_DEV_ORDER,
                        "zone_id": f"{CTL}_04",
                        "order": reversed_dev_order,
                    },
                )
                ctx.check(
                    "zones/device_order accepted",
                    result.get("order") == reversed_dev_order,
                    f"result={result}",
                )
            except RuntimeError as e:
                ctx.check("zones/device_order accepted", False, str(e)[:120])
                reversed_dev_order = []
        else:
            ctx.check(
                "zones/device_order accepted",
                False,
                f"zone 04 actuators: {original_dev_order}",
            )
            reversed_dev_order = []
        if reversed_dev_order:
            tree = await self._tree(ctx)
            now = [
                d.get("id")
                for d in _zone(tree, CTL, "04").get("devices", [])
                if d.get("role") == "actuator" and not d.get("learned")
            ]
            ctx.check(
                "systems/tree reflects saved device order",
                now == reversed_dev_order,
                f"devices={now}",
            )
            # Restore the schema order; layout storage survives profile
            # reloads, so residue here would leak into other recipes.
            try:
                await self._ws(
                    ctx,
                    {
                        "type": _WS_DEV_ORDER,
                        "zone_id": f"{CTL}_04",
                        "order": original_dev_order,
                    },
                )
            except RuntimeError:
                pass

        # Move it back where it belongs.
        try:
            result = await self._ws(
                ctx,
                {
                    "type": _WS_ASSIGN,
                    "device_id": TRV,
                    "device_type": "TRV",
                    "controller_id": CTL,
                    "zone_idx": "03",
                },
            )
            zone03 = (
                result.get("schema", {}).get(CTL, {}).get("zones", {}).get("03", {})
            )
            ctx.check(
                "TRV restored to zone 03",
                TRV in (zone03.get("actuators") or []),
                f"zone03={zone03}",
            )
        except RuntimeError as e:
            ctx.check("TRV restored to zone 03", False, str(e)[:120])
        ctx.wait_for_ramses_cc_reload(timeout=30)

        # Back in the zone discovery inferred, the `manual` mark clears
        # itself: the scan engine's zone evidence (or, on an older
        # ramses_cc, the origin captured at the first move) agrees with
        # the schema again.
        tree = await self._tree(ctx)
        zone03_devs = _zone(tree, CTL, "03").get("devices", [])
        trv_node = next((d for d in zone03_devs if d.get("id") == TRV), {})
        ctx.check(
            "manual mark auto-clears once back in its origin zone",
            trv_node.get("manual") is not True,
            f"node={trv_node}",
        )

        # zones/remove orphans the device; assigning puts it back.
        try:
            result = await self._ws(
                ctx,
                {"type": _WS_REMOVE, "device_id": _TRV_2},
            )
            schema_after = result.get("schema", {})
            zone05 = schema_after.get(CTL, {}).get("zones", {}).get("05", {})
            ctx.check(
                "zones/remove takes the device out of its zone",
                _TRV_2 not in (zone05.get("actuators") or [])
                and _TRV_2 in (schema_after.get("orphans_heat") or []),
                f"zone05={zone05}, orphans_heat={schema_after.get('orphans_heat')}",
            )
        except RuntimeError as e:
            ctx.check(
                "zones/remove takes the device out of its zone",
                False,
                str(e)[:120],
            )
        ctx.wait_for_ramses_cc_reload(timeout=30)

        try:
            result = await self._ws(
                ctx,
                {
                    "type": _WS_ASSIGN,
                    "device_id": _TRV_2,
                    "device_type": "TRV",
                    "controller_id": CTL,
                    "zone_idx": "05",
                },
            )
            orphans = result.get("schema", {}).get("orphans_heat") or []
            zone05 = (
                result.get("schema", {}).get(CTL, {}).get("zones", {}).get("05", {})
            )
            ctx.check(
                "re-assign puts the device back (out of orphans)",
                _TRV_2 in (zone05.get("actuators") or []) and _TRV_2 not in orphans,
                f"zone05={zone05}, orphans_heat={orphans}",
            )
        except RuntimeError as e:
            ctx.check(
                "re-assign puts the device back (out of orphans)",
                False,
                str(e)[:120],
            )
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()

        # Net-zero state: the stored schema must look like the start.
        # Poll — the .storage flush lags the last schema write.
        def _baseline() -> bool:
            schema = get_schema()
            zones = schema.get(CTL, {}).get("zones", {})
            return (
                TRV in (zones.get("03", {}).get("actuators") or [])
                and _TRV_2 in (zones.get("05", {}).get("actuators") or [])
                and _FREE_ZONE not in zones
                and _TRV_2 not in (schema.get("orphans_heat") or [])
            )

        ok = wait_for(_baseline, timeout=30, msg="for schema to reach baseline")
        schema = get_schema()
        ctx.check(
            "schema back to sim baseline after all moves",
            ok,
            f"zones={sorted(schema.get(CTL, {}).get('zones', {}))}, "
            f"orphans_heat={schema.get('orphans_heat')}",
        )

        # --- 7b. devices/owner round trip + systems/main ----------------------
        ctx.log_section("Recipe 167: devices/owner + systems/main")
        probe_owner = "rf_ui_probe"
        # Post-378 enforcement: a device can only take the owner of a
        # gateway (or keep its own) — an owner no gateway carries is
        # refused.  The injected baseline makes FOREIGN_OWNER valid:
        # FAR_GW carries it, so owner_choices offers it.
        err = await self._ws_error(
            ctx,
            {"type": _WS_OWNER, "device_id": TRV, "owner": probe_owner},
        )
        ctx.check(
            "devices/owner refuses an owner no gateway carries",
            "owner_not_allowed" in err,
            err[:150],
        )
        # A gateway may take any owner (multi-dwelling tagging)…
        try:
            result = await self._ws(
                ctx,
                {"type": _WS_OWNER, "device_id": FAR_GW, "owner": probe_owner},
            )
            ctx.check(
                "devices/owner tags a foreign gateway with any owner",
                result.get("schema", {}).get(FAR_GW, {}).get("_owner") == probe_owner,
                f"entry={result.get('schema', {}).get(FAR_GW)}",
            )
        except RuntimeError as e:
            ctx.check(
                "devices/owner tags a foreign gateway with any owner",
                False,
                str(e)[:120],
            )
        # …which makes that name a valid owner choice for devices — the
        # real multi-dwelling flow.  Round-trip it onto the TRV.
        try:
            result = await self._ws(
                ctx,
                {"type": _WS_OWNER, "device_id": TRV, "owner": probe_owner},
            )
            ctx.check(
                "devices/owner sets the gateway-proven owner on a device",
                result.get("schema", {}).get(TRV, {}).get("_owner") == probe_owner,
                f"entry={result.get('schema', {}).get(TRV)}",
            )
        except RuntimeError as e:
            ctx.check(
                "devices/owner sets the gateway-proven owner on a device",
                False,
                str(e)[:120],
            )
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        ctx.check(
            "owner write reaches the stored schema",
            wait_for(
                lambda: get_schema().get(TRV, {}).get("_owner") == probe_owner,
                timeout=30,
                msg="for the owner write to reach .storage",
            ),
            f"stored={get_schema().get(TRV)}",
        )
        # Restore both: the TRV to the schema's own owner, the gateway to
        # its injected-baseline owner — the schema returns to what the
        # baseline verify expects, so re-runs can take the fast path.
        for dev, own in ((TRV, "me"), (FAR_GW, FOREIGN_OWNER)):
            try:
                await self._ws(
                    ctx,
                    {"type": _WS_OWNER, "device_id": dev, "owner": own},
                )
            except RuntimeError:
                pass
            ctx.wait_for_ramses_cc_reload(timeout=30)

        # systems/main on the only controller: the canonical full-profile
        # schema carries no main_tcs, so this adds the key — functionally
        # identical for a single-controller system, and the config switch
        # reseeds the canonical schema on the next run anyway.
        try:
            result = await self._ws(
                ctx,
                {"type": _WS_MAIN_TCS, "controller_id": CTL},
            )
            ctx.check(
                "systems/main makes the sim controller the main one",
                result.get("schema", {}).get("main_tcs") == CTL,
                f"main_tcs={result.get('schema', {}).get('main_tcs')}",
            )
        except RuntimeError as e:
            ctx.check(
                "systems/main makes the sim controller the main one",
                False,
                str(e)[:120],
            )
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()

        # --- 8. Negative checks ----------------------------------------------
        ctx.log_section("Recipe 167: invalid requests refused")
        err = await self._ws_error(
            ctx,
            {
                "type": _WS_ADD,
                "controller_id": CTL,
                "zone_idx": "03",
            },
        )
        ctx.check(
            "zones/add on an existing zone refused",
            "zone_exists" in err,
            err[:150],
        )
        err = await self._ws_error(
            ctx,
            {
                "type": _WS_ASSIGN,
                "device_id": TRV,
                "device_type": "TRV",
                "controller_id": "01:999999",
                "zone_idx": "03",
            },
        )
        ctx.check(
            "zones/assign on an unknown controller refused",
            "not_found" in err,
            err[:150],
        )
        err = await self._ws_error(
            ctx,
            {
                "type": _WS_WEAK,
                "device_id": "04:999999",
                "action": "suppress",
            },
        )
        ctx.check(
            "weak_signal on an unknown device refused",
            "not_found" in err,
            err[:150],
        )
        err = await self._ws_error(
            ctx,
            {"type": _WS_OWNER, "device_id": "04:999999", "owner": "me"},
        )
        ctx.check(
            "devices/owner on an unknown device refused",
            "not_found" in err,
            err[:150],
        )
        err = await self._ws_error(
            ctx,
            {"type": _WS_MAIN_TCS, "controller_id": "01:999999"},
        )
        ctx.check(
            "systems/main on an unknown controller refused",
            "not_found" in err,
            err[:150],
        )
        # The sim zones have no name mismatch, so use_name must refuse:
        # it only fires on a mismatch ramses_cc noted (the positive path
        # needs an engineered mismatch — covered by the playback recipe).
        err = await self._ws_error(
            ctx,
            {"type": _WS_USE_NAME, "controller_id": CTL, "zone_idx": "03"},
        )
        ctx.check(
            "zones/use_name refused without a name mismatch",
            "not_found" in err,
            err[:150],
        )

        # --- 9. Disable → panel gone, commands refuse -------------------------
        if was_enabled:
            ctx.log_section(
                "Recipe 167: ramses_rf_ui was already enabled — leaving it on"
            )
            return
        ctx.log_section("Recipe 167: disabling ramses_rf_ui (restore)")
        try:
            _set_features(
                ctx.token,
                extras_entry_id,
                sorted(original_features),
            )
        except RuntimeError as e:
            ctx.check("options flow disables ramses_rf_ui", False, str(e)[:150])
            return
        ctx.refresh_token()

        # The extras reload takes a while; wait until HA answers again
        # before checking the panel is gone (an early check could still
        # see the old panel while the reload has not run).
        wait_for(is_ha_ready, timeout=30, interval=2, msg="for HA after disable")

        async def _panel_gone() -> bool:
            try:
                panels = await self._ws(ctx, {"type": "get_panels"})
            except RuntimeError:
                return False
            return _PANEL_PATH not in panels

        ctx.check(
            "sidebar panel removed after disable",
            await wait_for_async(
                _panel_gone,
                timeout=120,
                floor=60,
                msg="for extras reload (disable)",
            ),
            "ramses-rf still in get_panels",
        )

        # HA keeps websocket handlers registered for commands that were
        # once loaded, but _coordinator_for gates on the layout object:
        # with the feature off every command must refuse.
        err = await self._ws_error(
            ctx,
            {"type": _WS_ORDER, "controller_id": CTL, "order": ["03"]},
        )
        ctx.check(
            "zones/order refuses while the feature is off",
            "not_loaded" in err,
            err[:150],
        )
        err = await self._ws_error(ctx, {"type": _WS_TREE})
        ctx.check(
            "systems/tree refuses while the feature is off",
            "not_loaded" in err,
            err[:150],
        )

        ctx.check(
            "ramses_cc survived the lifecycle",
            is_ramses_cc_loaded(),
            "entry not loaded at the end",
        )
