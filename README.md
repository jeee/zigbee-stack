# zigbee-stack

Zigbee stack/configuration repo.

Initial target: run a local MQTT broker plus Zigbee2MQTT. Hardware-specific values live in `.env` and `zigbee2mqtt/configuration.yaml`.

## Files

- `docker-compose.yml` — Mosquitto + Zigbee2MQTT services
- `.env.example` — required local settings
- `zigbee2mqtt/configuration.example.yaml` — starter Zigbee2MQTT config

## Check

```bash
docker compose config
```
