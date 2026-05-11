# zigbee-stack

Native Zigbee support files for the Hue Disco/diyHue install.

This repository replaces the former bundled `roles/hue_disco/files/mg21-native/` tree from the Ansible zip install.

## Native adapter support

The native implementation uses zigpy-style coordinator backends behind one shared Hue/diyHue service layer:

- `bellows` — Ember/EZSP adapters, including Silicon Labs EFR32/MG21 devices such as SONOFF Dongle-E / Dongle Lite class hardware. This is the originally tested path.
- `zstack` — TI Z-Stack/ZNP adapters, including CC2652/CC1352-class coordinators. Added as a first-class backend; needs hardware validation on the target adapter.
- `deconz` — ConBee/RaspBee via `zigpy-deconz`. Wired in, but **not tested in this project** because no deCONZ adapter is available.

Configure selection through diyHue config:

```yaml
native_zigbee:
  adapter_type: bellows   # bellows | zstack | deconz
  radio:
    serial_port: /dev/ttyUSB0
    baudrate: 115200
    channel: 20
```
