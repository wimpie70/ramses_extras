/** Device Simulator Options section card. */

import { DeviceSimulatorSectionCard } from "./card/section-card.js";
import { buildOptions } from "./card/tabs/options-tab.js";

class DeviceSimulatorOptionsCard extends DeviceSimulatorSectionCard {
  constructor() {
    super("options", buildOptions);
  }
}

DeviceSimulatorOptionsCard.registerElement();
