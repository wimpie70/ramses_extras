/** Device Simulator Scenarios section card. */

import { DeviceSimulatorSectionCard } from "./card/section-card.js";
import { buildScenarios } from "./card/tabs/scenarios-tab.js";

class DeviceSimulatorScenariosCard extends DeviceSimulatorSectionCard {
  constructor() {
    super("scenarios", buildScenarios);
  }
}

DeviceSimulatorScenariosCard.registerElement();
