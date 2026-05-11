"""Abstract coordinator adapter interfaces."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Awaitable, Callable, Protocol

from diyhue_native_zigbee.core.models import DeviceCapabilities


class CommandPriority(str, Enum):
    """Priority levels for outgoing Zigbee commands."""

    REALTIME = "realtime"
    NORMAL = "normal"
    BACKGROUND = "background"


@dataclass(slots=True, frozen=True)
class TxOptions:
    """Transmission options for a Zigbee command."""

    priority: CommandPriority = CommandPriority.NORMAL
    expect_ack: bool = True
    timeout_seconds: float = 3.0


@dataclass(slots=True, frozen=True)
class NetworkConfig:
    """Coordinator network formation and startup settings."""

    serial_port: str
    baudrate: int = 115200
    channel: int = 20
    pan_id: int | None = None
    extended_pan_id: str | None = None
    network_key_hex: str | None = None


@dataclass(slots=True, frozen=True)
class ZigbeeFrame:
    """A simplified incoming Zigbee frame representation."""

    ieee: str
    endpoint: int
    cluster_id: int
    payload: bytes
    is_cluster_specific: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True, frozen=True)
class TxResult:
    """Outcome of an adapter transmit call."""

    accepted: bool
    message: str = ""


@dataclass(slots=True, frozen=True)
class DiscoveredDevice:
    """Interviewed device data returned by the adapter."""

    ieee: str
    endpoint: int
    manufacturer: str
    model: str
    capabilities: DeviceCapabilities


FrameHandler = Callable[[ZigbeeFrame], Awaitable[None]]


class ZigbeeAdapter(Protocol):
    """Runtime protocol implemented by coordinator backends."""

    async def start(self, config: NetworkConfig) -> None: ...
    async def stop(self) -> None: ...
    async def permit_join(self, seconds: int) -> None: ...

    async def send_zcl_unicast(
        self,
        *,
        dst_ieee: str,
        endpoint: int,
        cluster_id: int,
        payload: bytes,
        options: TxOptions,
    ) -> TxResult: ...

    async def send_zcl_group(
        self,
        *,
        group_id: int,
        endpoint: int,
        cluster_id: int,
        payload: bytes,
        options: TxOptions,
    ) -> TxResult: ...

    async def add_group(self, *, ieee: str, endpoint: int, group_id: int, name: str = "") -> None: ...

    async def store_scene(
        self,
        *,
        ieee: str,
        endpoint: int,
        group_id: int,
        scene_id: int,
        extension_field_sets: bytes,
    ) -> None: ...

    async def recall_scene_group(
        self,
        *,
        group_id: int,
        scene_id: int,
        transition_deciseconds: int = 4,
    ) -> None: ...

    async def configure_reporting(self, ieee: str, endpoint: int) -> None: ...
    async def list_discovered_devices(self) -> list[DiscoveredDevice]: ...
    def set_frame_handler(self, handler: FrameHandler) -> None: ...
