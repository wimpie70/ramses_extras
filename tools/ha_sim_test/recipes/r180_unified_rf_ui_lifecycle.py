"""Recipe R180: always-on RAMSES RF UI and heating dashboard lifecycle.

End-to-end coverage of the unified UI architecture:

- the ``ramses-rf`` sidebar panel is present without enabling a feature,
  and remains present while Heating Control is switched off;
- ``systems/tree`` exposes the user-switchable feature list, excluding
  the always-on ``default`` and ``ramses_rf_ui`` entries, its enabled
  feature panel-contribution manifests, its ``heating_enabled`` flag
  follows Heating Control, and its schedules module follows the
  schedules part of Heating Control;
- the rendered HA index dynamically contains the dashboard card module
  and dashboard strategy module as their feature/options change;
- the retired monolithic ``ramses-rf-ui-cards.js`` loader never comes
  back.

The recipe uses the real options flow, so every transition also exercises
the confirm step, config-entry update, integration reload and panel/card
re-synchronisation.  It restores the feature selection and heating part
options it found at the start.
"""

from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request
from typing import Any

from ..base import Recipe, RecipeContext
from ..helpers import get_current_instance, ws_send

_WS_TREE = "ramses_extras/ramses_rf_ui/systems/tree"
_PANEL_PATH = "ramses-rf"
_STATIC_URL = "/api/ramses_extras/features/ramses_rf_ui/frontend"
_DEBUGGER_CONTRIBUTION_URL = (
    "/local/ramses_extras/features/ramses_debugger/panel-contribution.js"
)
_HEATING_EXAMPLE_URL = "/local/ramses_extras/features/heating_control/panel-example.js"
_HEATING_SCHEDULES_URL = "/local/ramses_extras/features/heating_control/schedules.js"
_HEATING_SCHEDULE_DATA_URL = (
    "/local/ramses_extras/features/heating_control/schedule-data.js"
)
_FEATURE_DIR = (
    "/config/custom_components/ramses_extras/features/heating_dashboard/"
    "frontend/ramses-rf-ui-dashboard.js"
)
_ALWAYS_ON = {"default", "ramses_rf_ui"}
_PARTS = (
    "heating_control_page",
    "ramses_rf_ui_card",
    "heating_control_dashboard",
    "heating_control_schedules",
)


def _ha_get(token: str, path: str) -> tuple[int, str]:
    """GET a HA URL; return ``(status, text)`` without raising on HTTP."""
    ha_url = get_current_instance().ha_url
    req = urllib.request.Request(
        f"{ha_url}{path}",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        resp = urllib.request.urlopen(req, timeout=15)
        return resp.status, resp.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")
    except TimeoutError, urllib.error.URLError, ConnectionError:
        return 0, ""


def _ha_post(token: str, path: str, data: dict[str, Any]) -> dict[str, Any]:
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


def _config_entry(container: str, domain: str) -> dict[str, Any] | None:
    """Return the config entry for *domain* from ``.storage``."""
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
        timeout=15,
    )
    if result.returncode != 0:
        return None
    for entry in json.loads(result.stdout)["data"]["entries"]:
        if entry["domain"] == domain:
            return entry
    return None


def _features_of(entry: dict[str, Any]) -> dict[str, bool]:
    """Return the stored enabled-feature mapping as booleans."""
    features = (entry.get("data") or {}).get("enabled_features") or {}
    return {str(key): bool(value) for key, value in features.items()}


def _selected_features(features: dict[str, bool]) -> set[str]:
    """Return the user-selectable features currently switched on."""
    return {
        feature
        for feature, enabled in features.items()
        if enabled and feature not in _ALWAYS_ON
    }


def _set_features(
    token: str,
    entry_id: str,
    features: set[str],
    heating_parts: dict[str, bool] | None = None,
) -> dict[str, Any]:
    """Drive the real options flow to select features and heating parts."""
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

    user_input: dict[str, Any] = {"features": sorted(features)}
    if heating_parts is not None:
        user_input["heating_control"] = heating_parts
    step = _ha_post(
        token,
        f"/api/config/config_entries/options/flow/{flow_id}",
        user_input,
    )
    for _ in range(6):
        if step.get("type") in ("menu", "create_entry"):
            return step
        if step.get("step_id") == "confirm":
            step = _ha_post(
                token,
                f"/api/config/config_entries/options/flow/{flow_id}",
                {},
            )
            continue
        if step.get("step_id") == "device_simulator_warning":
            step = _ha_post(
                token,
                f"/api/config/config_entries/options/flow/{flow_id}",
                {"acknowledge": True, "action": "proceed"},
            )
            continue
        raise RuntimeError(f"unexpected options flow step: {step}")
    raise RuntimeError(f"options flow did not finish: {step}")


def _set_heating_parts_direct(
    token: str,
    entry_id: str,
    heating_parts: dict[str, bool],
) -> dict[str, Any]:
    """Drive the feature's own options menu (no confirm step)."""
    flow = _ha_post(
        token,
        "/api/config/config_entries/options/flow",
        {"handler": entry_id},
    )
    flow_id = flow["flow_id"]
    step = _ha_post(
        token,
        f"/api/config/config_entries/options/flow/{flow_id}",
        {"next_step_id": "feature_heating_control"},
    )
    if step.get("step_id") != "feature_heating_control":
        raise RuntimeError(f"expected heating settings, got {step}")
    step = _ha_post(
        token,
        f"/api/config/config_entries/options/flow/{flow_id}",
        heating_parts,
    )
    if step.get("type") != "menu":
        raise RuntimeError(f"heating settings did not save: {step}")
    return step


def _module_state(token: str) -> dict[str, bool]:
    """Return which RAMSES RF UI modules the rendered index loads."""
    status, html = _ha_get(token, f"/{_PANEL_PATH}")
    return {
        "status_ok": status == 200,
        "icons": "ramses-rf-ui-icons.js" in html,
        "card": "ramses-rf-ui-card.js" in html,
        "dashboard": "ramses-rf-ui-dashboard.js" in html,
        "old_cards": "ramses-rf-ui-cards.js" in html,
    }


def _parts(entry: dict[str, Any]) -> dict[str, bool]:
    """Return the heating part options, using their default of True."""
    options = entry.get("options") or {}
    return {part: bool(options.get(part, True)) for part in _PARTS}


class R180UnifiedRfUiLifecycle(Recipe):
    """Always-on panel plus dynamic heating card/dashboard coverage."""

    id = "R180"
    seq = 1800
    title = "always-on RAMSES RF UI and heating dashboard lifecycle"
    tags = ("ramses_rf_ui", "heating_control", "options_flow")

    async def _ws(self, ctx: RecipeContext, msg: dict[str, Any]) -> dict[str, Any]:
        """Send a websocket command with a token refresh after reloads."""
        return await ws_send(
            ctx.token,
            msg,
            refresh_token=lambda: ctx.refresh_token(),
        )

    def _modules_are(
        self,
        ctx: RecipeContext,
        *,
        card: bool,
        dashboard: bool,
    ) -> bool:
        """Return whether the rendered index has the wanted modules."""
        state = _module_state(ctx.token)
        return (
            state["status_ok"]
            and state["icons"]
            and state["card"] is card
            and state["dashboard"] is dashboard
            and not state["old_cards"]
        )

    def _wait_modules(
        self,
        ctx: RecipeContext,
        *,
        card: bool,
        dashboard: bool,
        label: str,
    ) -> bool:
        """Wait for the rendered index to match a card/dashboard state."""
        return ctx.wait_for(
            lambda: self._modules_are(ctx, card=card, dashboard=dashboard),
            timeout=60,
            interval=1,
            msg=f"for rendered modules: {label}",
            floor=8.0,
        )

    async def _check_tree_features(
        self,
        ctx: RecipeContext,
        heating_enabled: bool,
        schedules: bool = True,
    ) -> None:
        """Check the feature metadata and heating values in systems/tree."""
        tree = await self._ws(ctx, {"type": _WS_TREE})
        features = {item.get("id"): item for item in tree.get("features", [])}
        ctx.check(
            "always-on features are not offered as user switches",
            "default" not in features and "ramses_rf_ui" not in features,
            f"features={sorted(features)}",
        )
        heating = features.get("heating_control") or {}
        ctx.check(
            "systems/tree reports Heating Control state",
            heating.get("enabled") is heating_enabled,
            f"heating_control={heating}",
        )
        ctx.check(
            "systems/tree heating_enabled follows Heating Control",
            tree.get("heating_enabled") is heating_enabled,
            f"heating_enabled={tree.get('heating_enabled')}",
        )
        expected_schedules = (
            {"feature_id": "heating_control", "module": "schedules.js"}
            if heating_enabled and schedules
            else None
        )
        ctx.check(
            "systems/tree schedules module follows the schedules part",
            tree.get("schedules") == expected_schedules,
            f"schedules={tree.get('schedules')}",
        )
        debugger = features.get("ramses_debugger") or {}
        debugger_enabled = bool(debugger.get("enabled"))
        manifests = tree.get("panel_contributions") or []
        debugger_manifest = any(
            item.get("feature_id") == "ramses_debugger" for item in manifests
        )
        ctx.check(
            "systems/tree panel contributions follow enabled features",
            debugger_manifest is debugger_enabled,
            f"debugger enabled={debugger_enabled}, manifests={manifests}",
        )
        examples = {
            item.get("feature_id"): item for item in tree.get("panel_examples") or []
        }
        heating_example = examples.get("heating_control") or {}
        humidity_example = examples.get("humidity_control") or {}
        simulator_example = examples.get("device_simulator") or {}
        ctx.check(
            "systems/tree exposes feature-owned panel examples",
            heating_example.get("module") == "panel-example.js"
            and heating_example.get("order") == 10
            and humidity_example.get("requires_fan") is True
            and "ventilation_control" in humidity_example
            and simulator_example.get("turn_on_in_settings") is True,
            f"panel_examples={tree.get('panel_examples')}",
        )

    def _check_panel(self, ctx: RecipeContext, panels: dict[str, Any]) -> None:
        """Check that the unified sidebar panel is present and admin-only."""
        panel = panels.get(_PANEL_PATH) or {}
        ctx.check(
            "unified sidebar panel is registered",
            bool(panel),
            f"panels={sorted(panels)}",
        )
        ctx.check(
            "unified sidebar panel is admin-only",
            panel.get("require_admin") is True,
            f"require_admin={panel.get('require_admin')}",
        )

    async def _apply(
        self,
        ctx: RecipeContext,
        entry_id: str,
        selected: set[str],
        parts: dict[str, bool] | None,
    ) -> bool:
        """Apply an options-flow change, recording rather than raising."""
        try:
            _set_features(ctx.token, entry_id, selected, parts)
        except RuntimeError as err:
            ctx.check(
                "options flow accepts the requested change",
                False,
                str(err)[:150],
            )
            return False
        ctx.check("options flow accepts the requested change", True)
        ctx.refresh_token()
        return True

    async def run(self, ctx: RecipeContext) -> None:
        """Run the always-on panel and dynamic heating module lifecycle."""
        ctx.log_section("Recipe 180: unified RAMSES RF UI lifecycle")
        inst = get_current_instance()

        deployed = (
            subprocess.run(
                ["docker", "exec", inst.name, "test", "-f", _FEATURE_DIR],
                capture_output=True,
                timeout=10,
            ).returncode
            == 0
        )
        ctx.check(
            "unified RAMSES RF UI frontend deployed on ha-sim",
            deployed,
            "deploy the PR checkout to custom_components first",
        )
        if not deployed:
            return

        entry = _config_entry(inst.name, "ramses_extras")
        if entry is None:
            ctx.check("ramses_extras config entry found", False, "no entry")
            return
        entry_id = entry["entry_id"]
        original_features = _features_of(entry)
        original_selected = _selected_features(original_features)
        original_parts = _parts(entry)

        ctx.check(
            "always-on entries are stored enabled",
            original_features.get("default") is True
            and original_features.get("ramses_rf_ui") is True,
            f"enabled_features={original_features}",
        )
        ctx.check(
            "Heating Control migration key exists",
            "heating_control" in original_features,
            f"enabled_features={sorted(original_features)}",
        )

        status, panel_js = _ha_get(
            ctx.token,
            f"{_STATIC_URL}/ramses-extras-panel.js",
        )
        ctx.check(
            "unified panel module is served",
            status == 200 and "ramses-extras-panel" in panel_js,
            f"HTTP {status}, {len(panel_js)} bytes",
        )
        status, contribution_js = _ha_get(ctx.token, _DEBUGGER_CONTRIBUTION_URL)
        ctx.check(
            "debugger panel contribution module is deployed",
            status == 200 and "createPanelContribution" in contribution_js,
            f"HTTP {status}, {len(contribution_js)} bytes",
        )
        status, example_js = _ha_get(ctx.token, _HEATING_EXAMPLE_URL)
        ctx.check(
            "feature-owned overview example module is deployed",
            status == 200 and "createOverviewExample" in example_js,
            f"HTTP {status}, {len(example_js)} bytes",
        )
        status, schedules_js = _ha_get(ctx.token, _HEATING_SCHEDULES_URL)
        ctx.check(
            "feature-owned schedules module is deployed",
            status == 200 and "createSchedules" in schedules_js,
            f"HTTP {status}, {len(schedules_js)} bytes",
        )
        status, schedule_data_js = _ha_get(ctx.token, _HEATING_SCHEDULE_DATA_URL)
        ctx.check(
            "feature-owned schedule data module is deployed",
            status == 200 and "writeSchedule" in schedule_data_js,
            f"HTTP {status}, {len(schedule_data_js)} bytes",
        )

        restore_parts: dict[str, bool] | None = original_parts
        try:
            # Normalize to the fully-on state first.  Normally migration has
            # already put the sim there, so this submits no change at all.
            baseline_selected = set(original_selected)
            baseline_selected.add("heating_control")
            baseline_parts = dict.fromkeys(_PARTS, True)
            if (
                not original_features.get("heating_control")
                or original_parts != baseline_parts
            ):
                await self._apply(
                    ctx,
                    entry_id,
                    baseline_selected,
                    baseline_parts,
                )

            ctx.log_section("Recipe 180: fully enabled baseline")
            if not self._wait_modules(
                ctx,
                card=True,
                dashboard=True,
                label="card and dashboard on",
            ):
                ctx.check(
                    "index loads card and dashboard modules when fully on",
                    False,
                    f"state={_module_state(ctx.token)}",
                )
            else:
                ctx.check(
                    "index loads card and dashboard modules when fully on",
                    True,
                )

            panels = await self._ws(ctx, {"type": "get_panels"})
            self._check_panel(ctx, panels)
            await self._check_tree_features(ctx, True)

            ctx.log_section("Recipe 180: schedules option off")
            parts = dict(baseline_parts)
            parts["heating_control_schedules"] = False
            if await self._apply(ctx, entry_id, baseline_selected, parts):
                ctx.check(
                    "card and dashboard modules stay when schedules are off",
                    self._wait_modules(
                        ctx,
                        card=True,
                        dashboard=True,
                        label="schedules off",
                    ),
                    f"state={_module_state(ctx.token)}",
                )
                await self._check_tree_features(ctx, True, schedules=False)

            ctx.log_section("Recipe 180: dashboard option off")
            parts = dict(baseline_parts)
            parts["heating_control_dashboard"] = False
            if await self._apply(ctx, entry_id, baseline_selected, parts):
                ctx.check(
                    "index drops only the dashboard strategy module",
                    self._wait_modules(
                        ctx,
                        card=True,
                        dashboard=False,
                        label="dashboard off",
                    ),
                    f"state={_module_state(ctx.token)}",
                )
                await self._check_tree_features(ctx, True)

            ctx.log_section("Recipe 180: card and dashboard options off")
            parts["ramses_rf_ui_card"] = False
            if await self._apply(ctx, entry_id, baseline_selected, parts):
                ctx.check(
                    "index drops card and dashboard modules",
                    self._wait_modules(
                        ctx,
                        card=False,
                        dashboard=False,
                        label="card and dashboard off",
                    ),
                    f"state={_module_state(ctx.token)}",
                )
                panels = await self._ws(ctx, {"type": "get_panels"})
                self._check_panel(ctx, panels)
                await self._check_tree_features(ctx, True)

            ctx.log_section("Recipe 180: feature's own settings menu")
            direct_parts = dict(baseline_parts)
            direct_parts["heating_control_dashboard"] = False
            try:
                _set_heating_parts_direct(
                    ctx.token,
                    entry_id,
                    direct_parts,
                )
            except RuntimeError as err:
                ctx.check(
                    "feature heating settings accept the change",
                    False,
                    str(err)[:150],
                )
            else:
                ctx.check("feature heating settings accept the change", True)
                ctx.refresh_token()
                ctx.check(
                    "feature settings restore only the card module",
                    self._wait_modules(
                        ctx,
                        card=True,
                        dashboard=False,
                        label="card on from feature settings",
                    ),
                    f"state={_module_state(ctx.token)}",
                )

            ctx.log_section("Recipe 180: Heating Control feature off")
            without_heating = set(baseline_selected)
            without_heating.discard("heating_control")
            if await self._apply(ctx, entry_id, without_heating, None):
                ctx.check(
                    "Heating Control off removes dashboard modules",
                    self._wait_modules(
                        ctx,
                        card=False,
                        dashboard=False,
                        label="heating feature off",
                    ),
                    f"state={_module_state(ctx.token)}",
                )
                panels = await self._ws(ctx, {"type": "get_panels"})
                self._check_panel(ctx, panels)
                await self._check_tree_features(ctx, False)

            ctx.log_section("Recipe 180: Heating Control restored")
            if await self._apply(ctx, entry_id, baseline_selected, baseline_parts):
                ctx.check(
                    "index reloads card and dashboard modules when restored",
                    self._wait_modules(
                        ctx,
                        card=True,
                        dashboard=True,
                        label="heating restored",
                    ),
                    f"state={_module_state(ctx.token)}",
                )
                await self._check_tree_features(ctx, True)
        finally:
            # Return the sim to the exact high-level feature selection and
            # heating part switches the recipe found.  This matters when the
            # recipe is inserted into a full-suite run.
            try:
                _set_features(
                    ctx.token,
                    entry_id,
                    original_selected,
                    restore_parts,
                )
                ctx.refresh_token()
            except (KeyError, RuntimeError, urllib.error.URLError) as err:
                ctx.check(
                    "original feature state restored",
                    False,
                    str(err)[:150],
                )
            else:
                ctx.check("original feature state restored", True)
