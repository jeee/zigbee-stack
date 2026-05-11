"""Persistence backends for native Zigbee state."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, replace
from pathlib import Path
from typing import Protocol

from diyhue_native_zigbee.core.models import DeviceCapabilities, Group, Light, LightState, LightType, Scene
from diyhue_native_zigbee.entertainment.models import EntertainmentArea, EntertainmentLight


class Repository(Protocol):
    """Storage interface used by the service layer."""

    def save_light(self, light: Light) -> None: ...
    def get_light(self, light_id: str) -> Light: ...
    def list_lights(self) -> list[Light]: ...
    def find_light_by_ieee(self, ieee: str) -> Light | None: ...
    def save_group(self, group: Group) -> None: ...
    def get_group(self, group_id: int) -> Group: ...
    def list_groups(self) -> list[Group]: ...
    def save_scene(self, scene: Scene) -> None: ...
    def get_scene(self, group_id: int, scene_id: int) -> Scene: ...
    def save_entertainment_area(self, area: EntertainmentArea) -> None: ...
    def get_entertainment_area(self, area_id: str) -> EntertainmentArea: ...
    def list_entertainment_areas(self) -> list[EntertainmentArea]: ...


class InMemoryRepository:
    """Simple reference repository used by tests and scaffolding."""

    def __init__(self) -> None:
        self._lights: dict[str, Light] = {}
        self._groups: dict[int, Group] = {}
        self._scenes: dict[tuple[int, int], Scene] = {}
        self._areas: dict[str, EntertainmentArea] = {}

    def save_light(self, light: Light) -> None:
        self._lights[light.light_id] = _copy_light(light)

    def get_light(self, light_id: str) -> Light:
        return _copy_light(self._lights[light_id])

    def list_lights(self) -> list[Light]:
        return [_copy_light(light) for light in self._lights.values()]

    def find_light_by_ieee(self, ieee: str) -> Light | None:
        for light in self._lights.values():
            if light.ieee == ieee:
                return _copy_light(light)
        return None

    def save_group(self, group: Group) -> None:
        self._groups[group.group_id] = Group(group.group_id, group.name, set(group.members))

    def get_group(self, group_id: int) -> Group:
        group = self._groups[group_id]
        return Group(group.group_id, group.name, set(group.members))

    def list_groups(self) -> list[Group]:
        return [self.get_group(group_id) for group_id in self._groups]

    def save_scene(self, scene: Scene) -> None:
        self._scenes[(scene.group_id, scene.scene_id)] = _copy_scene(scene)

    def get_scene(self, group_id: int, scene_id: int) -> Scene:
        return _copy_scene(self._scenes[(group_id, scene_id)])

    def save_entertainment_area(self, area: EntertainmentArea) -> None:
        self._areas[area.area_id] = _copy_area(area)

    def get_entertainment_area(self, area_id: str) -> EntertainmentArea:
        return _copy_area(self._areas[area_id])

    def list_entertainment_areas(self) -> list[EntertainmentArea]:
        return [_copy_area(area) for area in self._areas.values()]


class SqliteRepository:
    """Small SQLite repository suitable for a single-node diyHue deployment."""

    def __init__(self, path: str | Path) -> None:
        self._path = str(path)
        self._conn = sqlite3.connect(self._path)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS lights (
                light_id TEXT PRIMARY KEY,
                ieee TEXT NOT NULL UNIQUE,
                endpoint INTEGER NOT NULL,
                manufacturer TEXT NOT NULL,
                model TEXT NOT NULL,
                light_type TEXT NOT NULL,
                state_json TEXT NOT NULL,
                capabilities_json TEXT NOT NULL,
                group_ids_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS groups_tbl (
                group_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                members_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS scenes (
                group_id INTEGER NOT NULL,
                scene_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                light_states_json TEXT NOT NULL,
                PRIMARY KEY (group_id, scene_id)
            );

            CREATE TABLE IF NOT EXISTS entertainment_areas (
                area_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                active INTEGER NOT NULL,
                owner TEXT,
                members_json TEXT NOT NULL
            );
            """
        )
        # Lightweight migration for older package versions.
        columns = {
            row["name"] for row in self._conn.execute("PRAGMA table_info(lights)").fetchall()
        }
        if "capabilities_json" not in columns:
            self._conn.execute(
                "ALTER TABLE lights ADD COLUMN capabilities_json TEXT NOT NULL DEFAULT '{}'"
            )
        self._conn.commit()

    def save_light(self, light: Light) -> None:
        self._conn.execute(
            """
            INSERT INTO lights(light_id, ieee, endpoint, manufacturer, model, light_type, state_json, capabilities_json, group_ids_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(light_id) DO UPDATE SET
                ieee=excluded.ieee,
                endpoint=excluded.endpoint,
                manufacturer=excluded.manufacturer,
                model=excluded.model,
                light_type=excluded.light_type,
                state_json=excluded.state_json,
                capabilities_json=excluded.capabilities_json,
                group_ids_json=excluded.group_ids_json
            """,
            (
                light.light_id,
                light.ieee,
                light.endpoint,
                light.manufacturer,
                light.model,
                light.light_type.value,
                json.dumps(asdict(light.state), separators=(",", ":"), sort_keys=True),
                json.dumps(asdict(light.capabilities), separators=(",", ":"), sort_keys=True),
                json.dumps(sorted(light.group_ids)),
            ),
        )
        self._conn.commit()

    def get_light(self, light_id: str) -> Light:
        row = self._conn.execute("SELECT * FROM lights WHERE light_id = ?", (light_id,)).fetchone()
        if row is None:
            raise KeyError(light_id)
        return _row_to_light(row)

    def find_light_by_ieee(self, ieee: str) -> Light | None:
        row = self._conn.execute("SELECT * FROM lights WHERE ieee = ?", (ieee,)).fetchone()
        return None if row is None else _row_to_light(row)

    def list_lights(self) -> list[Light]:
        rows = self._conn.execute("SELECT * FROM lights ORDER BY light_id").fetchall()
        return [_row_to_light(row) for row in rows]

    def save_group(self, group: Group) -> None:
        self._conn.execute(
            """
            INSERT INTO groups_tbl(group_id, name, members_json)
            VALUES (?, ?, ?)
            ON CONFLICT(group_id) DO UPDATE SET
                name=excluded.name,
                members_json=excluded.members_json
            """,
            (group.group_id, group.name, json.dumps(sorted(group.members))),
        )
        self._conn.commit()

    def get_group(self, group_id: int) -> Group:
        row = self._conn.execute("SELECT * FROM groups_tbl WHERE group_id = ?", (group_id,)).fetchone()
        if row is None:
            raise KeyError(group_id)
        return Group(group_id=int(row["group_id"]), name=row["name"], members=set(json.loads(row["members_json"])))

    def list_groups(self) -> list[Group]:
        rows = self._conn.execute("SELECT group_id FROM groups_tbl ORDER BY group_id").fetchall()
        return [self.get_group(int(row["group_id"])) for row in rows]

    def save_scene(self, scene: Scene) -> None:
        light_states_json = json.dumps(
            {light_id: asdict(state) for light_id, state in scene.light_states.items()},
            separators=(",", ":"),
            sort_keys=True,
        )
        self._conn.execute(
            """
            INSERT INTO scenes(group_id, scene_id, name, light_states_json)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(group_id, scene_id) DO UPDATE SET
                name=excluded.name,
                light_states_json=excluded.light_states_json
            """,
            (scene.group_id, scene.scene_id, scene.name, light_states_json),
        )
        self._conn.commit()

    def get_scene(self, group_id: int, scene_id: int) -> Scene:
        row = self._conn.execute(
            "SELECT * FROM scenes WHERE group_id = ? AND scene_id = ?",
            (group_id, scene_id),
        ).fetchone()
        if row is None:
            raise KeyError((group_id, scene_id))
        raw_states = json.loads(row["light_states_json"])
        return Scene(
            group_id=int(row["group_id"]),
            scene_id=int(row["scene_id"]),
            name=row["name"],
            light_states={light_id: LightState(**state) for light_id, state in raw_states.items()},
        )

    def save_entertainment_area(self, area: EntertainmentArea) -> None:
        self._conn.execute(
            """
            INSERT INTO entertainment_areas(area_id, name, active, owner, members_json)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(area_id) DO UPDATE SET
                name=excluded.name,
                active=excluded.active,
                owner=excluded.owner,
                members_json=excluded.members_json
            """,
            (
                area.area_id,
                area.name,
                int(area.active),
                area.owner,
                json.dumps([asdict(light) for light in area.lights], separators=(",", ":"), sort_keys=True),
            ),
        )
        self._conn.commit()

    def get_entertainment_area(self, area_id: str) -> EntertainmentArea:
        row = self._conn.execute(
            "SELECT * FROM entertainment_areas WHERE area_id = ?",
            (area_id,),
        ).fetchone()
        if row is None:
            raise KeyError(area_id)
        return _row_to_area(row)

    def list_entertainment_areas(self) -> list[EntertainmentArea]:
        rows = self._conn.execute("SELECT * FROM entertainment_areas ORDER BY area_id").fetchall()
        return [_row_to_area(row) for row in rows]


def _row_to_light(row: sqlite3.Row) -> Light:
    capabilities_raw = json.loads(row["capabilities_json"]) if row["capabilities_json"] else {}
    return Light(
        light_id=row["light_id"],
        ieee=row["ieee"],
        endpoint=int(row["endpoint"]),
        manufacturer=row["manufacturer"],
        model=row["model"],
        light_type=LightType(row["light_type"]),
        state=LightState(**json.loads(row["state_json"])),
        capabilities=DeviceCapabilities(**capabilities_raw),
        group_ids=set(json.loads(row["group_ids_json"])),
    )


def _row_to_area(row: sqlite3.Row) -> EntertainmentArea:
    lights = [EntertainmentLight(**item) for item in json.loads(row["members_json"])]
    return EntertainmentArea(
        area_id=row["area_id"],
        name=row["name"],
        lights=lights,
        active=bool(row["active"]),
        owner=row["owner"],
    )


def _copy_light(light: Light) -> Light:
    copied = replace(light)
    copied.state = replace(light.state)
    copied.capabilities = replace(light.capabilities)
    copied.group_ids = set(light.group_ids)
    return copied


def _copy_scene(scene: Scene) -> Scene:
    return Scene(
        group_id=scene.group_id,
        scene_id=scene.scene_id,
        name=scene.name,
        light_states={light_id: replace(state) for light_id, state in scene.light_states.items()},
    )


def _copy_area(area: EntertainmentArea) -> EntertainmentArea:
    return EntertainmentArea(
        area_id=area.area_id,
        name=area.name,
        lights=[replace(light) for light in area.lights],
        active=area.active,
        owner=area.owner,
    )
