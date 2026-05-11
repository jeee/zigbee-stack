# Integration guide

## Goal

Wire the native Zigbee backend into diyHue without replacing the current Zigbee2MQTT path.

## Recommended diyHue integration points

### 1. Startup

At diyHue startup:

- load backend config
- if `native_zigbee` config is present, instantiate `NativeMG21Backend` (name kept for compatibility)
- call `await backend.start()`
- keep the instance in a global or application service container

### 2. Pairing / search for lights

When diyHue receives the equivalent of a Hue light search request:

- call `await backend.permit_join(60)`
- after the permit window, refresh diyHue's light cache from `backend.diyhue_lights_payload()`

### 3. Light updates

Where diyHue currently applies a light state mutation:

- if native backend mode is active, route the state change into:

```python
await backend.handle_light_update(light_id, update)
```

### 4. Group updates

Where diyHue currently applies a group state mutation:

```python
await backend.handle_group_update(group_id, update)
```

### 5. Entertainment

The entertainment receiver should not call the normal REST pipeline.
Instead:

```python
backend.handle_entertainment_frame(area_id, rgb_by_light)
await backend.flush_entertainment()
```

Recommended flush cadence: every 50-100 ms depending on CPU and radio behavior.

### 6. API state exposure

When diyHue needs to serialize current lights/groups:

```python
lights_payload = backend.diyhue_lights_payload()
groups_payload = backend.diyhue_groups_payload()
```

### 7. Fallback behavior

Do not remove the existing backend. Keep a config switch:

- `zigbee2mqtt`
- `native_zigbee`

If native startup fails, diyHue should log the failure and either:

- stop startup, or
- fall back to the existing path based on your preference.

## Important operational notes

- groupcast should be preferred for group updates and scene recall
- entertainment should use the realtime pipeline only
- inbound reports should remain enabled so diyHue state stays synchronized
- real validation still requires live coordinator hardware and lamps; deCONZ is wired but not tested in this project
