"""CPU regression checks for the shared benchmark geometry and score rules."""
import ast
import json
import math
import sys
import unittest
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from robolab.tasks import benchmark_geometry as geo
from robolab.tasks.combo_skill_tasks import evaluation, progress_recording
from robolab.tasks.single_skill_tasks.joint_opening import rotate


class World:
    """No contact sensors or velocity readings, deliberately."""

    def __init__(self):
        self.env = SimpleNamespace(scene=SimpleNamespace(env_origins=torch.tensor([[0., 0., 0.], [8., 4., 0.]])))
        self.boxes = {}
        self.robot = SimpleNamespace(body_names=['right_link28', 'left_link17', 'right_link27', 'left_link18'],
                                     data=SimpleNamespace(body_pos_w=torch.full((2, 4, 3), 100.),
                                                          body_quat_w=torch.tensor([1., 0., 0., 0.]).repeat(2, 4, 1)))
        self.states = {}

    def get_or_init_predicate_state(self, key, factory):
        if key not in self.states:
            self.states[key] = factory()
        return self.states[key]

    def get_body(self, name):
        assert name == 'robot'
        return self.robot

    def box(self, name, centers, size=(.1, .1, .1), yaw=0.):
        q = torch.tensor([math.cos(yaw/2), 0., 0., math.sin(yaw/2)]).repeat(2, 1)
        points = torch.tensor(list(product((-0.5, 0.5), repeat=3))) * torch.tensor(size)
        self.boxes[name] = (torch.tensor(centers, dtype=torch.float32), q, rotate(q[:, None], points))

    def get_pose(self, name):
        return self.boxes[name][:2]

    def get_support_points(self, name):
        return self.get_bbox(name)[0]

    def get_bbox(self, name):
        p, _, offsets = self.boxes[name]
        return offsets + p[:, None], p


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.w = World()
        self.w.box('dst', [[0, 0, 0]]*2, (2, 1, 1), math.pi/2)

    def test_documented_rules(self):
        doc = (ROOT / "docs/benchmark/TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md").read_text()
        self.assertIn(geo.RULESET, doc)
        self.assertIn(f"≤ **{geo.NAVIGATION_MAX_DISTANCE:.2f} m**", doc)
        self.assertIn(f"≥ **{geo.MIN_COVERAGE:.0%}**", doc)
        self.assertIn(f"−{geo.SURFACE_BELOW*100:g} 至 +{geo.SURFACE_ABOVE*100:g} cm", doc)
        self.assertIn(f"底部下方 **{geo.TRAY_BELOW*100:g} cm**", doc)
        self.assertIn("、".join(f"{v*1000:g}" for v in geo.PAD_HALF_SIZE) + " mm", doc)
        for line in doc.splitlines():
            if line.startswith(("| `combo_", "| `task_")) and "导航到" in line:
                self.assertIn(f"≤{geo.NAVIGATION_MAX_DISTANCE:.2f}m", line.split("|")[3])

    def test_navigation(self):
        self.w.box('robot', [[1.25, .9, 10], [1.251, 0, -5]])
        self.assertEqual(geo.navigation_near(self.w, 'dst').tolist(), [True, False])
        anchor = dict(corners=self.w.get_bbox('dst')[0][0].tolist(),
                      quaternion=self.w.get_pose('dst')[1][0].tolist())
        self.w.box('dst', [[8, 8, 0]]*2)
        self.assertEqual(geo.navigation_near(self.w, 'dst', anchor).tolist(), [True, False])

    def test_half_off_edge_and_corner(self):
        self.w.box('obj', [[.5, .9, .55], [.5, 1, .55]])
        for mode in ('surface', 'tray'):
            self.assertEqual(geo.placement(self.w, 'obj', 'dst', mode, held=True).tolist(), [True, False])
        self.w.box('obj', [[.501, 0, .55], [0, 0, .571]])
        self.assertFalse(geo.placement(self.w, 'obj', 'dst', 'surface').any())

    def test_inside_and_tray(self):
        self.w.box('obj', [[.5, 0, .5], [0, 0, .501]])
        self.assertEqual(geo.placement(self.w, 'obj', 'dst', 'inside').tolist(), [True, False])
        self.w.box('obj', [[0, 0, .55], [0, 0, .6]])
        self.assertFalse(geo.placement(self.w, 'obj', 'dst', 'inside').any())
        self.assertEqual(geo.placement(self.w, 'obj', 'dst', 'tray').tolist(), [True, False])

    def test_height_and_source_boundary(self):
        self.w.box('obj', [[0, 0, .545], [0, 0, .555]])
        self.assertTrue(geo.placement(self.w, 'obj', 'dst', 'surface').all())
        self.w.box('obj', [[0, 0, .544], [0, 0, .556]])
        self.assertFalse(geo.placement(self.w, 'obj', 'dst', 'surface').any())
        self.w.box('obj', [[.549, 0, .55], [.55, 0, .55]])
        self.assertEqual(geo.placement(self.w, 'obj', 'dst', 'outside').tolist(), [False, True])

    def test_round_plate_and_box_lip(self):
        self.w.box('plate', [[0., 0., 0.]]*2, (.2, .2, .03))
        self.w.box('obj', [[.08, .08, .04], [0, .05, .04]], (.02, .02, .1))
        self.assertEqual(geo.placement(self.w, 'obj', 'plate', 'plate').tolist(), [False, True])
        self.w.box('bin', [[0., 0., 0.]]*2, (.32, .246, .1))
        self.w.box('obj', [[0, 0, .11], [0, 0, .06]], (.06, .06, .12))
        self.assertEqual(geo.placement(self.w, 'obj', 'bin', 'bin').tolist(), [False, True])

    def test_oblique_target(self):
        self.w.box('dst', [[1., -2., 0.]]*2, (.32, .24, .10), math.pi/4)
        self.w.box('obj', [[1., -2., .1]]*2, (.08, .08, .1), math.pi/4)
        pos, q = self.w.get_pose('obj')
        pos += rotate(q, torch.tensor([[.16, .08, 0.], [.16, .12, 0.]]))
        self.assertEqual(geo.placement(self.w, 'obj', 'dst', 'surface').tolist(), [True, False])

    def test_fingers(self):
        # Both hands, rotated 90 degrees. An object edge enters the finger gap,
        # while the object centre stays outside. No lifting or force required.
        robot = self.w.robot.data
        for env, indices in enumerate(([1, 3], [2, 0])):
            q = torch.tensor([.5**.5, 0., 0., .5**.5])
            robot.body_quat_w[env, indices] = q
            robot.body_pos_w[env, indices] = self.w.env.scene.env_origins[env] + rotate(
                q, torch.tensor([[-.05843, .0549, 0], [-.05843, -.0549, 0]]))
        self.w.box('obj', [[.08, 0, 0]]*2)
        self.assertTrue(geo.pickup(self.w, 'obj').all())
        self.assertFalse(geo.clear_of_grippers(self.w, 'obj').any())
        # A narrow item can rest between withdrawn pads without touching either.
        self.w.box('obj', [[0., 0., 0.]]*2, (.03, .03, .03))
        self.assertTrue(geo.pickup(self.w, 'obj').all())
        self.assertTrue(geo.clear_of_grippers(self.w, 'obj').all())
        self.w.box('obj', [[.09, 0, 0], [0, .08, 0]])
        self.assertFalse(geo.pickup(self.w, 'obj').any())

    def test_absolute_opening(self):
        w = self.w
        base = [[3., 4., 1.]] * 2
        w.box('base', base, yaw=math.pi / 2)
        door = dict(fixed='base', revolute=True, opening_axis=[0., 0., 1.],
                    closed_quaternion=[1., 0., 0., 0.])
        for angle, opened, closed in [(25, False, False), (60, False, False), (75, True, False),
                                      (5, False, True), (5.01, False, False), (74.99, False, False)]:
            w.box('door', base, yaw=math.radians(90 + angle))
            self.assertEqual(evaluation.joint_open(w, 'door', door).tolist(), [opened]*2)
            self.assertEqual(evaluation.joint_closed(w, 'door', door).tolist(), [closed]*2)
        drawer = dict(fixed='base', revolute=False, opening_axis=[1., 0., 0.],
                      moving_anchor=[0.]*3, closed_anchor=[0.]*3)
        for travel in (.18, .20, .305098563, .300344676):
            drawer["travel"] = travel
            for fraction, opened, closed in ((.05, False, True), (.051, False, False),
                                              (.749, False, False), (.75, True, False),
                                              (-.75, False, False)):
                w.box('drawer', [[3., 4. + round(travel*fraction, 6), 1.]]*2, yaw=math.pi / 2)
                self.assertEqual(evaluation.joint_open(w, 'drawer', drawer).tolist(), [opened]*2)
                self.assertEqual(evaluation.joint_closed(w, 'drawer', drawer).tolist(), [closed]*2)

    def test_velocity_boundaries(self):
        w = self.w
        w.env.step_dt = 1/15
        tick = w.env.episode_length_buf = torch.zeros(2, dtype=torch.long)
        w.get_velocity = lambda _: torch.full((2, 6), .16)
        for speed, angular, expected in [(.01, .1, True), (.0101, .1, False), (.01, .101, False)]:
            for i in range(9):
                t = i * w.env.step_dt
                w.box('obj', [[speed*t, 0., 0.]]*2, yaw=angular*t)
                if i % 2:
                    w.get_pose('obj')[1].neg_()
                tick += 1
                ok = geo.settled(w, f'quiet{speed}_{angular}', torch.ones(2, dtype=torch.bool), 'obj')
            self.assertEqual(ok.tolist(), [expected]*2)

    def test_planar_stop_and_vertical_payload_motion(self):
        w = self.w
        w.env.step_dt = 1/15
        tick = w.env.episode_length_buf = torch.zeros(2, dtype=torch.long)
        v = torch.zeros(2, 6)
        v[:, 2] = -.0654
        w.get_velocity = lambda _: v
        for _ in range(9):
            tick += 1
            stop = geo.settled(w, 'stop', torch.ones(2, dtype=torch.bool), 'robot')
            w.box('obj', [[0., 0., -.0654 * w.env.step_dt * int(tick[0])]]*2)
            drop = geo.settled(w, 'drop', torch.ones(2, dtype=torch.bool), 'obj')
        self.assertTrue(stop.all())
        self.assertFalse(drop.any())
        v[0, 1], v[1, 5] = .012, .11
        tick += 1
        self.assertFalse(geo.settled(w, 'stop', torch.ones(2, dtype=torch.bool), 'robot').any())

    def test_stability_window(self):
        w = self.w
        w.env.step_dt = 1/15
        tick = w.env.episode_length_buf = torch.zeros(2, dtype=torch.long)
        v = torch.zeros(2, 6)
        w.get_velocity = lambda _: v
        w.box('payload', [[0., 0., 0.]]*2)
        valid = torch.ones(2, dtype=torch.bool)

        def check():
            return geo.settled(w, 'test', valid, 'payload').tolist()

        for i in range(8):
            tick.fill_(i)
            self.assertEqual(check(), [False, False])
            self.assertEqual(check(), [False, False])
        tick += 1
        w.get_pose('payload')[0][0, 0] = .5
        self.assertEqual(check(), [False, True])
        v.zero_()
        for _ in range(9):
            tick += 1
            check()
        self.assertEqual(check(), [True, True])
        w.states['settled::test']['__reset__']([0])
        self.assertEqual(check(), [False, True])
        valid[1] = False
        self.assertEqual(check(), [False, False])
        valid[1] = True
        tick += 10
        self.assertEqual(check(), [False, False])

    def test_backfill_branches(self):
        deps = {'grasp': ['nav'], 'place': ['grasp'], 'close': ['place', 'other']}
        def check(step, place, other, close):
            values = dict(nav=False, grasp=False, place=place, other=other, close=close)
            return evaluation.progress(self.w, 'branches', {k: torch.tensor([v]) for k,v in values.items()},
                                       deps, ['place','other','close'], torch.tensor([step]), gated=['close'])
        done, result = check(1, False, False, True)
        self.assertFalse(any(done.values()))
        done, result = check(2, True, False, True)
        self.assertEqual([bool(v) for v in done.values()], [True, True, True, False, False])
        self.assertFalse(result)
        done, result = check(3, True, True, True)
        self.assertTrue(result and all(done.values()))
        self.assertFalse(check(4, False, True, True)[1])

    def test_legacy_direct_delivery_scores_full_progress(self):
        with TemporaryDirectory() as directory:
            recorder = progress_recording.ProgressRecorder(Path(directory), 'direct',
                {'nav': {'kind': 'navigate'}, 'grasp': {'kind': 'grasp'},
                 'place': {'kind': 'place', 'final': True}},
                score_stages=['nav', 'grasp', 'place'])
            values = {'nav': torch.tensor([False]), 'grasp': torch.tensor([False]),
                      'place': torch.tensor([True])}
            done, success = evaluation.progress(
                self.w, 'direct', values, {'grasp': ['nav'], 'place': ['grasp']},
                ['place'], torch.tensor([9]), observer_factory=lambda: recorder)
            self.assertTrue(success.item() and all(v.item() for v in done.values()))
            self.assertEqual(recorder.envs[0]['score'], 1.)
            self.assertEqual(recorder.envs[0]['fraction'], 1.)

    def test_combo_score_is_independent_of_stable_success(self):
        plan = {"nav": dict(kind="navigate", weight=10),
                "put": dict(kind="place", final=True, weight=70, after=["nav"]),
                "close": dict(kind="close", final=True, weight=20, after=["put"])}
        with TemporaryDirectory() as tmp:
            recorder = progress_recording.ProgressRecorder(Path(tmp), "combo", plan, cumulative=True)
            def step(t, put, close, stable=False):
                current = dict(nav=False, put=put, close=close)
                evaluation.progress(self.w, "combo", {k: torch.tensor([v]) for k,v in current.items()},
                                    {k:v.get("after", []) for k,v in plan.items()}, ["put","close"],
                                    torch.tensor([t]), gated=["close"], success=torch.tensor([stable]),
                                    observer_factory=lambda: recorder)
                row = recorder.envs[0]
                self.assertNotIn("fraction", row)
                self.assertNotIn("terminal_completed", row)
                return progress_recording.combo_result(plan, row, stable)["score"]
            self.assertEqual(step(1, False, True), 0.)
            self.assertEqual(step(2, True, False), .8)
            self.assertEqual(step(3, True, True), 1.)
            self.assertFalse(recorder.envs[0]["task_success"])
            self.assertEqual(step(4, False, False), 1.)
            self.assertEqual(step(5, True, True, True), 1.)
            self.w.states["combo"]["__reset__"]([0])
            self.assertEqual(step(0, False, True), 0.)

    def test_inner_walls_and_rotated_microwave(self):
        self.w.box("target", [[0.,0.,0.]]*2, (.56,.42,.33), yaw=math.pi/2)
        spec = dict(object="item", target="target", mode="microwave")
        # Point in the cavity versus a point on the same side as the control panel.
        self.w.box("item", [[.16,0.,-.065], [.16,.19,-.065]], (.08,.04,.08))
        self.assertEqual(evaluation.placed(self.w, spec).tolist(), [True, False])
        self.w.box("item", [[.16,0.,-.105], [.16,0.,.09]], (.08,.04,.08))
        self.assertFalse(evaluation.placed(self.w, spec).any())
        spec["mode"] = "trashcan"
        self.w.box("target", [[0.,0.,0.]]*2, (.344,.344,.548))
        self.w.box("item", [[0.,0.,-.17],[.11,.11,-.17]], (.06,.06,.1))
        self.assertEqual(evaluation.placed(self.w, spec).tolist(), [True, False])

    def test_two_items_stacked_inside_cabinet(self):
        self.w.box("target", [[0.,0.,.15]]*2, (.38,.38,.30))
        self.w.box("lower", [[0.,0.,.065]]*2, (.08,.08,.10))
        self.w.box("upper", [[0.,0.,.165],[0.,0.,.25]], (.08,.08,.10))
        for item, expected in (("lower", [True, True]), ("upper", [True, False])):
            spec = dict(object=item, target="target", mode="large_cabinet")
            self.assertEqual(evaluation.placed(self.w, spec).tolist(), expected)

    def test_combo_result_roundtrip(self):
        files = sorted((ROOT / "robolab/tasks/combo_skill_tasks").glob("task_*.py"))
        self.assertEqual(len(files), 10)
        for path in files:
            tree = ast.parse(path.read_text())
            plan = next(ast.literal_eval(n.value) for n in tree.body
                        if isinstance(n, ast.Assign) and n.targets[0].id == "STAGES")
            self.assertTrue(all(s["kind"] in ("navigate", "open", "place", "close")
                                for s in plan.values()))
            deps = {k: s.get("after", []) for k,s in plan.items()}
            finals = [k for k,s in plan.items() if s.get("final")]
            gated = [k for k,s in plan.items() if s["kind"] == "close" and not s.get("outside")]
            with self.subTest(path=path), TemporaryDirectory() as tmp:
                rec = progress_recording.ProgressRecorder(Path(tmp), path.stem, plan, cumulative=True)
                for step in range(3):
                    # No navigation or opening event. Only the final geometry is seen.
                    flags = {k: torch.tensor([k in gated or (step > 0 and k in finals)]) for k in plan}
                    evaluation.progress(self.w, path.stem, flags, deps, finals, torch.tensor([step]),
                                        observer_factory=lambda: rec, gated=gated,
                                        success=torch.tensor([step == 2]))
                    snapshot = json.loads((Path(tmp) / "subtask_progress.json").read_text())
                    trial = dict(instance_id=snapshot["seed"], task_completed=step == 2)
                    result = progress_recording.read_combo_result(snapshot, path, path.stem, trial)
                    self.assertEqual(result["score"], float(step > 0))
                    self.assertEqual(result, progress_recording.active_combo_result(step == 2))

    def test_legacy_milestone_and_score(self):
        with TemporaryDirectory() as directory:
            recorder = progress_recording.ProgressRecorder(Path(directory), 'test',
                {'grasp': {'kind': 'grasp'}, 'place': {'kind': 'place', 'final': True}},
                score_stages=['place'])
            def step(t, placed):
                return evaluation.progress(self.w, 'test',
                    {'grasp': torch.tensor([False, False]), 'place': torch.tensor(placed)},
                    {'place': ['grasp']}, ['place'], torch.tensor([t, t]),
                    observer_factory=lambda: recorder)[1].tolist()
            self.assertEqual(step(1, [True, True]), [True, True])
            self.assertEqual(step(1, [True, True]), [True, True])
            self.assertEqual(step(2, [True, True]), [True, True])
            self.assertEqual(step(3, [False, True]), [False, True])
            self.assertEqual(recorder.envs[0]['fraction'], 1.)
            self.assertEqual(recorder.envs[0]['score'], 0.)
            self.assertEqual(recorder.envs[1]['score'], 1.)
            recorder.flush()
            snapshot = json.loads((Path(directory) / 'subtask_progress.json').read_text())
            self.assertEqual(snapshot['ruleset'], geo.RULESET)


if __name__ == '__main__':
    unittest.main()
