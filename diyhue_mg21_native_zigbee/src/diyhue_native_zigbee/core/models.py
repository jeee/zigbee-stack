"""Core domain models for lights, groups, scenes, and outbound actions."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class LightType(str, Enum):
    """Supported high-level light classes."""

    DIMMABLE = "Dimmable light"
    COLOR_TEMPERATURE = "Color temperature light"
    EXTENDED_COLOR = "Extended color light"


@dataclass(slots=True)
class DeviceCapabilities:
    """Feature flags detected during device interview.

    The flags intentionally map to bridge-facing behavior rather than raw Zigbee
    clusters. This lets the compiler and entertainment path choose the best
    command set without hard-coding model names.
    """

    supports_brightness: bool = True
    supports_color_xy: bool = False
    supports_color_temperature: bool = False
    supports_groups: bool = True
    supports_scenes: bool = True
    supports_streaming: bool = False
    min_mirek: int = 153
    max_mirek: int = 500


@dataclass(slots=True)
class LightState:
    """Canonical state for a single light.

    Values use Hue-friendly ranges where possible so the bridge layer can
    reason about state without caring about Zigbee-specific wire encodings.
    """

    on: bool = False
    bri: int = 0
    ct: int | None = None
    xy: tuple[float, float] | None = None
    colormode: str | None = None
    reachable: bool = True


@dataclass(slots=True)
class Light:
    """A discovered or configured Zigbee light."""

    light_id: str
    ieee: str
    endpoint: int
    manufacturer: str
    model: str
    light_type: LightType
    state: LightState = field(default_factory=LightState)
    capabilities: DeviceCapabilities = field(default_factory=DeviceCapabilities)
    group_ids: set[int] = field(default_factory=set)


@dataclass(slots=True)
class Group:
    """A logical and Zigbee-backed group of lights."""

    group_id: int
    name: str
    members: set[str] = field(default_factory=set)


@dataclass(slots=True)
class Scene:
    """A stored scene associated with a Zigbee group."""

    group_id: int
    scene_id: int
    name: str
    light_states: dict[str, LightState]


class ActionScope(str, Enum):
    """Destination scope for an outbound action."""

    LIGHT = "light"
    GROUP = "group"


@dataclass(slots=True, frozen=True)
class ZigbeeAction:
    """A compiled outbound action ready to send through an adapter."""

    scope: ActionScope
    target: str | int
    cluster_id: int
    command_name: str
    payload: bytes
    transition_deciseconds: int = 4
