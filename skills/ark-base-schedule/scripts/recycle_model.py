"""Recycle-station free production and explicitly requested material boosts.

Progress is measured in completed 48-base-hour conversions. Daily output is
a steady-state throughput, preserving fractional progress between days.
"""
from __future__ import annotations

from functools import lru_cache
import json
import math
from pathlib import Path
from typing import Any


@lru_cache(maxsize=1)
def recycle_rules() -> dict[str, Any]:
    path = Path(__file__).resolve().parents[1] / "assets" / "recycle-data.json"
    return json.loads(path.read_text(encoding="utf-8"))


def station_config(context: dict[str, Any]) -> dict[str, Any]:
    config = (context.get("base_state") or {}).get("recycle_station") or {}
    if config:
        return config
    rooms = (context.get("facility_configuration") or {}).get("rooms") or {}
    station = next((room for room in rooms.values() if room.get("facility_id") == "recycle_station"), None)
    return {"level": station["level"]} if station else {}


def validate_station(context: dict[str, Any]) -> None:
    config = station_config(context)
    if not config:
        return
    level = config.get("level")
    if isinstance(level, bool) or not isinstance(level, int) or level not in range(4):
        raise ValueError("回收站等级必须为0至3的整数；0表示未建造")
    allowed = {"level", "material_value_lmd", "input_values_lmd", "boost_inputs"}
    if set(config) - allowed:
        raise ValueError(f"回收站包含未知配置: {sorted(set(config) - allowed)}")
    values = [config.get("material_value_lmd", 0.0), *(config.get("input_values_lmd") or {}).values()]
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0 for value in values):
        raise ValueError("回收材料及投入材料的估值必须为非负有限数字")
    if config.get("boost_inputs") and float(config.get("material_value_lmd", 0.0)) > 0:
        inputs = {item for items in config["boost_inputs"].values() for item, count in items.items() if count}
        if inputs - set(config.get("input_values_lmd") or {}):
            raise ValueError("回收站按材料估值比较经济收益时，需为每种投入材料提供 input_values_lmd")
    rooms = (context.get("facility_configuration") or {}).get("rooms") or {}
    stations = [room for room in rooms.values() if room.get("facility_id") == "recycle_station"]
    if len(stations) > 1 or any(room.get("level") != level for room in stations):
        raise ValueError("回收站最多一间，逐房间等级须与 base_state.recycle_station.level 一致")
    boost_timeline(context)


def boost_timeline(context: dict[str, Any]) -> dict[str, Any]:
    """Repeat a configured node-input schedule to find its cyclic boost stock."""
    from optimizer_common import context_segments

    config = station_config(context)
    inputs = config.get("boost_inputs") or {}
    segments = context_segments(context)
    rules = recycle_rules()
    if inputs and int(config.get("level", 0)) != 3:
        raise ValueError("回收站转化提效需要三级设施")
    unknown = set(inputs) - {s.segment_id for s in segments}
    if unknown:
        raise ValueError(f"回收站投入包含未知班次: {sorted(unknown)}")
    durations = rules["input_duration_hours"]
    additions: dict[str, float] = {}
    consumption: dict[str, int] = {}
    for segment_id, items in inputs.items():
        duration = 0.0
        for item_id, count in items.items():
            if item_id not in durations:
                raise ValueError(f"回收站不支持投入材料 {item_id}")
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise ValueError("回收站每次投入数量必须为非负整数")
            duration += float(durations[item_id]) * count
            consumption[item_id] = consumption.get(item_id, 0) + count
        additions[segment_id] = duration
    total_input = sum(additions.values())
    if total_input > 24.0 + 1e-9:
        raise ValueError("重复日回收站投入的提效时长超过24小时，储备会持续累积；请减少每日投入")
    initial = 0.0
    # With daily input <=24h, one traversal determines the cyclic carryover;
    # a second traversal records the actual operation-node events.
    for segment in segments:
        initial = max(0.0, initial + additions.get(segment.segment_id, 0.0) - segment.hours)
    stock = initial
    events = {}
    for segment in segments:
        items = inputs.get(segment.segment_id) or {}
        # Game checks the 96h cap before each item; the last item may exceed it.
        for item_id, count in items.items():
            for _ in range(count):
                if stock >= float(rules["boost_limit_hours"]) - 1e-9:
                    raise ValueError("回收站提效储备已达到96小时，当前节点无法继续投入")
                stock += float(durations[item_id])
        active = min(stock, segment.hours)
        events[segment.segment_id] = {"boost_hours": active, "inputs": items,
                                     "stock_after_inputs_hours": stock,
                                     "stock_at_end_hours": max(0.0, stock - segment.hours)}
        stock = max(0.0, stock - segment.hours)
    return {"initial_boost_hours": initial, "final_boost_hours": stock,
            "daily_inputs": consumption, "events": events}


def recycle_metrics(result: dict[str, Any], *, boost_fraction: float = 0.0) -> dict[str, float]:
    speed = 1.0 + (float(result["paper_bonus_pct"]) + float(result.get("staffing_base_bonus_pct", 0.0))) / 100.0
    speed += float(recycle_rules()["boost_bonus_pct"]) / 100.0 * boost_fraction
    return {"recycle_material": speed / float(recycle_rules()["base_hours_per_material"])}


def recycle_summary(context: dict[str, Any], material_count: float) -> dict[str, Any]:
    timeline = boost_timeline(context)
    config = station_config(context)
    input_values = config.get("input_values_lmd") or {}
    cost = sum(count * float(input_values.get(item, 0.0)) for item, count in timeline["daily_inputs"].items())
    return {
        "level": int(config.get("level", 0)),
        "expected_materials_per_day": material_count,
        "output_model": "steady_state_conversion_throughput",
        "drop_composition_model": "not_valued_individually",
        "limitations": ["Material identity, rotating drop pools and guarantee-counter distributions are not simulated; output is conversion throughput."],
        "material_value_lmd": float(config.get("material_value_lmd", 0.0)),
        "input_opportunity_cost_lmd_per_day": cost,
        "economic_utility_lmd_per_day": material_count * float(config.get("material_value_lmd", 0.0)) - cost,
        "boost_timeline": timeline,
        "warehouse_capacity": recycle_rules()["warehouse_capacity_by_level"][str(config["level"])],
        "collection_policy": "collect_at_every_operation_node",
        "source": recycle_rules()["sources"],
    }
