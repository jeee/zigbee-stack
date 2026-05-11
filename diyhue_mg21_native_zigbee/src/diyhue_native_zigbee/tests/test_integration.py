import pytest

from diyhue_native_zigbee.adapters.base import TxResult
from diyhue_native_zigbee.adapters.deconz import DeconzAdapter
from diyhue_native_zigbee.adapters.mg21_bellows import MG21BellowsAdapter
from diyhue_native_zigbee.adapters.zstack_znp import ZStackZnpAdapter
from diyhue_native_zigbee.core.models import DeviceCapabilities, Light, LightState, LightType
from diyhue_native_zigbee.integration.backend import NativeMG21Backend
from diyhue_native_zigbee.integration.config import BackendConfig, BackendMode, NativeAdapterType, NativeRadioConfig


def test_backend_selects_configured_native_adapter() -> None:
    bellows = NativeMG21Backend(
        BackendConfig(mode=BackendMode.NATIVE_ZIGBEE, radio=NativeRadioConfig(adapter_type=NativeAdapterType.BELLOWS, state_path=":memory:"))
    )
    zstack = NativeMG21Backend(
        BackendConfig(mode=BackendMode.NATIVE_ZIGBEE, radio=NativeRadioConfig(adapter_type=NativeAdapterType.ZSTACK, state_path=":memory:"))
    )
    deconz = NativeMG21Backend(
        BackendConfig(mode=BackendMode.NATIVE_ZIGBEE, radio=NativeRadioConfig(adapter_type=NativeAdapterType.DECONZ, state_path=":memory:"))
    )

    assert isinstance(bellows.adapter, MG21BellowsAdapter)
    assert isinstance(zstack.adapter, ZStackZnpAdapter)
    assert isinstance(deconz.adapter, DeconzAdapter)


class FakeAdapter:
    async def send_zcl_group(self, **kwargs):
        return TxResult(accepted=True)

    async def send_zcl_unicast(self, **kwargs):
        return TxResult(accepted=True)


@pytest.mark.asyncio
async def test_entertainment_group_stream_active_toggles_owner() -> None:
    backend = NativeMG21Backend(
        BackendConfig(
            mode=BackendMode.NATIVE_ZIGBEE,
            radio=NativeRadioConfig(entertainment_group_id="1", state_path=":memory:"),
        )
    )
    backend.service._adapter = FakeAdapter()
    backend.repository.save_light(
        Light(
            light_id="1",
            ieee="00:11",
            endpoint=11,
            manufacturer="Signify",
            model="LCT015",
            light_type=LightType.EXTENDED_COLOR,
            state=LightState(on=True, bri=100),
            capabilities=DeviceCapabilities(supports_color_xy=True, supports_brightness=True, supports_streaming=True),
        )
    )
    backend.service.create_group(1, "Entertainment", {"1"})

    await backend.handle_group_action("1", {"stream": {"active": True}}, controller_id="sync-app")
    groups = backend.diyhue_groups_payload()
    assert groups["1"]["stream"]["active"] is True
    assert groups["1"]["stream"]["owner"] == "sync-app"

    await backend.handle_group_action("1", {"stream": {"active": False}}, controller_id="sync-app")
    groups = backend.diyhue_groups_payload()
    assert groups["1"]["stream"]["active"] is False
    assert groups["1"]["stream"]["owner"] is None


@pytest.mark.asyncio
async def test_entertainment_group_state_update_still_flows_to_group_backend() -> None:
    backend = NativeMG21Backend(
        BackendConfig(
            mode=BackendMode.NATIVE_ZIGBEE,
            radio=NativeRadioConfig(entertainment_group_id="1", state_path=":memory:"),
        )
    )
    backend.service._adapter = FakeAdapter()
    backend.repository.save_light(
        Light(
            light_id="1",
            ieee="00:11",
            endpoint=11,
            manufacturer="Signify",
            model="LCT015",
            light_type=LightType.EXTENDED_COLOR,
            state=LightState(on=False, bri=1),
            capabilities=DeviceCapabilities(supports_color_xy=True, supports_brightness=True, supports_streaming=True),
        )
    )
    backend.service.create_group(1, "Entertainment", {"1"})

    await backend.handle_group_action("1", {"on": True, "bri": 200, "stream": {"active": True}}, controller_id="sync-app")
    updated = backend.repository.get_light("1")
    assert updated.state.on is True
    assert updated.state.bri == 200
    assert backend.diyhue_groups_payload()["1"]["stream"]["active"] is True
