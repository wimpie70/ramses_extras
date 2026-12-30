/**
 * Schema-driven editor for backend-described per-device settings.
 *
 * The backend remains the owner of the schema, validation and storage. This
 * element only renders the described scalar values with Home Assistant's form
 * element and reports complete feature-scoped drafts to its caller.
 *
 * @module described-device-settings
 */

const clone = (value) => JSON.parse(JSON.stringify(value ?? {}));

/** The value as the user edits it, in the unit the description uses. */
export const displayValue = (setting, value) => {
  if (typeof value === 'number' && (setting.factor ?? 1) !== 1)
    return value / setting.factor;
  return value;
};

/** The value as it is stored, from what the user edited. */
export const storedValue = (setting, value) => {
  if (typeof value === 'number' && (setting.factor ?? 1) !== 1)
    return value * setting.factor;
  return value;
};

const integerOf = (setting) =>
  setting.integer ?? Number.isInteger(setting.default);

/** The ha-form field of one backend-described setting. */
export const fieldOfSetting = (setting) => {
  const factor = setting.factor ?? 1;
  const sample = setting.default;
  const field = { name: setting.key };
  if (setting.choices)
    Object.assign(field, {
      required: true,
      selector: {
        select: {
          mode: 'dropdown',
          options: setting.choices.map(([value, label]) => ({ value, label })),
        },
      },
    });
  else if (typeof sample === 'number')
    field.selector = {
      number: {
        min: setting.minimum / factor,
        max: setting.maximum / factor,
        step: setting.step ?? (factor === 1 && integerOf(setting) ? 1 : 'any'),
        mode: 'box',
        unit_of_measurement: setting.unit,
      },
    };
  else if (typeof sample === 'boolean') field.selector = { boolean: {} };
  else
    Object.assign(field, {
      default: setting.default || setting.empty,
      selector: { text: {} },
    });
  return field;
};

const wordsOf = (setting, value) => {
  if (setting.choices) {
    const found = setting.choices.find(([choice]) => choice === value);
    return found?.[1] ?? String(value ?? '');
  }
  if (typeof value === 'number') {
    const shown = displayValue(setting, value);
    return `${Number.isInteger(shown) ? shown : shown.toFixed(2).replace(/0+$/, '').replace(/\.$/, '')}${
      setting.unit ? ` ${setting.unit}` : ''
    }`;
  }
  if (typeof value === 'boolean') return value ? 'on' : 'off';
  return String(value ?? '');
};

const helpOf = (setting) => {
  const help = setting.help || '';
  if (typeof setting.default === 'boolean' || setting.default === undefined || setting.default === '')
    return help;
  const fallback = `Default: ${wordsOf(setting, setting.default)}.`;
  return `${help} ${fallback}`.trim();
};

/** Data for ha-form, converted to the units that are shown. */
export const displayData = (settings, values) =>
  Object.fromEntries(
    settings.map((setting) => [
      setting.key,
      displayValue(setting, values?.[setting.key] ?? setting.default),
    ]),
  );

/** Raw values to store, converted back from the units that are shown. */
export const storedData = (settings, values) =>
  Object.fromEntries(
    settings.map((setting) => [
      setting.key,
      storedValue(setting, values?.[setting.key] ?? setting.default),
    ]),
  );

export const DEVICE_SETTINGS_STYLE = `
  .device-setting-feature {
    padding: 12px 0 16px;
    border-top: 1px solid var(--divider-color);
  }
  .device-setting-feature:first-child { border-top: 0; padding-top: 0; }
  .device-setting-feature h3 { margin: 0 0 4px; font-size: 17px; font-weight: 500; }
  .device-setting-about { margin: 0 0 10px; color: var(--secondary-text-color); }
`;

/**
 * Mount backend-described device-setting sections in a caller-owned element.
 * Sections are objects with `id`, `title`, `settings`, `values` and optional
 * `errors`/`description`. `onChange` receives the full raw value object of a
 * section whenever Home Assistant's form changes.
 *
 * @param {HTMLElement} slot Where the sections are mounted.
 * @param {object} options Hass, sections, disabled state and change callback.
 * @returns {Array<object>} The ha-form elements that were mounted.
 */
export const mountDescribedDeviceSettings = (
  slot,
  { hass, sections = [], disabled = false, onChange },
) => {
  const forms = [];
  slot.replaceChildren();
  for (const section of sections) {
    const box = document.createElement('section');
    box.className = 'device-setting-feature';
    box.dataset.section = section.id;
    const title = document.createElement('h3');
    title.textContent = section.title;
    box.append(title);
    if (section.description) {
      const about = document.createElement('p');
      about.className = 'device-setting-about';
      about.textContent = section.description;
      box.append(about);
    }

    const form = document.createElement('ha-form');
    const settings = section.settings ?? [];
    const data = displayData(settings, section.values);
    form.hass = hass;
    form.schema = settings.map(fieldOfSetting);
    form.data = clone(data);
    form.disabled = disabled;
    form.error = section.errors ?? {};
    form.computeLabel = ({ name }) =>
      settings.find((setting) => setting.key === name)?.name ?? name;
    form.computeHelper = ({ name }) => {
      const setting = settings.find((item) => item.key === name);
      return setting ? helpOf(setting) : '';
    };
    form.localizeValue = (key) =>
      hass?.localize?.(`component.ramses_extras.selector.${key}`) || key;
    form._shownData = JSON.stringify(form.data);
    form.addEventListener('value-changed', (event) => {
      const shown = JSON.stringify(event.detail.value ?? {});
      if (shown === form._shownData) return;
      form._shownData = shown;
      onChange?.(section.id, storedData(settings, event.detail.value));
    });
    box.append(form);
    forms.push(form);
    slot.append(box);
  }
  return forms;
};
