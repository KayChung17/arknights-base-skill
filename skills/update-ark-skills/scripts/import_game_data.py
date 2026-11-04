#!/usr/bin/env python3
"""Append missing operators from a pinned ArknightsGameData snapshot.

Use the source buff slots as upgrade groups, preserving renamed upgrades and
unlock levels. Existing hand-authored operator records remain untouched.
"""
from __future__ import annotations

import argparse
import html
import json
import re
from pathlib import Path

from import_owned_skill_table import (
    EXTRA_GROUPS, KNOWN_BASE_BONUS_OVERRIDES, KNOWN_EFFECTS,
    first_direct_percent, infer_tags, products_for, stable_operator_id,
)


ROOM_TYPES = {
    "CONTROL": "control_center", "TRADING": "trading_post",
    "MANUFACTURE": "factory", "POWER": "power_plant",
    "MEETING": "reception_room", "HIRE": "office",
    "DORMITORY": "dormitory", "TRAINING": "training_room",
    "WORKSHOP": "workshop", "RECYCLE": "recycle_station",
}


def append_game_data(catalog: dict, building: dict, characters: dict, *, source_url: str, retrieved_at: str) -> tuple[dict, dict]:
    existing_names = {operator["name"] for operator in catalog["operators"]}
    additions = []
    unmodeled = []
    for char_id, entry in building["chars"].items():
        character = characters.get(char_id)
        if character is None or character.get("isNotObtainable") or character["name"] in existing_names:
            continue
        name = character["name"]
        skills = []
        for slot_index, slot in enumerate(entry["buffChar"]):
            for unlock in slot["buffData"]:
                buff_id = unlock["buffId"]
                buff = building["buffs"][buff_id]
                facility = ROOM_TYPES[buff["roomType"]]
                skill_name = buff["buffName"]
                description = html.unescape(re.sub(r"<[^>]*>", "", buff["description"]))
                bonus = KNOWN_BASE_BONUS_OVERRIDES.get(
                    (name, skill_name), first_direct_percent(description, facility),
                )
                tags = infer_tags(name, skill_name, description)
                effects = KNOWN_EFFECTS.get((name, skill_name), [])
                status = "structured" if bonus or tags or effects else "description_only"
                # These facilities have no production-economy calculator. Keep
                # their conditional benefits explicit in the coverage report.
                if facility in {"dormitory", "training_room", "workshop"}:
                    status = "description_only"
                if facility == "reception_room" and ("一起工作" in description or "额外" in description):
                    status = "description_only"
                skill = {
                    "facility": facility,
                    "elite": int(unlock["cond"]["phase"].split("_")[-1]),
                    "required_level": int(unlock["cond"]["level"]),
                    "skill_name": skill_name,
                    "variant_group": f"{facility}:game_slot:{slot_index}",
                    "description": description,
                    "base_bonus_pct": bonus,
                    "model_status": status,
                    "tags": tags,
                    "products": products_for(facility, description, name, skill_name),
                    "source": {"url": source_url, "char_id": char_id, "buff_id": buff_id, "retrieved_at": retrieved_at},
                }
                if effects:
                    skill["effects"] = effects
                skills.append(skill)
                if status in {"description_only", "unsupported"}:
                    unmodeled.append({"operator": name, "skill_name": skill_name, "facility": facility, "model_status": status})
        additions.append({
            "id": stable_operator_id(name), "name": name,
            "groups": [group for group, members in EXTRA_GROUPS.items() if name in members],
            "skills": skills,
        })
    operators = sorted(catalog["operators"] + additions, key=lambda operator: operator["name"])
    result = dict(catalog, operators=operators)
    result["import_summary"] = {
        "source_operator_count": len(additions),
        "source_skill_count": sum(len(operator["skills"]) for operator in additions),
        "canonical_operator_count": len(operators),
        "canonical_skill_count": sum(len(operator["skills"]) for operator in operators),
        "warning_count": len(unmodeled),
    }
    return result, {"source_url": source_url, "retrieved_at": retrieved_at, "added_operators": [o["name"] for o in additions], "unmodeled_skills": unmodeled}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--building", type=Path, required=True)
    parser.add_argument("--characters", type=Path, required=True)
    parser.add_argument("--existing", type=Path, required=True)
    parser.add_argument("--version-metadata", type=Path, required=True)
    parser.add_argument("--source-ref", required=True)
    parser.add_argument("--retrieved-at", required=True)
    parser.add_argument("--data-version", required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    source_url = f"https://github.com/Kengxxiao/ArknightsGameData/blob/{args.source_ref}/zh_CN/gamedata/excel/building_data.json"
    read = lambda path: json.loads(path.read_text(encoding="utf-8"))
    catalog, report = append_game_data(read(args.existing), read(args.building), read(args.characters), source_url=source_url, retrieved_at=args.retrieved_at)
    catalog["data_version"] = args.data_version
    metadata = read(args.version_metadata)
    metadata.update({
        "data_version": args.data_version, "retrieved_at": args.retrieved_at,
        "canonical_operator_count": catalog["import_summary"]["canonical_operator_count"],
        "canonical_skill_count": catalog["import_summary"]["canonical_skill_count"],
    })
    metadata["sources"].append({"name": "ArknightsGameData 国服技能增补", "url": source_url, "retrieved_at": args.retrieved_at, "scope": "只追加缺失干员；技能槽与解锁条件来自 buffChar，未实现设施和条件收益见增补报告"})
    metadata["notes"] = f"Full skill table with structured overlays and append-only game-data supplements through {args.retrieved_at}. Account ownership and progression remain separate inputs."
    for path, value in ((args.existing, catalog), (args.version_metadata, metadata), (args.report, report)):
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(catalog["import_summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
