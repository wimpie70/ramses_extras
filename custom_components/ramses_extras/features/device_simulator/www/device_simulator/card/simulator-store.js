/**
 * Shared Device Simulator state and backend controller.
 *
 * This feature-local store owns simulator state, websocket calls and
 * subscriptions. The standalone wrapper and the thin section cards subscribe
 * to it, so opening another simulator section does not duplicate backend
 * traffic or discard running UI state.
 */

import {
  SCENARIO_MANUAL_DEVICE,
  SCENARIO_PROFILE_EMISSIONS,
  SCENARIO_LOAD_PROFILE,
  SCENARIO_DEVICE_PLAYBACK,
  LOADER_DRAFT_KEY,
  MESSAGE_HISTORY_LIMIT,
} from "./constants.js";

/** Time in which a closing section may be replaced by the next section. */
export const SIMULATOR_STOP_GRACE_MS = 2000;

export class DeviceSimulatorStore {
  constructor() {
    this._profiles = [];
    this._devices = [];
    this._scenarioRegistry = {};
    this._scenarioSchemas = {};
    this._runningScenarios = [];
    this._autoAnswer = true;
    this._answerUnknownDevices = false;
    this._preserveState = true;
    this._rfEnforceKnownList = false;
    this._rfKnownListEnabled = false;
    this._emissionsActive = false;
    this._events = [];
    this._stats = { rx: 0, tx: 0, devices: 0, active: 0 };
    this._profileReload = {};
    this._profilePreloadSchema = {};
    this._profileResetCache = {};
    this._profileEavesdrop = {};
    this._profileSkipHydrate = {};
    this._profileClearLog = {};
    this._profileClearDiscovery = {};
    this._profileAutoAnswer = {};
    this._tab = "profiles";
    this._newCodeInput = {};
    this._profileReload = {};
    this._profilePreloadSchema = {};
    this._profileResetCache = {};
    this._profileEavesdrop = {};
    this._profileSkipHydrate = {};
    this._profileClearLog = {};
    this._profileClearDiscovery = {};
    this._profileNotice = null;
    this._scenarioParams = {};
    this._deviceSubscription = null;
    this._subscriptionGeneration = 0;
    this._connectGeneration = -1;
    this._activeProfile = null;
    this._activeProfileYaml = null;
    this._activeProfileTimeoutScale = null;
    this._loaderActiveProfileSnapshot = null;
    this._activeProfileKnownList = null;
    this._activeProfileSchema = null;
    this._activeProfileZones = [];
    this._runningMetadata = {};
    this._profileDeviceSummary = [];
    this._profileDeviceCounts = null;
    this._autonomousSpeed = 1.0;
    this._pendingSpeed = 1.0;
    this._speedSaving = false;
    this._deviceMsgPreviews = {};
    this._profileZoneMembership = {};
    this._msgSubscription = null;
    this._savedPlaybacks = [];
    this._playbackSelection = null;
    this._playbackImportDraft = { log_content: "", name: "" };
    this._playbackSaving = false;
    this._playbackInterMsgDelay = "";
    this._playbackSkipAnswers = false;
    this._scenarioSubscription = null;
    this._playbackSearchQuery = "";
    this._selectedScenarioId = null;
    this._ready = false;
    this._silencingInProgress = false;
    this._simReadyPromise = null;
    this._heartbeatTimeoutScale = 1.0;
    this._pendingHeartbeatTimeoutScale = 1.0;
    this._heartbeatScaleSaving = false;
    this._loaderTimeoutScale = 1.0;

    this._loadLoaderDraft();
    this._loadSelectedScenario();
  }

  _loadSelectedScenario() {
    try {
      const stored = window.localStorage.getItem("ramsesExtras.deviceSimulator.selectedScenario");
      if (stored) {
        this._selectedScenarioId = stored;
      }
    } catch {
      // ignore
    }
  }

  _normalizeDeviceId(deviceId) {
    if (typeof deviceId !== "string") {
      return deviceId;
    }
    const trimmed = deviceId.trim().toUpperCase();
    if (!trimmed.includes(":")) {
      return trimmed;
    }
    if (!trimmed.includes("_")) {
      return trimmed;
    }
    const [base] = trimmed.split("_");
    return base && base.includes(":") ? base : trimmed;
  }

  _updateDeviceEntities(deviceId, entities) {
    if (!deviceId || !Array.isArray(entities) || !Array.isArray(this._devices)) {
      return false;
    }

    const normalizedId = this._normalizeDeviceId(deviceId);
    let changed = false;

    this._devices = this._devices.map((device) => {
      const candidateSource =
        typeof device.id === "string"
          ? device.id
          : typeof device.device_id === "string"
            ? device.device_id
            : null;
      const candidateId = this._normalizeDeviceId(candidateSource);

      if (!candidateId || candidateId !== normalizedId) {
        return device;
      }

      changed = true;
      return {
        ...device,
        entities,
      };
    });

    if (changed) {
      this._scheduleRender();
    }

    return changed;
  }

  _setSelectedScenario(scenarioId) {
    this._selectedScenarioId = scenarioId || null;
    try {
      if (scenarioId) {
        window.localStorage.setItem("ramsesExtras.deviceSimulator.selectedScenario", scenarioId);
      } else {
        window.localStorage.removeItem("ramsesExtras.deviceSimulator.selectedScenario");
      }
    } catch {
      // ignore
    }
    this._scheduleRender();
  }

  _runSelectedScenario() {
    const id = this._selectedScenarioId;
    if (!id) return;
    if (id === SCENARIO_DEVICE_PLAYBACK) {
      const conv = this._playbackSelection
        || (this._savedPlaybacks && this._savedPlaybacks[0] && this._savedPlaybacks[0].id)
        || null;
      if (!conv) return;
      void this._startSavedPlayback(conv);
      return;
    }
    void this._startScenario(id);
  }

  _pauseSelectedScenario() {
    const id = this._selectedScenarioId;
    if (!id) return;
    void this._pauseScenario(id);
  }

  _resumeSelectedScenario() {
    const id = this._selectedScenarioId;
    if (!id) return;
    void this._resumeScenario(id);
  }

  _stopSelectedScenario() {
    const id = this._selectedScenarioId;
    if (!id) return;
    void this._stopScenario(id);
  }

  _getScenarioFieldMeta(scenarioId, key) {
    const schema = this._scenarioSchemas[scenarioId] || [];
    return schema.find((field) => field.key === key) || null;
  }

  _getDynamicOptions(source) {
    if (!source) {
      return [];
    }

    if (source === "zones") {
      return (this._activeProfileZones || []).map((zone) => ({
        value: zone.id,
        label: `${zone.label || zone.zone_id}${zone.sensor ? ` · sensor ${zone.sensor}` : ""}`,
      }));
    }

    return [];
  }

  async _onConnected() {
    const generation = this._subscriptionGeneration;
    if (
      this._connectPromise &&
      this._connectGeneration === generation
    ) {
      return this._connectPromise;
    }

    this._connectGeneration = generation;
    const connectPromise = (async () => {
      const ready = await this._waitForSimulatorReady();
      if (
        !ready ||
        !this._active ||
        generation !== this._subscriptionGeneration
      ) {
        return;
      }

      this._fetchData();
      void this._fetchRfConfig();
      this._subscribeToDevices();
      this._subscribeToScenarios();
      this._subscribeToEntities();
      if (this._tab === "devices") {
        void this._subscribeToMessageEvents();
      }
    })();
    this._connectPromise = connectPromise;
    try {
      return await connectPromise;
    } finally {
      if (this._connectPromise === connectPromise) {
        this._connectPromise = null;
      }
    }
  }

  _onDisconnected() {
    this._subscriptionGeneration += 1;
    if (this._deviceSubscription) {
      try {
        this._deviceSubscription();
      } catch (err) {
        // eslint-disable-next-line no-console
        console.warn("Device Simulator: failed to unsubscribe", err);
      }
      this._deviceSubscription = null;
    }

    if (this._msgSubscription) {
      try {
        this._msgSubscription();
      } catch (err) {
        // eslint-disable-next-line no-console
        console.warn("Device Simulator: failed to unsubscribe from message events", err);
      }
      this._msgSubscription = null;
    }

    if (this._scenarioSubscription) {
      try {
        this._scenarioSubscription();
      } catch (err) {
        // eslint-disable-next-line no-console
        console.warn("Device Simulator: failed to unsubscribe from scenarios", err);
      }
      this._scenarioSubscription = null;
    }

    if (this._entitySubscription) {
      try {
        this._entitySubscription();
      } catch (err) {
        // eslint-disable-next-line no-console
        console.warn("Device Simulator: failed to unsubscribe from entities", err);
      }
      this._entitySubscription = null;
    }
  }

  async _waitForSimulatorReady({ maxWaitMs = 45000, pollIntervalMs = 750 } = {}) {
    if (this._ready) {
      return true;
    }

    if (this._simReadyPromise) {
      return this._simReadyPromise;
    }

    this._simReadyPromise = (async () => {
      const started = Date.now();
      while (this._active) {
        if (!this._hass || !this._hass.connection) {
          await new Promise((resolve) => setTimeout(resolve, 500));
          continue;
        }

        try {
          const result = await this._hass.callWS({
            type: "ramses_extras/device_simulator/get_status",
          });
          if (result?.ready) {
            this._ready = true;
            this._simReadyPromise = null;
            return true;
          }
        } catch (err) {
          const code = err?.code || err?.error?.code;
          const shouldRetry =
            code === "unknown_command" ||
            code === "not_found" ||
            String(err?.message || "").toLowerCase().includes("unknown command");
          if (!shouldRetry) {
            // eslint-disable-next-line no-console
            console.warn("DeviceSimulatorCard: status probe failed", err);
          }
        }

        if (maxWaitMs && Date.now() - started >= maxWaitMs) {
          break;
        }

        await new Promise((resolve) => setTimeout(resolve, pollIntervalMs));
      }

      this._simReadyPromise = null;
      return false;
    })();

    return this._simReadyPromise;
  }

  // ========== DATA FETCHING ==========

  async _fetchActiveProfileYaml(profileName) {
    if (!this._hass) return;
    const targetProfile = profileName || this._activeProfile;
    if (!targetProfile) return;
    try {
      const result = await this._hass.callWS({
        type: "ramses_extras/device_simulator/get_profile_yaml",
        profile: targetProfile,
      });
      if (result?.profile !== this._activeProfile) return;
      const current = this._scenarioParams[SCENARIO_LOAD_PROFILE] || {};
      const nextSpeed = result.timeout_scale ?? this._loaderTimeoutScale ?? 1.0;
      this._scenarioParams = {
        ...this._scenarioParams,
        [SCENARIO_LOAD_PROFILE]: {
          ...current,
          profile_name: result.profile,
          profile_yaml: result.yaml,
          speed: current.speed ?? nextSpeed,
        },
      };
      this._activeProfileYaml = result.yaml;
      this._loaderTimeoutScale = current.speed ?? nextSpeed;
      this._loaderActiveProfileSnapshot = result.profile;
      this._persistLoaderDraft();
      this._scheduleRender();
    } catch (error) {
      // eslint-disable-next-line no-console
      console.warn("DeviceSimulatorCard: failed to fetch profile YAML", error);
    }
  }

  async _fetchData() {
    if (!this._hass) return;
    // Debounce: if a fetch is already in-flight, don't start another.
    // This prevents flooding HA with get_status calls when many device
    // update events fire in rapid succession (e.g. during test runs).
    if (this._fetchInFlight) {
      this._fetchPending = true;
      return;
    }
    this._fetchInFlight = true;
    if (!this._ready) {
      await this._waitForSimulatorReady();
      if (!this._ready) {
        this._fetchInFlight = false;
        return;
      }
    }
    try {
      const result = await this._hass.callWS({
        type: "ramses_extras/device_simulator/get_status",
      });
      // Only fetch RF config if not already cached
      if (this._rfEnforceKnownList === undefined || this._rfKnownListEnabled === undefined) {
        await this._fetchRfConfig();
      }
      const profileSummary = Array.isArray(result.profile_device_summary)
        ? result.profile_device_summary
        : [];
      const zoneMembership = result.profile_zone_membership || {};
      const devices = Array.isArray(result.devices) ? result.devices : [];
      const mergedDevices = [...devices];
      const existingIds = new Set(mergedDevices.map((d) => d.id));
      if (profileSummary.length) {
        for (const entry of profileSummary) {
          if (!entry?.id || existingIds.has(entry.id)) {
            continue;
          }
          const stub = this._buildProfileDeviceStub(entry);
          if (stub) {
            mergedDevices.push(stub);
            existingIds.add(entry.id);
          }
        }
      }

      this._profiles = result.profiles || [];
      this._profileZoneMembership = zoneMembership;
      this._devices = mergedDevices;
      this._scenarioRegistry = result.scenario_registry || {};
      this._scenarioSchemas = result.scenario_param_schemas || {};
      // eslint-disable-next-line no-console
      console.debug(
        "DeviceSimulatorCard: scenario schemas",
        Object.keys(this._scenarioSchemas),
        this._scenarioSchemas
      );
      this._runningScenarios = result.running_scenarios || [];
      this._runningMetadata = result.running_metadata || {};
      this._autoAnswer = result.auto_answer !== false;
      this._answerUnknownDevices = result.answer_unknown_devices === true;
      this._preserveState = result.preserve_state === true;
      this._emissionsActive = result.autonomous_emissions_active === true;
      this._stats = result.stats || this._stats;
      this._ready = result.ready === true;
      const previousActive = this._activeProfile;
      this._activeProfile = result.active_profile || null;
      this._activeProfileYaml = result.active_profile_yaml || null;
      this._activeProfileTimeoutScale = result.active_profile_timeout_scale ?? null;
      this._activeProfileKnownList = result.active_profile_known_list || null;
      this._activeProfileSchema = result.active_profile_schema || null;
      this._activeProfileZones = result.active_profile_zones || [];
      this._profileDeviceSummary = profileSummary;
      this._profileDeviceCounts = result.profile_device_counts || null;
      this._deviceMsgPreviews = result.device_message_previews || {};
      if (typeof result.autonomous_speed === "number") {
        this._autonomousSpeed = result.autonomous_speed;
        if (!this._speedSaving) {
          this._pendingSpeed = result.autonomous_speed;
        }
      }
      this._heartbeatTimeoutScale = result.heartbeat_timeout_scale_override || result.active_profile_timeout_scale || 1.0;
      this._loaderTimeoutScale = this._heartbeatTimeoutScale;
      if (!this._heartbeatScaleSaving) {
        this._pendingHeartbeatTimeoutScale = this._heartbeatTimeoutScale;
      }

      const activeProfileChanged =
        this._activeProfile &&
        this._activeProfile !== this._loaderActiveProfileSnapshot;
      if (activeProfileChanged && this._activeProfileYaml) {
        const current = this._scenarioParams[SCENARIO_LOAD_PROFILE] || {};
        const nextSpeed =
          current.speed ?? this._activeProfileTimeoutScale ?? 1.0;
        this._scenarioParams = {
          ...this._scenarioParams,
          [SCENARIO_LOAD_PROFILE]: {
            ...current,
            profile_name: this._activeProfile,
            profile_yaml: this._activeProfileYaml,
            speed: nextSpeed,
          },
        };
        this._loaderTimeoutScale = nextSpeed;
        this._loaderActiveProfileSnapshot = this._activeProfile;
        this._persistLoaderDraft();
      } else if (!this._activeProfile && previousActive) {
        this._loaderActiveProfileSnapshot = null;
      }

      this._scheduleRender();

      if (activeProfileChanged && !this._activeProfileYaml) {
        await this._fetchActiveProfileYaml();
      }
    } catch {
      // Silently handle fetch errors
    }

    // Fetch saved playbacks separately (non-fatal on failure)
    try {
      const pb = await this._hass.callWS({
        type: "ramses_extras/device_simulator/list_saved_playbacks",
      });
      this._savedPlaybacks = pb?.playbacks || [];
      this._scheduleRender();
    } catch {
      // leave previous list intact
    }

    // Clear in-flight flag and process any pending fetch (debounce)
    this._fetchInFlight = false;
    if (this._fetchPending) {
      this._fetchPending = false;
      void this._fetchData();
    }
  }

  async _deleteSavedPlayback(identifier) {
    if (!this._hass || !identifier) return;
    try {
      await this._hass.callWS({
        type: "ramses_extras/device_simulator/delete_saved_playback",
        identifier,
      });
      this._savedPlaybacks = this._savedPlaybacks.filter(
        (p) => p.id !== identifier && p.file !== identifier,
      );
      this._scheduleRender();
    } catch (err) {
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: delete_saved_playback failed", err);
    }
  }

  async _pauseScenario(scenarioId) {
    if (!this._hass) return;
    try {
      await this._hass.callWS({
        type: "ramses_extras/device_simulator/pause_scenario",
        scenario: scenarioId,
      });
      await this._fetchData();
    } catch (err) {
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: pause_scenario failed", err);
    }
  }

  async _resumeScenario(scenarioId) {
    if (!this._hass) return;
    try {
      await this._hass.callWS({
        type: "ramses_extras/device_simulator/resume_scenario",
        scenario: scenarioId,
      });
      await this._fetchData();
    } catch (err) {
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: resume_scenario failed", err);
    }
  }

  async _startSavedPlayback(identifier) {
    if (!this._hass || !identifier) return;
    const params = this._scenarioParams?.[SCENARIO_DEVICE_PLAYBACK] || {};
    const loops = Number(params.loops) || 1;
    const payload = {
      type: "ramses_extras/device_simulator/start_scenario",
      scenario: SCENARIO_DEVICE_PLAYBACK,
      params: {
        conversation: identifier,
        loops,
      },
    };
    if (this._playbackInterMsgDelay !== "" && this._playbackInterMsgDelay !== null) {
      const parsed = Number(this._playbackInterMsgDelay);
      if (!Number.isNaN(parsed)) {
        payload.params.inter_message_delay = parsed;
      }
    }
    if (this._playbackSkipAnswers) {
      payload.params.skip_answers = true;
    }
    try {
      await this._hass.callWS(payload);
      await this._fetchData();
    } catch (err) {
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: start_saved_playback failed", err);
    }
  }

  async _savePlaybackImport() {
    if (!this._hass) return;
    const draft = this._playbackImportDraft || {};
    const content = (draft.log_content || "").trim();
    if (!content) return;
    this._playbackSaving = true;
    this._scheduleRender();
    try {
      const result = await this._hass.callWS({
        type: "ramses_extras/device_simulator/import_user_log",
        content,
        name: draft.name || undefined,
        save_yaml: true,
      });
      // Reset draft, refresh list
      this._playbackImportDraft = { log_content: "", name: "" };
      // Pre-select the new one so it appears as the default in the Devices tab
      if (result?.conversation_name) {
        this._playbackSelection = result.conversation_name;
      }
    } catch (err) {
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: save playback import failed", err);
    } finally {
      this._playbackSaving = false;
      await this._fetchData();
    }
  }

  _clearPlaybackImport() {
    this._playbackImportDraft = { log_content: "", name: "" };
    this._scheduleRender();
  }

  async _loadPlaybackIntoEditor(identifier) {
    if (!this._hass || !identifier) return;
    try {
      const res = await this._hass.callWS({
        type: "ramses_extras/device_simulator/get_playback_text",
        identifier,
      });
      this._playbackImportDraft = {
        log_content: res?.text || "",
        // Pre-fill a new name so saving doesn't silently overwrite the original.
        name: `${identifier}_edited`,
      };
      // Jump to Scenarios tab where the editor lives.
      if (this._tab !== "scenarios") {
        this._setTab("scenarios");
      } else {
        this._scheduleRender();
      }
    } catch (err) {
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: load playback failed", err);
    }
  }

  async _toggleScenario(scenarioId, enable) {
    if (!this._hass) return;
    const type = enable
      ? "ramses_extras/device_simulator/start_scenario"
      : "ramses_extras/device_simulator/stop_scenario";
    const payload = { type, scenario: scenarioId };
    if (enable) {
      const params = this._scenarioParams?.[scenarioId];
      if (params && Object.keys(params).length) {
        payload.params = this._prepareScenarioParams(scenarioId);
        // Extract clear_message_log from params and send as top-level parameter
        if (payload.params.clear_message_log !== undefined) {
          payload.clear_message_log = payload.params.clear_message_log;
          delete payload.params.clear_message_log;
        }
      }
    }
    try {
      await this._hass.callWS(payload);
      await this._fetchData();
    } catch (err) {
      // eslint-disable-next-line no-console
      console.error(`DeviceSimulatorCard: toggle_scenario ${scenarioId} failed`, err);
      await this._fetchData();
    }
  }

  async _subscribeToDevices() {
    if (!this._hass || this._deviceSubscription) return;
    if (!this._hass.connection) return;
    const connection = this._hass.connection;
    const generation = this._subscriptionGeneration;

    const ready = await this._waitForSimulatorReady();
    if (!ready || generation !== this._subscriptionGeneration) {
      return;
    }

    const attemptSubscription = async (retries = 5) => {
      try {
        // Subscribe to real-time device updates
        const unsubscribe = await connection.subscribeMessage(
          (event) => {
            if (event?.event_type === "devices_changed") {
              const data = event.data || {};
              const action = data.action || "updated";
              const deviceId = data.device_id;
              const totalCount = Number.isFinite(data.count)
                ? data.count
                : (Array.isArray(this._devices) ? this._devices.length : null);

              // eslint-disable-next-line no-console
              console.log(
                `Device Simulator: ${action} ${deviceId || 'all devices'} ` +
                `(total: ${totalCount ?? 'unknown'})`,
              );

              if (action === "entity_update" && deviceId && Array.isArray(data.entities)) {
                const updated = this._updateDeviceEntities(deviceId, data.entities);
                if (!updated) {
                  void this._fetchData();
                }
                return;
              }

              this._fetchData();
            }
          },
          { type: "ramses_extras/device_simulator/subscribe_devices" },
        );
        if (
          !this._active ||
          generation !== this._subscriptionGeneration ||
          this._hass?.connection !== connection ||
          this._deviceSubscription
        ) {
          unsubscribe();
          return;
        }
        this._deviceSubscription = unsubscribe;

        // eslint-disable-next-line no-console
        console.log("Device Simulator: subscribed to device updates");
      } catch (err) {
        if (!this._active || generation !== this._subscriptionGeneration) return;
        // eslint-disable-next-line no-console
        console.error("Device Simulator: failed to subscribe to devices", err);
        this._deviceSubscription = null;
        if (retries > 0) {
          await new Promise((resolve) => setTimeout(resolve, 1000));
          if (this._active && generation === this._subscriptionGeneration) {
            await attemptSubscription(retries - 1);
          }
        }
      }
    };

    await attemptSubscription();
  }

  async _subscribeToMessageEvents() {
    if (!this._hass || this._msgSubscription) return;
    if (!this._hass.connection) return;
    const connection = this._hass.connection;
    const generation = this._subscriptionGeneration;

    try {
      const unsubscribe = await connection.subscribeMessage(
        (event) => {
          if (!event?.event_type || event.event_type !== "device_messages") {
            return;
          }
          const payload = event?.data;
          if (!payload || !Array.isArray(payload.messages)) {
            return;
          }
          this._mergeDeviceMessages(payload.messages);
        },
        { type: "ramses_extras/device_simulator/subscribe_messages" },
      );
      if (
        !this._active ||
        generation !== this._subscriptionGeneration ||
        this._hass?.connection !== connection ||
        this._msgSubscription
      ) {
        unsubscribe();
        return;
      }
      this._msgSubscription = unsubscribe;
    } catch (err) {
      if (!this._active || generation !== this._subscriptionGeneration) return;
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: failed to subscribe to message events", err);
    }
  }

  async _subscribeToEntities() {
    if (!this._hass || this._entitySubscription) return;
    if (!this._hass.connection) return;
    const connection = this._hass.connection;
    const generation = this._subscriptionGeneration;

    try {
      const unsubscribe = await connection.subscribeEvents(
        (event) => {
          if (!event?.data || !event?.data?.entity_id) return;
          this._updateEntityState(event.data.entity_id, event.data.new_state);
        },
        "state_changed",
      );
      if (
        !this._active ||
        generation !== this._subscriptionGeneration ||
        this._hass?.connection !== connection ||
        this._entitySubscription
      ) {
        unsubscribe();
        return;
      }
      this._entitySubscription = unsubscribe;
    } catch (err) {
      if (!this._active || generation !== this._subscriptionGeneration) return;
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: failed to subscribe to entity events", err);
    }
  }

  _updateEntityState(entityId, newState) {
    if (!this._devices || !Array.isArray(this._devices)) return;
    for (const device of this._devices) {
      if (!device.entities || !Array.isArray(device.entities)) continue;
      for (const entity of device.entities) {
        if (entity.entity_id === entityId) {
          entity.available = newState?.state !== "unavailable";
          entity.state = newState?.state || "unavailable";
          this._scheduleRender();
          return;
        }
      }
    }
  }

  _showEntityData(entityId) {
    if (!this._hass) return;
    const state = this._hass.states[entityId];
    if (!state) return;

    const attributes = state.attributes || {};
    const attrString = Object.entries(attributes)
      .map(([key, value]) => `${key}: ${JSON.stringify(value)}`)
      .join("\n");

    // eslint-disable-next-line no-undef
    alert(`Entity: ${entityId}\n\nState: ${state.state}\n\nAttributes:\n${attrString}`);
  }

  async _subscribeToScenarios() {
    if (!this._hass || this._scenarioSubscription) return;
    if (!this._hass.connection) return;
    const connection = this._hass.connection;
    const generation = this._subscriptionGeneration;

    try {
      const unsubscribe = await connection.subscribeMessage(
        (event) => {
          if (event?.event_type === "scenarios_changed") {
            void this._fetchData();
          }
        },
        { type: "ramses_extras/device_simulator/subscribe_scenarios" },
      );
      if (
        !this._active ||
        generation !== this._subscriptionGeneration ||
        this._hass?.connection !== connection ||
        this._scenarioSubscription
      ) {
        unsubscribe();
        return;
      }
      this._scenarioSubscription = unsubscribe;
    } catch (err) {
      if (!this._active || generation !== this._subscriptionGeneration) return;
      // eslint-disable-next-line no-console
      console.error("Device Simulator: failed to subscribe to scenario updates", err);
      this._scenarioSubscription = null;
    }
  }

  // ========== INTERACTIONS ==========

  _setTab(tab) {
    const changed = this._tab !== tab;
    this._tab = tab;
    if (changed) {
      this._scheduleRender();
      void this._fetchData();
    }
    if (tab === "devices") {
      void this._subscribeToMessageEvents();
    }
  }

  async _loadProfile(name) {
    const reloadRf = this._profileReload[name] ?? true;
    const preloadSchema = this._profilePreloadSchema[name] ?? true;
    const resetCache = this._profileResetCache[name] ?? false;
    const eavesdrop = this._profileEavesdrop[name] ?? false;
    const skipHydrate = this._profileSkipHydrate[name] ?? false;
    const clearLog = this._profileClearLog[name] ?? false;
    const clearDiscovery = this._profileClearDiscovery[name] ?? false;
    const profile = this._profiles.find((item) => item.name === name);
    const autoAnswer =
      this._profileAutoAnswer[name] ?? profile?.enable_auto_answer ?? true;
    const result = await this._hass.callWS({
      type: "ramses_extras/device_simulator/load_profile",
      profile: name,
      reload_ramses_cc: reloadRf,
      preload_schema: preloadSchema,
      reset_rf_cache: resetCache,
      enable_eavesdrop: eavesdrop,
      remove_database: skipHydrate,
      clear_message_log: clearLog,
      clear_discovery_state: clearDiscovery,
      enable_auto_answer: autoAnswer,
    });
    this._activeProfile = name;
    this._scenarioState = "idle";
    this._activeScenario = null;
    if (result?.actions?.includes("reloading_ramses_cc")) {
      this._profileNotice = "ramses_cc is reloading — wait a few seconds before starting scenarios.";
      setTimeout(() => { this._profileNotice = null; this._scheduleRender(); }, 5000);
    } else {
      this._profileNotice = null;
    }
    void this._fetchData();
    this._invalidateRfConfigCache();
  }

  async _stopProfileDevices() {
    await this._stopScenario("profile_emissions");
    await this._fetchData();
  }

  async _resumeDiscoveredDevices() {
    // Use the same filtering logic as the UI to identify discovered devices
    const discoveredDeviceIds = this._devices
      .filter((d) => {
        const isDiscovered = d.source === "scenario" ||
                           d.owned_by_profile === true ||
                           (d.id && d.id.includes(":")) ||
                           (d.device_id && d.device_id.includes(":"));
        return isDiscovered && !d.emitting;
      })
      .map((d) => d.id || d.device_id)
      .filter((id) => id && typeof id === 'string');
    await this._resumeDevices(discoveredDeviceIds);
  }

  async _resumeAllDevices() {
    // Resume all devices from the full database (heat + hvac)
    await this._resumeDevices(null, true);
  }

  async _resumeDevice(deviceId) {
    if (!deviceId) {
      return;
    }
    await this._resumeDevices([deviceId]);
  }

  async _resumeDevices(deviceIds, fullDatabase = false) {
    if (!this._hass) {
      return;
    }
    const payload = {
      type: "ramses_extras/device_simulator/resume_devices",
    };
    if (fullDatabase) {
      payload.full_database = true;
    } else if (Array.isArray(deviceIds) && deviceIds.length) {
      payload.device_ids = deviceIds;
    }
    try {
      await this._hass.callWS(payload);
    } catch (error) {
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: resume_devices failed", error);
    }
    await this._fetchData();
  }

  async _silenceAllDevices() {
    // Prevent rapid successive calls
    if (this._silencingInProgress) {
      return;
    }
    this._silencingInProgress = true;
    try {
      await this._silenceDevices();
    } finally {
      setTimeout(() => { this._silencingInProgress = false; }, 1000);
    }
  }

  async _silenceDevices(deviceIds, { setSuppress = true } = {}) {
    if (!this._hass) {
      return;
    }
    const payload = {
      type: "ramses_extras/device_simulator/silence_devices",
      set_suppress: Boolean(setSuppress),
    };
    if (Array.isArray(deviceIds) && deviceIds.length) {
      payload.device_ids = deviceIds;
    }
    try {
      await this._hass.callWS(payload);
      await this._fetchData();
    } catch (error) {
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: silence_devices failed", error);
    }
  }

  async _discoverCapabilities(deviceIds) {
    if (!this._hass) {
      return;
    }
    const payload = {
      type: "ramses_extras/device_simulator/discover_capabilities",
    };
    if (Array.isArray(deviceIds) && deviceIds.length) {
      payload.device_ids = deviceIds;
    }
    try {
      const result = await this._hass.callWS(payload);
      // eslint-disable-next-line no-console
      console.log("DeviceSimulatorCard: discover_capabilities result", result);
      if (result.errors && result.errors.length) {
        // eslint-disable-next-line no-console
        console.warn("DeviceSimulatorCard: discovery errors", result.errors);
      }
    } catch (error) {
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: discover_capabilities failed", error);
    }
    await this._fetchData();
  }

  async _activateProfileDevice(deviceId) {
    if (!deviceId || !this._hass) {
      return;
    }
    try {
      await this._hass.callWS({
        type: "ramses_extras/device_simulator/activate_profile_device",
        device_id: deviceId,
      });
    } catch (error) {
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: failed to activate profile device", error);
    }
    void this._fetchData();
  }

  async _startScenario(scenarioId) {
    const params = this._prepareScenarioParams(scenarioId);
    const payload = {
      type: "ramses_extras/device_simulator/start_scenario",
      scenario: scenarioId,
      params,
    };
    // Extract clear_message_log from params and send as top-level parameter
    if (params.clear_message_log !== undefined) {
      payload.clear_message_log = params.clear_message_log;
      delete params.clear_message_log;
    }
    try {
      await this._hass.callWS(payload);
    } catch (error) {
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: failed to start scenario", error);
    }
    void this._fetchData();
  }

  async _confirmDeleteProfile(profileName) {
    if (!profileName || !this._hass) {
      return;
    }

    const profile = this._profiles.find((p) => p.name === profileName);
    if (profile?.is_builtin) {
      this._profileNotice = "Built-in profiles cannot be deleted.";
      this._scheduleRender();
      return;
    }

    const confirmed = window.confirm(`Delete profile "${profileName}"? This cannot be undone.`);
    if (!confirmed) {
      return;
    }

    try {
      await this._hass.callWS({
        type: "ramses_extras/device_simulator/delete_profile",
        profile: profileName,
      });

      if (this._activeProfile === profileName) {
        this._activeProfile = null;
        this._activeProfileYaml = null;
        this._activeProfileTimeoutScale = null;
        this._loaderActiveProfileSnapshot = null;
        this._scenarioParams = {
          ...this._scenarioParams,
          [SCENARIO_LOAD_PROFILE]: {},
        };
        this._persistLoaderDraft();
      }

      void this._fetchData();
    } catch (error) {
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: failed to delete profile", error);
    }
    this._invalidateRfConfigCache();
  }

  async _stopScenario(scenarioId) {
    try {
      await this._hass.callWS({
        type: "ramses_extras/device_simulator/stop_scenario",
        scenario: scenarioId,
      });
    } catch (error) {
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: failed to stop scenario", error);
    }
    void this._fetchData();
  }

  async _setAutoAnswer(enabled) {
    await this._hass.callWS({
      type: "ramses_extras/device_simulator/set_auto_answer",
      enabled,
    });
    this._autoAnswer = enabled;
    this._scheduleRender();
    void this._fetchData();
  }

  async _setPreserveState(enabled) {
    await this._hass.callWS({
      type: "ramses_extras/device_simulator/set_preserve_state",
      enabled,
    });
    this._preserveState = enabled;
    this._scheduleRender();
    void this._fetchData();
  }

  async _setHeartbeatTimeoutScale(scale) {
    const numericScale = Number(scale);
    if (Number.isNaN(numericScale) || numericScale <= 0) {
      return;
    }
    this._heartbeatScaleSaving = true;
    this._pendingHeartbeatTimeoutScale = numericScale;
    this._scheduleRender();
    try {
      await this._hass.callWS({
        type: "ramses_extras/device_simulator/set_heartbeat_timeout_scale",
        scale: numericScale,
        reload_ramses_cc: true,
      });
      this._heartbeatTimeoutScale = numericScale;
      this._loaderTimeoutScale = numericScale;
      const current = this._scenarioParams[SCENARIO_LOAD_PROFILE] || {};
      this._scenarioParams = {
        ...this._scenarioParams,
        [SCENARIO_LOAD_PROFILE]: {
          ...current,
          speed: numericScale,
        },
      };
      this._persistLoaderDraft();
    } catch (error) {
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: failed to set heartbeat timeout scale", error);
    } finally {
      this._heartbeatScaleSaving = false;
      this._scheduleRender();
    }
  }

  async _fetchRfConfig() {
    if (!this._hass) return;
    try {
      const result = await this._hass.callWS({
        type: "ramses_extras/device_simulator/get_rf_config",
      });
      this._rfEnforceKnownList = result.enforce_known_list === true;
      this._rfKnownListEnabled = result.known_list_enabled === true;
    } catch {
      // Silently fail - RF config is optional
      this._rfEnforceKnownList = false;
      this._rfKnownListEnabled = false;
    }
  }

  _invalidateRfConfigCache() {
    this._rfEnforceKnownList = undefined;
    this._rfKnownListEnabled = undefined;
  }

  async _setAnswerUnknownDevices(enabled) {
    await this._hass.callWS({
      type: "ramses_extras/device_simulator/set_answer_unknown_devices",
      enabled,
    });
    this._answerUnknownDevices = enabled;
    this._scheduleRender();
    void this._fetchData();
  }

  async _setAutonomousSpeed(value) {
    if (!this._hass) {
      return;
    }

    const numeric = Number(value);
    if (!Number.isFinite(numeric)) {
      return;
    }

    const clamped = Math.min(200, Math.max(0.005, numeric));
    this._pendingSpeed = clamped;
    this._speedSaving = true;
    this._scheduleRender();

    try {
      await this._hass.callWS({
        type: "ramses_extras/device_simulator/set_autonomous_speed",
        speed: clamped,
      });
      this._autonomousSpeed = clamped;
    } catch (error) {
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: failed to set autonomous speed", error);
    } finally {
      this._speedSaving = false;
      this._scheduleRender();
      void this._fetchData();
    }
  }

  // ========== RENDERING ==========

  async _clearCache({ clearSchema = true, clearPackets = false } = {}) {
    const result = await this._hass.callWS({
      type: "ramses_extras/device_simulator/clear_ramses_cache",
      clear_schema: clearSchema,
      clear_packets: clearPackets,
    });
    return result;
  }

  async _toggleDeviceEnabled(deviceId, current) {
    try {
      await this._hass.callWS({
        type: "ramses_extras/device_simulator/set_device_enabled",
        device_id: deviceId,
        enabled: !current,
      });
      this._devices = this._devices.map((d) =>
        d.id === deviceId ? { ...d, enabled: !current } : d
      );
      this._scheduleRender();
    } catch {
      this._fetchData();
    }
  }

  async _removeExcludedCode(deviceId, code) {
    const device = this._devices.find((d) => d.id === deviceId);
    if (!device) return;
    const updated = device.excluded_codes.filter((c) => c !== code);
    try {
      await this._hass.callWS({
        type: "ramses_extras/device_simulator/set_device_excluded_codes",
        device_id: deviceId,
        excluded_codes: updated,
      });
      this._devices = this._devices.map((d) =>
        d.id === deviceId ? { ...d, excluded_codes: updated } : d
      );
      this._scheduleRender();
    } catch {
      this._fetchData();
    }
  }

  async _addExcludedCode(deviceId) {
    const code = (this._newCodeInput[deviceId] || "").trim().toUpperCase();
    if (!code) return;
    const device = this._devices.find((d) => d.id === deviceId);
    if (!device || device.excluded_codes.includes(code)) return;
    const updated = [...device.excluded_codes, code];
    try {
      await this._hass.callWS({
        type: "ramses_extras/device_simulator/set_device_excluded_codes",
        device_id: deviceId,
        excluded_codes: updated,
      });
      this._devices = this._devices.map((d) =>
        d.id === deviceId ? { ...d, excluded_codes: updated } : d
      );
      this._newCodeInput = { ...this._newCodeInput, [deviceId]: "" };
      this._scheduleRender();
    } catch {
      this._fetchData();
    }
  }

  _knownList(includeHgi = false) {
    const profile = this._profiles.find((p) => p.name === this._activeProfile);
    const knownList = profile?.known_list || {};
    if (includeHgi) {
      return knownList;
    }
    return Object.fromEntries(
      Object.entries(knownList).filter(([, meta]) => (meta?.class || "").toUpperCase() !== "HGI"),
    );
  }

  _manualDeviceCount() {
    return this._devices.filter((d) => !d.owned_by_profile).length;
  }

  _profileDeviceCount() {
    return this._devices.filter((d) => d.owned_by_profile).length;
  }

  _profileDeviceStateMeta(profileCountOverride, knownCountOverride) {
    const knownListCount = Object.keys(this._knownList()).length;
    const counts = this._profileDeviceCounts || {};
    const profileCount =
      profileCountOverride ?? counts.active ?? this._profileDeviceCount();
    const knownCount =
      knownCountOverride ?? counts.known ?? knownListCount ?? 0;
    const running = (this._runningScenarios || []).includes(
      SCENARIO_PROFILE_EMISSIONS,
    );

    const pluralize = (value, noun) =>
      `${value} ${noun}${value === 1 ? "" : "s"}`;

    if (running && profileCount > 0) {
      return {
        state: "active",
        label: "Active (autonomous)",
        description: `${pluralize(
          profileCount,
          "device",
        )} emitting autonomously until you stop them.`,
        chipClass: "chip profile",
        profileCount,
        knownCount,
      };
    }

    if (profileCount > 0) {
      return {
        state: "reply",
        label: "Registered (reply-only)",
        description: `${pluralize(
          profileCount,
          "device",
        )} answering discovery/RQ traffic. Emitters stay idle until you press Start.`,
        chipClass: "chip reply",
        profileCount,
        knownCount,
      };
    }

    if (knownCount > 0) {
      return {
        state: "disabled",
        label: "Disabled",
        description: `${pluralize(
          knownCount,
          "device",
        )} defined in the profile. Start them to register again.`,
        chipClass: "chip disabled",
        profileCount,
        knownCount,
      };
    }

    return {
      state: "disabled",
      label: "No profile devices",
      description: "Load a profile to register simulator devices.",
      chipClass: "chip muted",
      profileCount,
      knownCount,
    };
  }

  _activeScenarioIds() {
    const ids = new Set(this._runningScenarios || []);
    if (this._manualDeviceCount() > 0) {
      ids.add(SCENARIO_MANUAL_DEVICE);
    }
    return ids;
  }

  _scenarioConflicts(scenarioId) {
    const registry = this._scenarioRegistry || {};
    const meta = registry[scenarioId] || {};
    const newCompat = meta.can_run_with || [];
    if (newCompat.includes("*")) {
      return [];
    }
    const conflicts = [];
    const activeIds = this._activeScenarioIds();
    activeIds.forEach((runningId) => {
      if (runningId === scenarioId) {
        return;
      }
      const runningMeta = registry[runningId] || {};
      const runningCompat = runningMeta.can_run_with || [];
      if (
        runningCompat.includes("*") ||
        runningCompat.includes(scenarioId) ||
        newCompat.includes(runningId)
      ) {
        return;
      }
      conflicts.push(runningId);
    });
    return conflicts;
  }

  _applyManualTemplate(option) {
    if (!option || !option.value) return;
    const deviceId = option.value;
    const slug = (option.dataset.slug || "FAN").toUpperCase();
    const variant = option.dataset.variant || "default";
    const current = this._scenarioParams[SCENARIO_MANUAL_DEVICE] || {};
    this._scenarioParams = {
      ...this._scenarioParams,
      [SCENARIO_MANUAL_DEVICE]: {
        ...current,
        device_id: deviceId,
        device_type: slug,
        variant_id: variant,
      },
    };
    this._scheduleRender();
  }

  // ========== HTML BUILDERS ==========

  _mergeDeviceMessages(batch) {
    if (!Array.isArray(batch) || batch.length === 0) {
      return;
    }
    const nextPreviews = { ...this._deviceMsgPreviews };
    batch.forEach((message) => {
      if (!message) {
        return;
      }
      const ids = Array.isArray(message.device_ids) && message.device_ids.length
        ? message.device_ids
        : message.device_id
          ? [message.device_id]
          : [];
      if (!ids.length) {
        return;
      }
      ids.forEach((deviceId) => {
        if (!deviceId) {
          return;
        }
        const existing = nextPreviews[deviceId] ? [...nextPreviews[deviceId]] : [];
        const last = existing[existing.length - 1];
        const lastKey = last ? `${last.ts}-${last.direction}-${last.code}-${last.verb}` : null;
        const nextKey = `${message.ts}-${message.direction}-${message.code}-${message.verb}`;
        if (lastKey === nextKey) {
          return;
        }
        existing.push(message);
        if (existing.length > MESSAGE_HISTORY_LIMIT) {
          existing.splice(0, existing.length - MESSAGE_HISTORY_LIMIT);
        }
        nextPreviews[deviceId] = existing;
      });
    });
    this._deviceMsgPreviews = nextPreviews;
    this._scheduleRender();
  }

  async _clearDeviceMessages(deviceId) {
    if (!this._hass) {
      return;
    }
    try {
      await this._hass.callWS({
        type: "ramses_extras/device_simulator/clear_messages",
        ...(deviceId ? { device_ids: [deviceId] } : {}),
      });
      if (deviceId) {
        const next = { ...this._deviceMsgPreviews };
        delete next[deviceId];
        this._deviceMsgPreviews = next;
      } else {
        this._deviceMsgPreviews = {};
      }
      this._scheduleRender();
    } catch (err) {
      // eslint-disable-next-line no-console
      console.error("DeviceSimulatorCard: failed to clear messages", err);
    }
  }

  _buildProfileDeviceStub(summary) {
    if (!summary?.id) {
      return null;
    }
    const deviceId = summary.id;
    const zones = this._profileZoneMembership?.[deviceId] || [];
    return {
      id: deviceId,
      type: (summary.class || "profile").toLowerCase(),
      enabled: Boolean(summary.active),
      suppress_autonomous: false,
      suppress_responses: false,
      excluded_codes: [],
      source: "profile",
      owned_by_profile: true,
      zones,
    };
  }

  _handleScenarioParamInput(input) {
    const { scenarioId, field, type } = input.dataset;
    let value;
    if (input.type === "checkbox") {
      value = input.checked;
    } else if (type === "number") {
      const parsed = input.value === "" ? null : Number(input.value);
      value = Number.isNaN(parsed) ? null : parsed;
    } else {
      value = input.value;
    }
    this._scenarioParams = {
      ...this._scenarioParams,
      [scenarioId]: { ...(this._scenarioParams[scenarioId] || {}), [field]: value },
    };

    if (scenarioId === SCENARIO_LOAD_PROFILE) {
      if (field === "speed" && typeof value === "number" && value) {
        this._loaderTimeoutScale = value;
      }
      this._persistLoaderDraft();
    }
  }

  _prepareScenarioParams(scenarioId) {
    const schema = this._scenarioSchemas[scenarioId] || [];
    const overrides = this._scenarioParams[scenarioId] || {};
    const result = {};
    schema.forEach((field) => {
      const key = field.key;
      let value = overrides[key];
      if (value === undefined || value === null || value === "") {
        if (field.default !== undefined) {
          value = field.default;
        } else {
          return;
        }
      }
      if (field.type === "number") {
        const parsed = Number(value);
        if (!Number.isNaN(parsed)) {
          result[key] = parsed;
        }
        return;
      }
      if (field.type === "csv") {
        const list = String(value)
          .split(/[,\s]/)
          .map((item) => item.trim())
          .filter(Boolean);
        if (list.length) {
          result[key] = list;
        }
        return;
      }
      if (field.type === "checkbox") {
        result[key] = Boolean(value);
        return;
      }
      result[key] = value;
    });
    return result;
  }

  _buildScenarioParamsById(scenarioId) {
    const schema = this._scenarioSchemas[scenarioId];
    if (!schema || schema.length === 0) {
      return "";
    }
    const overrides = this._scenarioParams[scenarioId] || {};
    const fields = schema
      .map((field) => this._renderScenarioField(scenarioId, field, overrides[field.key]))
      .join("");
    return `<div class="scenario-form">${fields}</div>`;
  }

  _renderScenarioField(scenarioId, field, rawValue) {
    const value = rawValue ?? field.default ?? "";
    const inputId = `${scenarioId}-${field.key}`;
    const requiredMark = field.required ? "<span style=\"color:var(--error-color);\">*</span>" : "";
    const commonAttrs = `data-action="scenario-param" data-scenario-id="${scenarioId}" data-field="${field.key}" data-type="${field.type || 'text'}"`;

    if (field.type === "checkbox") {
      const checked = value === true ? " checked" : "";
      return `
        <div class="scenario-field scenario-field--checkbox">
          <label for="${inputId}">${field.label || field.key} ${requiredMark}</label>
          <ha-switch id="${inputId}" ${commonAttrs} type="checkbox"${checked}></ha-switch>
        </div>`;
    }

    const optionSource = this._getDynamicOptions(field.options_source);
    if ((Array.isArray(field.options) && field.options.length) || optionSource.length) {
      const optionList = optionSource.length ? optionSource : field.options;
      const optionsMarkup = optionList.map((opt) => {
        const optValue = opt.value ?? opt;
        const optLabel = opt.label ?? optValue;
        const selected = String(value ?? field.default ?? "") === String(optValue) ? " selected" : "";
        return `<option value="${optValue}"${selected}>${optLabel}</option>`;
      }).join("");
      return `
        <div class="scenario-field">
          <label for="${inputId}">${field.label || field.key} ${requiredMark}</label>
          <select id="${inputId}" ${commonAttrs}>${optionsMarkup}</select>
        </div>`;
    }

    if (field.type === "textarea") {
      const rowsAttr = field.rows ? ` rows="${field.rows}"` : " rows=\"8\"";
      const placeholder = field.placeholder || "known_list:\n  32:150000:\n    class: FAN";
      return `
        <div class="scenario-field">
          <label for="${inputId}">${field.label || field.key} ${requiredMark}</label>
          <textarea id="${inputId}" ${commonAttrs}${rowsAttr} placeholder="${placeholder}">${value}</textarea>
        </div>`;
    }

    const inputType = field.type === "number" ? "number" : "text";
    const stepAttr = field.step ? ` step="${field.step}"` : "";
    const minAttr = field.min !== undefined ? ` min="${field.min}"` : "";
    const maxAttr = field.max !== undefined ? ` max="${field.max}"` : "";
    const placeholder = field.placeholder || "";
    return `
      <div class="scenario-field">
        <label for="${inputId}">${field.label || field.key} ${requiredMark}</label>
        <input id="${inputId}" ${commonAttrs} type="${inputType}"${stepAttr}${minAttr}${maxAttr} placeholder="${placeholder}" value="${value}" />
      </div>`;
  }

  _loadLoaderDraft() {
    if (typeof window === "undefined" || !window.localStorage) {
      return;
    }
    try {
      const raw = window.localStorage.getItem(LOADER_DRAFT_KEY);
      if (!raw) {
        return;
      }
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object") {
        this._scenarioParams[SCENARIO_LOAD_PROFILE] = parsed;
        if (typeof parsed.speed === "number" && parsed.speed > 0) {
          this._loaderTimeoutScale = parsed.speed;
        }
      }
    } catch (error) {
      // eslint-disable-next-line no-console
      console.warn("Device Simulator: failed to load loader draft", error);
    }
  }

  _persistLoaderDraft() {
    if (typeof window === "undefined" || !window.localStorage) {
      return;
    }
    const params = this._scenarioParams[SCENARIO_LOAD_PROFILE];
    if (!params || Object.keys(params).length === 0) {
      window.localStorage.removeItem(LOADER_DRAFT_KEY);
      return;
    }
    try {
      window.localStorage.setItem(LOADER_DRAFT_KEY, JSON.stringify(params));
    } catch (error) {
      // eslint-disable-next-line no-console
      console.warn("Device Simulator: failed to persist loader draft", error);
    }
  }

  /** Notify the mounted section cards that shared state changed. */
  _scheduleRender() {
    for (const listener of [...(this._listeners ?? [])]) listener();
  }

  /** Subscribe a section card or wrapper to shared-state changes. */
  subscribe(listener) {
    this._listeners ??= new Set();
    this._listeners.add(listener);
    return () => this._listeners?.delete(listener);
  }

  /** Give the store the current Home Assistant connection. */
  setHass(hass) {
    const oldConnection = this._hass?.connection;
    this._hass = hass;
    if (
      this._active &&
      hass?.connection &&
      oldConnection !== hass.connection
    ) {
      if (oldConnection) this._onDisconnected();
      void this._onConnected();
    }
  }

  /**
   * Register one mounted consumer. Backend subscriptions start with the
   * first consumer and stop with the last one. Repeated connects by the
   * same card are idempotent because the base card can connect again when
   * the Home Assistant connection becomes ready.
   */
  attach(consumer, hass = null) {
    this._consumers ??= new Set();
    this._pruneDisconnectedConsumers();
    if (consumer?.isConnected === false) return;
    if (this._stopTimer) {
      clearTimeout(this._stopTimer);
      this._stopTimer = null;
    }
    if (hass) this.setHass(hass);
    this._consumers.add(consumer);
    if (this._active) return;
    this._active = true;
    void this._onConnected();
  }

  /** Unregister one mounted consumer. */
  detach(consumer) {
    if (!this._consumers?.delete(consumer)) return;
    this._pruneDisconnectedConsumers();
    if (this._consumers.size || !this._active || this._stopTimer) return;
    // Panel navigation often disconnects the previous section before the
    // next lazy section module has loaded and connected. Keep the backend
    // layer up across that handoff, while still cleaning up when the
    // simulator is really closed.
    this._stopTimer = setTimeout(() => {
      this._stopTimer = null;
      if (this._consumers?.size || !this._active) return;
      this._active = false;
      this._onDisconnected();
    }, SIMULATOR_STOP_GRACE_MS);
  }

  /** Forget consumers whose disconnect callback was not delivered. */
  _pruneDisconnectedConsumers() {
    if (!this._consumers) return;
    for (const consumer of [...this._consumers]) {
      if (consumer?.isConnected === false) this._consumers.delete(consumer);
    }
  }

}

let sharedStore = null;

/** The store shared by the standalone card and unified-panel section cards. */
export const getSimulatorStore = () => {
  sharedStore ??= new DeviceSimulatorStore();
  return sharedStore;
};
