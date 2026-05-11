from diyhue_native_zigbee.core.compiler import HueCommandCompiler
from diyhue_native_zigbee.core.models import DeviceCapabilities, Light, LightState, LightType


def _light(capabilities: DeviceCapabilities | None = None) -> Light:
    return Light(
        light_id="1",
        ieee="00:11",
        endpoint=11,
        manufacturer="Signify",
        model="LCT015",
        light_type=LightType.EXTENDED_COLOR,
        state=LightState(on=True, bri=200),
        capabilities=capabilities or DeviceCapabilities(
            supports_brightness=True,
            supports_color_xy=True,
            supports_color_temperature=True,
        ),
    )


def test_compile_xy_light_state() -> None:
    compiler = HueCommandCompiler()
    actions = compiler.compile_light_state(_light(), {"xy": [0.5, 0.4], "bri": 180})
    assert [action.command_name for action in actions] == ["move_to_color", "move_to_level_with_on_off"]


def test_compile_entertainment_rgb_color_light() -> None:
    compiler = HueCommandCompiler()
    actions = compiler.compile_entertainment_rgb(
        scope="light",  # type: ignore[arg-type]
        target="00:11",
        capabilities=_light().capabilities,
        rgb=(255, 32, 16),
    )
    names = [action.command_name for action in actions]
    assert "move_to_color" in names
    assert "move_to_level_with_on_off" in names


def test_compile_entertainment_rgb_ct_fallback() -> None:
    compiler = HueCommandCompiler()
    caps = DeviceCapabilities(supports_brightness=True, supports_color_xy=False, supports_color_temperature=True)
    actions = compiler.compile_entertainment_rgb(scope="light", target="00:11", capabilities=caps, rgb=(32, 64, 255))  # type: ignore[arg-type]
    assert [action.command_name for action in actions] == ["on", "move_to_color_temperature", "move_to_level_with_on_off"]
