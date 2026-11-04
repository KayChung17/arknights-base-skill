from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from import_game_data import append_game_data


class GameDataImportTests(unittest.TestCase):
    def test_append_preserves_existing_and_source_slots_unlocks(self):
        existing = {"name": "旧干员", "id": "old", "groups": [], "skills": [{"custom_overlay": True}]}
        buffs = {
            "e0": {"buffName": "旧名", "roomType": "HIRE", "description": "进驻人力办公室时，人脉资源的联络速度<@cc.vup>+20%</>"},
            "e2": {"buffName": "新名", "roomType": "HIRE", "description": "进驻人力办公室时，人脉资源的联络速度+30%"},
            "level": {"buffName": "其他技能", "roomType": "RECYCLE", "description": "进驻回收站时，材料转化效率+20%"},
        }
        entry = {"buffChar": [
            {"buffData": [{"buffId": "e0", "cond": {"phase": "PHASE_0", "level": 1}}, {"buffId": "e2", "cond": {"phase": "PHASE_2", "level": 1}}]},
            {"buffData": [{"buffId": "level", "cond": {"phase": "PHASE_0", "level": 30}}]},
        ]}
        building = {"buffs": buffs, "chars": {"old": entry, "new": entry, "npc": entry}}
        characters = {"old": {"name": "旧干员"}, "new": {"name": "新干员"}, "npc": {"name": "NPC", "isNotObtainable": True}}
        result, report = append_game_data({"operators": [existing]}, building, characters, source_url="source", retrieved_at="2026-11-04")
        self.assertEqual(next(o for o in result["operators"] if o["name"] == "旧干员"), existing)
        new = next(o for o in result["operators"] if o["name"] == "新干员")
        a, b, c = new["skills"]
        self.assertEqual(a["variant_group"], b["variant_group"])
        self.assertNotEqual(b["variant_group"], c["variant_group"])
        self.assertEqual((a["base_bonus_pct"], b["base_bonus_pct"]), (20, 30))
        self.assertEqual((b["elite"], c["required_level"]), (2, 30))
        self.assertEqual(c["model_status"], "structured")
        self.assertEqual(c["base_bonus_pct"], 20)
        self.assertEqual(report["added_operators"], ["新干员"])
        repeated, repeated_report = append_game_data(result, building, characters, source_url="source", retrieved_at="2026-11-04")
        self.assertEqual(repeated["operators"], result["operators"])
        self.assertEqual(repeated_report["added_operators"], [])
