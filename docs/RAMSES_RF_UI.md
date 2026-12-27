# RAMSES RF UI

An app-like view of your `ramses_cc` heating system: every controller with
its zones and devices, live temperatures and heat demand, and the tools to
accept devices, put them in zones, rename and arrange things, check device
health and change the `ramses_cc` settings, all in one place.

It comes as:

- a **sidebar panel**, _RAMSES RF UI_, with tabs for Home, Ventilation, Gateways,
  Device management and Health, and the settings behind a gear. It can also show
  [all components in one place](#all-components-in-one-place);
- a **dashboard card**, `custom:ramses-rf-ui-home-card`, the Home view on
  any dashboard;
- a **dashboard**, _RAMSES RF UI_, built for you with a view per controller.

> The screenshots on this page use made-up demo data: the device ids and
> names are invented.

<a href="ramses-rf-ui/home-overview.png"><img src="ramses-rf-ui/home-overview.png" width="900"/></a>

## Contents

- [Enabling](#enabling)
- [The panel](#the-panel)
- [Home](#home)
  - [Choosing a controller](#choosing-a-controller)
  - [The controller card](#the-controller-card)
  - [Zones](#zones)
  - [Devices in a zone](#devices-in-a-zone)
  - [Hot water](#hot-water)
  - [Other devices](#other-devices)
  - [Gateways](#gateways)
  - [Show learned](#show-learned-not-in-schema)
- [Editing the system](#editing-the-system)
  - [Put a device in a zone](#put-a-device-in-a-zone)
  - [Edit device](#edit-device-move-retype-rename-take-out)
  - [Add a zone](#add-a-zone)
  - [Rename a zone](#rename-a-zone)
  - [Delete a zone](#delete-a-zone)
  - [Name a controller, gateway or device](#name-a-controller-gateway-or-device)
  - [Use the controller's zone name](#use-the-controllers-zone-name)
  - [Make main controller](#make-main-controller)
  - [Arrange zones](#arrange-zones)
  - [Order the devices of a zone](#order-the-devices-of-a-zone)
  - [Faked sensors](#faked-sensors)
  - [The M mark and the tag icon](#the-m-mark-and-the-tag-icon)
  - [What an edit does (schema only)](#what-an-edit-does-schema-only)
- [Device management](#device-management)
  - [Filters and search](#filters-and-search)
  - [The table](#the-table)
  - [Accept, Discard, Enable, Disable, Remove](#accept-discard-enable-disable-remove)
  - [The accept order](#the-accept-order)
  - [Owners](#owners)
- [Health](#health)
- [Settings](#settings)
- [All components in one place](#all-components-in-one-place)
  - [The overview](#the-overview)
  - [The components](#the-components)
  - [The gateways](#the-gateways)
  - [On a phone or a tablet](#on-a-phone-or-a-tablet)
  - [Its settings](#its-settings)
- [Phones, tablets and themes](#phones-tablets-and-themes)
- [The dashboard card](#the-dashboard-card)
  - [Adding the card](#adding-the-card)
  - [What it does not do](#what-it-does-not-do)
  - [Who can do what on the card](#who-can-do-what-on-the-card)
  - [Examples](#examples)
- [The dashboard](#the-dashboard)
  - [Adding the dashboard](#adding-the-dashboard)
  - [Its views](#its-views)
  - [It keeps itself up to date](#it-keeps-itself-up-to-date)
  - [Changing it](#changing-it)
- [Refresh, caching and browser history](#refresh-caching-and-browser-history)
- [Questions](#questions)

---

## Enabling

1. **Settings → Devices & services → Ramses Extras → Configure →
   Enable/Disable Features**, tick **RAMSES RF UI** (off by default).
2. Its own settings page, **Feature: RAMSES RF UI**, turns the sidebar panel
   and the dashboard card on or off (both on by default), and picks whether the
   panel shows [all components](#all-components-in-one-place) (off by default).
   Changes apply without a restart.

What it needs:

- A working `ramses_cc`. Nothing else is installed or changed on the
  `ramses_cc` side.
- For **Device management** and **Health**: the `ramses_cc` passive device
  scan. Turn it on in ⚙ **→ Advanced features → Enable passive device
  scan** (the gear in the panel, or the `ramses_cc` options). While
  it is off, Device management says so and links you there.
- The sidebar panel is shown to users allowed to change Home Assistant
  settings. The dashboard card can go on any dashboard, for anyone.

## The panel

Open **RAMSES RF UI** in the sidebar.

| Part                      | What it does                                                                      |
| ------------------------- | --------------------------------------------------------------------------------- |
| **RAMSES RF** title, ☰   | ☰ opens the Home Assistant sidebar on a narrow screen.                           |
| ⟳                         | Reloads everything now. It turns at each refresh, also when that is by itself.    |
| **30 s**                  | How often the panel [refreshes by itself](#refresh-caching-and-browser-history).  |
| ⚙                         | The [settings](#settings): the `ramses_cc` options, inside the panel.             |
| **Home**                  | Controllers, zones, devices. Also where the system is edited.                     |
| **Ventilation**           | Only when there is a fan: its speed, air and areas.                               |
| **Gateways** _N_          | The [gateways](#gateways); a red number counts the ones not connected.            |
| **Device management** _N_ | The devices the passive scan found; _N_ is how many.                              |
| **Health** _N_            | Devices with a problem; _N_ is how many.                                          |
| Search box                | On Device management and Health: filters on name, id, type, controller and owner. |

A blue bell with a number on **Device management** means that so many new
devices wait to be [accepted](#the-accept-order). It shows on every tab, and
goes away once you have accepted or discarded them all.

A red number in the corner of **Home** and **Device management** means that so
many faked sensors are not detected, and that their controller needs a
[power cycle](#power-cycle-the-controller).

<a href="ramses-rf-ui/accept-badge.png"><img src="ramses-rf-ui/accept-badge.png" width="860" alt="The tabs of the panel: Gateways with a red number 1, and Device management with 24 devices and a blue bell with the number 2"/></a>

---

## Home

Home shows each controller (temperature control system) with its zones and
their devices, live from the entity states. It is the same view as the
dashboard card, plus the editing tools.

### Choosing a controller

With more than one controller, a row of chips picks what to show:

- **All controllers** _N_: every controller, one under the other.
- One chip per controller: its name, id, and 🔥 _heating / zones_ (how many
  of its zones are calling for heat).

The choice is kept in the browser.

<a href="ramses-rf-ui/home-picker-annex.png"><img src="ramses-rf-ui/home-picker-annex.png" width="800"/></a>

_Only the second controller, "Annex", selected._

### The controller card

<a href="ramses-rf-ui/home-controller.png"><img src="ramses-rf-ui/home-controller.png" width="900"/></a>

- **Type badge** (CTL), **name** and **id**. The name is the schema `_name`
  when set, else the Home Assistant name. A tag icon after a name means it
  comes from the schema `_name` and Home Assistant has another name.
- **main**: with several controllers, the one `ramses_cc` puts newly
  accepted devices under (`main_tcs`). See
  [Make main controller](#make-main-controller).
- **Mode** and **Preset**: change the controller's mode (`heat`, `off`,
  `auto`, as the controller offers) and preset (`none`, `eco`, `away`, …)
  right here. They call the Home Assistant climate services.
- **Zones heating** _x / y_: how many zones are heating, of how many.
- **Rename**, **Make main controller**, **Add faked sensor**, **Add zone**,
  **Arrange zones**:
  see [Editing the system](#editing-the-system). **Add zone** only shows
  while the controller has a free zone number.
- **System devices**: the devices of the controller itself, such as the
  boiler interface (OTB) or a relay, in a row under the header.
- A controller without zones says **No zones yet.**

### Zones

<a href="ramses-rf-ui/home-zones.png"><img src="ramses-rf-ui/home-zones.png" width="900"/></a>

Each zone is a box:

- **Name** and **Zone** _NN_, with the zone's heating type when known
  (radiator valves, underfloor heating, …).
- **Status badge**: 🔥 **Heating**, **Idle** or another state, as `ramses_cc`
  reports it; `--` when there is nothing to report. The top edge is orange
  while the zone heats.
- **Temperature → setpoint** in large type.
- **window open**: shown while the zone's window sensor is open (the Kitchen
  above).
- **Mode: … until …**: when the zone is not following its schedule, for
  example a temporary override and when it ends (the Bathroom above).
- **Name differs: schema …, controller …**: the schema `_name` of the zone
  is not the name the controller has (Home office above). See
  [Use the controller's zone name](#use-the-controllers-zone-name).
- The zone tools (cog, pencil, bin) are **Edit device**, **Rename** and
  **Delete**: see [Editing the system](#editing-the-system). When the box is
  wide enough (one zone per row on a phone) they show with their labels.
- A click on the zone opens its Home Assistant climate entity.

### Devices in a zone

Every device of the zone is one line:

| Part       | Meaning                                                                                                                               |
| ---------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| Type badge | `RND`, `DTS`, `TRV`, `BDR`, … **Orange** when the device has a weak signal (the Hall TRV above).                                      |
| Name       | The schema `_name` if set (with the tag icon when Home Assistant has another), else the Home Assistant name. A long name ends in `…`; hover for the full name and id. |
| Id         | The RAMSES id, such as `04:056057`.                                                                                                   |
| **sensor** | The zone's temperature sensor (on wider boxes).                                                                                       |
| **M**      | Changed by hand in the panel; hover to see what: see [the M mark](#the-m-mark-and-the-tag-icon).                                      |
| **faked**  | A virtual sensor (**F** where there is no room for the word): see [Faked sensors](#faked-sensors).                                    |
| Reading    | The temperature, and for a valve or relay its heat demand: `20.9° · 48%`.                                                             |
| Battery    | Green: normal, red: low, grey: not reported, with the level when the device sends it.                                                 |

A click on a device opens its Home Assistant device page.

### Hot water

A controller with stored hot water (DHW) gets a **Hot water** box with its
temperature → setpoint, its mode, and its sensor and relay.

### Other devices

Heating devices that are in no zone: newly accepted ones, and ones taken out
of a zone (`orphans_heat`).

<a href="ramses-rf-ui/home-other.png"><img src="ramses-rf-ui/home-other.png" width="900"/></a>

- **seen in zone** _NN_: the zone the passive scan saw the device talk to;
  **Add to zone** will suggest it.
- **Add to zone**: opens the zone dialog
  ([Put a device in a zone](#put-a-device-in-a-zone)).
- **Restore faked**: on a device that was a [faked sensor](#restore-a-faked-sensor)
  and no longer is one in the schema, instead of **Add to zone**.
- **Bind**: on a [faked sensor](#faked-sensors) that is not bound yet, instead of
  **Add to zone**.
- The whole section is a drop target: drop a zone's device here to take it
  out of its zone.

### Gateways

In the panel they have their own tab, **Gateways**; the dashboard card has them
under the zones.

<a href="ramses-rf-ui/gateways.png"><img src="ramses-rf-ui/gateways.png" width="900" alt="The Gateways tab with three gateways, one of them not connected"/></a>

Every gateway (HGI) with:

- type, name (as in Home Assistant, unless it has its own in the schema) and
  id; ✎ to [name it](#name-a-controller-gateway-or-device);
- a badge with how it is connected: **USB**, **MQTT**, **ZIGBEE** or
  **NETWORK** (a serial port over the network);
- **active**: the gateway `ramses_cc` sends through;
- its link: **connected** (green), **connecting** (orange, while `ramses_cc`
  reloads) or **not connected** (red);
- packets received and the time of the last one;
- in the panel only, its port or MQTT address (a user name and password in it
  show as `***`). The card and the dashboard show just the badge, and Home
  Assistant users who are not administrators do not get the address at all;
- **OK** or **problem**: its status sensor. **OK** beats green, like a
  heart, when the gateway receives a packet (at most once a second). This only
  reads the counter `ramses_cc` already keeps: it sends nothing and opens no
  connection to the gateway or the MQTT broker. It does not beat when your
  device is set to reduce motion.

Three buttons act on the whole system. Home Assistant has the same ones on each
gateway's device page; here they are shown once:

- **Discover known devices**: asks the devices in the schema that have not been
  heard yet to answer. This sends radio messages.
- **Force update**: updates the entities now, instead of at the next scheduled
  update.
- **Sync topology**: saves the zones, hot water and devices RAMSES RF has
  learned to the `ramses_cc` settings now, instead of at the next automatic
  sync.

A button says **Working…** until it is done, then a line under the buttons says
how it went.

### Show learned (not in schema)

Home shows the system schema. Tick **Show learned (not in schema)** to also
see the zones and devices `ramses_rf` knows from the radio traffic but the
schema does not have. They carry a dashed **learned** badge and cannot be
edited. A zone you deleted from the schema shows up here again, because the
controller still has it: a sign that the schema and the real system differ.
The switch is kept in the browser.

<a href="ramses-rf-ui/home-learned.png"><img src="ramses-rf-ui/home-learned.png" width="900"/></a>

_The "Attic" zone and its TRV are known to `ramses_rf` but not in the
schema._

---

## Editing the system

All of these are on the Home tab of the panel (not on the dashboard card).

### Put a device in a zone

Two ways:

- **Drag** a device from _Other devices_ onto its zone. The zone you hover
  is outlined:

  <a href="ramses-rf-ui/home-drop-target.png"><img src="ramses-rf-ui/home-drop-target.png" width="800"/></a>

- Or click **Add to zone** on the device.

Either way the zone dialog opens:

<a href="ramses-rf-ui/dialog-add-to-zone.png"><img src="ramses-rf-ui/dialog-add-to-zone.png" width="460"/></a>

- **Name**: optional, saved with **Save name**, see
  [Name a device](#name-a-controller-gateway-or-device).
- **Controller**: the accepted controllers. It starts on the one the device was
  dropped on, or where the scan saw it, else on the main one (`main_tcs`).
- **Zone**: the zones of that controller. It starts on the zone the device was
  dropped on, or the zone the scan saw it in. A zone that already has a
  sensor says **· has a sensor**. For a controller with no zones, use
  **Add zone** on it first.
- **Device type**: what the device is. Sensors (thermostat, DTS92, DTS92E,
  round thermostat TR87RF, analog thermostat) become the zone's **sensor**.
  Actuators (radiator valve, radiator valve 00:, relay BDR91) become one of
  its **actuators**. The type is saved as the device's `_class`.
- **Save**: puts the device in the zone, takes it out of any other zone or
  orphan list, and reloads `ramses_cc`.

### Edit device (move, retype, rename, take out)

The cog button on a zone opens **Edit device** for the devices of that zone:

<a href="ramses-rf-ui/dialog-edit-device.png"><img src="ramses-rf-ui/dialog-edit-device.png" width="460"/></a>
<a href="ramses-rf-ui/dialog-edit-device-picker.png"><img src="ramses-rf-ui/dialog-edit-device-picker.png" width="460"/></a>

- **Device**: pick which device of the zone to edit. The other fields follow
  the device you pick: its name, its controller, its zone (**· its zone now**),
  its type.
- **Name** + **Save name**: saves only the name. The dialog stays open and says
  **Name saved.**, so you can change the zone or type next.
- **Controller**: starts on the one the device is in. Pick another accepted
  controller to move the device there; **Zone** then lists its zones.
- **Zone**: pick another zone to move it.
- **Device type**: change its type, and with it whether it is the zone's
  sensor or an actuator.
- **Take out of zone**: moves it to _Other devices_ (`orphans_heat`), out of
  every zone.
- **Save** applies the zone and type and closes. **Cancel**, Escape or a click
  beside the dialog closes it without saving. With a name typed but not saved,
  Save, Take out of zone and picking another device ask you to save the name
  first.

A radiator valve that is also the zone's sensor stays its sensor when you save.

RAMSES RF reloads after each save that changes something. Meanwhile the zones
stay on the screen, with a note above them. A save made while it reloads shows
**Saving…** and goes through once it is back.

On a computer you can also drag a device from one zone onto another, or onto
_Other devices_ to take it out. On a phone, use Edit device.
While you drag, the device stays in its zone, faded. Dropping it does not move it
yet: the panel first asks, with the zone dialog or a question. If you cancel, the
device stays where it was.

### Add a zone

For a zone the system did not detect: **Add zone** on the controller.

<a href="ramses-rf-ui/dialog-add-zone.png"><img src="ramses-rf-ui/dialog-add-zone.png" width="460"/></a>

- **Zone number**: the free numbers of the controller, 00 to 0B.
- **Zone name**: optional.
- **Zone type**: **Not set (RAMSES RF decides)**, or radiator valves,
  underfloor heating, zone valve, mixing valve, electric heat.

The zone starts empty: put its sensor and valves in it afterwards. The
controller itself does not get the zone (see
[schema only](#what-an-edit-does-schema-only)).

### Rename a zone

The pencil button on a zone:

<a href="ramses-rf-ui/dialog-rename-zone.png"><img src="ramses-rf-ui/dialog-rename-zone.png" width="460"/></a>

The name is saved as the zone's `_name` in the schema, which `ramses_cc` then
uses. It works for any zone, also one with no devices. The greyed text is
the Home Assistant name, used while the schema has none; clear the box to
remove the schema name and go back to it.

> Saving a name overwrites the Home Assistant entity name. It is usually
> better to rename the entity in Home Assistant (and regenerate the entity
> ids there). The dialog says so too.

### Delete a zone

The bin button on a zone, after a confirmation. Its devices are not lost:
they go to _Other devices_ (`orphans_heat`) and can be put in another zone.

Only the schema changes, so the zone's own device and its entities stay in
Home Assistant. `ramses_cc` may then give the notice _Devices no longer in
schema_. If you do not need them any more, delete the device in Home
Assistant: **Settings → Devices & services → RAMSES RF**, open the device and
choose **Delete** in its ⋮ menu.

### Name a controller, gateway or device

- Controller: **Rename** on the controller card.
- Gateway: ✎ on its row under _Gateways_.
- Any other device: the **Name** box in **Edit device** (or **Add to zone**
  for a device in no zone), then **Save name**.

<a href="ramses-rf-ui/dialog-rename-controller.png"><img src="ramses-rf-ui/dialog-rename-controller.png" width="460"/></a>

The name is saved as `_name` on the device's entry in the schema. `ramses_cc`
uses it as the device's name, and the panel shows it instead of the Home
Assistant name, with a tag icon while the two are not the same. A blank name removes it. As for zones, renaming
the entity in Home Assistant is usually the better choice.

### Use the controller's zone name

When a zone's schema `_name` is not the name the controller has, the zone
shows **Name differs: schema "…", controller "…"** and a **Use controller
name** button, which puts the controller's name in the schema.

### Make main controller

With more than one controller, the one marked **main** is the one
`ramses_cc` puts the devices it accepts under. **Make main controller** on
another controller sets it as `main_tcs` in the schema, after a
confirmation.

### Arrange zones

**Arrange zones** on a controller lets you order its zones: drag a zone, or
use ◀ ▶. Click **Done** when finished.

<a href="ramses-rf-ui/home-arrange.png"><img src="ramses-rf-ui/home-arrange.png" width="900"/></a>

Only the display order changes, for every browser and the dashboard card.
The zone numbers and the schema stay as they are.

### Order the devices of a zone

When a zone has several valves, or several other devices of the same type, there
is a small **⇅** on the line between two of them. Click it to swap the two:

<a href="ramses-rf-ui/devices-order.png"><img src="ramses-rf-ui/devices-order.png" width="632" alt="The living room zone before and after a click on the arrows between its two valves: they changed places"/></a>

- The zone's **sensor always comes first**, so it has no arrows.
- There are arrows only between two devices of the **same type** that are next to
  each other, not between a valve and a relay.
- Only the display order changes, for every browser and the dashboard card. As
  with the zone order, the schema stays as it is, so `ramses_cc` does not reload.
- A device that is new in the zone comes last.

To move a device to **another zone**, drag it there as before.

### Faked sensors

A faked sensor is a **virtual** device: `ramses_cc` sends the temperature of a
Home Assistant sensor to the controller, as a real thermostat or hot water
sensor does. So a zone can follow any temperature sensor Home Assistant knows.

There are two kinds: a **room sensor** for a zone and a **hot water sensor**.
You pick which device it pretends to be, from the types that fit:

| For       | Device type                        | Its id starts with |
| --------- | ---------------------------------- | ------------------ |
| A zone    | Thermostat (`THM`)                 | `03:`              |
| A zone    | Digital thermostat, DTS92 (`DTS`)  | `12:`              |
| A zone    | Digital thermostat, DTS92E (`DT2`) | `22:`              |
| A zone    | Round thermostat, TR87RF (`RND`)   | `34:`              |
| Hot water | Hot water sensor (`DHW`)           | `07:`              |

They all do the same: only the id, which the controller sees, is different. If the
controller does not accept one, remove it and add another type. Radiator valves and
relays cannot be faked. The gateway must be able to send as another device: an
evofw3 type can, a Honeywell HGI80 cannot.

**This works only for RF2 zones**: in a zone with an RF3 device, faking does not
work. It was tested on two controllers with RF3 enabled firmware.

<a href="ramses-rf-ui/dialog-faked.png"><img src="ramses-rf-ui/dialog-faked.png" width="900" alt="The dialog to add a faked sensor, and the dialog to bind it"/></a>

1. Click **Add faked sensor** on the controller. Pick the zone (or the hot
   water), the device type, the Home Assistant sensor the temperature comes from,
   and a name if you like. A zone that has a sensor already cannot be picked: take that sensor
   out first. **Add sensor** puts the device in the schema, and `ramses_cc`
   reloads.

   **Temperature from** is a search. Click it and type a part of the name or the
   entity id, for example `guest shelf`: the order of the words, capitals and
   accents do not matter. Then click the sensor in the list, or use the arrow
   keys and Enter. **None: nothing is sent**, the first in the list, is for when
   you do not want to pick a sensor yet. It works the same when you pick another
   sensor later, and in **Restore faked**.

   <a href="ramses-rf-ui/dialog-faked-search.png"><img src="ramses-rf-ui/dialog-faked-search.png" width="460" alt="The search for a Home Assistant temperature sensor in the dialog"/></a>

2. The controller does not know the sensor yet. On the controller, start binding
   the sensor **of the same zone** (in its installer menu), then click **Bind**.
3. The request is not sent to one controller: every controller in range hears it,
   and the one that is binding answers, for the zone it is binding. The panel reads
   both from the answer, puts the sensor **there**, and tells you when that is not
   what you picked. `ramses_cc` reloads once more. Without an answer nothing
   changes: start binding on the controller again and click **Bind** again.
4. **Check that the controller shows the sensor as bound.** The panel knows that
   the controller answered, not that it finished: only the controller shows that.
   If it does not, click the **faked** mark and bind again.

You can close the dialog in between: the sensor waits under _Other devices_, with
a **Bind** button. It does not have to be accepted in Device management: you added
it yourself, so it is **accepted** from the start.

From then on its temperature is sent when it changed by 0.1 °C or more (looked at
once a minute), and at least every 15 minutes. **When the Home Assistant sensor
is unavailable nothing is sent**, not an old temperature. The controller then
sees a sensor that went quiet, as with an empty battery.

The **faked** mark on the device:

- **blue**: its temperature is being sent;
- **orange**: nothing is sent, because it is not bound, has no Home Assistant
  sensor, that sensor is unavailable, or it is no longer a faked sensor in the
  schema (see below). Hover to see which.

It has the same colour in Device management. Click the mark on Home to pick
another Home Assistant sensor, bind again or **Remove** the sensor. Removing it
does not unbind it on the controller: do that there.

#### Restore a faked sensor

When the system schema is cleared, your faked sensors are gone from it, but the
controller still has them and waits for their temperature. Ramses Extras remembers
every faked sensor that was in a zone: its id, device type, name and zone, and
**the Home Assistant sensor it takes its temperature from**.

<a href="ramses-rf-ui/dialog-restore.png"><img src="ramses-rf-ui/dialog-restore.png" width="460" alt="The dialog to restore a faked sensor"/></a>

1. Wait until the controller reports the sensor again: RAMSES RF then lists it as
   a real one, in its zone or under _Other devices_. **Sync topology** on the
   gateway (HGI) can speed that up. If it is not reported, you are asked to
   [power cycle the controller](#power-cycle-the-controller).
2. Click **Restore faked** on the sensor: the orange icon at the right in its zone
   (picture below), or the button under _Other devices_, in Device management and
   in Health. Whether it is new, accepted or removed there does not matter.
3. The zone and the Home Assistant sensor are filled in as they were; you can
   change them. Click **Restore**.

<a href="ramses-rf-ui/restore-faked.png"><img src="ramses-rf-ui/restore-faked.png" width="900" alt="The Restore faked icon on a sensor in its zone, and the button on one under Other devices"/></a>

The sensor gets the same id as before, so you do not have to bind it again: its
temperature is sent again within a minute or two. If the controller no longer has
it, bind it again.

`ramses_cc` only knows a faked sensor after a reload, and it can skip that reload.
If the **faked** mark stays orange for longer than two minutes, reload the RAMSES
RF integration once in Home Assistant.

A sensor that you removed with **Remove** is not offered. A new faked sensor is
remembered within a minute after it is bound.

##### Power cycle the controller

After a schema reset, RAMSES RF finds the zones again, but a controller does not
always report the faked sensor by itself. When a zone (or the hot water) is back in
the system schema for **5 minutes** and its faked sensor is not detected, not even
as a new device, a heads-up asks you to power cycle that controller:

- on Home, in the section of the controller, above its name. The zones it is about
  have a red edge;
- in Device management, on the line of the controller.

A red number counts the sensors it is about: in the corner of the **Home** and
**Device management** tabs for all controllers, and at the top of Home on the button
of each controller, when there are several.

<a href="ramses-rf-ui/power-cycle.png"><img src="ramses-rf-ui/power-cycle.png" width="900" alt="The heads-up to power cycle a controller, above it on Home, with a red edge on the zone that misses its faked sensor, and a red 1 on the tabs and on the button of the controller"/></a>

1. Switch the controller off and on again.
2. Click **I have power cycled my controller**. The heads-up goes away, also in
   other browsers and after a restart of Home Assistant. There is no other way to
   hide it, but it also goes away by itself when the sensor is detected.
3. When the controller reports the sensor, use **Restore faked** as above.

Nothing is added to the system schema until the controller reports the sensor. If
it no longer has the sensor, for example because you reset the zone on it, click
**Forget** in the heads-up, and [add and bind a new one](#faked-sensors).

If the sensor is still not reported, nothing more is asked, and it is lost after
one month. When it was detected and disappears again, for example after another
schema reset, the heads-up is back.

##### Lost, and forgotten

When nothing reports the sensor for **one month**, it is **lost**. Home, Device
management and Health then show an alert with the zone it was last seen in, and it
is in Device management with the status **lost**.

<a href="ramses-rf-ui/faked-lost.png"><img src="ramses-rf-ui/faked-lost.png" width="900" alt="The alert about a lost faked sensor, and its row in Device management"/></a>

- If the controller still has it, press **Sync topology** on the gateway (HGI).
  As soon as it is reported, it is not lost any more and you can restore it.
- **Dismiss** only hides the alert, in this browser. The sensor stays remembered.
- **Forget**, on its row in Device management, gets rid of it, after a warning. If
  the controller still has it, unbind it there.

A forgotten sensor is kept for one month, out of sight. If it is reported again in
that time, **Restore faked** is back, with its zone and Home Assistant sensor.
After that month it is gone for good, and shows as a new, real device. The dialog
of Restore faked has the same **Forget**.

Adding, binding, sending and removing use the `ramses_cc` actions `bind_device`,
`put_room_temp`, `put_dhw_temp` and `remove_device`. Do not also send temperatures
to the same sensor with an automation.

### The M mark and the tag icon

- **M** (orange) on a device: it was changed by hand in the panel: put in a
  zone, moved, taken out, left without a zone by a deleted zone, or its
  owner edited. The mark goes away by itself when it says nothing any more,
  for example when the device is back in the zone `ramses_rf` detected for
  it. Devices that only follow a gateway's new owner are not marked.
  **Hover over the M** to see [what was changed](#what-the-m-mark-tells).
- **Tag icon** after a name: the name comes from the schema `_name`, and Home
  Assistant has another name for it; hover to see that name. `ramses_cc` gives
  the `_name` to Home Assistant, so the icon goes away a moment after most
  renames. It stays when you named the device yourself in Home Assistant.
  Zones have no M.

The marks are kept by Ramses Extras, not in the schema.

#### What the M mark tells

Hover over the **M** with the mouse. The hint has one line for each thing that
was changed, as it was before → as it is now:

<a href="ramses-rf-ui/m-mark-hint.png"><img src="ramses-rf-ui/m-mark-hint.png" width="600" alt="The hint on the M of a relay: Zone: Hall (zone 02) → Bathroom (zone 03), Type: TRV → BDR"/></a>

| Line      | Shown when                                                                                             |
| --------- | ------------------------------------------------------------------------------------------------------ |
| **Zone**  | The device was put in a zone, moved or taken out (`no zone`). A move to another controller names both. |
| **Type**  | Another device type was chosen.                                                                        |
| **Name**  | The schema `_name` was set, changed or removed (`not set`).                                            |
| **Owner** | The owner was edited.                                                                                  |

- _Before_ is the value from before the first change, also after several
  changes. A change that was undone is not listed.
- A deleted zone is shown by its number only.
- For a device changed before this was added, only the zone it came from can be
  shown, when it is known. Otherwise the hint only says that the device was
  changed by hand.

### What an edit does (schema only)

Every edit above changes the `ramses_cc` **system schema**, exactly as
⚙ _→ System schema_ would, after checking it. `ramses_cc` then reloads
to apply it.

Nothing is sent to the controller or the devices, except for a
[faked sensor](#faked-sensors), which is bound and sends its temperature:

- a zone added here does not exist on the controller;
- a moved or removed device keeps its binding in the controller;
- `ramses_cc` may later place a device again from what it learns from the
  traffic.

---

## Device management

The devices the `ramses_cc` passive device scan found, and what you decided
about them.

<a href="ramses-rf-ui/devices.png"><img src="ramses-rf-ui/devices.png" width="900"/></a>

### Filters and search

- **All**, **New**, **Accepted**, **Lost**, **Discarded**, **Removed**, each
  with its count.
- The search box (top right) matches name, id, type, the controller it is
  bound to, and owner.

<a href="ramses-rf-ui/devices-new.png"><img src="ramses-rf-ui/devices-new.png" width="800"/></a>

_The **New** filter._

<a href="ramses-rf-ui/devices-search.png"><img src="ramses-rf-ui/devices-search.png" width="800"/></a>

_A search for "bathroom"._

### The table

| Column        | Shows                                                                                                                                                                          |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Device**    | Its Home Assistant name and its id.                                                                                                                                            |
| **Type**      | The type the scan thinks it is, and how sure it is (high, medium, low). A battery icon for battery devices. Hover for the message codes seen.                                  |
| **Status**    | new, accepted, lost, discarded, removed; also **disabled**, **faked**, and health problems such as **Weak signal** or **Class mismatch**.                                      |
| **Bound to**  | The controller and **zone** of the device: see [Bound to](#bound-to).                                                                                                          |
| **Owner**     | See [Owners](#owners).                                                                                                                                                         |
| **RSSI**      | Signal strength in dBm (closer to 0 is better): **green** is good (-75 or better), **orange** is weak (-76 to -95), **red** is very weak. The limits are those of `ramses_rf`. |
| **Last seen** | How long ago it was heard. Hover for the packets sent and received.                                                                                                            |

New devices come first, as they wait for **Accept**. With every filter the
devices are in order of type, then of name.

The zone ids `ramses_cc` keeps notes under (`<controller>_<zone>`) are not
devices and are not listed.

#### Bound to

- A **new** device shows the controller and zone the radio scan saw it with.
- Once it is **accepted**, it shows the controller and zone it has in the
  **schema**, also after you move it or put it in a zone. Hover over it to see
  what the radio scan saw.
- **seen:** _controller · zone_, in grey: the schema has no controller for the
  device yet, and this is what the radio scan saw. Put it in a zone on Home.
- **last seen in:** _controller · zone_, in grey: a device that was a
  [faked sensor](#restore-a-faked-sensor), and this is the zone it had. The
  controller has not said yet where it is now.
- A **controller** always shows –: it is not bound to anything.

### Accept, Discard, Enable, Disable, Remove

| Status         | Buttons                                                                                                                                                  |
| -------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| new            | **Accept**: add it to the schema. **Discard**: ignore it (after a confirmation).                                                                         |
| discarded      | **Accept**: use it after all. Not when it [never sent anything](#a-discarded-device-that-never-sent-anything).                                           |
| accepted, lost | **Disable** / **Enable**: stop or start using it, it stays in the schema. **Remove**: take it out of the schema (after a confirmation).           |

**Accept** and **Discard** are next to the status, the other buttons at the end of
the row. Discarded one by mistake? Choose the **Discarded** filter and press
**Accept**. A device that was a [faked sensor](#restore-a-faked-sensor) also has
**Restore faked** next to its status, or only **Forget** when it is **lost**.

These call the `ramses_cc` services, as its _Review discovered devices_ does. An
accepted device that `ramses_cc` keeps no record of, such as a faked sensor, only
has **Remove**.

**Remove** changes the schema only: the device and its entities stay in Home
Assistant until you [delete them there](#delete-a-zone).

While there are new devices, a note at the top reminds you: **before you
accept a device, check that it is bound to the right controller** (the
_Bound to_ column). If it is not, you would have to correct it by hand in the
schema; it is better to wait until the scan has worked it out.

#### A discarded device that never sent anything

It has no **Accept**, but the text _It never sent anything_ next to its status.
Mostly it is what is left of a [faked sensor](#restore-a-faked-sensor) you removed:
RAMSES RF does not know any more that it was faked, so **Accept** would add it as a
real sensor that never sends. Its **Last seen** can have a time: that is when the
controller last sent something to it. When the device sends something after all,
**Accept** shows. A gateway always has **Accept**.

To take it off the list: ⚙ → **Clear cache** → **Clear discovery state (found
devices list)**. This empties the whole list: every device that still sends comes
back as new, also the others you discarded. Do not tick **Clear schema** for this:
that removes your controllers, zones and devices.

#### A controller that is not yours

A neighbour's controller shows as new, and so does each of its valves and
thermostats. Nothing uses them as long as you do not accept them. **Not mine** on
the new controller discards it and all the new devices heard with it at once:

<a href="ramses-rf-ui/devices-not-mine.png"><img src="ramses-rf-ui/devices-not-mine.png" width="900" alt="A new controller with the buttons Accept, Discard and Not mine, and three new devices bound to it"/></a>

- It first shows the list. Check that none of them is yours: the scan can
  have a device under the wrong controller.
- It leaves out the devices you accepted, the ones in the schema and your faked
  sensors.
- The button is only there when new devices were heard with the controller.
  Without them, **Discard** does the same.
- A valve can be heard hours later. A note above the list then names the new
  devices of a controller you discarded, or that has another owner in the
  schema, with the same button.
- To take it back, press **Accept** on each device under the **Discarded** filter,
  the controller first. Until then its devices
  [wait for it](#the-accept-order).

### The accept order

Devices are accepted in order, so the schema is built right:

1. a **gateway** (HGI, `18:`) first;
2. then a **controller** (`01:`, `23:`, CTL): until a gateway is accepted its
   Accept is off and says **Accept the gateway (HGI) first.**;
3. then the **heating devices** (TRVs, thermostats, relays, boiler
   interface, …) of that controller: until the controller a device was heard
   with is in the schema, it says **Accept controller 01:… first.** One that was
   not heard with a controller yet waits for any: **Accept a controller first.**

Having another controller is not enough: `ramses_cc` would put the device under
your main controller, without telling you.

The same would happen after a restart, until the device is heard again. A device of
another controller than the main one then says **Wait until RAMSES RF hears it with
controller 01:… again.** Accept is back by itself once it is.

RAMSES RF reloads when you accept a gateway. The devices that are not accepted yet
disappear from the list then, and are back as soon as they are heard again.

<a href="ramses-rf-ui/devices-fresh.png"><img src="ramses-rf-ui/devices-fresh.png" width="900"/></a>

_A new install: only the gateway can be accepted yet._

### Owners

The **Owner** column is the `_owner` of the device in the schema. It is how
`ramses_cc` tells your devices from a neighbour's.

- A **gateway** can get any owner name: a text field while it is new
  (the schema's own owner is the greyed hint), an edit box once accepted. It
  saves when you leave the box or press Enter; Escape undoes. An **other**
  chip shows when it is not the schema's own owner.
- Giving a gateway an owner also sets the schema's own owner when there is
  none, as `ramses_cc` does when it adopts a gateway. Until then it counts as
  `me`, so the devices of `me` get the new name too.
- Changing a gateway's owner changes only that gateway. The devices follow
  when you also make it the schema's own owner: the panel asks (see below).
- Every **other device** takes the owner of an accepted gateway: `–` until a
  gateway is accepted, then the first gateway's owner, or a list to choose
  from when gateways have different owners.
- The list also shows when the owner a device has in the schema is
  [missing or another one](#correct-the-owner-of-a-device).
- A device whose owner is not the schema's own is treated as someone else's,
  and `ramses_cc` blocks it.

The panel asks first when a gateway would get an owner other than the
schema's own. `ramses_cc` would then leave that gateway out, and if it is
your only gateway there is no radio and no device is found. You can set the
schema's own owner to the same name (the devices with the old owner follow),
or keep it anyway.

If a gateway already has another owner, `ramses_cc` does not use it. A note at
the top of Home, Device management and Health says so:

<a href="ramses-rf-ui/devices-foreign.png"><img src="ramses-rf-ui/devices-foreign.png" width="900" alt="The note about a gateway of the owner neighbour, with the buttons Use this gateway as mine and Dismiss"/></a>

| If the gateway is…                              | Press                            | What changes                                                                                   |
| ----------------------------------------------- | -------------------------------- | ---------------------------------------------------------------------------------------------- |
| a neighbour's                                   | **Dismiss**                      | Nothing. The note is hidden in this browser, until the gateway gets another owner.             |
| yours, with the wrong owner                     | **Use this gateway as mine**     | Only this gateway: it gets the schema's own owner.                                             |
| yours, and all your devices have its owner name | **Use "…" for the whole schema** | The schema's own owner becomes that name, so the gateway and your devices are all yours again. |

- The last button only shows when no device has the schema's own owner and
  another device has the same owner as the gateway. To rename your own owner in
  any other case, use **System owner name** in
  ⚙ _→ System schema_.
- The two repairs ask first, and `ramses_cc` then reloads.
- The note is **red** when there is no other gateway: no device is detected then.
  It cannot be dismissed.
- The gateway may be missing from the list in Device management, which only has
  devices the scan has heard. The note then says so, and its buttons still work.
- There is no note for a gateway you took out of the gateway pool yourself.

#### Correct the owner of a device

With one owner in use, the owner of a controller, valve, thermostat or relay is
plain text: there is nothing else to choose. It becomes a list in two cases.
Pick a name and it is saved at once.

**The device has another owner**, here the Annex controller. `ramses_cc` takes it
for a neighbour's: it is blocked, and its status is **removed**. If it is yours,
pick your own owner. If it is a neighbour's, leave it as it is.

> [!IMPORTANT]
> **After you pick your own owner, the device still shows as removed.** The owner
> is saved, but `ramses_cc` updates the status later, in two steps: first **new**,
> then **accepted**. To do it now, press **Sync topology** under
> [Gateways](#gateways) on Home **twice**, and wait for "Synced." each time. Or
> wait: it takes about 10 minutes, or longer if the device has not been heard yet.
>
> **Do not press Accept or Discard** while it shows as new. Accept can move the
> device to another zone, and Discard removes it from the schema.

<a href="ramses-rf-ui/devices-owner-list.png"><img src="ramses-rf-ui/devices-owner-list.png" width="900" alt="The Owner list of a controller with the owner neighbour: home, neighbour"/></a>

Device management shows the same heads-up above the devices, with the ids, until
the status is right. In some cases `ramses_cc` never corrects the status, for
example when it has no scan data of the device. The heads-up then stays until you
press **Dismiss**, which hides it in this browser. It shows again when another
device needs it, or when the same device needs it another time:

<a href="ramses-rf-ui/devices-owner-saved.png"><img src="ramses-rf-ui/devices-owner-saved.png" width="900" alt="The heads-up: Owner saved, status not updated yet, for the Annex controller, with a Dismiss button"/></a>

**The device has no owner**, here the Living room thermostat. The list shows `–`
until you pick one. A device that is still new has no list: **Accept** gives it
its owner.

<a href="ramses-rf-ui/devices-owner-missing.png"><img src="ramses-rf-ui/devices-owner-missing.png" width="900" alt="The Owner list of a thermostat without an owner: –, home"/></a>

The list has the schema's own owner, the owners of the accepted gateways and the
owner the device has now. Another name cannot be typed, because a typing error
would block your own device.

A **second controller** can have another owner, but only do that for a
neighbour's: two controllers of your own need the same owner, the schema's own.

---

## Health

The devices with a problem, with the same columns, buttons and order as Device
management:

<a href="ramses-rf-ui/health.png"><img src="ramses-rf-ui/health.png" width="900"/></a>

| Problem            | Meaning                                                                                       |
| ------------------ | --------------------------------------------------------------------------------------------- |
| **Lost**           | Not heard for longer than the _Days without traffic before marking a device as lost_ setting. |
| **Orphaned**       | Accepted, but in no zone or system.                                                           |
| **Weak signal**    | Poor reception. Its type badge on Home turns orange.                                          |
| **Class mismatch** | The class in the schema differs from what `ramses_cc` sees.                                   |
| **Missing class**  | `ramses_cc` cannot tell the device's class from the schema.                                   |
| **Bound mismatch** | The controller it is bound to differs from the schema.                                        |
| **Name mismatch**  | Its name in the schema differs from the one `ramses_cc` sees.                                 |

Hover a problem chip for `ramses_cc`'s own details.

A **Weak signal** has two extra buttons, as in `ramses_cc` _Review device
health_:

- **Suppress**: no future weak-signal warnings for this device (after a
  confirmation);
- **Dismiss**: hide this warning; it comes back if the signal gets worse
  again.

With nothing wrong, the tab says **No health problems. 🎉**

---

## Settings

The `ramses_cc` options (the same as **Settings → Devices & services →
RAMSES RF → Configure**), inside the panel. The gear ⚙ at the top right opens
them: a list of the sections, and the one you pick next to it, with Home
Assistant's own form fields. Press it again to close them: you are back on the tab
you came from.

<a href="ramses-rf-ui/settings.png"><img src="ramses-rf-ui/settings.png" width="900"/></a>

| Group          | Sections                                                       |
| -------------- | -------------------------------------------------------------- |
| **Connection** | Connection / Port, HGI Pool Management, Gateway configuration  |
| **System**     | System schema, Review discovered devices, Review device health |
| **Tools**      | Advanced features, Packet log, Clear cache                     |

- Under the name of a section is how it stands: how the gateway is connected, the
  number of gateways, controllers and zones, how often it scans, whether the
  device scan and the packet log are on. A blue number counts the new devices, an
  orange one the devices that are lost, orphaned or have a weak signal.
- Each field has its name and help next to it.
- **Save** is grey until you change something in Gateway configuration, System
  schema, Advanced features or Packet log. The section then says **Not saved yet**,
  and **Reset** drops your changes. **Save** stores the section (**Settings
  saved.**) and shows it again with the stored values.
- When you leave a section with something that is not saved, it asks what to do:
  **Save**, **Discard** or **Keep editing**, with a list of what you changed. When you
  close the browser tab, the browser asks.
- **Clear cache** has a red **Clear** button, grey until you pick what to clear.
- When the page was hidden for more than about 5 minutes, the section is loaded
  again, with a note: anything you had not saved is gone.
- In a section with several steps, the bar on top shows the steps taken;
  click the first one to go back to the start of the section.

On a phone the list comes first, and a section opens on top of it: ← or the
browser's Back button returns to the list. The help of a field is behind its ⓘ.

| The list                                                                                                         | A section                                                                                                              |
| ---------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| <a href="ramses-rf-ui/settings-phone-list.png"><img src="ramses-rf-ui/settings-phone-list.png" width="240"/></a> | <a href="ramses-rf-ui/settings-phone-section.png"><img src="ramses-rf-ui/settings-phone-section.png" width="240"/></a> |

---

## All components in one place

A first version of one page for everything of Ramses Extras. It is off by default:
turn on **Show all components in the sidebar panel** in the settings of the feature
([Enabling](#enabling)). **RAMSES RF UI** in the sidebar then shows this page. Turn
it off, and it is the page of [The panel](#the-panel) again.

If you have the page open when this switch changes, the other page takes its place at
once and the settings close. That is not an error.

<a href="ramses-rf-ui/extras-overview.png"><img src="ramses-rf-ui/extras-overview.png" width="900" alt="The overview: a bar with the gateways, tabs for Overview, Heating, Ventilation and Debugger under it, and a box for each component. The box of the heating has every zone with its temperature. The box of the debugger has a red edge"/></a>

### The overview

The page opens on the **Overview**, with a box for each component. Click a box to
open its component. A box with a problem has a red edge.

| Box             | What it says                                                                                                                                                                                                                                                                              |
| --------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Heating**     | On a computer every zone with its temperature, by controller, with an orange flame when it is heating, and the hot water. On a phone or a tablet how many zones are heating, and the hot water. Then the new devices to accept (blue), and the faked sensors that are not detected (red). |
| **Ventilation** | One fan: its speed, the indoor temperature, CO₂ and humidity, as far as it reports them. Several: how many, and the highest CO₂ and humidity with the name of that fan.                                                                                                                   |
| **Gateways**    | On a phone or a tablet how many there are, whether they are connected, and new ones to accept (blue). Red when one is not connected or its status sensor has a problem. On a computer they are in [a bar](#the-gateways) instead.                                                         |
| **Debugger**    | The errors (red) and warnings (orange) in the log, and how many messages were counted.                                                                                                                                                                                                    |

A component is only there when you have it: heating and ventilation with devices, the
debugger when its feature is on. The gateways are always there.

### The components

On a computer each component is also a tab. A tab has the same counts as the boxes:
new devices, faked sensors that are not detected, and the errors of the debugger (or
its warnings, when there are no errors).

- **Heating** has the tabs **Overview** (Home on the other page), **Device
  management** and **Health**. In a house without heating the last two are with the
  ventilation.
- **Ventilation** is the tab of the other page.
- **Debugger** has the three cards of the Ramses Debugger: **Log**, **Traffic** and
  **Packet log**. Only the open one works, so the other two ask Home Assistant for
  nothing.

<a href="ramses-rf-ui/extras-heating.png"><img src="ramses-rf-ui/extras-heating.png" width="900" alt="The Heating component, with the tabs Overview, Device management and Health under it"/></a>

<a href="ramses-rf-ui/extras-debugger.png"><img src="ramses-rf-ui/extras-debugger.png" width="900" alt="The Debugger component, with the tabs Log, Traffic and Packet log"/></a>

The errors and warnings are those of RAMSES RF and Ramses Extras in the log of Home
Assistant (**Settings → System → Logs**). One that came back many times counts once,
as it does there. Clear the log there, and they are gone here too.

### The gateways

On a computer the gateways are in a bar above the tabs. It is on every page, also in
the settings and the debugger, and it stays in view when you scroll. Each gateway has
its line, with the same as on the [Gateways](#gateways) tab of the other page: its name
and id, how it is connected, the port, the packets and the status, which beats like a
heart when the gateway receives a packet.

<a href="ramses-rf-ui/extras-gateways.png"><img src="ramses-rf-ui/extras-gateways.png" width="900" alt="The bar with two gateways, opened with Actions: the owner, Disable and Remove under each gateway, and three buttons for the whole system"/></a>

All that is done with a gateway is done there:

- A **new** gateway shows by itself, with **Accept**, **Discard** and a box for its
  [owner](#owners). Accept it first: the controllers and devices come after it.
- ✎ to [name it](#name-a-controller-gateway-or-device), and a click on its line to open
  it in Home Assistant.
- **Actions** opens the rest: the owner, **Disable** and **Remove** of each gateway, the
  gateways that were discarded, and **Discover known devices**, **Force update** and
  **Sync topology** for the whole system. Press it again to close it.

**Device management** does not list the gateways here, and does not count them. The
[accept order](#the-accept-order) is the same: until a gateway is accepted a controller
cannot be, and it says where to accept the gateway.

On a phone or a tablet a bar would take too much of the screen. The gateways have a box
on the overview there, and a page with all of this. What is said in this guide of the
gateway (HGI) in Device management is done on that page, or in the bar.

### On a phone or a tablet

There are no tabs for the components, also with the screen on its side: the boxes
are the way in, and ← at the top the way back. A laptop with a touch screen has the
tabs.

| The overview                                                                                                                                   | A component                                                                                                                                                                   | The gateways                                                                                                                                                                                | The settings                                                                                                                                       |
| ---------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| <a href="ramses-rf-ui/extras-phone.png"><img src="ramses-rf-ui/extras-phone.png" width="240" alt="The boxes under each other on a phone"/></a> | <a href="ramses-rf-ui/extras-phone-heating.png"><img src="ramses-rf-ui/extras-phone-heating.png" width="240" alt="The Heating component on a phone, with an arrow back"/></a> | <a href="ramses-rf-ui/extras-phone-gateways.png"><img src="ramses-rf-ui/extras-phone-gateways.png" width="240" alt="The page of the gateways on a phone, with all that can be done with them"/></a> | <a href="ramses-rf-ui/extras-phone-settings.png"><img src="ramses-rf-ui/extras-phone-settings.png" width="240" alt="The settings on a phone"/></a> |

### Its settings

⚙ has the [settings](#settings) of the other page, and more:

<a href="ramses-rf-ui/extras-settings.png"><img src="ramses-rf-ui/extras-settings.png" width="900" alt="The settings with the group Ramses Extras, and the list of features with a checkbox for each"/></a>

- **Open on**: what you see first. Pick the overview, one of the components you have,
  or **The page I used last** (the settings do not count). It is the overview until you
  pick something else, and while the component you picked is not there, such as a
  debugger that is turned off. This is kept in the browser, so your phone and your
  computer can differ.
- **Ramses Extras**: the same options as **Settings → Devices & services → Ramses
  Extras → Configure**. _Enable/Disable Features_ has a checkbox for each feature,
  _Advanced Settings_ has the options of Ramses Extras itself, and a feature that is
  on and has options has its own section.
- Opened from the overview, the group **Ramses Extras** comes first; from a component,
  the groups of RAMSES RF. In the debugger ⚙ opens only the settings of the debugger.

When you turn features on or off, the question before you leave lists which ones.

The heating is named **Heating Control** in this list. In Home Assistant's own dialog
it is **RAMSES RF UI**. For now the whole page belongs to this feature: turn it off,
and the page is gone from the sidebar too. That is temporary, until the transition to
the general UI is complete. To get it back, see [Questions](#questions).

---

## Phones, tablets and themes

The layout follows the screen: phones in portrait and landscape, tablets and
large monitors.

On a phone in portrait the zones are **two per row**. **Zones per row 1 | 2**
at the top of Home (only shown at phone width) switches to one per row,
which leaves room for longer names, the zone tools with their labels, and
**sensor** labels. The choice is kept per browser.

| Two per row                                                                                  | One per row                                                                                  | Landscape                                                                                                |
| -------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| <a href="ramses-rf-ui/phone-two.png"><img src="ramses-rf-ui/phone-two.png" width="240"/></a> | <a href="ramses-rf-ui/phone-one.png"><img src="ramses-rf-ui/phone-one.png" width="240"/></a> | <a href="ramses-rf-ui/phone-landscape.png"><img src="ramses-rf-ui/phone-landscape.png" width="400"/></a> |

On a narrow zone box, long device names end in `…`; the type badge, id,
reading and battery stay on the same line. Under _Other devices_, the reading,
battery, **seen in zone** and **Add to zone** go on a second line on a phone.

It follows the Home Assistant theme, light or dark:

<a href="ramses-rf-ui/home-light.png"><img src="ramses-rf-ui/home-light.png" width="700"/></a>

---

## The dashboard card

The Home view as a card, for any dashboard.

### Adding the card

**Edit dashboard → Add card**, search for **RAMSES RF UI home**, or add it in
YAML:

```yaml
type: custom:ramses-rf-ui-home-card
title: Heating # optional, a heading above the card
controller: '01:145038' # optional, only this controller
show_other_devices: true # optional, default true
phone_columns: 2 # optional, zones per row on a phone: 1 or 2
controller_buttons: true # optional, default true
```

| Option               | Default | What it does                                                                                     |
| -------------------- | ------- | ------------------------------------------------------------------------------------------------ |
| `title`              | none    | A heading above the card.                                                                        |
| `controller`         | all     | Show only this controller (its id). The controller picker and _Other devices_ are then left out. |
| `show_other_devices` | `true`  | `false` hides _Gateways_ and _Other devices_.                                                    |
| `phone_columns`      | `2`     | Zones per row when the card is phone-width: `1` or `2`.                                          |
| `controller_buttons` | `true`  | `false` hides the controller picker, for a dashboard with a tab per controller.                  |

<a href="ramses-rf-ui/card.png"><img src="ramses-rf-ui/card.png" width="800"/></a>

The card shows the controllers, zones, devices and hot water, the controller
picker (with more than one controller), _Gateways_ and _Other devices_. It takes the full
width of its section, and refreshes its data every 60 s; temperatures,
demand and modes update live.

### What it does not do

The card has none of the editing tools: no Edit device, Add faked sensor,
Add zone, Rename, Delete, Arrange zones, ⇅, Show learned, drag and drop, Device
management, Health or the settings. Those change the system schema, and stay in the panel. The zone
order you set with **Arrange zones**, and the device order you set with **⇅** in
the panel, are used by the card too.

### Who can do what on the card

Any user who can see the dashboard:

- sees the controllers, zones, devices and their readings, and the gateways
  with a badge for how each is connected, not its address;
- can change a controller's **Mode** and **Preset** (they call the Home
  Assistant climate services, as a thermostat card does);
- clicking a zone opens its climate entity; clicking a device opens its Home
  Assistant device page for users allowed to change Home Assistant settings,
  and the device's entity details for everyone else.

### Examples

One card per controller, each on its own dashboard or view:

```yaml
type: custom:ramses-rf-ui-home-card
title: Main house
controller: '01:145038'
```

A wall tablet or a phone, only the zones, one per row:

```yaml
type: custom:ramses-rf-ui-home-card
show_other_devices: false
phone_columns: 1
```

The card is wide. A **panel** view gives it the whole screen, without a box
around it, just like the Home tab of the panel. In a **sections** view it is as
wide as its section: make that one wider in the section's settings.

## The dashboard

A ready-made dashboard, built from your system (strategy
`custom:ramses-rf-ui`).

### Adding the dashboard

1. **Settings → Dashboards → Add dashboard**.
2. Pick **RAMSES RF UI**, give it a title and an icon, and choose whether it
   shows in the sidebar.
3. Open it from the sidebar or from the dashboards list.

### Its views

- **Home** (the RAMSES RF logo tab): the card for all controllers, with
  _Gateways_ and _Other devices_. It has no controller picker: the tabs do that.
- With more than one controller, **one view per controller**, named after it:
  the card with only that controller.

<a href="ramses-rf-ui/dashboard-home.png"><img src="ramses-rf-ui/dashboard-home.png" width="900"/></a>

_The Home view; the tabs at the top are the views._

<a href="ramses-rf-ui/dashboard-controller.png"><img src="ramses-rf-ui/dashboard-controller.png" width="900"/></a>

_The view of the "Annex" controller._

With one controller there is only the Home view.

Every view fills the page and adapts to the screen as the Home tab of the panel
does: more zones side by side on a wide screen, fewer on a phone.

### It keeps itself up to date

The dashboard is not stored as cards: it is built from your system each time
it opens. A new controller, a renamed controller or a new zone shows up by
itself, without editing the dashboard.

### Changing it

To move, add or change cards, open the dashboard, click the pencil (**Edit
dashboard**) and choose **Take control**. Home Assistant then turns it into a
normal dashboard with the same views and cards, which you can edit as you
like. From then on it is no longer built from your system: a new controller
gets no view of its own until you add one (copy a view and set its card's
`controller`). The views are **panel** views, which hold one card each: add a
view for other cards. To get the automatic dashboard back, add a new **RAMSES RF UI**
dashboard.

---

## Refresh, caching and browser history

- The panel reloads its data every **30 s**, and at once with ⟳ or after an
  edit; the dashboard card every **60 s**. Temperatures, demand and modes
  update live with the entity states.
- ⟳ turns while the data is loaded, and at least once. It stays still when your
  device is set to show less movement.
- The list next to ⟳ sets how often the panel does that by itself: every 5, 10,
  15, 20, 25 or 30 s, every minute or every 10 minutes. New devices, alerts and
  changes made elsewhere show that much later at most. It only asks Home
  Assistant: nothing is sent to the controller or the devices, however often it is.
- Nothing refreshes by itself where you do not see it: while the browser tab is
  hidden (you are on another tab, the browser is minimised, or the app is in the
  background), on another page of Home Assistant, and while the settings are
  open (apart from the minute after a save, when their list shows the new
  values; with all components in one place on a computer it goes on, because the
  gateways are in view there). It does **at once** when you come back. The dashboard card does the same.
- The view is only drawn again when something on it changes, and not while you
  click, drag a device, have a mode list or a dialog open, or type an owner.
- While `ramses_cc` starts or reloads, or Home Assistant restarts, the last
  known system stays on the screen with a note, and updates as soon as it is
  back. An error shows when `ramses_cc` takes more than a minute.
- Home draws at once from the last known system (kept in the browser), then
  refreshes.
- Each tab has its own browser history entry (`#home`, `#ventilation`,
  `#gateways`, `#devices`, `#health`, `#settings`, and `#overview` with all
  components in one place): the browser's Back button goes to the tab you were on,
  and a link or reload opens that tab.
- Kept per browser: the selected controller, **Show learned**, **Zones per
  row**, how often the panel refreshes by itself, and with all components in one place
  the page used last and what to open on.

---

## Questions

**Device management is empty, or says the scan is off.**
Turn on the passive device scan: ⚙ **→ Advanced features → Enable
passive device scan**. If a red note says a gateway is not used, see
[Owners](#owners).

**I put a device in a zone, but the controller does not use it.**
The panel changes the `ramses_cc` schema only. Bind the device to the zone on
the controller itself (as the device's manual says); the schema then
matches it.

**My faked sensor does not bind.**
The controller must be waiting for a sensor when you click **Bind**, and the
gateway must be one that can send as another device (not an HGI80). Start binding
on the controller first, then click **Bind** right away.

**A zone I deleted came back.**
It is still on the controller, so `ramses_rf` still hears it. With **Show
learned** on it shows as **learned**.

**Why can't I edit on the dashboard card?**
Editing changes the system schema, so it is only in the panel.

**RAMSES RF UI is gone from the sidebar.**
The feature, or its sidebar panel, was turned off. Turn it on again in **Settings →
Devices & services → Ramses Extras → Configure**, see [Enabling](#enabling).

**Which name wins: the schema name or the Home Assistant name?**
The schema `_name` when there is one, else the Home Assistant name. A tag icon
after the name shows that the two are not the same.

Back to: [Ramses Extras wiki](https://github.com/wimpie70/ramses_extras/wiki)
