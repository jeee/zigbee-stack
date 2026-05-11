"""MG21-first native Zigbee backend scaffold for diyHue.

This package provides a clean separation between high-level bridge logic and
low-level Zigbee coordinator control, with specific attention to EFR32MG21
coordinators such as the SONOFF Dongle Lite MG21.
"""

from .core.compiler import HueCommandCompiler
from .core.manager import ZigbeeCoordinatorManager
from .core.scheduler import RealtimeScheduler
from .core.service import ZigbeeService

__all__ = [
    "HueCommandCompiler",
    "RealtimeScheduler",
    "ZigbeeCoordinatorManager",
    "ZigbeeService",
]
