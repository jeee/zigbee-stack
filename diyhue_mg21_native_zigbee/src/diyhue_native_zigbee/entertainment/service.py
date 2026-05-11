"""Entertainment streaming service with ownership and color-capable fast path."""

from __future__ import annotations

from dataclasses import dataclass, field

from diyhue_native_zigbee.core.scheduler import RealtimeScheduler
from diyhue_native_zigbee.db.repository import Repository
from diyhue_native_zigbee.entertainment.models import EntertainmentArea


class EntertainmentOwnershipError(RuntimeError):
    """Raised when a second controller tries to take an already owned area."""


@dataclass(slots=True)
class EntertainmentService:
    """Manage entertainment areas and enqueue low-latency color updates.

    When every light in one area receives the same RGB value, the service uses a
    synchronized group frame so the Zigbee layer can emit a single groupcast.
    """

    scheduler: RealtimeScheduler
    repository: Repository
    areas: dict[str, EntertainmentArea] = field(default_factory=dict)

    def register_area(self, area: EntertainmentArea) -> None:
        self.areas[area.area_id] = area
        self.repository.save_entertainment_area(area)

    def restore_areas(self) -> None:
        for area in self.repository.list_entertainment_areas():
            self.areas[area.area_id] = area

    def start_area(self, area_id: str, *, owner: str) -> None:
        area = self.areas[area_id]
        if area.owner is not None and area.owner != owner:
            raise EntertainmentOwnershipError(f"area {area_id} is already owned by {area.owner}")
        area.active = True
        area.owner = owner
        self.repository.save_entertainment_area(area)

    def stop_area(self, area_id: str, *, owner: str | None = None) -> None:
        area = self.areas[area_id]
        if owner is not None and area.owner not in (None, owner):
            raise EntertainmentOwnershipError(f"area {area_id} is owned by {area.owner}")
        area.active = False
        area.owner = None
        self.repository.save_entertainment_area(area)

    def ingest_rgb_frame(self, area_id: str, rgb_by_light: dict[str, tuple[int, int, int]]) -> None:
        """Queue the newest frame for an active entertainment area.

        A frame is upgraded to a synchronized group frame when every light in the
        area receives the same RGB value. That avoids per-device jitter and keeps
        radio usage stable for larger groups.
        """

        area = self.areas[area_id]
        if not area.active:
            return

        area_light_ids = {light.light_id for light in area.lights}
        updates: dict[str, dict[str, object]] = {}
        ordered_rgbs: list[tuple[int, int, int]] = []
        for light_id in area_light_ids:
            rgb = rgb_by_light.get(light_id)
            if rgb is None:
                continue
            red, green, blue = rgb
            normalized = (int(red), int(green), int(blue))
            updates[light_id] = {"rgb": normalized}
            ordered_rgbs.append(normalized)

        if not updates:
            return

        unique_rgbs = set(ordered_rgbs)
        if len(unique_rgbs) == 1 and area.area_id.isdigit():
            self.scheduler.enqueue_group_frame(
                int(area.area_id),
                light_ids=tuple(updates.keys()),
                update={"rgb": next(iter(unique_rgbs))},
            )
            return

        self.scheduler.enqueue_frame(updates)
