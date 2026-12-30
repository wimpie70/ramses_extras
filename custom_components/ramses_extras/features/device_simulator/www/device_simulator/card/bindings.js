import { SCENARIO_LOAD_PROFILE } from "./constants.js";

/**
 * Shared DOM event bindings for Device Simulator section cards.
 *
 * Every section renders only a subset of these controls. Missing selectors are
 * harmless, so all sections can use the same binder without knowing about the
 * other sections.
 *
 * @param {ShadowRoot} root - Root of the section being rendered.
 * @param {DeviceSimulatorStore} store - Shared simulator store/controller.
 * @param {Object} hooks - Optional section-specific UI hooks.
 */
export const bindSimulatorEvents = (root, store, hooks = {}) => {
  root.querySelectorAll(".tab").forEach(tab => {
    tab.addEventListener("click", () => store._setTab(tab.dataset.tab));
  });

  root.querySelectorAll("[data-action='load-profile']").forEach(btn => {
    btn.addEventListener("click", () => store._loadProfile(btn.dataset.profile));
  });

  root.querySelectorAll("[data-action='start-scenario']").forEach(btn => {
    btn.addEventListener("click", () => store._startScenario(btn.dataset.scenarioId));
  });

  root.querySelectorAll("[data-action='select-scenario']").forEach(btn => {
    btn.addEventListener("click", () => store._setSelectedScenario(btn.dataset.scenarioId));
  });

  const clearSelected = root.querySelector("[data-action='clear-selected-scenario']");
  if (clearSelected) {
    clearSelected.addEventListener("click", () => store._setSelectedScenario(null));
  }

  const runSelected = root.querySelector("[data-action='run-selected']");
  if (runSelected) {
    runSelected.addEventListener("click", () => store._runSelectedScenario());
  }
  const pauseSelected = root.querySelector("[data-action='pause-selected']");
  if (pauseSelected) {
    pauseSelected.addEventListener("click", () => store._pauseSelectedScenario());
  }
  const resumeSelected = root.querySelector("[data-action='resume-selected']");
  if (resumeSelected) {
    resumeSelected.addEventListener("click", () => store._resumeSelectedScenario());
  }
  const stopSelected = root.querySelector("[data-action='stop-selected']");
  if (stopSelected) {
    stopSelected.addEventListener("click", () => store._stopSelectedScenario());
  }

  root.querySelectorAll("[data-action='stop-profile-devices']").forEach((btn) => {
    btn.addEventListener("click", () => store._stopProfileDevices());
  });

  root.querySelectorAll("[data-action='activate-profile-device']").forEach((btn) => {
    btn.addEventListener("click", () => store._activateProfileDevice(btn.dataset.deviceId));
  });

  root.querySelectorAll("[data-action='resume-device']").forEach((btn) => {
    btn.addEventListener("click", () => store._resumeDevice(btn.dataset.deviceId));
  });

  root.querySelectorAll("[data-action='silence-device']").forEach((btn) => {
    // Per-device "Stop emission" pauses the emitter without silencing the
    // device — leaves it in the idle state so it can be resumed normally.
    btn.addEventListener("click", () => store._silenceDevices(
      [btn.dataset.deviceId],
      { setSuppress: false },
    ));
  });

  root.querySelectorAll("[data-action='discover-device']").forEach((btn) => {
    btn.addEventListener("click", () => store._discoverCapabilities([btn.dataset.deviceId]));
  });

  const resumeDiscovered = root.querySelector("[data-action='resume-discovered-devices']");
  if (resumeDiscovered) {
    resumeDiscovered.addEventListener("click", () => store._resumeDiscoveredDevices());
  }

  const resumeAll = root.querySelector("[data-action='resume-all-devices']");
  if (resumeAll) {
    resumeAll.addEventListener("click", () => store._resumeAllDevices());
  }

  const silenceAll = root.querySelector("[data-action='silence-all-devices']");
  if (silenceAll) {
    silenceAll.addEventListener("click", () => store._silenceAllDevices());
  }

  const speedSlider = root.querySelector("[data-action='speed-slider']");
  if (speedSlider) {
    speedSlider.addEventListener("input", (e) => {
      store._pendingSpeed = Number(e.target.value);
      store._scheduleRender();
    });
    speedSlider.addEventListener("change", (e) => store._setAutonomousSpeed(e.target.value));
  }

  const speedInput = root.querySelector("[data-action='speed-input']");
  if (speedInput) {
    speedInput.addEventListener("input", (e) => {
      store._pendingSpeed = Number(e.target.value);
      store._scheduleRender();
    });
    speedInput.addEventListener("change", (e) => store._setAutonomousSpeed(e.target.value));
  }

  const speedPresets = root.querySelectorAll("[data-action='speed-preset']");
  speedPresets.forEach((btn) => {
    btn.addEventListener("click", () => store._setAutonomousSpeed(btn.dataset.speed));
  });

  const heartbeatScaleSlider = root.querySelector("[data-action='heartbeat-scale-slider']");
  if (heartbeatScaleSlider) {
    heartbeatScaleSlider.addEventListener("input", (e) => {
      store._pendingHeartbeatTimeoutScale = Number(e.target.value);
      store._scheduleRender();
    });
    heartbeatScaleSlider.addEventListener("change", (e) => store._setHeartbeatTimeoutScale(e.target.value));
  }

  const heartbeatScaleInput = root.querySelector("[data-action='heartbeat-scale-input']");
  if (heartbeatScaleInput) {
    heartbeatScaleInput.addEventListener("input", (e) => {
      store._pendingHeartbeatTimeoutScale = Number(e.target.value);
      store._scheduleRender();
    });
    heartbeatScaleInput.addEventListener("change", (e) => store._setHeartbeatTimeoutScale(e.target.value));
  }

  const heartbeatScalePresets = root.querySelectorAll("[data-action='heartbeat-scale-preset']");
  heartbeatScalePresets.forEach((btn) => {
    btn.addEventListener("click", () => store._setHeartbeatTimeoutScale(btn.dataset.scale));
  });

  root.querySelectorAll("[data-action='delete-profile']").forEach(btn => {
    btn.addEventListener("click", () => store._confirmDeleteProfile(btn.dataset.profile));
  });

  root.querySelectorAll("[data-action='stop-scenario']").forEach(btn => {
    btn.addEventListener("click", () => store._stopScenario(btn.dataset.scenarioId));
  });

  root.querySelectorAll("[data-action='pause-scenario']").forEach(btn => {
    btn.addEventListener("click", () => store._pauseScenario(btn.dataset.scenarioId));
  });

  root.querySelectorAll("[data-action='resume-scenario']").forEach(btn => {
    btn.addEventListener("click", () => store._resumeScenario(btn.dataset.scenarioId));
  });

  root.querySelectorAll("[data-action='delete-saved-playback']").forEach(btn => {
    btn.addEventListener("click", () => store._deleteSavedPlayback(btn.dataset.identifier));
  });

  root.querySelectorAll("[data-action='load-playback-editor']").forEach(btn => {
    btn.addEventListener("click", () => store._loadPlaybackIntoEditor(btn.dataset.identifier));
  });

  root.querySelectorAll("[data-action='start-saved-playback']").forEach(btn => {
    btn.addEventListener("click", () => store._startSavedPlayback(btn.dataset.identifier));
  });

  const playbackSelect = root.querySelector("[data-action='playback-select']");
  if (playbackSelect) {
    playbackSelect.addEventListener("change", (e) => {
      store._playbackSelection = e.target.value;
      store._scheduleRender();
    });
  }

  root.querySelectorAll("[data-action='playback-import-field']").forEach((input) => {
    input.addEventListener("input", (e) => {
      const field = e.target.dataset.field;
      store._playbackImportDraft = {
        ...(store._playbackImportDraft || {}),
        [field]: e.target.value,
      };
      // Toggle Save disabled live without re-rendering the textarea (lose focus)
      const saveBtn = root.querySelector("[data-action='save-playback-import']");
      if (saveBtn) {
        saveBtn.disabled = !(store._playbackImportDraft.log_content || "").trim();
      }
      const clearBtn = root.querySelector("[data-action='clear-playback-import']");
      if (clearBtn) {
        clearBtn.disabled = !(
          (store._playbackImportDraft.log_content || "").trim()
          || (store._playbackImportDraft.name || "").trim()
        );
      }
    });
  });

  const saveBtn = root.querySelector("[data-action='save-playback-import']");
  if (saveBtn) {
    saveBtn.addEventListener("click", () => store._savePlaybackImport());
  }
  const clearImportBtn = root.querySelector("[data-action='clear-playback-import']");
  if (clearImportBtn) {
    clearImportBtn.addEventListener("click", () => store._clearPlaybackImport());
  }

  root.querySelectorAll("[data-action='toggle-scenario']").forEach((el) => {
    el.addEventListener("change", (e) => {
      store._toggleScenario(el.dataset.scenarioId, Boolean(e.target.checked));
    });
  });

  const imdInput = root.querySelector("[data-action='playback-inter-msg-delay']");
  if (imdInput) {
    imdInput.addEventListener("input", (e) => {
      store._playbackInterMsgDelay = e.target.value;
    });
  }

  const skipAnswers = root.querySelector("[data-action='playback-skip-answers']");
  if (skipAnswers) {
    skipAnswers.addEventListener("change", (e) => {
      store._playbackSkipAnswers = Boolean(e.target.checked);
    });
  }

  const searchInput = root.querySelector("[data-action='playback-search']");
  if (searchInput) {
    searchInput.addEventListener("input", (e) => {
      store._playbackSearchQuery = e.target.value;
      store._scheduleRender();
    });
  }

  const aaToggle = root.querySelector("[data-action='toggle-auto-answer']");
  if (aaToggle) aaToggle.addEventListener("change", (e) => store._setAutoAnswer(e.target.checked));

  const auToggle = root.querySelector("[data-action='toggle-answer-unknown']");
  if (auToggle) auToggle.addEventListener("change", (e) => store._setAnswerUnknownDevices(e.target.checked));

  const psToggle = root.querySelector("[data-action='toggle-preserve-state']");
  if (psToggle) psToggle.addEventListener("change", (e) => store._setPreserveState(e.target.checked));

  root.querySelectorAll("[data-action='toggle-device']").forEach(el => {
    el.addEventListener("change", () => {
      const d = store._devices.find(d => d.id === el.dataset.deviceId);
      if (d) store._toggleDeviceEnabled(d.id, d.enabled);
    });
  });

  root.querySelectorAll("[data-action='clear-device-log']").forEach((btn) => {
    btn.addEventListener("click", () => {
      const deviceId = btn.dataset.deviceId;
      void store._clearDeviceMessages(deviceId || null);
    });
  });

  root.querySelectorAll("[data-action='remove-code']").forEach(btn => {
    btn.addEventListener("click", () => store._removeExcludedCode(btn.dataset.deviceId, btn.dataset.code));
  });

  root.querySelectorAll("[data-action='add-code']").forEach(btn => {
    btn.addEventListener("click", () => store._addExcludedCode(btn.dataset.deviceId));
  });

  root.querySelectorAll("[data-action='show-entity-data']").forEach(el => {
    el.addEventListener("click", () => store._showEntityData(el.dataset.entityId));
  });

  root.querySelectorAll("[data-action='code-input']").forEach(input => {
    input.addEventListener("input", (e) => {
      store._newCodeInput = { ...store._newCodeInput, [input.dataset.deviceId]: e.target.value };
    });
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") store._addExcludedCode(input.dataset.deviceId);
    });
  });

  root.querySelectorAll("[data-action='reload-check']").forEach(chk => {
    chk.addEventListener("change", (e) => {
      store._profileReload = { ...store._profileReload, [chk.dataset.profile]: e.target.checked };
    });
  });

  root.querySelectorAll("[data-action='preload-check']").forEach(chk => {
    chk.addEventListener("change", (e) => {
      store._profilePreloadSchema = { ...store._profilePreloadSchema, [chk.dataset.profile]: e.target.checked };
    });
  });

  root.querySelectorAll("[data-action='reset-cache-check']").forEach(chk => {
    chk.addEventListener("change", (e) => {
      store._profileResetCache = { ...store._profileResetCache, [chk.dataset.profile]: e.target.checked };
    });
  });

  root.querySelectorAll("[data-action='eavesdrop-check']").forEach(chk => {
    chk.addEventListener("change", (e) => {
      store._profileEavesdrop = { ...store._profileEavesdrop, [chk.dataset.profile]: e.target.checked };
    });
  });

  root.querySelectorAll("[data-action='skip-hydrate-check']").forEach(chk => {
    chk.addEventListener("change", (e) => {
      store._profileSkipHydrate = { ...store._profileSkipHydrate, [chk.dataset.profile]: e.target.checked };
    });
  });

  root.querySelectorAll("[data-action='clear-log-check']").forEach(chk => {
    chk.addEventListener("change", (e) => {
      store._profileClearLog = { ...store._profileClearLog, [chk.dataset.profile]: e.target.checked };
    });
  });

  root.querySelectorAll("[data-action='clear-discovery-check']").forEach(chk => {
    chk.addEventListener("change", (e) => {
      store._profileClearDiscovery = { ...store._profileClearDiscovery, [chk.dataset.profile]: e.target.checked };
    });
  });

  root.querySelectorAll("[data-action='auto-answer-check']").forEach(chk => {
    chk.addEventListener("change", (e) => {
      store._profileAutoAnswer = { ...store._profileAutoAnswer, [chk.dataset.profile]: e.target.checked };
    });
  });

  root.querySelectorAll("[data-action='scenario-param']").forEach((input) => {
    const handler = () => {
      store._handleScenarioParamInput(input);
      hooks.updateLoaderStatus?.();
    };
    const dataType = (input.dataset.type || input.type || "text").toLowerCase();
    if (dataType === "checkbox") {
      input.addEventListener("change", handler);
    } else {
      input.addEventListener("input", handler);
      input.addEventListener("change", handler);
    }
  });

  const dismissNotice = root.querySelector("[data-action='dismiss-notice']");
  if (dismissNotice) {
    dismissNotice.addEventListener("click", () => { store._profileNotice = null; store._scheduleRender(); });
  }

  const manualTemplate = root.querySelector("[data-action='manual-template']");
  if (manualTemplate) {
    manualTemplate.addEventListener("change", (event) => {
      const select = event.target;
      const option = select.selectedOptions?.[0];
      if (option && option.value) {
        store._applyManualTemplate(option);
        select.value = "";
      }
    });
  }

  const resetLoader = root.querySelector("[data-action='reset-loader']");
  if (resetLoader) {
    resetLoader.addEventListener("click", () => {
      store._scenarioParams = { ...store._scenarioParams, [SCENARIO_LOAD_PROFILE]: {} };
      store._scheduleRender();
      store._persistLoaderDraft();
    });
  }

  hooks.updateLoaderStatus?.();
};
