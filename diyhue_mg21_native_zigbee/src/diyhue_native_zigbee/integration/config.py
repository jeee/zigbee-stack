"""Configuration models and loaders for selecting the diyHue Zigbee backend.

This module includes a small parser for diyHue v1.76.x Docker deployments,
where configuration is commonly stored at ``/opt/diyhue/config/config.yaml``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

try:
    import yaml
except Exception:  # pragma: no cover - optional dependency at import time
    yaml = None


class BackendMode(str, Enum):
    """Supported backend choices for diyHue."""

    ZIGBEE2MQTT = "zigbee2mqtt"
    NATIVE_ZIGBEE = "native_zigbee"


class NativeAdapterType(str, Enum):
    """Supported native zigpy radio backends."""

    BELLOWS = "bellows"
    ZSTACK = "zstack"
    DECONZ = "deconz"  # Implemented but untested in this project.


@dataclass(slots=True)
class NativeRadioConfig:
    """Runtime settings for the native Zigbee radio backend."""

    serial_port: str = "/dev/ttyUSB0"
    baudrate: int = 115200
    channel: int = 20
    adapter_type: NativeAdapterType = NativeAdapterType.BELLOWS
    database_path: str = "/opt/diyhue/config/native_zigbee.db"
    state_path: str = "/opt/diyhue/config/native_backend.sqlite"
    enable_entertainment: bool = True
    entertainment_queue_size: int = 3
    entertainment_max_fps: float = 15.0
    entertainment_group_id: str = "1"
    config_path: str = "/opt/diyhue/config/config.yaml"


@dataclass(slots=True)
class BackendConfig:
    """Top-level backend selection for diyHue."""

    mode: BackendMode = BackendMode.ZIGBEE2MQTT
    radio: NativeRadioConfig = field(default_factory=NativeRadioConfig)

    @classmethod
    def from_mapping(cls, raw: dict[str, Any]) -> "BackendConfig":
        """Build config from a parsed diyHue YAML mapping.

        Native shape::

            native_zigbee:
              adapter_type: bellows     # bellows | zstack | deconz
              radio:
                serial_port: /dev/ttyUSB0
                baudrate: 115200
                channel: 20
                entertainment_group_id: "1"

        The presence of the ``native_zigbee`` section selects native mode.
        Without it, diyHue keeps using Zigbee2MQTT/its normal backend.
        """

        if "native_zigbee" not in raw:
            return cls(mode=BackendMode.ZIGBEE2MQTT)

        native = raw["native_zigbee"] or {}
        if not isinstance(native, dict):
            raise ValueError("native_zigbee must be a mapping")

        if "mg21" in native:
            raise ValueError("native_zigbee.mg21 is obsolete; use native_zigbee.radio")
        radio_raw = native.get("radio", {})
        if not isinstance(radio_raw, dict):
            raise ValueError("native_zigbee.radio must be a mapping")

        defaults = NativeRadioConfig()
        adapter_raw = str(native.get("adapter_type", radio_raw.get("adapter_type", defaults.adapter_type.value))).lower()
        try:
            adapter_type = NativeAdapterType(adapter_raw)
        except ValueError as exc:
            allowed = ", ".join(adapter.value for adapter in NativeAdapterType)
            raise ValueError(f"unsupported native_zigbee.adapter_type {adapter_raw!r}; expected one of: {allowed}") from exc

        radio = NativeRadioConfig(
            serial_port=str(radio_raw.get("serial_port", defaults.serial_port)),
            baudrate=int(radio_raw.get("baudrate", defaults.baudrate)),
            channel=int(radio_raw.get("channel", defaults.channel)),
            adapter_type=adapter_type,
            database_path=str(radio_raw.get("database_path", defaults.database_path)),
            state_path=str(radio_raw.get("state_path", defaults.state_path)),
            enable_entertainment=bool(radio_raw.get("enable_entertainment", defaults.enable_entertainment)),
            entertainment_queue_size=int(radio_raw.get("entertainment_queue_size", defaults.entertainment_queue_size)),
            entertainment_max_fps=float(radio_raw.get("entertainment_max_fps", defaults.entertainment_max_fps)),
            entertainment_group_id=str(radio_raw.get("entertainment_group_id", defaults.entertainment_group_id)),
            config_path=str(radio_raw.get("config_path", defaults.config_path)),
        )
        return cls(mode=BackendMode.NATIVE_ZIGBEE, radio=radio)

    @classmethod
    def from_yaml_file(cls, path: str | Path) -> "BackendConfig":
        """Load backend config from a diyHue YAML file."""

        if yaml is None:
            raise RuntimeError("PyYAML is required to load config.yaml")
        config_path = Path(path)
        if not config_path.exists():
            return cls()
        data = yaml.safe_load(config_path.read_text()) or {}
        config = cls.from_mapping(data)
        config.radio.config_path = str(config_path)
        return config
