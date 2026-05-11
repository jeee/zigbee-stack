"""Structured command payload encoding helpers.

The first scaffold used human-readable placeholder byte strings. This module
upgrades that into a stable, documented wire format for the internal adapter
boundary. The format is not raw Zigbee; instead, it is a compact JSON payload
that preserves enough structure for backends to turn high-level commands into
real ZCL operations.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


@dataclass(slots=True, frozen=True)
class CommandEnvelope:
    """Structured representation of an outbound command.

    Attributes
    ----------
    name:
        Logical command name such as ``on`` or ``move_to_level_with_on_off``.
    args:
        Positional command arguments in Hue-friendly units.
    kwargs:
        Additional command options. Reserved for future extension.
    """

    name: str
    args: tuple[Any, ...] = ()
    kwargs: dict[str, Any] | None = None

    def to_bytes(self) -> bytes:
        """Serialize the envelope into UTF-8 JSON bytes."""

        return json.dumps(
            {
                "name": self.name,
                "args": list(self.args),
                "kwargs": self.kwargs or {},
            },
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")

    @classmethod
    def from_bytes(cls, payload: bytes) -> "CommandEnvelope":
        """Parse UTF-8 JSON bytes into an envelope instance."""

        raw = json.loads(payload.decode("utf-8"))
        return cls(
            name=str(raw["name"]),
            args=tuple(raw.get("args", [])),
            kwargs=dict(raw.get("kwargs", {})),
        )
