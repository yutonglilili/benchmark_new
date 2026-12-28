"""CPU checks for weighted progress, temporal gates and live terminal conditions."""

from itertools import permutations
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

    def step(self, *names, observer=None, guards=None):
        self.env.episode_length_buf += 1
        for n in self.current:
            self.current[n][0] = n in names
        return track(self, self.key, self.plan, self.current, observer, guards)


class TestFrozenProgress(unittest.TestCase):
    def test_placement_progress_without_grasp(self):
        for number, expected in {
            35: {"stapler_bin_box": 45, "knife_bin_box": 55},
            39: {"open_drawer": 25, "charger_bin_drawer": 60, "close_drawer": 15},
            40: {
                "reach_oats": 10,
                "reach_fridge": 10,
                "oats_inside_fridge": 35,
                "apple_inside_fridge": 25,
                "close_fridge": 20,
            },
        }.items():
            with self.subTest(task=number):
                self.assertEqual({k: v["weight"] for k, v in stages(number).items()}, expected)
        s = Scenario(35)
        self.assertFalse(s.step("knife_bin_box")[1].any())
        self.assertTrue(s.step("knife_bin_box", "stapler_bin_box")[1][0])

    def test_weighted_persistence(self):
        with TemporaryDirectory() as tmp:
            s = Scenario(35)
            factory = lambda: ProgressRecorder(Path(tmp), s.key, s.plan)
            s.step("knife_bin_box", observer=factory)
            s.step()
            data = json.loads((Path(tmp) / "subtask_progress.json").read_text())
            row = data["environments"][0]
            self.assertEqual((row["fraction"], row["score"]), (0.55, 0.0))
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

    def test_removed_milestones(self):
        grasps = {(i, n) for i in PLANS for n, v in stages(i).items() if v["kind"] == "grasp"}
        self.assertEqual(grasps, {(54, "grasp_cup")})
        extractions = {(i, n) for i in PLANS for n, v in stages(i).items() if v["kind"] == "extract"}
        self.assertEqual(extractions, {(46, "extract_apple")})
        self.assertEqual(list(stages(47)), ["uncover", "corn_bin_pot", "lid_cover_pot", "pot_burner_stove"])
        self.assertFalse(any("rack" in str(spec) for spec in stages(53).values()))

    def test_no_initial_source_close_credit(self):
        for i in (42, 46, 49, 52, 53, 57, 59, 61, 62, 63):
            s = Scenario(i)
            close = next(n for n, v in s.plan.items() if v.get("outside"))
            with self.subTest(task=i):
                done, _ = s.step(close, guards={close: torch.tensor([False, False])})
                self.assertFalse(done[close].any())

    def test_destination_cannot_receive_initial_close_credit(self):
        for i in (36, 39, 40, 43, 54):
            s = Scenario(i)
            name = list(s.plan)[-1]
            goals = s.plan[name]["requires"]
            with self.subTest(task=i):
                s.step(name)
                self.assertFalse(s.step(name, *goals)[0][name][0])
                s.step(*goals)
                self.assertTrue(s.step(name, *goals)[1][0])
                self.assertFalse(s.step(*goals)[1].any())

    def test_loaded_drawer_close_settling_lag(self):
        for i in (36, 39, 54):
            s = Scenario(i)
            name = list(s.plan)[-1]
            goals = s.plan[name]["requires"]
            with self.subTest(task=i):
                # Closed at reset -> opened & loaded -> drawer settles 1 tick before contents.
                self.assertFalse(s.step(name)[1].any())
                self.assertFalse(s.step(*goals)[1].any())
                self.assertFalse(s.step(name)[1].any())
                self.assertTrue(s.step(name, *goals)[1][0])

    def test_independent_outcomes_in_every_order(self):
        for number in (45, 47, 49, 52, 53, 55, 57, 59, 61, 62, 63, 64):
            finals = [k for k, v in stages(number).items() if v.get("final")]
            for order in permutations(finals):
                with self.subTest(task=number, order=order):
                    s = Scenario(number)
                    for count in range(1, len(order) + 1):
                        done, success = s.step(*order[:count])
                        self.assertEqual(success.tolist(), [count == len(order), False])
                    self.assertTrue(all(v[0] for v in done.values()))
                    self.assertFalse(s.step(*order[:-1])[1].any())

    def test_microwave_two_checkpoints_only(self):
        loaded = ("cup_inside_microwave", "close_loaded", "quarter_turn")
        delivered = ("close_door", "cup_surface_desk")
        for missing in loaded:
            s = Scenario(60)
            s.step(*(n for n in loaded if n != missing))
            self.assertFalse(s.step(*delivered)[1].any())
        s = Scenario(60)
        self.assertFalse(s.step(*delivered)[1].any())
        self.assertFalse(s.step(*loaded)[1].any())
        self.assertFalse(s.step("cup_surface_desk")[1].any())
        self.assertFalse(s.step("close_door")[1].any())
        self.assertTrue(s.step(*delivered)[1][0])
        self.assertFalse(s.step("cup_surface_desk")[1].any())
        s.state["frozen::" + s.key]["__reset__"]([0])
        self.assertFalse(s.step(*delivered)[1].any())

    def test_all_cup_permutations(self):
        for perm in permutations(range(3)):
            matrix = torch.eye(3, dtype=torch.bool)[list(perm)][None]
            self.assertEqual(matching_count(matrix).item(), 3)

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
        for i in (36, 37, 39, 40, 43, 46, 54):
            with self.subTest(task=i):
                s = Scenario(i)
                names = list(s.plan)
                self.assertFalse(s.step(*names)[1].any())
                done, result = s.step(*names)
                self.assertFalse(result.any())
                self.assertTrue(any(not done[n][0] for n, v in s.plan.items() if v.get("requires")))

    def test_every_plan_and_partial_reset(self):
        self.assertEqual(set(PLANS), set(range(35, 65)))
        for number in PLANS:
            with self.subTest(task=number):
                s = Scenario(number)
                weights = [spec["weight"] for spec in s.plan.values()]
                self.assertTrue(all(w > 0 and w % 5 == 0 for w in weights))
                self.assertEqual(sum(weights), 100)
                self.assertFalse(s.step()[1].any())
                live = []
                outside = []
                for n, spec in s.plan.items():
                    if spec.get("final"):
                        live.append(n)
                    if spec["kind"] == "extract":
                        outside.append(n)
                    held = (
                        ["cup_inside_microwave", "close_loaded"]
                        if n in ("close_loaded", "quarter_turn")
                        else []
                    )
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
