/* global URLSearchParams */
/**
 * Reusable helpers for feature-owned contributions to the unified panel.
 *
 * The shell uses these helpers to find feature modules. Feature modules stay
 * declarative: they export a `panelContribution` object and the shell performs
 * loading, lifecycle handling and error isolation.
 */

// As main.js does: dynamic imports need a stamp of this page load, because
// a hard refresh does not always revalidate them. How often an import failed,
// by feature/module: a browser does not use a failed module URL again, so a
// retry gets another stamp.
const loadStamp = Date.now().toString(36);
const importAttempts = new Map();

/** The URL of a deployable JavaScript module of a feature. */
export const featureModuleUrl = (featureId, moduleName, attempt = 0) => {
  const base = window.ramsesExtras?.assetBase ?? "/local/ramses_extras";
  const params = new URLSearchParams();
  if (window.ramsesExtras?.version)
    params.set("v", window.ramsesExtras.version);
  params.set("_", attempt ? `${loadStamp}-${attempt}` : loadStamp);
  return `${base}/features/${featureId}/${moduleName}?${params}`;
};

/** Import a feature module; tests can inject a module under the same key. */
export const importFeatureModule = async (featureId, moduleName) => {
  const key = `${featureId}/${moduleName}`;
  const injected = window.ramsesExtras?.featureModules?.[key];
  if (injected) return injected;
  const attempt = importAttempts.get(key) ?? 0;
  try {
    const module = await import(featureModuleUrl(featureId, moduleName, attempt));
    importAttempts.delete(key);
    return module;
  } catch (err) {
    importAttempts.set(key, attempt + 1);
    throw err;
  }
};

/** Import the module of a custom element when it is not registered yet. */
export const ensureCustomElement = async (featureId, page) => {
  const element = page.element;
  if (!element) return false;
  if (customElements.get(element)) return true;
  if (!page.module) return false;
  try {
    await importFeatureModule(featureId, page.module);
  } catch {
    return false;
  }
  return Boolean(customElements.get(element));
};

const translationCache = new Map();

const languageOf = (language) =>
  (language || navigator.language || "en").split("-")[0].toLowerCase();

const interpolate = (text, params = {}) =>
  text.replace(/\{(\w+)\}/g, (match, key) => params[key] ?? match);

const lookup = (translations, key) =>
  key.split(".").reduce((value, part) => value?.[part], translations);

/** Fetch one translation file; null means that language is not there. */
const fetchTranslations = async (featureId, language) => {
  const base = window.ramsesExtras?.assetBase ?? "/local/ramses_extras";
  const params = new URLSearchParams();
  if (window.ramsesExtras?.version)
    params.set("v", window.ramsesExtras.version);
  params.set("_", loadStamp);
  const url = `${base}/features/${featureId}/translations/${language}.json?${params}`;
  const response = await fetch(url);
  if (response.status === 404) return null;
  if (!response.ok)
    throw new Error(
      `Translations of ${featureId} for ${language}: HTTP ${response.status}`,
    );
  return response.json();
};

/** The translator of a feature panel module, with English as fallback. */
export const featureTranslator = async (featureId, language) => {
  const lang = languageOf(language);
  const key = `${featureId}/${lang}`;
  if (!translationCache.has(key)) {
    const loading = (async () => {
      const selected = await fetchTranslations(featureId, lang);
      const fallback =
        lang === "en" ? null : await fetchTranslations(featureId, "en");
      return { selected, fallback };
    })();
    translationCache.set(key, loading);
    loading.catch(() => {
      if (translationCache.get(key) === loading) translationCache.delete(key);
    });
  }
  const { selected, fallback } = await translationCache.get(key);
  return (translationKey, params) => {
    const value =
      lookup(selected, translationKey) ?? lookup(fallback, translationKey);
    return typeof value === "string" ? interpolate(value, params) : translationKey;
  };
};

const TAB_ID = /^[a-z0-9][a-z0-9-]*$/;
const ELEMENT_NAME = /^[a-z][a-z0-9-]*-[a-z0-9-]+$/;
const SETTINGS_STEP = /^[a-z0-9_]+$/;
const simpleModule = (name) =>
  typeof name === "string" &&
  name.endsWith(".js") &&
  !name.includes("/") &&
  !name.includes("..");
const optionalFunction = (value) =>
  value === undefined || typeof value === "function";
const plainObject = (value) =>
  value && typeof value === "object" && !Array.isArray(value);

/** Validate a page declaration; the page unchanged when it is valid. */
const contributionPage = (page, partId) => {
  if (
    !page ||
    !TAB_ID.test(page.id) ||
    typeof page.name !== "string" ||
    !page.name ||
    !ELEMENT_NAME.test(page.element) ||
    !simpleModule(page.module) ||
    !optionalFunction(page.badge) ||
    (page.shared !== undefined && !TAB_ID.test(page.shared)) ||
    (page.config !== undefined && !plainObject(page.config))
  )
    throw new Error(`Invalid panel page in ${partId}`);
  return page;
};

/** Validate a settings editor declaration; it is unchanged when valid. */
const contributionSettingsPage = (page, partId) => {
  if (
    !page ||
    !ELEMENT_NAME.test(page.element) ||
    !simpleModule(page.module) ||
    (page.config !== undefined && !plainObject(page.config)) ||
    (page.absorbsSections !== undefined &&
      (!Array.isArray(page.absorbsSections) ||
        page.absorbsSections.some((step) => !SETTINGS_STEP.test(step))))
  )
    throw new Error(`Invalid settings page in ${partId}`);
  return page;
};

/** Validate a part declaration; the part unchanged when it is valid. */
const contributionPart = (part) => {
  const pages = Array.isArray(part?.pages) ? part.pages : null;
  if (
    !part ||
    !TAB_ID.test(part.id) ||
    typeof part.name !== "string" ||
    !part.name ||
    typeof part.icon !== "string" ||
    !part.icon ||
    !pages ||
    (!pages.length && !part.settingsPage) ||
    !optionalFunction(part.visible) ||
    !optionalFunction(part.badge) ||
    !optionalFunction(part.overviewRows) ||
    !optionalFunction(part.overviewBackground)
  )
    throw new Error(`Invalid panel part ${part?.id ?? "without an id"}`);
  if (part.settingsTab) {
    if (!TAB_ID.test(part.settingsTab) || !part.settingsTab.endsWith("-settings"))
      throw new Error(`Invalid settings tab of panel part ${part.id}`);
  }
  if (
    (part.settingsTab || part.settingsPage) &&
    (typeof part.settingsSection !== "string" || !part.settingsSection)
  )
    throw new Error(`Invalid settings section of panel part ${part.id}`);
  if (part.settingsPage) contributionSettingsPage(part.settingsPage, part.id);
  const ids = new Set();
  for (const page of pages) {
    contributionPage(page, part.id);
    if (ids.has(page.id) || page.id === part.settingsTab)
      throw new Error(`Duplicate panel tab ${page.id}`);
    ids.add(page.id);
  }
  return part;
};

/** Validate and return the panel contribution exported by a feature module. */
export const panelContributionOf = (module, featureId) => {
  const contribution = module?.panelContribution;
  if (
    !contribution ||
    contribution.featureId !== featureId ||
    !Array.isArray(contribution.parts)
  )
    throw new Error(`Invalid panel contribution for ${featureId}`);
  const ids = new Set();
  for (const part of contribution.parts) {
    contributionPart(part);
    if (ids.has(part.id)) throw new Error(`Duplicate panel part ${part.id}`);
    ids.add(part.id);
  }
  return contribution;
};

/** The ids a part of a contribution uses, including its settings tab. */
const partIds = (part) => [
  part.id,
  ...part.pages.map(({ id }) => id),
  ...(part.settingsTab ? [part.settingsTab] : []),
];

/** Move a contribution with a duplicate or reserved id to the errors. */
const rejectIdConflicts = (contributions, errors, reservedIds) => {
  const used = new Set(reservedIds);
  for (const [featureId, contribution] of contributions) {
    const ids = contribution.parts.flatMap(partIds);
    const duplicate = ids.find((id, index) =>
      used.has(id) || ids.indexOf(id) !== index,
    );
    if (!duplicate) {
      ids.forEach((id) => used.add(id));
      continue;
    }
    contributions.delete(featureId);
    errors.set(
      featureId,
      new Error(`Duplicate or reserved panel tab ${duplicate}`),
    );
  }
};

/** Load all contribution modules of enabled features without failing the panel. */
export const loadPanelContributions = async (
  manifests,
  reservedIds = [],
  language = undefined,
) => {
  const loaded = await Promise.all(
    manifests.map(async (manifest) => {
      const featureId = manifest.feature_id;
      const moduleName = manifest.module || "panel-contribution.js";
      try {
        const module = await importFeatureModule(featureId, moduleName);
        const contribution = module.createPanelContribution
          ? await module.createPanelContribution({
              t: await featureTranslator(featureId, language),
            })
          : module.panelContribution;
        return [
          featureId,
          panelContributionOf({ panelContribution: contribution }, featureId),
          null,
        ];
      } catch (err) {
        return [featureId, null, err];
      }
    }),
  );
  // Keep the backend order no matter which import finished first.
  const contributions = new Map();
  const errors = new Map();
  for (const [featureId, contribution, error] of loaded) {
    if (contribution) contributions.set(featureId, contribution);
    else errors.set(featureId, error);
  }
  rejectIdConflicts(contributions, errors, reservedIds);
  return { contributions, errors };
};

/** The parts of loaded contributions, each with its feature id attached. */
export const contributionParts = (contributions) =>
  [...contributions.values()].flatMap((contribution) =>
    contribution.parts.map((part) => ({
      ...part,
      featureId: contribution.featureId,
      contribution,
    })),
  );

/** Validate and return the overview example exported by a feature module. */
export const panelExampleOf = (example, featureId) => {
  const page = typeof example === "function" ? example : example?.page;
  if (typeof page !== "function")
    throw new Error(`Invalid panel example for ${featureId}`);
  return page;
};

/**
 * Load the overview examples declared for features without failing the panel.
 * `support` is the shell-owned fixture/drawing context passed to factories.
 */
export const loadPanelExamples = async (manifests, support) => {
  const loaded = await Promise.all(
    manifests.map(async (manifest) => {
      const featureId = manifest.feature_id;
      const moduleName = manifest.module || "panel-example.js";
      try {
        const module = await importFeatureModule(featureId, moduleName);
        const example = module.createOverviewExample
          ? await module.createOverviewExample(support)
          : module.overviewExample;
        return [featureId, panelExampleOf(example, featureId), null];
      } catch (err) {
        return [featureId, null, err];
      }
    }),
  );
  const examples = new Map();
  const errors = new Map();
  for (const [featureId, page, error] of loaded) {
    if (page) examples.set(featureId, page);
    else errors.set(featureId, error);
  }
  return { examples, errors };
};
