from __future__ import annotations

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_combinations import build_library
from efficiency_calculator import EfficiencyCalculator
from export_schedule_template import export_maa_schedule, validate_maa_schedule, validate_schedule_matches_result
from optimizer_common import context_rooms
from recycle_model import boost_timeline, recycle_metrics, validate_station
from simulate_schedule import simulate_assignment
from solve_schedule import _apply_free_secondary_improvements, solve_hybrid
from timeline_utils import build_operation_timeline


def context(level=3):
    _, segments = build_operation_timeline(["00:00", "08:00", "16:00"])
    return {
        "objective": {"goal_id": "all_gold", "preferences": {"priority": "lmd_equivalent", "solver": {
            "allocate_drones": False, "require_dormitory_cycle": True,
            "parallel_candidate_workers": 1, "adaptive_candidate_expansion_rounds": 0,
        }}},
        "roster": [{"name": name, "elite": 2, "level": 90, "recruited": True}
                   for name in ("旅骨", "行铃", "国度", "砾", "斑点", "夜烟")],
        "facility_configuration": {"rooms": {}, "dormitories": [{"room_id": f"dormitory_{i+1}", "level": 5} for i in range(4)]},
        "base_state": {"recycle_station": {"level": level}, "dormitory_levels": [5]*4},
        "segment_template": segments, "horizon": {"mode": "steady_state"},
    }


class RecycleStationTests(unittest.TestCase):
    def test_free_unstaffed_production_and_level_capacities(self):
        for level, rate, capacity in ((1, .5, 1), (2, .5, 2), (3, .6, 2)):
            room = context_rooms(context(level))["recycle_station"]
            self.assertEqual(room["capacity"], capacity)
            result = EfficiencyCalculator("回收站", [], "recycle_material", facility_level=level).compute()
            self.assertAlmostEqual(recycle_metrics(result)["recycle_material"] * 24, rate)

    def test_elite_upgrade_and_independent_operators_stack(self):
        for elite, level, expected in ((0, 1, .71), (2, 3, .91)):
            result = EfficiencyCalculator("回收站", [{"name": "旅骨", "elite": elite}, {"name": "行铃", "elite": elite}],
                                          "recycle_material", facility_level=level).compute()
            # E0 skills: 20+20 and two staff; E2: 30+30, never 20+30 per operator.
            self.assertAlmostEqual(recycle_metrics(result)["recycle_material"] * 24, expected)

    def test_control_center_morale_reduction(self):
        operator = {"name": "国度", "elite": 2, "assigned_facility": "recycle_station"}
        calc = EfficiencyCalculator("回收站", [operator], global_operators=[operator, {"name": "阿米娅", "elite": 2, "assigned_facility": "control_center"}])
        self.assertAlmostEqual(calc.morale_cost_rates()["国度"], .85)

    def test_boost_stock_cycles_and_counts_explicit_inputs(self):
        ctx = context()
        ctx["base_state"]["recycle_station"]["boost_inputs"] = {"segment_3": {"30013": 6}}
        timeline = boost_timeline(ctx)
        self.assertEqual(timeline["initial_boost_hours"], 4)
        self.assertEqual(timeline["final_boost_hours"], 4)
        self.assertEqual([e["boost_hours"] for e in timeline["events"].values()], [4, 0, 8])
        self.assertEqual(timeline["daily_inputs"], {"30013": 6})

    def test_invalid_boosts_and_station_counts(self):
        for level, inputs in ((2, {"30013": 1}), (3, {"30013": 13}), (3, {"unknown": 1}), (3, {"30013": .5})):
            ctx = context(level)
            ctx["base_state"]["recycle_station"]["boost_inputs"] = {"segment_1": inputs}
            with self.assertRaises(ValueError):
                validate_station(ctx)
        ctx = context()
        ctx["facility_configuration"]["rooms"] = {str(i): {"facility_id": "recycle_station", "level": 3} for i in range(2)}
        with self.assertRaises(ValueError):
            context_rooms(ctx)

    def test_simulator_boosts_empty_station_without_changing_lmd(self):
        ctx = context()
        ctx["base_state"]["recycle_station"]["boost_inputs"] = {"segment_3": {"30013": 6}}
        library = build_library(ctx, top_k=60)
        empty = next(c for c in library["rooms"]["recycle_station"]["combinations"] if not c["operators"])
        assignments = [{"segment_id": segment, "room_id": "recycle_station", "combination_id": empty["combination_id"]} for segment in ctx["segment_template"]]
        simulation = simulate_assignment(ctx, library, assignments)
        self.assertAlmostEqual(simulation["aggregate_metrics"]["recycle_material"], .725)
        self.assertEqual(simulation["net_lmd_balance"], 0)
        self.assertEqual(simulation["recycle_station"]["boost_timeline"]["daily_inputs"], {"30013": 6})

    def test_solver_reserves_workers_recovers_morale_and_exports_maa(self):
        ctx = context()
        ctx["facility_configuration"]["rooms"]["factory_1"] = {"facility_id": "factory", "level": 1, "product_id": "pure_gold"}
        library = build_library(ctx, top_k=60)
        result = solve_hybrid(ctx, library=library, top_solutions=1, max_proxy_attempts=2, time_limit=8)
        simulation = result["selected_solution"]["simulation"]
        self.assertTrue(simulation["dormitory_plan"]["repeating_day_verified"])
        self.assertGreater(simulation["aggregate_metrics"]["recycle_material"], .6)
        for segment in result["candidate_plan"]["segments"].values():
            names = [op["name"] for room in segment["rooms"].values() for op in room["operators"]]
            self.assertEqual(len(names), len(set(names)))
        exported = export_maa_schedule(result)
        self.assertEqual(validate_maa_schedule(exported), [])
        self.assertEqual(validate_schedule_matches_result(result, exported), [])
        self.assertEqual(len(exported["plans"][0]["rooms"]["recycle"]), 1)
        self.assertNotIn("product", exported["plans"][0]["rooms"]["recycle"][0])

    def test_idle_workers_outside_truncated_library_can_fill_station(self):
        ctx = context()
        library = build_library(ctx, top_k=1)
        room = library["rooms"]["recycle_station"]
        empty = next(c for c in room["combinations"] if not c["operators"])
        room["combinations"] = [empty]
        assignments = [{"segment_id": segment, "room_id": "recycle_station",
                        "combination_id": empty["combination_id"]} for segment in ctx["segment_template"]]
        baseline = simulate_assignment(ctx, library, assignments)
        _, simulation, changes = _apply_free_secondary_improvements(ctx, library, assignments, baseline, [], [], [])
        self.assertGreater(changes["improvement_count"], 0)
        self.assertGreater(simulation["aggregate_metrics"]["recycle_material"], .6)
        self.assertTrue(simulation["dormitory_plan"]["repeating_day_verified"])


if __name__ == "__main__":
    unittest.main()
