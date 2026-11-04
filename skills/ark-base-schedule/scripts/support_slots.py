"""Discover stationed-base companions and their legal passive support slots."""
from __future__ import annotations

from typing import Any
from functools import lru_cache

from data_loader import operator_index, operator_group_index, select_available_skills


PASSIVE_FACILITIES = {"workshop", "training_room", "dormitory"}


def support_candidates(context: dict[str, Any]) -> dict[str, set[str]]:
    if "_support_candidates" in context:
        return context["_support_candidates"]
    roster = tuple((op["name"], int(op.get("elite", 0)), int(op.get("level", 90)))
                   for op in context.get("roster", []) if op.get("recruited", True))
    return _support_candidates(roster)


@lru_cache(maxsize=32)
def _support_candidates(roster_key: tuple) -> dict[str, set[str]]:
    index = operator_index()
    groups = operator_group_index()
    roster = [{"name": name, "elite": elite, "level": level} for name, elite, level in roster_key]
    active_tags: set[str] = set()
    for op in roster:
        for facility in {s["facility"] for s in index.get(op["name"], {}).get("skills", [])}:
            for skill in select_available_skills(index.get(op["name"], {}), facility, int(op.get("elite", 0)), "", int(op.get("level", 90))):
                active_tags.update(skill.get("tags", []))
    needed_groups = set()
    for tags, group in (
        ({"nasti_per_rhine", "muelsyse_drone_per_rhine"}, "rhine_lab"),
        ({"factory_per_sees_member_5_cap_4"}, "sees"),
        ({"trade_per_elite_operator_facility_2_cap_20"}, "elite_operator"),
        ({"trade_per_sui_occupied_facility_4_cap_20", "human_fireworks_per_sui_5_cap_25"}, "sui"),
    ):
        if active_tags & tags:
            needed_groups.add(group)
    companions = {op["name"] for op in roster if set(groups.get(op["name"], [])) & needed_groups}
    if active_tags & {"vigil_anywhere_trade_bonus_5", "vigil_anywhere_trade_bonus_10"}:
        companions.update(op["name"] for op in roster if op["name"] == "伺夜")
    dorm_sources = set()
    for op in roster:
        skills = select_available_skills(index.get(op["name"], {}), "dormitory", int(op.get("elite", 0)), "", int(op.get("level", 90)))
        if any(set(skill.get("tags", [])) & {"monster_cooking_per_dorm_level_1", "silent_resonance_per_dorm_occupant_1", "ave_dorm_heat_1"} for skill in skills):
            dorm_sources.add(op["name"])
    return {"workshop": companions, "training_room": companions,
            "dormitory": companions | dorm_sources, "recycle_station": companions}


def add_support_rooms(context: dict[str, Any], rooms: dict[str, dict[str, Any]]) -> None:
    candidates = support_candidates(context)
    base = context.get("base_state") or {}
    levels = base.get("right_side_levels") or {}
    for facility in ("workshop", "training_room"):
        if not candidates[facility] or (facility == "training_room" and base.get("training_room_active", False)):
            continue
        if not any(room.get("facility_id") == facility for room in rooms.values()):
            rooms[facility] = {"facility_id": facility, "level": levels.get(facility, 3), "product_id": "support_presence"}
    if candidates["dormitory"]:
        dorms = (context.get("facility_configuration") or {}).get("dormitories") or []
        for i, dorm in enumerate(dorms, 1):
            room_id = str(dorm.get("room_id") or f"dormitory_{i}")
            rooms.setdefault(room_id, {"facility_id": "dormitory", "level": dorm["level"], "product_id": "morale_recovery"})
