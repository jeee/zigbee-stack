"""Helpers for mapping the native Zigbee model into diyHue-style dictionaries."""

from __future__ import annotations

from diyhue_native_zigbee.core.models import Group, Light
from diyhue_native_zigbee.entertainment.models import EntertainmentArea


def _archetype_for_light(light: Light) -> str:
    model = (light.model or "").upper()
    if model.startswith("LCA") or model.startswith("LCG") or model.startswith("LCT"):
        return "sultanbulb"
    return "classicbulb"


def _productid_for_light(light: Light) -> str:
    model = (light.model or "").upper()
    if model == "LCA016":
        return "Philips-LCA016-ExtendedColor"
    if model == "LCG008":
        return "Philips-LCG008-ExtendedColor"
    return f"Native-{model or 'Light'}"


def _light_type(light: Light) -> str:
    if light.capabilities.supports_color_xy:
        return "Extended color light"
    if light.capabilities.supports_color_temperature:
        return "Color temperature light"
    return light.light_type.value if getattr(light, 'light_type', None) is not None else "Dimmable light"


def light_to_diyhue_payload(light: Light) -> dict[str, object]:
    state: dict[str, object] = {
        "on": light.state.on,
        "bri": light.state.bri,
        "reachable": light.state.reachable,
        "alert": "none",
        "mode": "homeautomation",
    }
    if light.capabilities.supports_color_temperature and light.state.ct is not None:
        state["ct"] = light.state.ct
    if light.capabilities.supports_color_xy:
        state["xy"] = list(light.state.xy or (0.3227, 0.3290))
        state["colormode"] = light.state.colormode or "xy"
    elif light.state.colormode is not None:
        state["colormode"] = light.state.colormode

    capabilities = {
        "certified": True,
        "control": {
            "maxlumen": 800,
            "mindimlevel": 1000,
        },
        "streaming": {
            "renderer": True,
            "proxy": False,
        },
    }
    if light.capabilities.supports_color_temperature:
        capabilities["control"]["ct"] = {
            "min": light.capabilities.min_mirek,
            "max": light.capabilities.max_mirek,
        }
    if light.capabilities.supports_color_xy:
        capabilities["control"]["colorgamuttype"] = "C"

    uniqueid = light.ieee.replace(":", ":") + "-0b"
    return {
        "name": f"{light.manufacturer} {light.model}",
        "manufacturername": light.manufacturer,
        "modelid": light.model,
        "productid": _productid_for_light(light),
        "swversion": "1.0.0-native",
        "type": _light_type(light),
        "state": state,
        "capabilities": capabilities,
        "config": {
            "archetype": _archetype_for_light(light),
            "function": "mixed",
            "direction": "omnidirectional",
            "startup": {"mode": "safety", "configured": True},
        },
        "protocol": "mqtt",
        "protocol_cfg": {"ip": "mqtt", "uid": f"native-{light.light_id}"},
        "uniqueid": uniqueid,
        "swupdate": {"state": "noupdates", "lastinstall": "2020-12-09T19:13:52"},
    }


def group_to_diyhue_payload(group: Group, *, entertainment_area: EntertainmentArea | None = None) -> dict[str, object]:
    payload: dict[str, object] = {
        "name": group.name,
        "lights": sorted(group.members),
        "sensors": [],
        "recycle": False,
        "type": "Room",
        "class": "Living room",
        "action": {
            "on": False,
            "bri": 100,
            "hue": 0,
            "sat": 254,
            "effect": "none",
            "xy": [0.0, 0.0],
            "ct": 153,
            "alert": "none",
            "colormode": "xy",
        },
        "state": {"all_on": False, "any_on": False},
    }
    if entertainment_area is not None:
        payload.update({
            "type": "Entertainment",
            "class": "TV",
            "configuration_type": "screen",
            "locations": {lid: [float(i), 0.0, 0.0] for i, lid in enumerate(sorted(group.members))},
            "stream": {
                "proxymode": "auto",
                "proxynode": "/bridge",
                "active": entertainment_area.active,
                "owner": entertainment_area.owner,
            },
        })
    return payload
