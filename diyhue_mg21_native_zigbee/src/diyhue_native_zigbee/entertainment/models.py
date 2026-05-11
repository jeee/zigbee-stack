"""Models for entertainment-mode state and frame handling."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True, frozen=True)
class EntertainmentLight:
    """A light assigned to an entertainment area."""

    light_id: str
    x: float
    y: float
    z: float = 0.0


@dataclass(slots=True)
class EntertainmentArea:
    """A named set of lights used for low-latency streaming."""

    area_id: str
    name: str
    lights: list[EntertainmentLight] = field(default_factory=list)
    active: bool = False
    owner: str | None = None
