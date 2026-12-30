/**
 * Small helpers for using Home Assistant's own form element in feature-owned
 * editors. The shell has its own copy of this loading logic because it is
 * versioned with the shell; feature modules use this framework helper.
 */

/** Make sure Home Assistant's <ha-form> element is defined. */
export const ensureHaForm = async () => {
  if (customElements.get("ha-form")) return true;
  try {
    // Loading a card editor pulls ha-form into the page.
    const helpers = await window.loadCardHelpers?.();
    const card = await helpers?.createCardElement({
      type: "entities",
      entities: [],
    });
    await card?.constructor?.getConfigElement?.();
  } catch {
    // fall through to the check below
  }
  return Boolean(customElements.get("ha-form"));
};

/** Initial form data: suggested values first, then defaults. */
export const initialData = (schema) => {
  const data = {};
  for (const field of schema ?? []) {
    const suggested = field.description?.suggested_value;
    if (suggested !== undefined && suggested !== null) {
      data[field.name] = suggested;
    } else if (field.default !== undefined) {
      data[field.name] = field.default;
    } else if (field.type === "expandable") {
      data[field.name] = initialData(field.schema);
    }
  }
  return data;
};
