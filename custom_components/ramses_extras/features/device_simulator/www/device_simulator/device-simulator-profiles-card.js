/** Device Simulator Profiles section card. */

import { DeviceSimulatorSectionCard } from "./card/section-card.js";
import { buildProfiles } from "./card/tabs/profiles-tab.js";

class DeviceSimulatorProfilesCard extends DeviceSimulatorSectionCard {
  constructor() {
    super("profiles", buildProfiles);
  }
}

DeviceSimulatorProfilesCard.registerElement();
