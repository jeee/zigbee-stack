"""Z-Stack/ZNP adapter for TI CC26x2/CC13x2 coordinators via zigpy-znp."""

from __future__ import annotations

from diyhue_native_zigbee.adapters.mg21_bellows import MG21BellowsAdapter


class ZStackZnpAdapter(MG21BellowsAdapter):
    """Adapter for TI Z-Stack/ZNP coordinators such as CC2652 devices."""

    def __init__(self, *args, **kwargs) -> None:
        kwargs.setdefault("application_module", "zigpy_znp.zigbee.application")
        kwargs.setdefault("adapter_name", "zstack/znp")
        kwargs.setdefault("dependency_hint", "zigpy-znp")
        super().__init__(*args, **kwargs)
