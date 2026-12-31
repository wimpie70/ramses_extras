/* global URL */
/**
 * The dashboard card `custom:ramses-rf-ui-home-card`: the view of the heating
 * on any dashboard. Loaded on every page, while its switch is on.
 *
 * Options: `controller` (one controller id; default all),
 * `show_other_devices` (default true), `show_ventilation` (default true),
 * `title`, `phone_columns` (zones per row on a phone-width card: 2, the
 * default, or 1), `controller_buttons` (default true: with more controllers,
 * buttons to pick one), `show_schedules` (default true: the schedules, and
 * the setpoints as buttons to change them, while they are on in the
 * settings of the heating).
 */

const { RamsesRfUiHomeCard } = await import(
  new URL(
    `./ramses-rf-ui-home-card.js${new URL(import.meta.url).search}`,
    import.meta.url,
  ).href
);

const CARD = "ramses-rf-ui-home-card";

if (!customElements.get(CARD)) {
  // Of its own: an element cannot have two names.
  customElements.define(CARD, class extends RamsesRfUiHomeCard {});
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: CARD,
    name: "RAMSES RF UI home",
    description:
      "Controllers, zones and their devices, with temperatures and heat demand.",
    preview: false,
  });
}
