"""Low-latency scheduling for entertainment and realtime updates.

The scheduler supports both per-light updates and true Zigbee groupcast
updates. Group updates are emitted first so a shared flash or color step can be
applied with a single RF transmission, minimizing visible jitter across the
whole group.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass

from diyhue_native_zigbee.core.metrics import NativeBackendMetrics


@dataclass(slots=True, frozen=True)
class RealtimeUpdate:
    """A desired state update for one light in the realtime pipeline."""

    light_id: str
    update: dict[str, object]
    timestamp: float
    priority: int = 0


@dataclass(slots=True, frozen=True)
class GroupRealtimeUpdate:
    """A desired state update for one Zigbee group.

    Group updates are used when many lights in the same area should react at the
    same time, such as synchronized flashing. The service layer turns these into
    a single Zigbee groupcast.
    """

    group_id: int
    light_ids: tuple[str, ...]
    update: dict[str, object]
    timestamp: float
    priority: int = 0


class DeviceRateLimiter:
    """Simple per-device or per-group command rate limiter.

    Entertainment mode must prefer dropping stale work over building up delay.
    This limiter tracks the earliest time a key may receive another update.
    """

    def __init__(self, *, max_updates_per_second: float = 15.0) -> None:
        self._min_interval = 0.0 if max_updates_per_second <= 0 else 1.0 / max_updates_per_second
        self._next_allowed: dict[str, float] = {}

    def allow(self, key: str, *, now: float | None = None) -> bool:
        current = time.monotonic() if now is None else now
        allowed_at = self._next_allowed.get(key, 0.0)
        if current < allowed_at:
            return False
        self._next_allowed[key] = current + self._min_interval
        return True


class RealtimeScheduler:
    """Coalesce realtime updates while preferring low latency.

    The scheduler stores only the latest desired state per light or group.
    Frames are accepted into very small queues, and under load the oldest work
    is discarded so recent output remains responsive.
    """

    def __init__(
        self,
        *,
        staleness_window_seconds: float = 0.08,
        max_queue_size: int = 3,
        max_updates_per_second: float = 15.0,
        metrics: NativeBackendMetrics | None = None,
    ) -> None:
        self._staleness_window_seconds = staleness_window_seconds
        self._max_queue_size = max_queue_size
        self._pending: dict[str, RealtimeUpdate] = {}
        self._frame_order: deque[tuple[float, tuple[str, ...]]] = deque()
        self._pending_groups: dict[int, GroupRealtimeUpdate] = {}
        self._group_frame_order: deque[tuple[float, int]] = deque()
        self._rate_limiter = DeviceRateLimiter(max_updates_per_second=max_updates_per_second)
        self.metrics = metrics or NativeBackendMetrics()

    def enqueue_frame(
        self,
        updates_by_light: dict[str, dict[str, object]],
        *,
        timestamp: float | None = None,
    ) -> None:
        """Queue one logical frame of per-light updates."""

        now = time.monotonic() if timestamp is None else timestamp
        self.metrics.entertainment_frames_received += 1

        if len(self._frame_order) >= self._max_queue_size:
            dropped_timestamp, dropped_lights = self._frame_order.popleft()
            self.metrics.entertainment_frames_dropped += 1
            for light_id in dropped_lights:
                pending = self._pending.get(light_id)
                if pending is not None and pending.timestamp <= dropped_timestamp:
                    self._pending.pop(light_id, None)

        frame_lights: list[str] = []
        for light_id, update in updates_by_light.items():
            self._pending[light_id] = RealtimeUpdate(light_id=light_id, update=dict(update), timestamp=now)
            frame_lights.append(light_id)
        self._frame_order.append((now, tuple(frame_lights)))
        self.metrics.queue_high_watermark = max(self.metrics.queue_high_watermark, len(self._frame_order) + len(self._group_frame_order))

    def enqueue_group_frame(
        self,
        group_id: int,
        *,
        light_ids: tuple[str, ...] | list[str],
        update: dict[str, object],
        timestamp: float | None = None,
    ) -> None:
        """Queue one synchronized group update.

        Only the latest update per group is retained. This is the preferred path
        for synchronized effects because it can be emitted as a single Zigbee
        groupcast.
        """

        now = time.monotonic() if timestamp is None else timestamp
        self.metrics.entertainment_frames_received += 1

        if len(self._group_frame_order) >= self._max_queue_size:
            _, dropped_group_id = self._group_frame_order.popleft()
            self.metrics.entertainment_frames_dropped += 1
            pending = self._pending_groups.get(dropped_group_id)
            if pending is not None:
                self._pending_groups.pop(dropped_group_id, None)

        ordered_light_ids = tuple(sorted({str(light_id) for light_id in light_ids}))
        self._pending_groups[group_id] = GroupRealtimeUpdate(
            group_id=group_id,
            light_ids=ordered_light_ids,
            update=dict(update),
            timestamp=now,
        )
        self._group_frame_order.append((now, group_id))
        self.metrics.queue_high_watermark = max(self.metrics.queue_high_watermark, len(self._frame_order) + len(self._group_frame_order))

    def flush(self, *, now: float | None = None) -> tuple[list[GroupRealtimeUpdate], list[RealtimeUpdate]]:
        """Return fresh, rate-limited group and light updates and clear the queue.

        Group updates are returned first because they represent the most
        synchronized path. Callers should dispatch them before any remaining
        per-light updates.
        """

        current = time.monotonic() if now is None else now
        fresh_groups: list[GroupRealtimeUpdate] = []
        for group_id, pending in list(self._pending_groups.items()):
            age = current - pending.timestamp
            if age <= self._staleness_window_seconds and self._rate_limiter.allow(f"group:{group_id}", now=current):
                fresh_groups.append(pending)
            else:
                self.metrics.entertainment_frames_dropped += 1
            self._pending_groups.pop(group_id, None)

        fresh: list[RealtimeUpdate] = []
        for light_id, pending in list(self._pending.items()):
            age = current - pending.timestamp
            if age <= self._staleness_window_seconds and self._rate_limiter.allow(light_id, now=current):
                fresh.append(pending)
            else:
                self.metrics.entertainment_frames_dropped += 1
            self._pending.pop(light_id, None)

        self._frame_order.clear()
        self._group_frame_order.clear()
        fresh_groups.sort(key=lambda item: (item.timestamp, item.group_id))
        fresh.sort(key=lambda item: (item.timestamp, item.light_id))
        self.metrics.last_group_flush_size = len(fresh_groups)
        self.metrics.last_frame_flush_size = len(fresh)
        self.metrics.last_frame_flush_time = current
        return fresh_groups, fresh

    def pending_lights(self) -> int:
        return len(self._pending)

    def pending_groups(self) -> int:
        return len(self._pending_groups)

    def queued_frames(self) -> int:
        return len(self._frame_order) + len(self._group_frame_order)

    def __len__(self) -> int:
        return len(self._pending) + len(self._pending_groups)
