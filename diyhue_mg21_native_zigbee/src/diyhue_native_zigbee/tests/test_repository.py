from pathlib import Path

from diyhue_native_zigbee.core.models import DeviceCapabilities, Light, LightState, LightType
from diyhue_native_zigbee.db.repository import SqliteRepository
from diyhue_native_zigbee.entertainment.models import EntertainmentArea, EntertainmentLight


def test_sqlite_repository_persists_capabilities_and_areas(tmp_path: Path) -> None:
    repo = SqliteRepository(tmp_path / "state.sqlite")
    repo.save_light(
        Light(
            light_id="1",
            ieee="00:11",
            endpoint=11,
            manufacturer="Signify",
            model="LCT015",
            light_type=LightType.EXTENDED_COLOR,
            state=LightState(on=True, bri=120),
            capabilities=DeviceCapabilities(supports_color_xy=True, supports_color_temperature=True),
        )
    )
    repo.save_entertainment_area(
        EntertainmentArea(area_id="a", name="Desk", lights=[EntertainmentLight(light_id="1", x=0.0, y=0.0)], active=True, owner="client")
    )

    loaded = repo.get_light("1")
    area = repo.get_entertainment_area("a")
    assert loaded.capabilities.supports_color_xy is True
    assert area.owner == "client"
