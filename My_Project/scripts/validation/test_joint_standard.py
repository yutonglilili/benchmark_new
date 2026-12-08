"""CPU acceptance of the shared joint standard, task callbacks and seed USDs.

Run with the Isaac Python environment and its omni.usd.libs on PYTHONPATH and
LD_LIBRARY_PATH. No SimulationApp, model call or robot policy is started.
"""

import ast
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import torch
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from robolab.tasks.single_skill_tasks import joint_opening as joint
from robolab.tasks.combo_skill_tasks import evaluation


def functions(path, names, namespace):
    """Load the actual callbacks without importing simulator scene builders."""
    tree = ast.parse(path.read_text())
    selected = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), "exec"), namespace)
    return namespace


def assignments(path):
    values = {}
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign):
            target = node.targets[0]
            for name in target.elts if isinstance(target, ast.Tuple) else [target]:
                if isinstance(name, ast.Name):
                    values[name.id] = node.value
    return values


class World:
    def __init__(self, values, revolute, transverse=0.):
        values = torch.tensor(values, dtype=torch.float64)
        half = torch.deg2rad(torch.full_like(values, 37.)) / 2
        base_q = torch.stack((half.cos(), half*0, half*0, half.sin()), -1)
        base_pos = torch.arange(len(values)*3, dtype=values.dtype).reshape(-1, 3)
        self.reference = dict(fixed="base", revolute=revolute, opening_axis=[1., 0., 0.],
                              closed_quaternion=[1., 0., 0., 0.],
                              closed_anchor=[.3, -.1, .2], moving_anchor=[.02, .03, -.01])
        half = torch.deg2rad(values) / 2 if revolute else values*0
        local_q = torch.stack((half.cos(), half.sin(), half*0, half*0), -1)
        offset = torch.stack((values*0 if revolute else values,
                              torch.full_like(values, transverse), values*0), -1)
        local_pos = (offset + values.new_tensor(self.reference["closed_anchor"])
                     - joint.rotate(local_q, values.new_tensor(self.reference["moving_anchor"])))
        self.poses = {"base": (base_pos, base_q),
                      "part": (base_pos + joint.rotate(base_q, local_pos), joint.multiply(base_q, local_q))}
        self.states = {}

    def use_reference(self, reference, values, object="part"):
        self.reference = reference
        values = torch.tensor(values, dtype=torch.float64)
        base_pos, base_q = self.poses["base"]
        self.poses[reference["fixed"]] = self.poses["base"]
        axis = values.new_tensor(reference["opening_axis"])
        half = torch.deg2rad(values)/2 if reference["revolute"] else values*0
        delta = torch.cat((half.cos()[:, None], half.sin()[:, None]*axis), -1)
        local_q = joint.multiply(delta, values.new_tensor(reference["closed_quaternion"]))
        offset = values[:, None]*axis if not reference["revolute"] else values.new_zeros(len(values), 3)
        local_pos = (values.new_tensor(reference["closed_anchor"]) + offset
                     - joint.rotate(local_q, values.new_tensor(reference["moving_anchor"])))
        self.poses[object] = (base_pos+joint.rotate(base_q, local_pos), joint.multiply(base_q, local_q))

    def get_pose(self, name, env_id=None):
        values = self.poses[name]
        return values if env_id is None else tuple(value[env_id] for value in values)

    def get_or_init_predicate_state(self, key, factory):
        if key not in self.states:
            self.states[key] = factory()
        return self.states[key]


class JointStandard(unittest.TestCase):
    def test_door_boundaries_shortest_angle_and_quaternion_sign(self):
        world = World([59.99, 60., 60.01, -60., 300., 350., 10., -10., 10.01, 180., 181.], True)
        expected_open = [False, True, True, True, True, False, False, False, False, True, True]
        expected_closed = [False]*5 + [True, True, True, False, False, False]
        self.assertEqual(joint.joint_open(world, "part", world.reference).tolist(), expected_open)
        self.assertEqual(joint.joint_closed(world, "part", world.reference).tolist(), expected_closed)
        world.poses["part"][1].mul_(-1)
        self.assertEqual(joint.joint_open(world, "part", world.reference).tolist(), expected_open)
        self.assertEqual(joint.joint_closed(world, "part", world.reference).tolist(), expected_closed)

    def test_drawer_boundaries_use_only_opening_axis(self):
        world = World([.11999, .12, .12001, -.12], False, transverse=.5)
        self.assertEqual(joint.joint_open(world, "part", world.reference).tolist(), [False, True, True, False])
        world = World([.01999, .02, .02001, -.02, -.02001], False, transverse=.5)
        self.assertEqual(joint.joint_closed(world, "part", world.reference).tolist(), [True, True, False, True, False])

    def test_fixed_body_motion_and_initial_opening_do_not_change_zero(self):
        world = World([.12], False)
        self.assertTrue(joint.joint_open(world, "part", world.reference).item())
        for position, _ in world.poses.values():
            position.add_(position.new_tensor([12., -7., 3.]))
        self.assertTrue(joint.joint_open(world, "part", world.reference).item())
        self.assertAlmostEqual(joint.joint_measurement(world, "part", world.reference)[0].item(), .12)

    def test_every_single_skill_and_independent_callback_uses_shared_standard(self):
        namespace = functions(ROOT/"robolab/tasks/single_skill_tasks/common.py",
                              {"_finish", "opened_joint", "closed_joint"},
                              dict(torch=torch, get_world=lambda env: env.world,
                                   joint_open=joint.joint_open, joint_closed=joint.joint_closed))
        common = SimpleNamespace(opened_joint=namespace["opened_joint"], closed_joint=namespace["closed_joint"])
        tested = []
        for path in sorted((ROOT/"robolab/tasks/single_skill_tasks").glob("task_*.py")):
            source = path.read_text()
            if "common.opened_joint" not in source and "common.closed_joint" not in source:
                continue
            callback = functions(path, {"success"}, {"common": common})["success"]
            revolute = 'object="door"' in source
            closing = "common.closed_joint" in source
            values = [9.99, 10., 10.01] if revolute and closing else [59.99, 60., 60.01] if revolute else [.01999, .02, .02001] if closing else [.11999, .12, .12001]
            world = World(values, revolute)
            env = SimpleNamespace(world=world, cfg=SimpleNamespace(joint_opening_references={"part": world.reference}))
            self.assertEqual(callback(env, object="part").tolist(), [True, True, False] if closing else [False, True, True], path.name)
            self.assertIs(callback(env, object="part", env_id=1), True, path.name)
            tested.append(path.name)
        self.assertEqual(len(tested), 15)
        for name in ("open_drawer.py", "open_airfryer.py", "open_microwave.py", "open_fridge_scripted.py"):
            tree = ast.parse((ROOT/"robolab/tasks"/name).read_text())
            term = next(node for node in ast.walk(tree) if isinstance(node, ast.Assign)
                        and any(isinstance(target, ast.Name) and target.id == "success" for target in node.targets))
            params = ast.literal_eval(next(arg.value for arg in term.value.keywords if arg.arg == "params"))
            self.assertEqual(set(params), {"object"}, name)

    def test_combo_dispatch_and_catalogs_cannot_supply_old_thresholds(self):
        self.assertIs(evaluation.joint_open, joint.joint_open)
        self.assertIs(evaluation.joint_closed, joint.joint_closed)
        namespace = functions(ROOT/"robolab/tasks/combo_skill_tasks/common.py", {"evaluate"},
                              dict(get_world=lambda env: env.world, evaluation=evaluation,
                                   make_observer=lambda *args: None))
        for path in (ROOT/"robolab/tasks/combo_skill_tasks").glob("task_*.py"):
            data = assignments(path)
            stages = ast.literal_eval(data["STAGES"])
            joints = ast.literal_eval(data["JOINTS"])
            for name, spec in stages.items():
                if spec["kind"] not in {"open", "close"}:
                    continue
                self.assertNotIn("threshold", spec)
                self.assertNotIn("tolerance", spec)
                revolute = "RevoluteJoint" in joints[spec["object"]][1]
                closing = spec["kind"] == "close"
                values = [10., 10.01] if revolute and closing else [59.99, 60.] if revolute else [.02, .02001] if closing else [.11999, .12]
                world = World(values, revolute, transverse=.05)
                world.poses[spec["object"]] = world.poses["part"]
                env = SimpleNamespace(world=world, episode_length_buf=torch.zeros(2, dtype=torch.long))
                stage = {key: value for key, value in spec.items() if key in {"kind", "object", "fixed", "final"}}
                done, _ = namespace["evaluate"](env, task_key=path.stem, stages={name: stage},
                                               references={spec["object"]: world.reference})
                self.assertEqual(done[name].tolist(), [True, False] if closing else [False, True], (path.name, name))
        from robolab.benchmark.unified import verify_current_tasks
        for name in ("single_skill_tasks", "single_skill_tasks_eval25_36", "combo_tasks", "combo_tasks_eval25_36"):
            catalog = yaml.safe_load((ROOT/f"configs/benchmark/{name}.yaml").read_text())["tasks"]
            verify_current_tasks(catalog)
            for task in catalog:
                for key, spec in task.get("thresholds", {}).items():
                    self.assertNotIn("transverse", key)
                    expected = (.12, ">=") if "drawer_open_min" in key else (.02, "<=") if "drawer_closed_max" in key else (60., ">=") if "door_open_min" in key else (10., "<=")
                    self.assertEqual((spec["value"], spec["operator"]), expected, (name, task["task_id"], key))

    def test_real_seed_usd_closed_references_and_boundary_poses(self):
        from pxr import Usd, UsdGeom, UsdPhysics
        checked = initial_checked = 0
        for catalog_name in ("single_skill_tasks", "combo_tasks"):
            catalog = yaml.safe_load((ROOT/f"configs/benchmark/{catalog_name}.yaml").read_text())["tasks"]
            for task in catalog:
                path = ROOT/task["task_file"]
                data = assignments(path)
                if catalog_name == "single_skill_tasks":
                    if "OPENING_REFS" not in data:
                        continue
                    movable = ast.literal_eval(data["MOVABLE"])
                    side = ast.literal_eval(next(arg.value for arg in data["OPENING_REFS"].keywords if arg.arg == "closed_side"))
                    bindings = [(name, None, side) for name in movable]
                else:
                    movable = ast.literal_eval(data["MOVABLE"])
                    bindings = [(name, spec[1], spec[2]) for name, spec in ast.literal_eval(data["JOINTS"]).items()]
                if not bindings:
                    continue
                manifest = json.loads((ROOT/task["seed_file"]).read_text())
                for seed in manifest["seeds"]:
                    stage = Usd.Stage.Open(str(ROOT/seed["scene_usd"]))
                    self.assertIsNotNone(stage)
                    for name, joint_path, side in bindings:
                        if joint_path is None:
                            candidates = [p for p in Usd.PrimRange(stage.GetPrimAtPath(movable[name]))
                                          if p.IsA(UsdPhysics.RevoluteJoint) or p.IsA(UsdPhysics.PrismaticJoint)]
                            self.assertEqual(len(candidates), 1)
                            prim = candidates[0]
                        else:
                            prim = stage.GetPrimAtPath(joint_path)
                        ref = joint.closed_reference(stage, prim, movable[name], "base", side)
                        authored = seed["joint_states"].get(str(prim.GetPath()))
                        if authored is not None:
                            cache = UsdGeom.XformCache()
                            poses = {}
                            for alias, prim_path in (("base", ref["fixed_path"]), ("part", movable[name])):
                                matrix = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(prim_path))
                                q = matrix.RemoveScaleShear().ExtractRotationQuat().GetNormalized()
                                poses[alias] = (torch.tensor([tuple(matrix.ExtractTranslation())], dtype=torch.float64),
                                                torch.tensor([[q.GetReal(), *q.GetImaginary()]], dtype=torch.float64))
                            # Independent seed metadata checks the real authored pose,
                            # rather than only poses constructed from our reference.
                            actual = joint.joint_geometry(SimpleNamespace(get_pose=poses.__getitem__), "part", ref)
                            self.assertAlmostEqual(actual.opening.item(), authored["opening"],
                                                   delta=.002 if ref["revolute"] else .00002,
                                                   msg=(task["task_id"], seed["seed_id"], "authored initial opening"))
                            initial_checked += 1
                        values = [59.99, 60., 10., 10.01] if ref["revolute"] else [.11999, .12, .02, .02001]
                        world = World(values, ref["revolute"])
                        world.use_reference(ref, values)
                        self.assertEqual(joint.joint_open(world, "part", ref).tolist(), [False, True, False, False])
                        self.assertEqual(joint.joint_closed(world, "part", ref).tolist(), [False, False, True, False])
                        checked += 1
        self.assertEqual(checked, 864)
        self.assertEqual(initial_checked, 720)


if __name__ == "__main__":
    unittest.main(verbosity=2)
