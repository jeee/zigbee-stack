"""Integration helpers for diyHue v1.76.x / HueEmulator3.py.

These helpers are intentionally narrow and Docker-aware. They load the native
backend from ``/opt/diyhue/config/config.yaml`` and provide request-shaping
functions for ``/groups/<id>/action`` with ``stream.active`` support.
"""

from __future__ import annotations

from typing import Any

from diyhue_native_zigbee.integration.backend import NativeMG21Backend, build_backend
from diyhue_native_zigbee.integration.config import BackendConfig

DEFAULT_DOCKER_CONFIG_PATH = "/opt/diyhue/config/config.yaml"


async def start_backend_for_diyhue(config_path: str = DEFAULT_DOCKER_CONFIG_PATH) -> NativeMG21Backend | None:
    """Load config and start the native backend when enabled."""

    return await build_backend(BackendConfig.from_yaml_file(config_path))


async def handle_group_action_request(
    backend: NativeMG21Backend,
    group_id: str,
    action_payload: dict[str, Any],
    *,
    controller_id: str = "diyhue",
) -> None:
    """Bridge diyHue group action requests into the native backend."""

    await backend.handle_group_action(group_id, action_payload, controller_id=controller_id)


def merge_native_payloads_into_diyhue_state(
    backend: NativeMG21Backend,
    diyhue_state: dict[str, Any],
) -> dict[str, Any]:
    """Overlay native light and group payloads into diyHue's bridge state."""

    diyhue_state = dict(diyhue_state)
    diyhue_state.setdefault("lights", {}).update(backend.diyhue_lights_payload())
    diyhue_state.setdefault("groups", {}).update(backend.diyhue_groups_payload())
    return diyhue_state
