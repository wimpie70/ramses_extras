/** Device Simulator Events section card. */

import { DeviceSimulatorSectionCard } from "./card/section-card.js";
import { buildEvents } from "./card/tabs/events-tab.js";

class DeviceSimulatorEventsCard extends DeviceSimulatorSectionCard {
  constructor() {
    super("events", buildEvents);
  }
}

DeviceSimulatorEventsCard.registerElement();
