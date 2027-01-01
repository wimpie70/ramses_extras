"""Recipe R176: ventilation systems in the ramses_rf_ui systems tree.

End-to-end coverage of the combined heat + HVAC tree on the mixed
profile (controller ``01:150000`` with zones ``03``-``08`` and DHW, plus
the Orcon-style FAN ``32:150000`` with its REM ``37:170000`` and CO2
``37:120000``):

- ``systems/tree`` carries a ``ventilation`` list next to ``systems``:
  the sim fan as a system of its own, with ``remotes`` and ``sensors``
  children from the schema lists, its entity ids, an ``areas`` list and
  the arbiter ``control`` key. The feature-owned ``ventilation_card``
  manifest is present exactly while a detailed fan card feature is enabled.
- The fan and its placed remotes/sensors no longer surface under
  ``other_devices`` — a device in a ventilation system is not a loose
  end of the heating view (issue 416).
- The heating side is unchanged: the controller, its zones and the DHW
  are where they were — the two domains share one tree.
- The served frontend is the ventilation-capable build: the static
  ``ramses-rf-ui-home.js`` exports the Ventilation tab renderer.

The recipe is read-only: it verifies the mixed baseline like R167 and
reloads it only when another recipe left a different schema behind.

Note: like R167 this needs the ramses_rf_ui feature deployed on ha-sim
and enabled (it enables the feature itself when it is off, and leaves
that as it was).
"""

from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request

from ..base import Recipe, RecipeContext
from ..const import CO2, CTL, FAN, REM
from ..helpers import (
    get_current_instance,
    get_schema,
    load_profile_yaml,
    wait_for_async,
    ws_send,
)
from ..profile import mixed_yaml

_FEATURE_DIR = (
    "/config/custom_components/ramses_extras/features/ramses_rf_ui/__init__.py"
)
_WS_TREE = "ramses_extras/ramses_rf_ui/systems/tree"
_STATIC_URL = "/api/ramses_extras/features/ramses_rf_ui/frontend"
_PANEL_PATH = "ramses-rf"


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


def _set_features(token: str, entry_id: str, features: list[str]) -> dict:
    """Drive the extras options flow to select *features*."""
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
    for _ in range(4):
        if step.get("type") in ("menu", "create_entry"):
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


class R176VentilationSystemsTree(Recipe):
    id = "R176"
    seq = 1760
    title = "ventilation systems in the ramses_rf_ui systems tree"
    tags = ("ramses_rf_ui", "ventilation", "schema")

    async def _ws(self, ctx: RecipeContext, msg: dict) -> dict:
        """ws_send with an auto-refreshed token (reloads drop tokens)."""
        return await ws_send(ctx.token, msg, refresh_token=lambda: ctx.refresh_token())

    async def run(self, ctx: RecipeContext) -> None:
        ctx.log_section("Recipe 176: ventilation systems in the tree")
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
            "deploy the checkout to custom_components first",
        )
        if not deployed:
            return

        # --- 1b. Baseline: the mixed profile ------------------------------
        want_zones = {"03", "04", "05", "06", "07", "08"}
        have = set(((get_schema().get(CTL) or {}).get("zones") or {}).keys())
        have_fan = isinstance(get_schema().get(FAN), dict)
        if not want_zones <= have or not have_fan:
            print(
                f"  mixed baseline missing (zones: {sorted(have) or 'none'},"
                f" fan: {have_fan}) — reloading mixed..."
            )
            await load_profile_yaml(
                ctx.token,
                mixed_yaml(),
                refresh_token=lambda: ctx.refresh_token(),
            )

            async def _baseline_ready() -> bool:
                zones = (get_schema().get(CTL) or {}).get("zones") or {}
                return want_zones <= set(zones) and isinstance(
                    get_schema().get(FAN), dict
                )

            if not await wait_for_async(
                _baseline_ready, timeout=90, msg="for mixed baseline"
            ):
                ctx.check(
                    "mixed baseline restored",
                    False,
                    f"schema keys: {sorted(get_schema())}",
                )
                return

        # --- 1c. The feature runs ------------------------------------------
        extras_entry = _config_entry(inst.name, "ramses_extras")
        if extras_entry is None:
            ctx.check("ramses_extras config entry found", False, "no entry")
            return
        features = (extras_entry.get("data") or {}).get("enabled_features") or {}
        enabled = {k for k, v in features.items() if v and k != "default"}
        if "ramses_rf_ui" not in enabled:
            print("  Enabling ramses_rf_ui via the options flow...")
            try:
                _set_features(
                    ctx.token,
                    extras_entry["entry_id"],
                    sorted(enabled | {"ramses_rf_ui"}),
                )
            except RuntimeError as e:
                ctx.check("options flow enables ramses_rf_ui", False, str(e)[:150])
                return
            ctx.refresh_token()

            async def _panel_up() -> bool:
                try:
                    panels = await self._ws(ctx, {"type": "get_panels"})
                except RuntimeError:
                    return False
                return _PANEL_PATH in panels

            if not await wait_for_async(
                _panel_up, timeout=120, floor=60, msg="for extras reload + panel"
            ):
                ctx.check("sidebar panel up", False, "ramses-rf not in get_panels")
                return

        # --- 2. The served frontend is the ventilation build ---------------
        status, body = _ha_get(ctx.token, f"{_STATIC_URL}/ramses-rf-ui-home.js")
        ctx.check(
            "frontend serves the ventilation renderer",
            status == 200 and b"renderVentilation" in body,
            f"HTTP {status}, {len(body)} bytes",
        )

        # --- 3. systems/tree: the fan is a system of its own ----------------
        tree = await self._ws(ctx, {"type": _WS_TREE})
        ventilation = {f.get("id"): f for f in tree.get("ventilation", [])}
        fan = ventilation.get(FAN)
        ctx.check(
            "the sim fan is a ventilation system",
            fan is not None,
            f"ventilation={sorted(ventilation)}",
        )
        if not fan:
            return

        ctx.check(
            "fan node carries type, acceptance and entity ids",
            fan.get("type") == "FAN"
            and fan.get("accepted") is True
            and isinstance(fan.get("entities"), list),
            f"type={fan.get('type')}, accepted={fan.get('accepted')}, "
            f"entities={len(fan.get('entities') or [])}",
        )

        remotes = {r.get("id"): r for r in fan.get("remotes", [])}
        sensors = {s.get("id"): s for s in fan.get("sensors", [])}
        ctx.check(
            "the schema remotes and sensors are the fan's children",
            REM in remotes and CO2 in sensors,
            f"remotes={sorted(remotes)}, sensors={sorted(sensors)}",
        )

        ctx.check(
            "areas list and control key present",
            isinstance(fan.get("areas"), list) and "control" in fan,
            f"areas={fan.get('areas')}, control={fan.get('control')}",
        )

        card = tree.get("ventilation_card")
        features = {f.get("id"): f for f in tree.get("features", [])}
        card_feature = features.get("hvac_fan_card") or {}
        card_expected = bool(card_feature.get("enabled"))
        card_valid = (
            isinstance(card, dict)
            and card.get("feature_id") == "hvac_fan_card"
            and isinstance(card.get("element"), str)
            and isinstance(card.get("module"), str)
        )
        ctx.check(
            "feature-owned ventilation card manifest follows its feature",
            card_valid if card_expected else card is None,
            f"enabled={card_expected}, card={card}",
        )

        # --- 4. Nothing ventilation-shaped is a loose end any more ----------
        other_ids = {d.get("id") for d in tree.get("other_devices", [])}
        ctx.check(
            "fan, remote and CO2 sensor are out of other_devices",
            not ({FAN, REM, CO2} & other_ids),
            f"other={sorted(other_ids)}",
        )

        # --- 5. The heating side is unchanged --------------------------------
        systems = {s.get("id"): s for s in tree.get("systems", [])}
        zones = (systems.get(CTL) or {}).get("zones", [])
        indexes = {z.get("index") for z in zones}
        dhw = (systems.get(CTL) or {}).get("dhw")
        ctx.check(
            "the heating system is still whole",
            want_zones <= indexes and dhw is not None,
            f"zones={sorted(indexes)}, dhw={'yes' if dhw else 'no'}",
        )
