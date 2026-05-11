"""Translation layer from Hue-like state changes to Zigbee actions."""

from __future__ import annotations

from dataclasses import dataclass

from .codec import CommandEnvelope
from .color import rgb_to_ct_mirek, rgb_to_xy_brightness, xy_to_uint16_pair
from .models import ActionScope, DeviceCapabilities, Light, ZigbeeAction

CLUSTER_ON_OFF = 0x0006
CLUSTER_LEVEL = 0x0008
CLUSTER_COLOR = 0x0300


@dataclass(slots=True)
class HueCommandCompiler:
    """Compile bridge-facing state mutations into outbound Zigbee actions."""

    default_transition_deciseconds: int = 4

    def compile_light_state(self, light: Light, update: dict[str, object]) -> list[ZigbeeAction]:
        """Compile a single light state update into capability-aware actions."""

        return self._compile_state(
            scope=ActionScope.LIGHT,
            target=light.ieee,
            update=update,
            capabilities=light.capabilities,
        )

    def compile_group_state(self, group_id: int, update: dict[str, object]) -> list[ZigbeeAction]:
        """Compile a group state change into groupcast actions."""

        synthetic_capabilities = DeviceCapabilities(
            supports_brightness=True,
            supports_color_xy="xy" in update,
            supports_color_temperature="ct" in update,
        )
        return self._compile_state(
            scope=ActionScope.GROUP,
            target=group_id,
            update=update,
            capabilities=synthetic_capabilities,
        )

    def compile_entertainment_rgb(
        self,
        *,
        scope: ActionScope,
        target: str | int,
        capabilities: DeviceCapabilities,
        rgb: tuple[int, int, int],
    ) -> list[ZigbeeAction]:
        """Compile one entertainment RGB update into the best available commands."""

        if not any(rgb):
            return [
                ZigbeeAction(
                    scope=scope,
                    target=target,
                    cluster_id=CLUSTER_ON_OFF,
                    command_name="off",
                    payload=CommandEnvelope(name="off").to_bytes(),
                    transition_deciseconds=0,
                )
            ]

        converted = rgb_to_xy_brightness(rgb)
        update: dict[str, object] = {"on": True, "bri": converted.bri}
        if capabilities.supports_color_xy:
            update["xy"] = [converted.x, converted.y]
        elif capabilities.supports_color_temperature:
            update["ct"] = rgb_to_ct_mirek(rgb)
        return self._compile_state(scope=scope, target=target, update=update, capabilities=capabilities, transition_ds=0)

    def _compile_state(
        self,
        *,
        scope: ActionScope,
        target: str | int,
        update: dict[str, object],
        capabilities: DeviceCapabilities,
        transition_ds: int | None = None,
    ) -> list[ZigbeeAction]:
        transition = self.default_transition_deciseconds if transition_ds is None else transition_ds
        transition = int(update.get("transitiontime", transition))
        actions: list[ZigbeeAction] = []

        if "on" in update:
            command_name = "off" if not bool(update["on"]) else "on"
            actions.append(
                ZigbeeAction(
                    scope=scope,
                    target=target,
                    cluster_id=CLUSTER_ON_OFF,
                    command_name=command_name,
                    payload=CommandEnvelope(name=command_name).to_bytes(),
                    transition_deciseconds=transition,
                )
            )

        if "xy" in update and capabilities.supports_color_xy:
            x, y = self._normalize_xy(update["xy"])
            x_u16, y_u16 = xy_to_uint16_pair((x, y))
            actions.append(
                ZigbeeAction(
                    scope=scope,
                    target=target,
                    cluster_id=CLUSTER_COLOR,
                    command_name="move_to_color",
                    payload=CommandEnvelope(name="move_to_color", args=(x_u16, y_u16, transition)).to_bytes(),
                    transition_deciseconds=transition,
                )
            )
        elif "ct" in update and capabilities.supports_color_temperature:
            ct = self._clamp_int(update["ct"], capabilities.min_mirek, capabilities.max_mirek)
            actions.append(
                ZigbeeAction(
                    scope=scope,
                    target=target,
                    cluster_id=CLUSTER_COLOR,
                    command_name="move_to_color_temperature",
                    payload=CommandEnvelope(name="move_to_color_temperature", args=(ct, transition)).to_bytes(),
                    transition_deciseconds=transition,
                )
            )

        if "bri" in update and capabilities.supports_brightness:
            bri = self._clamp_int(update["bri"], 1, 254)
            actions.append(
                ZigbeeAction(
                    scope=scope,
                    target=target,
                    cluster_id=CLUSTER_LEVEL,
                    command_name="move_to_level_with_on_off",
                    payload=CommandEnvelope(name="move_to_level_with_on_off", args=(bri, transition)).to_bytes(),
                    transition_deciseconds=transition,
                )
            )

        return actions

    @staticmethod
    def _clamp_int(value: object, minimum: int, maximum: int) -> int:
        if not isinstance(value, int):
            raise TypeError(f"expected int, got {type(value)!r}")
        return max(minimum, min(maximum, value))

    @staticmethod
    def _normalize_xy(value: object) -> tuple[float, float]:
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            raise ValueError("xy must be a two-item list or tuple")
        x = float(value[0])
        y = float(value[1])
        return max(0.0, min(1.0, x)), max(0.0, min(1.0, y))
