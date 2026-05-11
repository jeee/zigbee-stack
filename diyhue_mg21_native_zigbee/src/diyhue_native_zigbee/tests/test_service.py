import pytest

from diyhue_native_zigbee.adapters.base import DiscoveredDevice, TxResult, ZigbeeFrame
from diyhue_native_zigbee.core.compiler import HueCommandCompiler
from diyhue_native_zigbee.core.models import DeviceCapabilities, Light, LightState, LightType
from diyhue_native_zigbee.core.service import ZigbeeService
from diyhue_native_zigbee.db.repository import InMemoryRepository
from diyhue_native_zigbee.entertainment.models import EntertainmentArea, EntertainmentLight


class FakeAdapter:
    def __init__(self) -> None:
        self.unicast_calls = []
        self.group_calls = []
        self.frame_handler = None
        self.devices = [
            DiscoveredDevice(
                ieee="00:11",
                endpoint=11,
                manufacturer="Signify",
                model="LCT015",
                capabilities=DeviceCapabilities(
                    supports_brightness=True,
                    supports_color_xy=True,
                    supports_color_temperature=True,
                    supports_streaming=True,
                ),
            )
        ]

    async def start(self, config):
        return None

    async def stop(self):
        return None

    async def permit_join(self, seconds: int):
        return None

    async def send_zcl_unicast(self, **kwargs):
        self.unicast_calls.append(kwargs)
        return TxResult(accepted=True)

    async def send_zcl_group(self, **kwargs):
        self.group_calls.append(kwargs)
        return TxResult(accepted=True)

    async def add_group(self, **kwargs):
        return None

    async def store_scene(self, **kwargs):
        return None

    async def recall_scene_group(self, **kwargs):
        return None

    async def configure_reporting(self, ieee: str, endpoint: int):
        return None

    async def list_discovered_devices(self):
        return self.devices

    def set_frame_handler(self, handler):
        self.frame_handler = handler


@pytest.mark.asyncio
async def test_discovery_and_light_update() -> None:
    repo = InMemoryRepository()
    service = ZigbeeService(adapter=FakeAdapter(), repository=repo, compiler=HueCommandCompiler())
    discovered = await service.interview_and_register_devices()
    assert discovered[0].manufacturer == "Signify"

    await service.apply_light_state("1", {"on": True, "xy": [0.3, 0.3], "bri": 100})
    light = repo.get_light("1")
    assert light.state.on is True
    assert light.state.xy == (0.3, 0.3)


@pytest.mark.asyncio
async def test_flush_realtime_updates_sends_color_and_brightness() -> None:
    repo = InMemoryRepository()
    light = Light(
        light_id="1",
        ieee="00:11",
        endpoint=11,
        manufacturer="Signify",
        model="LCT015",
        light_type=LightType.EXTENDED_COLOR,
        state=LightState(on=True, bri=150),
        capabilities=DeviceCapabilities(
            supports_brightness=True,
            supports_color_xy=True,
            supports_color_temperature=True,
            supports_streaming=True,
        ),
    )
    repo.save_light(light)
    adapter = FakeAdapter()
    service = ZigbeeService(adapter=adapter, repository=repo, compiler=HueCommandCompiler())
    service.entertainment.register_area(EntertainmentArea(area_id="a", name="Area", lights=[EntertainmentLight(light_id="1", x=0, y=0)], active=True))
    service.entertainment.ingest_rgb_frame("a", {"1": (255, 0, 0)})
    await service.flush_realtime_updates()
    assert len(adapter.unicast_calls) >= 2


@pytest.mark.asyncio
async def test_identical_group_frame_prefers_single_groupcast() -> None:
    repo = InMemoryRepository()
    for light_id, ieee in (("1", "00:11"), ("2", "00:12")):
        repo.save_light(
            Light(
                light_id=light_id,
                ieee=ieee,
                endpoint=11,
                manufacturer="Signify",
                model="LCT015",
                light_type=LightType.EXTENDED_COLOR,
                state=LightState(on=True, bri=150),
                capabilities=DeviceCapabilities(
                    supports_brightness=True,
                    supports_color_xy=True,
                    supports_color_temperature=True,
                    supports_streaming=True,
                ),
            )
        )
    adapter = FakeAdapter()
    service = ZigbeeService(adapter=adapter, repository=repo, compiler=HueCommandCompiler())
    service.create_group(1, "Entertainment", {"1", "2"})
    service.entertainment.start_area("1", owner="test")
    service.entertainment.ingest_rgb_frame("1", {"1": (255, 255, 255), "2": (255, 255, 255)})

    await service.flush_realtime_updates()

    assert adapter.unicast_calls == []
    assert len(adapter.group_calls) >= 2
    assert service.metrics.synchronized_groupcasts_sent == 1
    assert service.metrics.last_groupcast_size == 2


@pytest.mark.asyncio
async def test_mixed_capability_group_falls_back_to_unicast() -> None:
    repo = InMemoryRepository()
    repo.save_light(
        Light(
            light_id="1",
            ieee="00:11",
            endpoint=11,
            manufacturer="Signify",
            model="LCT015",
            light_type=LightType.EXTENDED_COLOR,
            capabilities=DeviceCapabilities(supports_brightness=True, supports_color_xy=True, supports_color_temperature=True, supports_streaming=True),
        )
    )
    repo.save_light(
        Light(
            light_id="2",
            ieee="00:12",
            endpoint=11,
            manufacturer="Signify",
            model="LWB010",
            light_type=LightType.DIMMABLE,
            capabilities=DeviceCapabilities(supports_brightness=True, supports_color_xy=False, supports_color_temperature=False, supports_streaming=False),
        )
    )
    adapter = FakeAdapter()
    service = ZigbeeService(adapter=adapter, repository=repo, compiler=HueCommandCompiler())
    service.create_group(1, "Entertainment", {"1", "2"})
    service.entertainment.start_area("1", owner="test")
    service.entertainment.ingest_rgb_frame("1", {"1": (255, 0, 0), "2": (255, 0, 0)})

    await service.flush_realtime_updates()

    assert len(adapter.group_calls) >= 2
    assert len(adapter.unicast_calls) >= 1


@pytest.mark.asyncio
async def test_ingest_frame_updates_reachability() -> None:
    repo = InMemoryRepository()
    light = Light(
        light_id="1",
        ieee="00:11",
        endpoint=11,
        manufacturer="Signify",
        model="LCT015",
        light_type=LightType.EXTENDED_COLOR,
        state=LightState(on=True, bri=150, reachable=True),
    )
    repo.save_light(light)
    service = ZigbeeService(adapter=FakeAdapter(), repository=repo, compiler=HueCommandCompiler())
    await service.ingest_frame(
        ZigbeeFrame(ieee="00:11", endpoint=11, cluster_id=0x0006, payload=b"", metadata={"attributes": {"reachable": False, "on_off": False}})
    )
    updated = repo.get_light("1")
    assert updated.state.reachable is False
    assert updated.state.on is False
