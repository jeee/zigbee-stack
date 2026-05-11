"""Helpers for consuming inbound Zigbee reports and updating light state."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from diyhue_native_zigbee.adapters.base import ZigbeeFrame
from diyhue_native_zigbee.core.models import Light

CLUSTER_ON_OFF = 0x0006
CLUSTER_LEVEL = 0x0008
CLUSTER_COLOR = 0x0300


class ReportProcessor:
    """Apply simplified inbound reports to the canonical light state."""

    def apply(self, light: Light, frame: ZigbeeFrame) -> Light:
        merged = replace(light)
        state = replace(light.state)
        attrs: dict[str, Any] = dict(frame.metadata.get("attributes", {}))

        if "reachable" in attrs:
            state.reachable = bool(attrs["reachable"])

        if frame.cluster_id == CLUSTER_ON_OFF and "on_off" in attrs:
            state.on = bool(attrs["on_off"])

        if frame.cluster_id == CLUSTER_LEVEL and "current_level" in attrs:
            state.bri = int(attrs["current_level"])

        if frame.cluster_id == CLUSTER_COLOR:
            if "color_temperature" in attrs:
                state.ct = int(attrs["color_temperature"])
                state.colormode = "ct"
            if "current_x" in attrs and "current_y" in attrs:
                state.xy = (
                    float(attrs["current_x"]) / 65535.0,
                    float(attrs["current_y"]) / 65535.0,
                )
                state.colormode = "xy"

        merged.state = state
        return merged
