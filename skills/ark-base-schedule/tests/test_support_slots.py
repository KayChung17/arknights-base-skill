from __future__ import annotations

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from build_combinations import build_library
from build_model import build_milp
from export_schedule_template import export_maa_schedule, validate_maa_schedule, validate_schedule_matches_result
from optimizer_common import context_rooms
from simulate_schedule import simulate_assignment
from solve_schedule import _apply_support_relocations, _candidate_plan, solve_hybrid
from timeline_utils import build_operation_timeline


def context():
    _, segments = build_operation_timeline(["00:00", "08:00", "16:00"])
    return {
        "objective": {"goal_id": "all_gold", "preferences": {"priority": "lmd_equivalent", "solver_weights": {"pure_gold": 1.0}, "solver": {
            "allocate_drones": False, "require_dormitory_cycle": True, "parallel_candidate_workers": 1,
        }}},
        "roster": [{"name": name, "elite": 2, "level": 80, "recruited": True}
                   for name in ("娜斯提", "多萝西", "砾", "斑点", "夜烟", "泡普卡")],
        "facility_configuration": {"rooms": {
            "factory_1": {"facility_id": "factory", "level": 1, "product_id": "pure_gold"},
            "factory_2": {"facility_id": "factory", "level": 1, "product_id": "pure_gold"},
        }, "dormitories": [{"room_id": "dormitory_1", "level": 5}]},
        "base_state": {"dormitory_levels": [5], "recycle_station": {"level": 3}},
        "segment_template": segments, "horizon": {"mode": "steady_state"},
    }


def assignments(ctx, library, choices):
    result = []
    for segment in ctx["segment_template"]:
        for room_id, room in library["rooms"].items():
            names = set(choices.get((segment, room_id), []))
            combo = next(c for c in room["combinations"] if {op["name"] for op in c["operators"]} == names)
            result.append({"segment_id": segment, "room_id": room_id, "combination_id": combo["combination_id"]})
    return result


class SupportSlotTests(unittest.TestCase):
    def test_joint_model_values_support_placements(self):
        ctx = context()
        library = build_library(ctx, top_k=40, allow_partial=True)
        model = build_milp(ctx, library)
        for facility in ("workshop", "training_room", "dormitory", "recycle_station"):
            self.assertTrue(any(record.get("kind") == "cross_facility_interaction"
                                and library["rooms"][record["source_room_id"]]["room"]["facility_id"] == facility
                                and record.get("objective_coefficient", 0) > 0 for record in model.variable_records))

    def test_each_slot_activates_base_presence_with_actual_morale_cost(self):
        ctx = context()
        library = build_library(ctx, top_k=40, allow_partial=True)
        baseline = simulate_assignment(ctx, library, assignments(ctx, library, {("segment_1", "factory_2"): ["娜斯提"]}))
        for room_id in ("workshop", "training_room", "dormitory_1", "recycle_station"):
            with self.subTest(room=room_id):
                chosen = assignments(ctx, library, {("segment_1", "factory_2"): ["娜斯提"], ("segment_1", room_id): ["多萝西"]})
                result = simulate_assignment(ctx, library, chosen)
                self.assertGreater(result["aggregate_metrics"]["pure_gold"], baseline["aggregate_metrics"]["pure_gold"])
                self.assertTrue(result["dormitory_plan"]["repeating_day_verified"])
                consumption = result["dormitory_plan"]["operator_flows"]["多萝西"]["daily_consumption"]
                self.assertEqual(consumption, 8 if room_id == "recycle_station" else 0)
                if room_id == "dormitory_1":
                    beds = next(item for item in result["dormitory_plan"]["assignments"] if item["segment_id"] == "segment_1")
                    self.assertIn("多萝西", beds["operators"])
                    self.assertLessEqual(len(beds["operators"]), 5)

    def test_move_and_replacement_improves_full_day(self):
        ctx = context()
        library = build_library(ctx, top_k=40, allow_partial=True)
        chosen = assignments(ctx, library, {("segment_1", "factory_1"): ["多萝西"], ("segment_1", "factory_2"): ["娜斯提"]})
        baseline = simulate_assignment(ctx, library, chosen)
        changed, result, evidence = _apply_support_relocations(ctx, library, chosen, baseline, [], [], [])
        self.assertTrue(evidence["changes"])
        self.assertGreater(result["actual_objective_score"], baseline["actual_objective_score"])
        self.assertTrue(result["dormitory_plan"]["repeating_day_verified"])
        self.assertNotEqual(chosen, changed)

    def test_training_roles_and_dorm_beds_export(self):
        ctx = context()
        ctx["base_state"]["training_room_trainees"] = ["娜斯提"]
        library = build_library(ctx, top_k=40, allow_partial=True)
        chosen = assignments(ctx, library, {("segment_1", "training_room"): ["多萝西", "娜斯提"]})
        simulation = simulate_assignment(ctx, library, chosen)
        plan = _candidate_plan(ctx, library, chosen, simulation, {})
        exported = export_maa_schedule(plan)
        self.assertEqual(validate_maa_schedule(exported), [])
        self.assertEqual(validate_schedule_matches_result(plan, exported), [])
        room = exported["plans"][0]["rooms"]["training"][0]
        self.assertEqual(room["operatorsA"], ["多萝西"])
        self.assertEqual(room["operatorsB"], ["娜斯提"])
        self.assertNotIn("operators", room)

    def test_active_training_room_and_default_assistant_capacity(self):
        ctx = context()
        self.assertEqual(context_rooms(ctx)["training_room"]["capacity"], 1)
        ctx["base_state"]["training_room_active"] = True
        self.assertNotIn("training_room", context_rooms(ctx))

    def test_solver_joint_support_and_dorm_cycle(self):
        ctx = context()
        ctx["objective"]["preferences"]["solver"]["adaptive_candidate_expansion_rounds"] = 0
        library = build_library(ctx, top_k=40, allow_partial=True)
        result = solve_hybrid(ctx, library=library, top_solutions=1, time_limit=8)
        self.assertTrue(result["selected_solution"]["simulation"]["dormitory_plan"]["repeating_day_verified"])
        exported = export_maa_schedule(result)
        self.assertEqual(validate_schedule_matches_result(result, exported), [])
        self.assertEqual(validate_maa_schedule(exported), [])
        for plan in exported["plans"]:
            names = [name for key, rooms in plan["rooms"].items() for room in rooms
                     for name in (room.get("operators", []) + room.get("operatorsA", []) + room.get("operatorsB", []))]
            self.assertEqual(len(names), len(set(names)))


if __name__ == "__main__":
    unittest.main()
