import pytest

from diyhue_native_zigbee.integration.config import BackendConfig, BackendMode, NativeAdapterType


def test_native_zigbee_section_implies_native_mode_and_parses_zstack() -> None:
    config = BackendConfig.from_mapping(
        {
            "native_zigbee": {
                "adapter_type": "zstack",
                "radio": {"serial_port": "/dev/ttyUSB0"},
            }
        }
    )

    assert config.mode == BackendMode.NATIVE_ZIGBEE
    assert config.radio.adapter_type == NativeAdapterType.ZSTACK


def test_without_native_zigbee_uses_zigbee2mqtt_mode() -> None:
    config = BackendConfig.from_mapping({})

    assert config.mode == BackendMode.ZIGBEE2MQTT


def test_rejects_legacy_mg21_key() -> None:
    with pytest.raises(ValueError):
        BackendConfig.from_mapping({"native_zigbee": {"mg21": {}}})
