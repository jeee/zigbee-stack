"""Application service for lights, groups, scenes, discovery, and streaming."""

from __future__ import annotations

from dataclasses import replace
from typing import Iterable

from diyhue_native_zigbee.adapters.base import CommandPriority, DiscoveredDevice, TxOptions, ZigbeeAdapter, ZigbeeFrame
from diyhue_native_zigbee.core.compiler import HueCommandCompiler
from diyhue_native_zigbee.core.metrics import NativeBackendMetrics, Stopwatch
from diyhue_native_zigbee.core.models import ActionScope, DeviceCapabilities, Group, Light, LightState, LightType, Scene
from diyhue_native_zigbee.core.reporting import ReportProcessor
from diyhue_native_zigbee.core.scheduler import GroupRealtimeUpdate, RealtimeScheduler, RealtimeUpdate
from diyhue_native_zigbee.db.repository import Repository
from diyhue_native_zigbee.entertainment.service import EntertainmentService


class ZigbeeService:
    """High-level API used by the bridge layer."""

    def __init__(
        self,
        *,
        adapter: ZigbeeAdapter,
        repository: Repository,
        compiler: HueCommandCompiler,
        scheduler: RealtimeScheduler | None = None,
        entertainment: EntertainmentService | None = None,
        report_processor: ReportProcessor | None = None,
        metrics: NativeBackendMetrics | None = None,
    ) -> None:
        self._adapter = adapter
        self._repository = repository
        self._compiler = compiler
        self._report_processor = report_processor or ReportProcessor()
        self._metrics = metrics or NativeBackendMetrics()
        self._scheduler = scheduler if scheduler is not None else RealtimeScheduler(metrics=self._metrics)
        self._entertainment = entertainment if entertainment is not None else EntertainmentService(
            scheduler=self._scheduler,
            repository=repository,
        )

    @property
    def metrics(self) -> NativeBackendMetrics:
        return self._metrics

    @property
    def entertainment(self) -> EntertainmentService:
        return self._entertainment

    def register_light(self, light: Light) -> None:
        self._repository.save_light(light)

    def discover_or_update_light(self, device: DiscoveredDevice) -> Light:
        """Create or refresh a light from device interview data."""

        existing = self._repository.find_light_by_ieee(device.ieee)
        light_id = existing.light_id if existing is not None else str(len(self._repository.list_lights()) + 1)
        light = Light(
            light_id=light_id,
            ieee=device.ieee,
            endpoint=device.endpoint,
            manufacturer=device.manufacturer,
            model=device.model,
            light_type=self._infer_light_type(device.capabilities),
            capabilities=device.capabilities,
            state=existing.state if existing is not None else LightState(),
            group_ids=existing.group_ids if existing is not None else set(),
        )
        self._repository.save_light(light)
        return light

    async def permit_join(self, seconds: int = 60) -> None:
        await self._adapter.permit_join(seconds)

    async def interview_and_register_devices(self) -> list[Light]:
        devices = await self._adapter.list_discovered_devices()
        lights = [self.discover_or_update_light(device) for device in devices]
        return lights

    def create_group(self, group_id: int, name: str, light_ids: set[str]) -> Group:
        group = Group(group_id=group_id, name=name, members=set(light_ids))
        self._repository.save_group(group)
        for light_id in light_ids:
            light = self._repository.get_light(light_id)
            light.group_ids.add(group_id)
            self._repository.save_light(light)
        self.ensure_entertainment_area(group_id)
        return group

    def ensure_entertainment_area(self, group_id: int) -> None:
        """Mirror a diyHue entertainment group into the native area store."""

        try:
            group = self._repository.get_group(group_id)
        except KeyError:
            return
        lights = []
        for index, light_id in enumerate(sorted(group.members)):
            lights.append(
                __import__(
                    "diyhue_native_zigbee.entertainment.models",
                    fromlist=["EntertainmentLight"],
                ).EntertainmentLight(light_id=light_id, x=float(index), y=0.0, z=0.0)
            )
        try:
            area = self._repository.get_entertainment_area(str(group_id))
            area.name = group.name
            area.lights = lights
            self._repository.save_entertainment_area(area)
            self._entertainment.areas[str(group_id)] = area
        except KeyError:
            area = __import__(
                "diyhue_native_zigbee.entertainment.models",
                fromlist=["EntertainmentArea"],
            ).EntertainmentArea(area_id=str(group_id), name=group.name, lights=lights)
            self._repository.save_entertainment_area(area)
            self._entertainment.areas[str(group_id)] = area

    async def sync_group_membership(self, group_id: int) -> None:
        group = self._repository.get_group(group_id)
        for light_id in group.members:
            light = self._repository.get_light(light_id)
            if light.capabilities.supports_groups:
                await self._adapter.add_group(ieee=light.ieee, endpoint=light.endpoint, group_id=group_id)

    async def configure_reporting(self, light_ids: Iterable[str] | None = None) -> None:
        target_lights = (
            [self._repository.get_light(light_id) for light_id in light_ids]
            if light_ids is not None
            else self._repository.list_lights()
        )
        for light in target_lights:
            await self._adapter.configure_reporting(light.ieee, light.endpoint)

    async def apply_light_state(self, light_id: str, update: dict[str, object]) -> None:
        light = self._repository.get_light(light_id)
        actions = self._compiler.compile_light_state(light, update)
        for action in actions:
            await self._dispatch_action(action, endpoint=light.endpoint, realtime=False)
        updated = self._merge_state(light, update)
        self._repository.save_light(updated)

    async def apply_group_state(self, group_id: int, update: dict[str, object]) -> None:
        group = self._repository.get_group(group_id)
        actions = self._compiler.compile_group_state(group_id, update)
        for action in actions:
            await self._dispatch_action(action, endpoint=11, realtime=False)
        for light_id in group.members:
            light = self._repository.get_light(light_id)
            self._repository.save_light(self._merge_state(light, update))
        self.ensure_entertainment_area(group_id)

    async def store_scene(self, scene: Scene) -> None:
        group = self._repository.get_group(scene.group_id)
        for light_id in group.members:
            light = self._repository.get_light(light_id)
            if not light.capabilities.supports_scenes:
                continue
            serialized = self._serialize_scene_extension(scene.light_states.get(light_id))
            await self._adapter.store_scene(
                ieee=light.ieee,
                endpoint=light.endpoint,
                group_id=scene.group_id,
                scene_id=scene.scene_id,
                extension_field_sets=serialized,
            )
        self._repository.save_scene(scene)

    async def recall_scene(self, group_id: int, scene_id: int) -> None:
        scene = self._repository.get_scene(group_id, scene_id)
        await self._adapter.recall_scene_group(group_id=group_id, scene_id=scene.scene_id)
        group = self._repository.get_group(group_id)
        for light_id in group.members:
            if light_id in scene.light_states:
                light = self._repository.get_light(light_id)
                light.state = replace(scene.light_states[light_id])
                self._repository.save_light(light)

    async def ingest_frame(self, frame: ZigbeeFrame) -> None:
        match = self._repository.find_light_by_ieee(frame.ieee)
        if match is None:
            return
        self._repository.save_light(self._report_processor.apply(match, frame))

    async def flush_realtime_updates(self) -> None:
        """Send the latest entertainment updates with low-latency semantics."""

        group_updates, light_updates = self._scheduler.flush()
        for group_update in group_updates:
            if await self._flush_group_realtime_update(group_update):
                continue
            for light_id in group_update.light_ids:
                light_updates.append(RealtimeUpdate(light_id=light_id, update=dict(group_update.update), timestamp=group_update.timestamp))

        for update in sorted(light_updates, key=lambda item: (item.timestamp, item.light_id)):
            light = self._repository.get_light(update.light_id)
            rgb = update.update.get("rgb")
            if not isinstance(rgb, tuple) or len(rgb) != 3:
                continue
            actions = self._compiler.compile_entertainment_rgb(
                scope=ActionScope.LIGHT,
                target=light.ieee,
                capabilities=light.capabilities,
                rgb=rgb,
            )
            for action in actions:
                await self._dispatch_action(action, endpoint=light.endpoint, realtime=True)
            self._repository.save_light(self._merge_entertainment_state(light, rgb))

    def list_lights(self) -> list[Light]:
        return self._repository.list_lights()

    def list_groups(self) -> list[Group]:
        return self._repository.list_groups()

    async def _flush_group_realtime_update(self, update: GroupRealtimeUpdate) -> bool:
        """Try to emit one synchronized groupcast for a whole realtime group update.

        When a group has mixed capabilities, the service first sends one
        synchronized groupcast for the shared subset, then adds only the per-light
        commands needed by stronger bulbs, such as XY color.
        """

        group = self._repository.get_group(update.group_id)
        rgb = update.update.get("rgb")
        if not isinstance(rgb, tuple) or len(rgb) != 3 or not group.members:
            return False

        common = self._shared_group_capabilities(group)
        if common is None:
            return False

        common_actions = self._compiler.compile_entertainment_rgb(
            scope=ActionScope.GROUP,
            target=group.group_id,
            capabilities=common,
            rgb=rgb,
        )
        common_signatures = {(action.cluster_id, action.command_name) for action in common_actions}
        for action in common_actions:
            await self._dispatch_action(action, endpoint=11, realtime=True)

        self._metrics.synchronized_groupcasts_sent += 1
        self._metrics.last_groupcast_size = len(group.members)
        self._metrics.max_group_size_seen = max(self._metrics.max_group_size_seen, len(group.members))

        for light_id in group.members:
            light = self._repository.get_light(light_id)
            specific_actions = self._compiler.compile_entertainment_rgb(
                scope=ActionScope.LIGHT,
                target=light.ieee,
                capabilities=light.capabilities,
                rgb=rgb,
            )
            for action in specific_actions:
                signature = (action.cluster_id, action.command_name)
                if signature in common_signatures:
                    continue
                await self._dispatch_action(action, endpoint=light.endpoint, realtime=True)
            self._repository.save_light(self._merge_entertainment_state(light, rgb))
        return True

    def _shared_group_capabilities(self, group: Group) -> DeviceCapabilities | None:
        lights = [self._repository.get_light(light_id) for light_id in sorted(group.members)]
        if not lights:
            return None
        supports_brightness = all(light.capabilities.supports_brightness for light in lights)
        supports_xy = all(light.capabilities.supports_color_xy for light in lights)
        supports_ct = all(light.capabilities.supports_color_temperature for light in lights)
        if not supports_brightness and not supports_xy and not supports_ct:
            return None
        return DeviceCapabilities(
            supports_brightness=supports_brightness,
            supports_color_xy=supports_xy,
            supports_color_temperature=(not supports_xy) and supports_ct,
            supports_groups=all(light.capabilities.supports_groups for light in lights),
            supports_scenes=all(light.capabilities.supports_scenes for light in lights),
            supports_streaming=all(light.capabilities.supports_streaming for light in lights),
            min_mirek=max(light.capabilities.min_mirek for light in lights),
            max_mirek=min(light.capabilities.max_mirek for light in lights),
        )

    async def _dispatch_action(self, action, *, endpoint: int, realtime: bool) -> None:
        stopwatch = Stopwatch()
        priority = CommandPriority.REALTIME if realtime else CommandPriority.NORMAL
        options = TxOptions(priority=priority, expect_ack=action.scope == ActionScope.LIGHT and not realtime)
        if action.scope == ActionScope.LIGHT:
            await self._adapter.send_zcl_unicast(
                dst_ieee=str(action.target),
                endpoint=endpoint,
                cluster_id=action.cluster_id,
                payload=action.payload,
                options=options,
            )
            self._metrics.unicast_commands_sent += 1
        else:
            await self._adapter.send_zcl_group(
                group_id=int(action.target),
                endpoint=endpoint,
                cluster_id=action.cluster_id,
                payload=action.payload,
                options=options,
            )
            self._metrics.group_commands_sent += 1
        self._metrics.commands_sent += 1
        self._metrics.record_latency(stopwatch.elapsed_ms())

    @staticmethod
    def _infer_light_type(capabilities: DeviceCapabilities) -> LightType:
        if capabilities.supports_color_xy:
            return LightType.EXTENDED_COLOR
        if capabilities.supports_color_temperature:
            return LightType.COLOR_TEMPERATURE
        return LightType.DIMMABLE

    @staticmethod
    def _merge_state(light: Light, update: dict[str, object]) -> Light:
        state = replace(light.state)
        if "on" in update:
            state.on = bool(update["on"])
        if "bri" in update:
            state.bri = int(update["bri"])
        if "ct" in update:
            state.ct = int(update["ct"])
            state.colormode = "ct"
        if "xy" in update:
            xy_raw = update["xy"]
            if isinstance(xy_raw, (list, tuple)) and len(xy_raw) == 2:
                state.xy = (float(xy_raw[0]), float(xy_raw[1]))
                state.colormode = "xy"
        merged = replace(light)
        merged.state = state
        return merged

    @staticmethod
    def _merge_entertainment_state(light: Light, rgb: tuple[int, int, int]) -> Light:
        from diyhue_native_zigbee.core.color import rgb_to_ct_mirek, rgb_to_xy_brightness

        converted = rgb_to_xy_brightness(rgb)
        state = replace(light.state)
        state.on = any(rgb)
        state.bri = converted.bri
        if light.capabilities.supports_color_xy:
            state.xy = (converted.x, converted.y)
            state.colormode = "xy"
        elif light.capabilities.supports_color_temperature:
            state.ct = rgb_to_ct_mirek(rgb)
            state.colormode = "ct"
        merged = replace(light)
        merged.state = state
        return merged

    @staticmethod
    def _serialize_scene_extension(state: LightState | None) -> bytes:
        if state is None:
            return b""
        xy_value = "" if state.xy is None else f"{state.xy[0]:.4f},{state.xy[1]:.4f}"
        ct_value = "" if state.ct is None else str(state.ct)
        return f"on={int(state.on)};bri={state.bri};ct={ct_value};xy={xy_value}".encode()
