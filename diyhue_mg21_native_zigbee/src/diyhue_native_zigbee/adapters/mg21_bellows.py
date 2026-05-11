"""MG21 / bellows adapter.

This adapter is intentionally defensive. It uses runtime imports and permissive
attribute lookups so the pure-Python parts of the package stay testable without
requiring live Zigbee hardware in the environment.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
from dataclasses import dataclass
from typing import Any

from diyhue_native_zigbee.adapters.base import (
    DiscoveredDevice,
    FrameHandler,
    NetworkConfig,
    TxOptions,
    TxResult,
    ZigbeeAdapter,
    ZigbeeFrame,
)
from diyhue_native_zigbee.core.codec import CommandEnvelope
from diyhue_native_zigbee.core.models import DeviceCapabilities

LOGGER = logging.getLogger(__name__)


class AdapterNotReadyError(RuntimeError):
    """Raised when a hardware-backed operation is attempted before startup."""


class ZigpyAdapterDependencyError(RuntimeError):
    """Raised when a selected zigpy radio backend is missing dependencies."""


# Backwards-compatible name used by older callers/tests.
BellowsNotInstalledError = ZigpyAdapterDependencyError


@dataclass(slots=True)
class MG21BellowsAdapter(ZigbeeAdapter):
    """zigpy ControllerApplication adapter.

    Defaults to the bellows/EZSP backend used by Ember-family adapters
    including EFR32MG21 hardware. The same implementation can be pointed at
    zigpy-znp or zigpy-deconz by changing ``application_module``.
    """

    application_factory: Any | None = None
    database_path: str = "native_zigbee.db"
    application_module: str = "bellows.zigbee.application"
    adapter_name: str = "bellows/EZSP"
    dependency_hint: str = "bellows"

    def __post_init__(self) -> None:
        self._config: NetworkConfig | None = None
        self._frame_handler: FrameHandler | None = None
        self._started = False
        self._application: Any | None = None
        self._lock = asyncio.Lock()

    async def start(self, config: NetworkConfig) -> None:
        async with self._lock:
            self._config = config
            if self.application_factory is None:
                self.application_factory = self._default_application_factory
            self._application = await self.application_factory(config, self.database_path, self._dispatch_frame)
            self._started = True
            LOGGER.info("Started %s adapter on %s at %s baud", self.adapter_name, config.serial_port, config.baudrate)

    async def stop(self) -> None:
        async with self._lock:
            app = self._application
            self._started = False
            self._application = None
            if app is not None:
                await self._invoke_optional(app, "shutdown")
                await self._invoke_optional(app, "disconnect")
            LOGGER.info("Stopped %s adapter", self.adapter_name)

    async def permit_join(self, seconds: int) -> None:
        self._require_started()
        await self._invoke_required(self._application, ["permit", "permit_ncp", "permit_with_link_key"], seconds)
        LOGGER.info("Permit join opened for %s seconds", seconds)

    async def send_zcl_unicast(
        self,
        *,
        dst_ieee: str,
        endpoint: int,
        cluster_id: int,
        payload: bytes,
        options: TxOptions,
    ) -> TxResult:
        self._require_started()
        envelope = CommandEnvelope.from_bytes(payload)
        device = self._find_device(dst_ieee)
        cluster = self._get_in_cluster(device, endpoint, cluster_id)
        await self._invoke_cluster_command(cluster, envelope)
        LOGGER.debug(
            "Unicast tx to %s ep=%s cluster=0x%04x command=%s priority=%s",
            dst_ieee,
            endpoint,
            cluster_id,
            envelope.name,
            options.priority.value,
        )
        return TxResult(accepted=True, message="bellows transmit queued")

    async def send_zcl_group(
        self,
        *,
        group_id: int,
        endpoint: int,
        cluster_id: int,
        payload: bytes,
        options: TxOptions,
    ) -> TxResult:
        self._require_started()
        envelope = CommandEnvelope.from_bytes(payload)
        group_endpoint = await self._ensure_group_endpoint(group_id, endpoint)
        cluster = self._get_group_out_cluster(group_endpoint, cluster_id)
        await self._invoke_cluster_command(cluster, envelope)
        LOGGER.debug(
            "Group tx group=%s ep=%s cluster=0x%04x command=%s priority=%s",
            group_id,
            endpoint,
            cluster_id,
            envelope.name,
            options.priority.value,
        )
        return TxResult(accepted=True, message="bellows group transmit queued")

    async def add_group(self, *, ieee: str, endpoint: int, group_id: int, name: str = "") -> None:
        self._require_started()
        device = self._find_device(ieee)
        cluster = self._get_in_cluster(device, endpoint, 0x0004)
        if hasattr(cluster, "add"):
            await cluster.add(group_id, name)
        else:
            await self._invoke_cluster_command(cluster, CommandEnvelope("add", (group_id, name)))

    async def store_scene(
        self,
        *,
        ieee: str,
        endpoint: int,
        group_id: int,
        scene_id: int,
        extension_field_sets: bytes,
    ) -> None:
        self._require_started()
        device = self._find_device(ieee)
        cluster = self._get_in_cluster(device, endpoint, 0x0005)
        if hasattr(cluster, "store"):
            await cluster.store(group_id, scene_id)
        else:
            await self._invoke_cluster_command(cluster, CommandEnvelope("store", (group_id, scene_id)))

    async def recall_scene_group(
        self,
        *,
        group_id: int,
        scene_id: int,
        transition_deciseconds: int = 4,
    ) -> None:
        self._require_started()
        group_endpoint = await self._ensure_group_endpoint(group_id, 11)
        cluster = self._get_group_out_cluster(group_endpoint, 0x0005)
        if hasattr(cluster, "recall"):
            await cluster.recall(group_id, scene_id)
        else:
            await self._invoke_cluster_command(cluster, CommandEnvelope("recall", (group_id, scene_id, transition_deciseconds)))

    async def configure_reporting(self, ieee: str, endpoint: int) -> None:
        self._require_started()
        device = self._find_device(ieee)
        # Configure the most useful attributes. This is a best-effort helper.
        report_specs = [
            (0x0006, "on_off", 0, 300, 1),
            (0x0008, "current_level", 1, 300, 1),
            (0x0300, "current_x", 1, 300, 16),
            (0x0300, "current_y", 1, 300, 16),
            (0x0300, "color_temperature", 1, 300, 1),
        ]
        for cluster_id, attr_name, min_interval, max_interval, reportable_change in report_specs:
            try:
                cluster = self._get_in_cluster(device, endpoint, cluster_id)
                if hasattr(cluster, "configure_reporting"):
                    await cluster.configure_reporting(attr_name, min_interval, max_interval, reportable_change)
            except Exception:  # pragma: no cover - depends on live radio stack details
                LOGGER.debug("configure_reporting failed for %s cluster 0x%04x", ieee, cluster_id, exc_info=True)

    async def list_discovered_devices(self) -> list[DiscoveredDevice]:
        self._require_started()
        devices = []
        app = self._application
        raw_devices = getattr(app, "devices", {})
        if isinstance(raw_devices, dict):
            iterator = raw_devices.values()
        else:
            iterator = raw_devices
        for device in iterator:
            try:
                interviewed = await self._interview_device(device)
                if interviewed is not None:
                    devices.append(interviewed)
            except Exception:  # pragma: no cover - bellows specifics require hardware tests
                LOGGER.debug("device interview failed", exc_info=True)
        return devices

    def set_frame_handler(self, handler: FrameHandler) -> None:
        self._frame_handler = handler

    async def _dispatch_frame(self, frame: ZigbeeFrame) -> None:
        if self._frame_handler is not None:
            await self._frame_handler(frame)

    async def _default_application_factory(
        self,
        config: NetworkConfig,
        database_path: str,
        frame_callback,
    ) -> Any:
        try:
            radio_app = importlib.import_module(self.application_module)
        except ModuleNotFoundError as exc:  # pragma: no cover - import depends on environment
            raise ZigpyAdapterDependencyError(
                f"Install {self.dependency_hint} and zigpy extras to use the {self.adapter_name} adapter"
            ) from exc

        app_cls = getattr(radio_app, "ControllerApplication")
        app_config = {
            "device": {
                "path": config.serial_port,
                "baudrate": config.baudrate,
            },
            "database_path": database_path,
            "network": {
                "channel": config.channel,
            },
        }
        if config.pan_id is not None:
            app_config["network"]["pan_id"] = config.pan_id
        if config.extended_pan_id:
            app_config["network"]["extended_pan_id"] = config.extended_pan_id
        if config.network_key_hex:
            app_config["network"]["network_key"] = config.network_key_hex
        app = await app_cls.new(app_config)
        self._wire_application_callbacks(app, frame_callback)
        return app

    def _wire_application_callbacks(self, app: Any, frame_callback) -> None:
        listener = getattr(app, "add_listener", None)
        if callable(listener):
            listener(_BellowsFrameListener(frame_callback))

    async def _interview_device(self, device: Any) -> DiscoveredDevice | None:
        ieee = str(getattr(device, "ieee", ""))
        if not ieee:
            return None
        endpoints = getattr(device, "endpoints", {})
        endpoint_id = self._select_light_endpoint(endpoints)
        if endpoint_id is None:
            return None

        endpoint = endpoints[endpoint_id]
        manufacturer = str(getattr(device, "manufacturer", "Unknown"))
        model = str(getattr(device, "model", "Unknown"))
        capabilities = self._infer_capabilities(endpoint)
        return DiscoveredDevice(
            ieee=ieee,
            endpoint=endpoint_id,
            manufacturer=manufacturer,
            model=model,
            capabilities=capabilities,
        )

    @staticmethod
    def _select_light_endpoint(endpoints: dict[Any, Any]) -> int | None:
        for endpoint_id, endpoint in endpoints.items():
            if not isinstance(endpoint_id, int) or endpoint_id == 0:
                continue
            output_clusters = set(getattr(endpoint, "in_clusters", {}).keys())
            if 0x0006 in output_clusters and 0x0008 in output_clusters:
                return endpoint_id
        return next((endpoint_id for endpoint_id in endpoints if isinstance(endpoint_id, int) and endpoint_id != 0), None)

    @staticmethod
    def _infer_capabilities(endpoint: Any) -> DeviceCapabilities:
        out_clusters = set(getattr(endpoint, "in_clusters", {}).keys())
        supports_color = 0x0300 in out_clusters
        return DeviceCapabilities(
            supports_brightness=0x0008 in out_clusters,
            supports_color_xy=supports_color,
            supports_color_temperature=supports_color,
            supports_groups=0x0004 in out_clusters,
            supports_scenes=0x0005 in out_clusters,
            supports_streaming=supports_color,
        )

    def _find_device(self, ieee: str) -> Any:
        self._require_started()
        app = self._application
        raw_devices = getattr(app, "devices", {})
        if isinstance(raw_devices, dict):
            for key, device in raw_devices.items():
                if str(key) == ieee or str(getattr(device, "ieee", "")) == ieee:
                    return device
        raise KeyError(f"device not found for IEEE {ieee}")

    @staticmethod
    def _get_out_cluster(device: Any, endpoint_id: int, cluster_id: int) -> Any:
        endpoint = device.endpoints[endpoint_id]
        return endpoint.out_clusters[cluster_id]

    @staticmethod
    def _get_in_cluster(device: Any, endpoint_id: int, cluster_id: int) -> Any:
        endpoint = device.endpoints[endpoint_id]
        return endpoint.in_clusters[cluster_id]

    async def _ensure_group_endpoint(self, group_id: int, endpoint_id: int) -> Any:
        app = self._application
        groups = getattr(app, "groups", None)
        if groups is None:
            raise AdapterNotReadyError("application does not expose group management")
        group = groups[group_id] if hasattr(groups, "__getitem__") and group_id in groups else None
        if group is None:
            add_group = getattr(groups, "add_group", None)
            if callable(add_group):
                group = await add_group(group_id, f"diyHue Group {group_id}")
            else:
                group = groups[group_id]
        return getattr(group, "endpoint", group)

    @staticmethod
    def _get_group_out_cluster(group_endpoint: Any, cluster_id: int) -> Any:
        return group_endpoint.out_clusters[cluster_id]

    async def _invoke_cluster_command(self, cluster: Any, envelope: CommandEnvelope) -> Any:
        command = getattr(cluster, envelope.name, None)
        if callable(command):
            return await command(*envelope.args, **envelope.kwargs)
        command_method = getattr(cluster, "command", None)
        if callable(command_method):
            return await command_method(envelope.name, *envelope.args)
        raise AttributeError(f"cluster does not support command {envelope.name!r}")

    async def _invoke_required(self, target: Any, names: list[str], *args: Any) -> Any:
        for name in names:
            candidate = getattr(target, name, None)
            if callable(candidate):
                return await candidate(*args)
        raise AttributeError(f"None of the required methods exist: {names!r}")

    async def _invoke_optional(self, target: Any, name: str, *args: Any) -> Any:
        candidate = getattr(target, name, None)
        if callable(candidate):
            return await candidate(*args)
        return None

    def _require_started(self) -> None:
        if not self._started or self._application is None:
            raise AdapterNotReadyError(f"{self.adapter_name} adapter has not been started")


class _BellowsFrameListener:
    """Best-effort listener object for bellows/zigpy events."""

    def __init__(self, callback) -> None:
        self._callback = callback

    def zha_send_event(self, event_data: dict[str, Any]) -> None:  # pragma: no cover - depends on bellows callbacks
        frame = _event_to_frame(event_data)
        if frame is not None:
            asyncio.create_task(self._callback(frame))

    def attribute_updated(self, *args: Any, **kwargs: Any) -> None:  # pragma: no cover
        event_data = kwargs.get("event_data")
        frame = _event_to_frame(event_data) if isinstance(event_data, dict) else None
        if frame is not None:
            asyncio.create_task(self._callback(frame))


def _event_to_frame(event_data: dict[str, Any] | None) -> ZigbeeFrame | None:
    if not event_data:
        return None
    ieee = str(event_data.get("ieee") or "")
    endpoint = int(event_data.get("endpoint_id") or event_data.get("endpoint", 0))
    cluster_id = int(event_data.get("cluster_id", 0))
    attributes = dict(event_data.get("attributes", {}))
    if not ieee or not endpoint or not cluster_id:
        return None
    return ZigbeeFrame(
        ieee=ieee,
        endpoint=endpoint,
        cluster_id=cluster_id,
        payload=b"",
        metadata={"attributes": attributes},
    )
