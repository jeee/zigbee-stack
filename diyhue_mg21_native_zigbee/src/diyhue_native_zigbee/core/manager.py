"""Coordinator manager responsible for adapter lifecycle."""

from __future__ import annotations

from dataclasses import dataclass

from diyhue_native_zigbee.adapters.base import NetworkConfig, ZigbeeAdapter


@dataclass(slots=True)
class ZigbeeCoordinatorManager:
    """Manage startup, shutdown, and runtime access to the coordinator adapter."""

    adapter: ZigbeeAdapter
    config: NetworkConfig

    async def start(self) -> None:
        """Start the underlying adapter."""

        await self.adapter.start(self.config)

    async def stop(self) -> None:
        """Stop the underlying adapter."""

        await self.adapter.stop()

    async def permit_join(self, seconds: int = 60) -> None:
        """Open the network for a controlled pairing window."""

        await self.adapter.permit_join(seconds)
