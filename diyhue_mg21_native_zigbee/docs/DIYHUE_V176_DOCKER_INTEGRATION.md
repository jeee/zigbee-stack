# diyHue v1.76.x Docker integration

This package now includes a version-specific integration path for **diyHue v1.76.x** using:

- `HueEmulator3.py`
- Python backend
- Docker deployment
- config file at `/opt/diyhue/config/config.yaml`

## Config snippet

Add this block to `/opt/diyhue/config/config.yaml`:

```yaml
native_zigbee:
  adapter_type: bellows  # bellows | zstack | deconz
  radio:
    serial_port: /dev/ttyUSB0
    baudrate: 115200
    channel: 20
    database_path: /opt/diyhue/config/native_zigbee.db
    state_path: /opt/diyhue/config/native_backend.sqlite
    entertainment_group_id: "1"
    enable_entertainment: true
    entertainment_queue_size: 3
    entertainment_max_fps: 15.0
```

## Expected diyHue wiring

At startup in `HueEmulator3.py`:

```python
from diyhue_native_zigbee.integration.hueemulator3 import start_backend_for_diyhue

native_backend = await start_backend_for_diyhue("/opt/diyhue/config/config.yaml")
```

When handling `PUT /groups/<id>/action`:

```python
from diyhue_native_zigbee.integration.hueemulator3 import handle_group_action_request

if native_backend is not None:
    await handle_group_action_request(native_backend, group_id, request_json, controller_id="diyhue")
```

When exporting group state back to diyHue:

```python
bridge_config["groups"].update(native_backend.diyhue_groups_payload())
```

## Entertainment group behavior

For `entertainment_group_id: "1"`, the backend now treats group `1` as the
native entertainment area. A request like this:

```json
{"stream": {"active": true}}
```

against `/groups/1/action` will:

1. create or refresh entertainment area `1` from group membership,
2. mark the area active,
3. assign the current controller as the owner,
4. keep ordinary light action fields (`on`, `bri`, `xy`, etc.) flowing through the native Zigbee backend.

Stopping the stream works through:

```json
{"stream": {"active": false}}
```

## Returned group payload

The group payload for group `1` includes:

```json
{
  "type": "Entertainment",
  "stream": {
    "active": true,
    "owner": "diyhue"
  }
}
```

That is the field set diyHue should expose back through `/groups/1` after the
`/groups/1/action` mutation.
