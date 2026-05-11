"""Runtime diagnostics and low-overhead metrics."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from time import monotonic


@dataclass(slots=True)
class NativeBackendMetrics:
    """Counters and gauges for the native Zigbee backend."""

    entertainment_frames_received: int = 0
    entertainment_frames_dropped: int = 0
    queue_high_watermark: int = 0
    commands_sent: int = 0
    group_commands_sent: int = 0
    unicast_commands_sent: int = 0
    synchronized_groupcasts_sent: int = 0
    last_group_flush_size: int = 0
    max_group_size_seen: int = 0
    last_groupcast_size: int = 0
    last_command_latency_ms: float = 0.0
    average_command_latency_ms: float = 0.0
    last_frame_flush_size: int = 0
    last_frame_flush_time: float = 0.0

    def record_latency(self, latency_ms: float) -> None:
        self.last_command_latency_ms = latency_ms
        if self.commands_sent <= 1:
            self.average_command_latency_ms = latency_ms
            return
        running_total = self.average_command_latency_ms * (self.commands_sent - 1)
        self.average_command_latency_ms = (running_total + latency_ms) / self.commands_sent

    def snapshot(self) -> dict[str, float | int]:
        return asdict(self)


class Stopwatch:
    """Small helper for latency measurement."""

    def __init__(self) -> None:
        self._started = monotonic()

    def elapsed_ms(self) -> float:
        return (monotonic() - self._started) * 1000.0
