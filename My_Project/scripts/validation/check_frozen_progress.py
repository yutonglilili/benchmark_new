"""CPU checks for weighted progress, temporal gates and live terminal conditions."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from robolab.tasks.frozen_tasks.evaluation import matching_count, track
from robolab.tasks.frozen_tasks.plans import PLANS, stages
from robolab.tasks.combo_skill_tasks.progress_recording import ProgressRecorder, progress_fractions


class Scenario:
    def __init__(self, number):
        self.key = f"Task_{number}"
        self.env = SimpleNamespace(episode_length_buf=torch.zeros(2, dtype=torch.long))
        self.plan = stages(number)
        self.state = {}
        self.current = {n: torch.zeros(2, dtype=torch.bool) for n in self.plan}

    def get_or_init_predicate_state(self, key, factory):
        if key not in self.state:
            self.state[key] = factory()
        return self.state[key]

    def step(self, *names, observer=None):
        self.env.episode_length_buf += 1
        for n in self.current:
            self.current[n][0] = n in names
        return track(self, self.key, self.plan, self.current, observer)


class TestFrozenProgress(unittest.TestCase):
    def test_weighted_persistence(self):
        with TemporaryDirectory() as tmp:
            s = Scenario(35)
            factory = lambda: ProgressRecorder(Path(tmp), s.key, s.plan)
            s.step("grasp_knife", observer=factory)
            s.step("knife_bin_box")
            s.step()
            data = json.loads((Path(tmp) / "subtask_progress.json").read_text())
            row = data["environments"][0]
            self.assertEqual((row["fraction"], row["score"]), (0.55, 0.20))
            self.assertFalse(row["task_success"])
            self.assertEqual(data["environments"][1]["score"], 0.0)

    def test_rack_has_exactly_two_ordered_stages(self):
        s = Scenario(37)
        self.assertEqual(list(s.plan), ["clear_rack", "cup_surface_table"])
        self.assertEqual([v["weight"] for v in s.plan.values()], [60, 40])
        self.assertFalse(s.step("cup_surface_table")[1].any())
        self.assertFalse(s.step("clear_rack", "cup_surface_table")[1].any())
        done, success = s.step("clear_rack")
        self.assertTrue(done["clear_rack"][0])
        self.assertFalse(success.any())
        self.assertTrue(s.step("clear_rack", "cup_surface_table")[1][0])

    def test_source_must_be_empty_at_closure(self):
        for i in (42, 46, 49, 52, 53, 59, 61, 62, 63):
            s = Scenario(i)
            close = next(n for n, v in s.plan.items() if v.get("outside"))
            extract = "extract_" + s.plan[close]["outside"]
            with self.subTest(task=i):
                s.step(close)
                s.step(close, extract)
                self.assertFalse(s.step(close, extract)[0][close][0])
                s.step(extract)
                self.assertTrue(s.step(extract, close)[0][close][0])
                self.assertFalse(s.step(close)[1].any())

    def test_destination_cannot_receive_initial_close_credit(self):
        for i in (36, 39, 40, 43, 45, 54):
            s = Scenario(i)
            name = list(s.plan)[-1]
            goals = s.plan[name]["requires"]
            with self.subTest(task=i):
                s.step(name)
                self.assertFalse(s.step(name, *goals)[0][name][0])
                s.step(*goals)
                self.assertTrue(s.step(name, *goals)[1][0])
                self.assertFalse(s.step(*goals)[1].any())

    def test_dishwasher_rack_before_door(self):
        s = Scenario(53)
        s.step("extract_plate")
        s.step("extract_plate", "close_door")
        self.assertFalse(s.step("extract_plate", "close_door", "close_rack")[0]["close_door"][0])
        s.step("extract_plate", "close_rack")
        self.assertTrue(s.step("extract_plate", "close_rack", "close_door")[0]["close_door"][0])

    def test_cola_cannot_be_removed_before_apple(self):
        s = Scenario(57)
        s.step("extract_soda")
        self.assertFalse(s.step("apple_inside_fridge", "extract_soda")[0]["extract_soda"][0])
        s.step("apple_inside_fridge")
        self.assertTrue(s.step("apple_inside_fridge", "extract_soda")[0]["extract_soda"][0])

    def test_microwave_needs_two_distinct_closures(self):
        s = Scenario(60)
        s.step("close_loaded", "close_door", "extract_cup")
        s.step("open_door")
        s.step("cup_inside_microwave")
        done, _ = s.step("cup_inside_microwave", "close_loaded", "close_door")
        self.assertTrue(done["close_loaded"][0])
        self.assertFalse(done["close_door"][0])
        s.step("quarter_turn")
        s.step("reopen_door")
        s.step("extract_cup")
        self.assertFalse(s.step("extract_cup", "cup_surface_desk")[1].any())
        self.assertTrue(s.step("extract_cup", "cup_surface_desk", "close_door")[1][0])

    def test_one_to_one(self):
        matrix = torch.stack(
            [
                torch.eye(3, dtype=torch.bool),
                torch.tensor([[1, 0, 0]] * 3, dtype=torch.bool),
                torch.tensor([[1, 1, 0], [1, 0, 0], [0, 1, 0]], dtype=torch.bool),
            ]
        )
        self.assertEqual(matching_count(matrix).tolist(), [3, 1, 2])

    def test_preexisting_and_out_of_order_goals(self):
        for i in (40, 47, 49, 55, 57, 59, 60, 61, 62, 63, 64):
            with self.subTest(task=i):
                s = Scenario(i)
                names = list(s.plan)
                self.assertFalse(s.step(*names)[1].any())
                done, result = s.step(*names)
                self.assertFalse(result.any())
                self.assertTrue(any(not done[n][0] for n, v in s.plan.items() if v.get("requires")))

    def test_loaded_carrier_at_destination(self):
        s = Scenario(62)
        s.step("extract_apple")
        s.step("extract_apple", "close_basket")
        s.step("extract_apple", "close_basket", "apple_plate_plate")
        keep = ["extract_apple", "close_basket"]
        s.step(*keep, "plate_surface_table")
        self.assertFalse(s.step(*keep, "apple_plate_plate", "plate_surface_table")[1].any())
        s.step(*keep, "apple_plate_plate")
        self.assertTrue(s.step(*keep, "apple_plate_plate", "plate_surface_table")[1][0])

    def test_every_plan_and_partial_reset(self):
        self.assertEqual(set(PLANS), set(range(35, 65)))
        for number in PLANS:
            with self.subTest(task=number):
                s = Scenario(number)
                self.assertFalse(s.step()[1].any())
                live = []
                outside = []
                for n, spec in s.plan.items():
                    if spec.get("final"):
                        live.append(n)
                    if spec["kind"] == "extract":
                        outside.append(n)
                    held = ["cup_inside_microwave"] if n == "close_loaded" else []
                    done, result = s.step(*live, *outside, *held, n)
                self.assertEqual(result.tolist(), [True, False])
                self.assertTrue(all(d[0] for d in done.values()))
                done, result = s.step(*live[:-1], *outside)
                self.assertFalse(result.any())
                rows = {k: dict(completed=bool(done[k][0]), current=bool(s.current[k][0])) for k in s.plan}
                self.assertEqual(
                    progress_fractions(s.plan, list(s.plan), rows),
                    (1.0, round(1 - s.plan[live[-1]]["weight"] / 100, 2)),
                )
                state = s.state["frozen::" + s.key]
                state["__reset__"]([1])
                self.assertTrue(state["done"][0].all())
                state["__reset__"]([0])
                self.assertFalse(state["done"].any())


if __name__ == "__main__":
    unittest.main()
