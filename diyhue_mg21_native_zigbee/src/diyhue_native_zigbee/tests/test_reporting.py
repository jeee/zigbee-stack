from diyhue_native_zigbee.adapters.base import ZigbeeFrame
from diyhue_native_zigbee.core.models import Light, LightState, LightType
from diyhue_native_zigbee.core.reporting import ReportProcessor


def test_report_processor_updates_color_and_reachable() -> None:
    light = Light(
        light_id="1",
        ieee="00:11",
        endpoint=11,
        manufacturer="Signify",
        model="LCT015",
        light_type=LightType.EXTENDED_COLOR,
        state=LightState(on=True, bri=100, reachable=True),
    )
    processor = ReportProcessor()
    frame = ZigbeeFrame(
        ieee="00:11",
        endpoint=11,
        cluster_id=0x0300,
        payload=b"",
        metadata={"attributes": {"current_x": 32767, "current_y": 20000, "reachable": False}},
    )
    updated = processor.apply(light, frame)
    assert updated.state.xy is not None
    assert updated.state.reachable is False
