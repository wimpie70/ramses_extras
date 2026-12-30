/** Device Simulator Devices section card. */

import { DeviceSimulatorSectionCard } from "./card/section-card.js";
import { buildDevices } from "./card/tabs/devices-tab.js";

class DeviceSimulatorDevicesCard extends DeviceSimulatorSectionCard {
  constructor() {
    super("devices", buildDevices);
  }
}

DeviceSimulatorDevicesCard.registerElement();
