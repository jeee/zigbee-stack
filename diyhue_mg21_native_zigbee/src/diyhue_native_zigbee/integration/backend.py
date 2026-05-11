"""diyHue-facing orchestration layer for the native Zigbee backend.

The integration points in this module are shaped for diyHue v1.76.x running the
Python backend from ``HueEmulator3.py`` inside Docker.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from diyhue_native_zigbee.adapters.base import NetworkConfig, ZigbeeAdapter
from diyhue_native_zigbee.adapters.deconz import DeconzAdapter
from diyhue_native_zigbee.adapters.mg21_bellows import MG21BellowsAdapter
from diyhue_native_zigbee.adapters.zstack_znp import ZStackZnpAdapter
from diyhue_native_zigbee.core.compiler import HueCommandCompiler
from diyhue_native_zigbee.core.diyhue_bridge import group_to_diyhue_payload, light_to_diyhue_payload
from diyhue_native_zigbee.core.metrics import NativeBackendMetrics
from diyhue_native_zigbee.core.scheduler import RealtimeScheduler
from diyhue_native_zigbee.core.service import ZigbeeService
from diyhue_native_zigbee.db.repository import SqliteRepository
from diyhue_native_zigbee.entertainment.service import EntertainmentService
from diyhue_native_zigbee.integration.config import BackendConfig, BackendMode, NativeAdapterType


@dataclass(slots=True)
class NativeMG21Backend:
    """Single object diyHue can hold onto for startup and request routing.

    The class name is preserved for compatibility; it now supports multiple
    native Zigbee radio adapters through ``config.radio.adapter_type``.
    """

    config: BackendConfig
    metrics: NativeBackendMetrics = field(init=False)
    repository: SqliteRepository = field(init=False)
    adapter: ZigbeeAdapter = field(init=False)
    scheduler: RealtimeScheduler = field(init=False)
    entertainment: EntertainmentService = field(init=False)
    service: ZigbeeService = field(init=False)

    def __post_init__(self) -> None:
        radio = self.config.radio
        self.metrics = NativeBackendMetrics()
        self.repository = SqliteRepository(radio.state_path)
        self.adapter = _build_adapter(radio.adapter_type, database_path=radio.database_path)
        self.scheduler = RealtimeScheduler(
            max_queue_size=radio.entertainment_queue_size,
            max_updates_per_second=radio.entertainment_max_fps,
            metrics=self.metrics,
        )
        self.entertainment = EntertainmentService(scheduler=self.scheduler, repository=self.repository)
        self.service = ZigbeeService(
            adapter=self.adapter,
            repository=self.repository,
            compiler=HueCommandCompiler(),
            scheduler=self.scheduler,
            entertainment=self.entertainment,
            metrics=self.metrics,
        )
        self.adapter.set_frame_handler(self.service.ingest_frame)
        self.entertainment.restore_areas()

    @property
    def entertainment_group_id(self) -> str:
        return str(self.config.radio.entertainment_group_id)

    async def start(self) -> None:
        radio = self.config.radio
        await self.adapter.start(
            NetworkConfig(
                serial_port=radio.serial_port,
                baudrate=radio.baudrate,
                channel=radio.channel,
            )
        )
        await self.service.interview_and_register_devices()
        await self.service.configure_reporting()
        self._ensure_default_entertainment_group()

    async def stop(self) -> None:
        await self.adapter.stop()

    async def permit_join(self, seconds: int = 60) -> None:
        await self.service.permit_join(seconds)
        await self.service.interview_and_register_devices()
        await self.service.configure_reporting()
        self._ensure_default_entertainment_group()

    async def handle_light_update(self, light_id: str, state_update: dict[str, object]) -> None:
        await self.service.apply_light_state(light_id, state_update)

    async def handle_group_update(self, group_id: int, state_update: dict[str, object]) -> None:
        await self.service.apply_group_state(group_id, state_update)

    async def handle_group_action(self, group_id: str | int, action_update: dict[str, Any], *, controller_id: str = "diyhue") -> None:
        """Handle diyHue v1.76.x ``/groups/<id>/action`` updates.

        This method understands the Hue Entertainment-style ``stream.active``
        field and keeps it separate from ordinary light state mutations.
        """

        group_id_str = str(group_id)
        stream_active = _extract_stream_active(action_update)
        state_update = {key: value for key, value in action_update.items() if key != "stream"}

        if group_id_str == self.entertainment_group_id and stream_active is not None:
            self._ensure_area_for_group_id(group_id_str)
            if stream_active:
                self.entertainment.start_area(group_id_str, owner=controller_id)
            else:
                self.entertainment.stop_area(group_id_str, owner=controller_id)

        if state_update:
            await self.handle_group_update(int(group_id_str), state_update)

    def handle_entertainment_frame(self, area_id: str, rgb_by_light: dict[str, tuple[int, int, int]]) -> None:
        self.entertainment.ingest_rgb_frame(area_id, rgb_by_light)

    async def flush_entertainment(self) -> None:
        await self.service.flush_realtime_updates()

    def diyhue_lights_payload(self) -> dict[str, dict[str, object]]:
        return {light.light_id: light_to_diyhue_payload(light) for light in self.service.list_lights()}

    def diyhue_groups_payload(self) -> dict[str, dict[str, object]]:
        payload: dict[str, dict[str, object]] = {}
        for group in self.service.list_groups():
            area = None
            if str(group.group_id) == self.entertainment_group_id:
                try:
                    area = self.repository.get_entertainment_area(str(group.group_id))
                except KeyError:
                    area = None
            payload[str(group.group_id)] = group_to_diyhue_payload(group, entertainment_area=area)
        return payload

    def metrics_payload(self) -> dict[str, float | int]:
        return self.metrics.snapshot() | {
            "scheduler_pending_lights": self.scheduler.pending_lights(),
            "scheduler_pending_groups": self.scheduler.pending_groups(),
            "scheduler_queued_frames": self.scheduler.queued_frames(),
        }

    def _ensure_default_entertainment_group(self) -> None:
        self._ensure_area_for_group_id(self.entertainment_group_id)

    def _ensure_area_for_group_id(self, group_id: str) -> None:
        try:
            self.service.ensure_entertainment_area(int(group_id))
        except KeyError:
            return


def _build_adapter(adapter_type: NativeAdapterType, *, database_path: str) -> ZigbeeAdapter:
    if adapter_type == NativeAdapterType.ZSTACK:
        return ZStackZnpAdapter(database_path=database_path)
    if adapter_type == NativeAdapterType.DECONZ:
        return DeconzAdapter(database_path=database_path)
    return MG21BellowsAdapter(database_path=database_path)


async def build_backend(config: BackendConfig) -> NativeMG21Backend | None:
    """Return a native backend only when the config selects it."""

    if config.mode != BackendMode.NATIVE_ZIGBEE:
        return None
    backend = NativeMG21Backend(config)
    await backend.start()
    return backend


def _extract_stream_active(action_update: dict[str, Any]) -> bool | None:
    """Return the requested entertainment stream state, if present."""

    stream = action_update.get("stream")
    if isinstance(stream, dict) and "active" in stream:
        return bool(stream["active"])
    return None
