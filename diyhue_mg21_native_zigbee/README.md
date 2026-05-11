# diyHue native Zigbee backend

This package upgrades the earlier scaffold into a native Zigbee backend intended to be wired into diyHue.
It is written in Python around a shared Hue/diyHue service layer plus selectable zigpy radio backends.

Supported adapter backends:

- `bellows` for Ember/EZSP adapters, including Silicon Labs EFR32/MG21 coordinators such as SONOFF Dongle-E / Dongle Lite class hardware. This is the originally tested path.
- `zstack` for TI Z-Stack/ZNP adapters, including CC2652/CC1352-class coordinators.
- `deconz` for ConBee/RaspBee via zigpy-deconz. This is wired in but **not tested in this project** because no deCONZ adapter is available.


## What is implemented

- selectable native adapter boundary with best-effort discovery, reporting configuration, and group/scene operations
- capability-aware device model and command compiler
- full-color entertainment conversion:
  - RGB → xy + brightness for color bulbs
  - RGB → ct + brightness fallback for CT bulbs
  - brightness-only fallback for dimmable bulbs
- real-time fast path scheduler with:
  - very small frame queue
  - latest-frame-wins behavior
  - bounded rate per device
  - stale-frame dropping
- persistence for:
  - lights
  - groups
  - scenes
  - entertainment areas and ownership
  - per-device capabilities
- inbound reporting for on/off, brightness, color, ct, and reachable state
- backend selection config for:
  - current Zigbee2MQTT mode
  - new Native MG21 mode
- diagnostics counters and latency tracking
- unit tests for the pure-Python logic

## What is still not guaranteed

This package is **not represented as a fully validated drop-in patch for every diyHue install**.
The remaining uncertainty is the hardware integration layer:

1. live bellows runtime behavior can still differ by firmware and radio stack version,
2. your exact diyHue checkout still determines the final hook points,
3. real Zigbee sync quality needs on-hardware validation.

The package is now much closer to a real integration target, but the final 100% claim still requires live testing.

## Install

```bash
pip install -e .[bellows,zstack,dev]
# or include experimental deCONZ support too:
# pip install -e .[all,dev]
pytest
```

## Minimal usage

```python
from diyhue_native_zigbee.integration.backend import NativeMG21Backend
from diyhue_native_zigbee.integration.config import BackendConfig, BackendMode

backend = NativeMG21Backend(
    BackendConfig(
        mode=BackendMode.NATIVE_MG21,
    )
)
await backend.start()
await backend.permit_join(60)
```

## Wiring into diyHue

The intended diyHue-side flow is:

1. parse config and select `BackendMode.NATIVE_MG21` or `BackendMode.ZIGBEE2MQTT`
2. create `NativeMG21Backend` during diyHue startup
3. route Hue light updates into `handle_light_update()`
4. route Hue group updates into `handle_group_update()`
5. route entertainment frames into `handle_entertainment_frame()`
6. flush realtime frames on a short interval using `flush_entertainment()`
7. expose `diyhue_lights_payload()` and `diyhue_groups_payload()` back to diyHue's API layer

See `docs/INTEGRATION_GUIDE.md` for the expected integration points.
