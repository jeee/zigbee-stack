"""Experimental deCONZ adapter via zigpy-deconz.

This backend is wired for completeness but is currently untested in this
project because no deCONZ/ConBee adapter is available in the test setup.
"""

from __future__ import annotations

from diyhue_native_zigbee.adapters.mg21_bellows import MG21BellowsAdapter


class DeconzAdapter(MG21BellowsAdapter):
    """Experimental adapter for deCONZ/ConBee/RaspBee coordinators."""

    def __init__(self, *args, **kwargs) -> None:
        kwargs.setdefault("application_module", "zigpy_deconz.zigbee.application")
        kwargs.setdefault("adapter_name", "deconz")
        kwargs.setdefault("dependency_hint", "zigpy-deconz")
        super().__init__(*args, **kwargs)
