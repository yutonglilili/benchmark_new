"""CPU regression tests for composed-task geometry and milestone semantics."""

import ast
import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch

from robolab.tasks.combo_skill_tasks import evaluation as ev

TASK_DIR = Path(__file__).resolve().parents[2] / "robolab/tasks/combo_skill_tasks"


class World:
    def __init__(self, n=2):
        self.states = {}
        self.n = n
        self.env = SimpleNamespace(num_envs=n, device="cpu")
        self.centers = {"target": torch.zeros(n, 3), "object": torch.zeros(n, 3), "robot": torch.zeros(n, 3)}
        self.sizes = {"target": torch.tensor([.4, .3, .2]), "object": torch.tensor([.05, .05, .05])}
        self.q = torch.tensor([1., 0, 0, 0]).repeat(n, 1)
        self.speed = torch.zeros(n, 6)

    def get_or_init_predicate_state(self, key, factory):
        if key not in self.states:
            self.states[key] = factory()
        return self.states[key]

    def get_bbox(self, name):
        signs = torch.tensor([[x, y, z] for x in [-1, 1] for y in [-1, 1] for z in [-1, 1]])
        corners = (signs * self.sizes[name] / 2).unsqueeze(0).expand(self.n, -1, -1)
        return ev.rotate(self.q.unsqueeze(1), corners) + self.centers[name].unsqueeze(1), self.centers[name]

    def get_pose(self, name):
        return self.centers[name], self.q

    def get_velocity(self, name):
        return self.speed


def test_progress_order_reset_isolation_and_final_regression():
    w = World()
    deps = {"place": ["grasp"]}
    def check(g, p, ticks):
        return ev.progress(w, "task", {"grasp": torch.tensor(g), "place": torch.tensor(p)},
                           deps, ["place"], torch.tensor(ticks))
    done, success = check([False, True], [True, False], [0, 0])
    assert not success.any() and not done["place"].any()
    # Repeated evaluations in one simulation step cannot advance dependencies.
    assert not check([True, False], [True, True], [0, 0])[1].any()
    done, success = check([True, False], [False, True], [1, 1])
    assert success.tolist() == [False, True]
    assert check([False, False], [True, False], [2, 2])[1].tolist() == [True, False]
    w.states["task"]["__reset__"]([0])
    done, success = check([False, False], [True, True], [0, 3])
    assert success.tolist() == [False, True]
    assert done["grasp"].tolist() == [False, True]


@pytest.mark.parametrize("mode,z", [("inside", 0.), ("tray", .125), ("surface", .125)])
def test_placement_requires_release_and_low_speed(mode, z):
    w = World()
    w.centers["object"][:, 2] = z
    assert ev.placement(w, "object", "target", mode, torch.tensor([False, True])).tolist() == [True, False]
    w.speed[0, 0] = .11
    assert ev.placement(w, "object", "target", mode, torch.zeros(2, dtype=torch.bool)).tolist() == [False, True]


@pytest.mark.parametrize("offset", [[.3, 0, 0], [0, 0, .3], [0, 0, -.3], [0, 0, .125]])
def test_container_rejects_outside_above_below_and_on_roof(offset):
    w = World()
    w.centers["object"][:] = torch.tensor(offset)
    assert not ev.placement(w, "object", "target", "inside", torch.zeros(2, dtype=torch.bool)).any()


def test_rotated_target_does_not_accept_world_aabb_corners():
    w = World()
    a = math.pi / 8
    w.q[:] = torch.tensor([math.cos(a), 0, 0, math.sin(a)])
    w.centers["object"][:] = torch.tensor([.22, .22, 0])
    assert not ev.placement(w, "object", "target", "inside", torch.zeros(2, dtype=torch.bool)).any()
    w.centers["object"][:] = torch.tensor([.06, .06, 0])
    assert ev.placement(w, "object", "target", "inside", torch.zeros(2, dtype=torch.bool)).all()


def test_pickup_requires_lift_and_contact():
    w = World()
    w.centers["object"][:, 2] = torch.tensor([.029, .04])
    assert ev.pickup(w, "object", 0., torch.tensor([True, True])).tolist() == [False, True]
    assert not ev.pickup(w, "object", 0., torch.tensor([True, False])).any()


def test_navigation_distance_boundary_height_and_rotated_footprint():
    w = World()
    w.centers["robot"][:] = torch.tensor([[.79, 0, -10], [.81, 0, 10]])
    assert ev.navigation_near(w, "target").tolist() == [True, False]
    w.sizes["target"] = torch.tensor([2., .1, .2])
    w.q[:] = torch.tensor([math.cos(math.pi/8), 0, 0, math.sin(math.pi/8)])
    w.centers["robot"][:] = torch.tensor([[.7, -.7, 0], [.7, .7, 0]])
    assert ev.navigation_near(w, "target").tolist() == [False, True]


def test_pickup_anchor_does_not_follow_carried_object():
    w = World()
    anchor = {"corners": w.get_bbox("object")[0][0].tolist(), "quaternion": [1, 0, 0, 0]}
    w.centers["object"][:, 0] = 4
    w.centers["robot"][:, 0] = 4
    assert ev.navigation_near(w, "object").all()
    assert not ev.navigation_near(w, "object", anchor=anchor).any()


def test_live_proximity_gates_milestones_but_not_final_state_after_departure():
    w = World()
    c = {"navigate": torch.tensor([True, True]), "place": torch.tensor([False, False])}
    deps = {"place": ["navigate"]}
    ev.progress(w, "guard", c, deps, ["place"], torch.zeros(2, dtype=torch.long))
    c["navigate"][:] = False
    c["place"][:] = True
    _, final = ev.progress(w, "guard", c, deps, ["place"], torch.ones(2, dtype=torch.long), {"place": c["navigate"]})
    assert not final.any()
    c["navigate"][:] = True
    assert ev.progress(w, "guard", c, deps, ["place"], torch.full((2,), 2), {"place": c["navigate"]})[1].all()
    c["navigate"][:] = False
    assert ev.progress(w, "guard", c, deps, ["place"], torch.full((2,), 3), {"place": c["navigate"]})[1].all()


def test_slider_threshold_and_transverse_displacement():
    w = World()
    reference = dict(revolute=False, closed_position=[0, 0, 0], axis=[0, 1, 0])
    w.centers["object"][:] = torch.tensor([[0, -.13, 0], [.1, -.13, 0]])
    assert ev.joint_open(w, "object", "target", reference, .12).tolist() == [True, False]
    w.centers["object"][0, 1] = -.119
    assert not ev.joint_open(w, "object", "target", reference, .12).any()


def test_door_threshold_uses_closed_pose_even_on_first_call():
    w = World()
    def pose(name):
        degrees = torch.tensor([59., 61.]) if name == "object" else torch.zeros(2)
        half = torch.deg2rad(degrees) / 2
        return torch.zeros(2, 3), torch.stack([half.cos(), half * 0, half * 0, half.sin()], -1)
    w.get_pose = pose
    ref = dict(revolute=True, closed_quaternion=[1, 0, 0, 0])
    assert ev.joint_open(w, "object", "target", ref, 60).tolist() == [False, True]


def test_close_requires_actual_closed_position_not_merely_moving_back():
    w = World()
    ref = dict(revolute=False, closed_position=[0, .27, 0])
    w.centers["object"][:] = torch.tensor([[0, .10, 0], [0, .26, 0]])
    assert ev.joint_closed(w, "object", "target", ref, .02).tolist() == [False, True]


@pytest.mark.parametrize("close_first", [False, True])
def test_task25_allows_either_close_place_order(close_first):
    data = declarations(next(TASK_DIR.glob("task_25_*.py")))
    stages = data["STAGES"]
    deps = {n: s.get("after", []) for n, s in stages.items()}
    finals = [n for n, s in stages.items() if s.get("final")]
    w = World()
    current = {n: torch.zeros(2, dtype=torch.bool) for n in stages}
    order = ["open_drawer", "grasp_apple"] + (["close_drawer", "place_apple"] if close_first else ["place_apple", "close_drawer"])
    for tick, name in enumerate(order):
        current[name][:] = True
        _, result = ev.progress(w, "task25", current, deps, finals, torch.full((2,), tick))
        assert bool(result.all()) == (tick == len(order) - 1)


def test_user_confirmed_destinations_and_required_closures():
    tasks = {int(p.name.split("_")[1]): declarations(p) for p in TASK_DIR.glob("task_*.py")}
    assert tasks[27]["STAGES"]["place_banana"]["target"] == "basket"
    assert tasks[27]["STAGES"]["place_redbull"]["target"] == "plate"
    for number, stage in [(25, "close_drawer"), (26, "close_door"),
                          (29, "close_microwave"), (32, "close_source"),
                          (32, "close_target"), (33, "close_door")]:
        assert tasks[number]["STAGES"][stage]["final"]
    for number in [27, 28, 30, 31, 34]:
        assert not any(s["kind"] == "close" for s in tasks[number]["STAGES"].values())
    expected_counts = {25: 3, 26: 3, 27: 2, 28: 3, 29: 5,
                       30: 3, 31: 3, 32: 6, 33: 6, 34: 4}
    for number, count in expected_counts.items():
        scored = tasks[number]['SCORED_STAGES']
        assert len(scored) == count
        assert len(set(scored)) == count
        assert set(scored) <= set(tasks[number]['STAGES'])


@pytest.mark.parametrize("number", range(28, 35))
def test_requested_tasks_require_source_and_delivery_navigation(number):
    data = declarations(next(TASK_DIR.glob(f"task_{number}_*.py")))
    stages = data["STAGES"]
    for spec in stages.values():
        if spec["kind"] in ("grasp", "place"):
            visit = stages[spec["near"]]
            assert visit["kind"] == "navigate"
            assert spec["near"] in spec["after"]
            if spec["kind"] == "grasp":
                assert visit["anchor"] == "initial"
            else:
                assert visit["object"] == spec["target"]
                assert any(stages[n]["kind"] == "grasp" and stages[n]["object"] == spec["object"]
                           for n in visit["after"])


@pytest.mark.parametrize("first", ["fanta", "redbull"])
@pytest.mark.parametrize("both_first", [False, True])
def test_task34_accepts_either_object_first_and_joint_or_separate_deliveries(first, both_first):
    data = declarations(next(TASK_DIR.glob("task_34_*.py")))
    stages = data["STAGES"]
    second = "redbull" if first == "fanta" else "fanta"
    pick = lambda obj: ["navigate_to_" + obj, "grasp_" + obj]
    put = lambda obj: ["navigate_to_trashcan_with_" + obj, "place_" + obj]
    order = pick(first) + (pick(second) + put(first) + put(second) if both_first else put(first) + pick(second) + put(second))
    world = World()
    values = {name: torch.zeros(2, dtype=torch.bool) for name in stages}
    deps = {n: s.get("after", []) for n, s in stages.items()}
    finals = [n for n, s in stages.items() if s.get("final")]
    for tick, name in enumerate(order):
        for n, s in stages.items():
            if not s.get("final"):
                values[n][:] = False
        values[name][:] = True
        if "near" in stages[name]:
            values[stages[name]["near"]][:] = True
        guards = {n: values[s["near"]] for n, s in stages.items() if "near" in s}
        _, result = ev.progress(world, "task34", values, deps, finals, torch.full((2,), tick), guards)
    assert result.all()


@pytest.mark.parametrize("number,objects,target", [(33, ("snack", "drink"), "cabinet"),
                                                  (34, ("fanta", "redbull"), "trashcan")])
@pytest.mark.parametrize("reverse", [False, True])
def test_two_objects_can_share_one_destination_visit(number, objects, target, reverse):
    stages = declarations(next(TASK_DIR.glob(f"task_{number}_*.py")))["STAGES"]
    world = World()
    c = {n: torch.zeros(2, dtype=torch.bool) for n in stages}
    deps = {n: s.get("after", []) for n, s in stages.items()}
    finals = [n for n, s in stages.items() if s.get("final")]
    sequence = []
    for obj in (objects[::-1] if reverse else objects):
        sequence.extend([["navigate_to_" + obj], ["grasp_" + obj]])
    visits = [f"navigate_to_{target}_with_{obj}" for obj in objects]
    sequence.append(visits + (["navigate_to_cabinet"] if number == 33 else []))
    if number == 33:
        sequence.append(["open_door"])
    sequence.append(["place_" + obj for obj in objects])
    if number == 33:
        sequence.append(['close_door'])
    for tick, names in enumerate(sequence):
        for n, s in stages.items():
            if not s.get("final"):
                c[n][:] = False
        for name in names:
            c[name][:] = True
            if "near" in stages[name]:
                c[stages[name]["near"]][:] = True
        guards = {n: c[s["near"]] for n, s in stages.items() if "near" in s}
        done, result = ev.progress(world, "shared", c, deps, finals, torch.full((2,), tick), guards)
        if names == sequence[4]:
            assert all(done[n].all() for n in visits)
    assert result.all()


def test_earlier_trashcan_visit_cannot_count_as_later_object_delivery():
    data = declarations(next(TASK_DIR.glob("task_34_*.py")))
    stages = data["STAGES"]
    world = World()
    c = {n: torch.zeros(2, dtype=torch.bool) for n in stages}
    deps = {n: s.get("after", []) for n, s in stages.items()}
    visit = "navigate_to_trashcan_with_redbull"
    c[visit][:] = True
    done, _ = ev.progress(world, "later", c, deps, [], torch.zeros(2, dtype=torch.long))
    assert not done[visit].any()
    c[visit][:] = False
    c["navigate_to_redbull"][:] = True
    ev.progress(world, "later", c, deps, [], torch.ones(2, dtype=torch.long))
    c["grasp_redbull"][:] = True
    done, _ = ev.progress(world, "later", c, deps, [], torch.full((2,), 2))
    assert done["grasp_redbull"].all() and not done[visit].any()


def declarations(path):
    return {node.targets[0].id: ast.literal_eval(node.value)
            for node in ast.parse(path.read_text()).body
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id in {"TASK_KEY", "MOVABLE", "TARGETS", "JOINTS", "STAGES", "SCORED_STAGES"}}


@pytest.mark.parametrize("path", sorted(TASK_DIR.glob("task_*.py")), ids=lambda p: p.stem)
def test_each_task_dependency_graph_and_multiobject_final_state(path):
    from robolab.agent_tools.task_file import read_literal_agent_tools, read_literal_task_instruction
    tools = read_literal_agent_tools(path)
    assert 'lift2.navigate_to_pose@1' in tools
    assert 'lift2.get_room_navigation_route@1' in tools
    assert read_literal_task_instruction(path)
    data = declarations(path)
    stages = data["STAGES"]
    names = list(stages)
    aliases = data["MOVABLE"] | data["TARGETS"]
    manifest_path = TASK_DIR.parents[2] / "assets/optimized_combo_skill_tasks" / data["TASK_KEY"] / "task_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    # All dynamic objects, including distractors, need views for episode reset.
    for root in manifest["dynamic_objects"]:
        assert any(p.startswith(root + "/") for p in data["MOVABLE"].values())
    for name, spec in stages.items():
        assert spec["object"] in aliases
        assert all(dep in names[:names.index(name)] for dep in spec.get("after", []))
        if spec["kind"] == "place":
            assert spec["target"] in aliases
            assert any(stages[dep]["kind"] == "grasp" for dep in spec["after"])
    finals = [name for name, spec in stages.items() if spec.get("final")]
    deps = {name: spec.get("after", []) for name, spec in stages.items()}
    w = World()
    current = {name: torch.zeros(2, dtype=torch.bool) for name in names}
    assert not ev.progress(w, data["TASK_KEY"], current, deps, finals, torch.zeros(2, dtype=torch.long))[1].any()
    for tick, name in enumerate(names, 1):
        current[name][:] = True
        _, result = ev.progress(w, data["TASK_KEY"], current, deps, finals, torch.full((2,), tick))
    assert result.all()
    for name in finals:
        current[name][0] = False
        _, result = ev.progress(w, data["TASK_KEY"], current, deps, finals, torch.full((2,), len(names) + 1))
        assert result.tolist() == [False, True]
        current[name][0] = True
