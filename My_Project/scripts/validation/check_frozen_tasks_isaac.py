"""Check task discovery, real terminations and USD geometry without a policy."""

import argparse
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def check(task, path):
    from robolab.tasks.combo_skill_tasks.common import _pose
    from robolab.tasks.benchmark_geometry import FINGERS
    from robolab.core.world.world_state import WorldState
    from robolab.tasks.frozen_tasks import common
    from pxr import Usd, UsdGeom, Gf

    stage = Usd.Stage.Open(str(path))
    boxes = UsdGeom.BBoxCache(0, ["default", "render", "proxy"])
    env = SimpleNamespace(
        num_envs=2,
        device=args.device,
        step_dt=1 / 15,
        episode_length_buf=torch.zeros(2, dtype=torch.long),
        scene=SimpleNamespace(env_origins=torch.zeros(2, 3)),
    )
    poses, points, states = {}, {}, {}
    for k, v in task.object_prim_paths.items():
        poses[k] = tuple(x.float().repeat(2, 1) for x in _pose(stage, v))
        box = boxes.ComputeWorldBound(stage.GetPrimAtPath(v))
        lo, hi = box.GetRange().GetMin(), box.GetRange().GetMax()
        points[k] = torch.tensor(
            [
                list(box.GetMatrix().Transform(Gf.Vec3d(x, y, z)))
                for x in [lo[0], hi[0]]
                for y in [lo[1], hi[1]]
                for z in [lo[2], hi[2]]
            ]
        ).repeat(2, 1, 1)
        assert torch.isfinite(points[k]).all() and points[k].abs().max() < 100, k
    poses["robot"] = tuple(x.float().repeat(2, 1) for x in _pose(stage, "/root/lift2_mount_bbox"))
    robot = SimpleNamespace(
        body_names=[link for pair in FINGERS for link in pair],
        data=SimpleNamespace(
            body_pos_w=torch.full((2, 4, 3), 100.0), body_quat_w=torch.tensor([1.0, 0, 0, 0]).repeat(2, 4, 1)
        ),
    )

    def state(k, f):
        if k not in states:
            states[k] = f()
        return states[k]

    world = SimpleNamespace(
        env=env,
        get_body=lambda _: robot,
        get_pose=poses.__getitem__,
        get_bbox=lambda k: (points[k], points[k].mean(1)),
        get_support_points=points.__getitem__,
        get_velocity=lambda _: torch.zeros(2, 6),
        get_or_init_predicate_state=state,
    )
    geometry = {k: dict(corners=v[0]) for k, v in points.items()}
    world._get_local_geometry = geometry.__getitem__
    world._get_prim = lambda k, env_id: stage.GetPrimAtPath(task.object_prim_paths[k])
    world.get_support_points = lambda k: WorldState.get_support_points(world, k)
    callback = task.terminations().success.func
    with patch.object(common, "get_world", return_value=world):
        for _ in range(11):
            assert not callback(env).any(), "initial state already successful"
            env.episode_length_buf += 1
        assert not callback(env, env_id=0)
        for [(fn, _)] in task.subtasks[0].conditions.values():
            assert isinstance(fn(env, env_id=0), bool)
        check_outcomes(task, env, callback, points, poses, states, world)


def check_outcomes(task, env, callback, points, poses, states, world):
    """Move one environment through the outcomes, keep a second one at reset."""
    from robolab.tasks.frozen_tasks.plans import stages
    from robolab.tasks.single_skill_tasks.joint_opening import rotate, multiply

    number = int(task.__name__[-2:])
    plan = stages(number)
    env.step_dt = 0.25
    if number == 60:
        from robolab.tasks.single_skill_tasks.joint_opening import joint_geometry

        initial_angle = joint_geometry(world, "knob", task.joint_opening_references["knob"]).opening[0].item()

    def move(obj, xy, z):
        pts = points[obj][0]
        dest = pts.new_tensor([*xy, z])
        mesh = world.get_support_points(obj)[0]
        lo, hi = mesh.amin(0), mesh.amax(0)
        delta = dest - torch.cat([(lo + hi)[:2] / 2, lo[2:]])
        pts += delta
        poses[obj][0][0] += delta

    def angle(obj, degrees):
        r = task.joint_opening_references[obj]
        base, base_q = poses[r["fixed"]]
        pos, q = poses[obj]
        if r["revolute"]:
            import math

            a = math.radians(degrees) / 2
            delta = q.new_tensor([math.cos(a), *[math.sin(a) * v for v in r["opening_axis"]]])
            q[0] = multiply(base_q[0], multiply(delta, q.new_tensor(r["closed_quaternion"])))
        else:
            axis = pos.new_tensor(r["opening_axis"])
            slide = axis * r["travel"] * (degrees / 90)
            pos[0] = base[0] + rotate(base_q[0], pos.new_tensor(r["closed_position"]) + slide)

    def advance():
        for _ in range(4):
            env.episode_length_buf += 1
            result = callback(env)
            assert not result[1]
        return result[0].item()

    key = "frozen::" + task.subtasks[0].name

    def achieved(name):
        return bool(states[key]["done"][0, list(plan).index(name)])

    for name, spec in plan.items():
        if spec["kind"] in ("close", "extract", "detach") or spec.get("mode") == "cover":
            assert not achieved(name), (number, name, "initial credit")
    for name, spec in plan.items():
        kind, obj = spec["kind"], spec["object"]
        if not spec.get("final") and kind not in ("place", "turn", "extract", "open", "close", "uncover"):
            continue
        if kind in ("place", "match"):
            # Rotate the assignment, so none of the cups is on its namesake plate.
            dst = spec["target"] if kind == "place" else "plate" + str(int(obj[-1]) % 3 + 1)
            mode = spec.get("mode", "plate")
            if number == 45 and obj == "wipes":
                dst = "lower"  # Split drawers with upper open.
            bounds = points[dst][0]
            xy = bounds.mean(0)[:2]
            z = bounds[:, 2].min() + 0.009
            if mode == "surface":
                z = 1.045 if number == 57 else bounds[:, 2].max()
            if mode == "inside":
                z = 0.936 if dst == "microwave" else 1.016
            if mode == "beside":
                xy = bounds.mean(0)[:2].clone()
                xy[0] = bounds[:, 0].max() + 0.09
                if number in (41, 51):
                    z = points["table" if number == 41 else "desk"][0, :, 2].max()
                    xy[0] = bounds[:, 0].max() + 0.251
                    move(obj, xy, z)
                    assert not advance(), "25.1 cm is too far"
                    xy[0] = bounds[:, 0].max() + 0.25
                    move(obj, xy, z + 0.05)
                    assert not advance(), "unsupported"
                elif number == 49:
                    xy[0] = bounds[:, 0].min() - 0.10
                    z = 0.838
                else:
                    z = 0.834
            if mode == "cover":
                pot = world.get_support_points("pot")[0]
                center = (pot.amax(0) + pot.amin(0)) / 2
                xy = center[:2]
                z = center[2] + 0.045
                for dx, dz in ((0.05, 0), (0, 0.05)):
                    move(obj, [xy[0] + dx, xy[1]], z + dz)
                    assert not advance() and not achieved(name), "misplaced lid"
            if mode == "burner":
                z = 0.879
            if mode == "bookshelf":
                z = 0.736
            if mode == "drip_tray":
                xy, z = [8.784, -0.961], 0.885
            if number in (47, 62) and dst in ("table", "stove"):
                passengers = ("corn", "lid") if number == 47 else ("apple",)
                delta = points[obj][0].clone()
                move(obj, xy, z)
                shift = points[obj][0, 0] - delta[0]
                for passenger in passengers:
                    points[passenger][0] += shift
                    poses[passenger][0][0] += shift
            else:
                move(obj, xy, z)
        elif kind == "turn":
            assert not advance()
            for degrees in (84, 96):
                angle(obj, initial_angle + degrees)
                assert not advance()
                assert not achieved("quarter_turn")
            angle(obj, initial_angle + 90)
        elif kind in ("open", "close"):
            if kind == "close" and spec.get("outside") and "extract_" + spec["outside"] not in plan:
                move(spec["outside"], [0, 0], 1.5)
            if name == "close_loaded":
                angle("knob", 92)
                assert not advance()
                assert not achieved("quarter_turn")
                angle("knob", 0)
            angle(obj, 85 if kind == "open" else 0)
            if kind == "close" and spec.get("other"):
                angle(spec["other"], 0)
        elif kind in ("extract", "detach", "uncover"):
            move(obj, [0, 0], 1.5)
        elif kind == "push":
            q = poses[obj][1][0]
            initial = q.clone()
            for x, y, z in ((7.3, 4.17, 0.03), (7.85, 3.95, 0.03), (7.3, 3.95, 0.14)):
                move(obj, [x, y], z)
                advance()
                assert not achieved(name), "shallow, inside pedestal, or lifted"
            for rotation in ([0.0, 0.0, 0.0, 1.0], [0.7071, 0.7071, 0.0, 0.0]):
                q.copy_(q.new_tensor(rotation))
                move(obj, [7.3, 3.95], 0.03)
                advance()
                assert not achieved(name), "backwards or tipped"
            q.copy_(initial)
            move(obj, [7.08, 3.95], 0.03)
        elif kind == "hang":
            move(obj, [7.073, 2.566], 1.4)
            assert not advance()
            assert not achieved("hang_cup"), "above the rack is not on the rack"
            flip = torch.tensor([0.0, 1.0, 0.0, 0.0])
            poses["cup"][1][0] = multiply(flip, poses["cup"][1][0])
            pts = points["cup"][0]
            pts.copy_(rotate(flip, pts - pts.mean(0)) + pts.mean(0))
            move(obj, [7.073, 2.566], 1.06)
        else:
            raise AssertionError(kind)
        success = advance()
        assert achieved(name), (number, name, states[key]["done"][0])
    assert success, (number, states[key]["done"][0])
    assert states[key]["done"][0].all()
    if number == 45:
        for dst in ("lower", "upper"):
            for obj in ("wipes", "cube"):
                move(obj, points[dst][0].mean(0)[:2], points[dst][0, :, 2].min() + 0.009)
            assert advance(), "same drawer is also valid"
    if number == 47:
        move("lid", [0, 0], 1.5)
        assert not advance(), "lid must stay on the pot"
    if number == 55:
        move("chair", [7.38, 4.00], 0.03)
        assert advance(), "moderate lateral offset"
        move("chair", [7.24, 4.19], 0.03)
        assert not advance(), "pulling the chair out revokes success"
    if number == 60:
        angle("knob", initial_angle)
        assert advance(), "the first checkpoint must survive a changed knob position"
    # Losing a live goal must revoke success even after full historical credit.
    closures = [s for s in plan.values() if s["kind"] == "close" and s.get("final")]
    for closure in closures:
        for link in filter(None, [closure["object"], closure.get("other")]):
            angle(link, 85)
            assert not advance(), (number, link, "open at end")
            angle(link, 0)
            assert advance()
    if number == 38:
        angle("door", 0)
    else:
        item = next(s["object"] for s in reversed(list(plan.values())) if s["kind"] in ("place", "match"))
        move(item, [20, 20], 2.0)
    assert not advance()
    for item in states.values():
        item["__reset__"](torch.tensor([0]))
    assert not states[key]["done"][0].any()


def run():
    import yaml
    from robolab.core.task.task import verify_task_valid
    from robolab.core.task.task_utils import load_task_from_file, clear_task_cache
    from robolab.agent_tools.task_file import read_literal_task_instruction, read_literal_agent_tools

    failures = []
    for row in yaml.safe_load((ROOT / "configs/benchmark/frozen_tasks.yaml").read_text())["tasks"]:
        number = int(row["task_id"].split("_")[1])
        if args.task and number not in args.task:
            continue
        task_file = ROOT / row["task_file"]
        for seed in args.seeds:
            path = (
                ROOT / row["scene_usd"]
                if not seed
                else (ROOT / row["scene_usd"]).parent / "seeds/evaluation" / f"seed_{seed:04}.usda"
            )
            os.environ["ROBOLAB_TASK_SCENE_USD"] = str(path)
            clear_task_cache()
            task = load_task_from_file(str(task_file))
            valid, reason = verify_task_valid(task)
            assert valid, reason
            assert Path(task.scene().scene.spawn.usd_path).resolve() == path
            assert task.instruction["default"] == read_literal_task_instruction(task_file)
            assert task.agent_tools == read_literal_agent_tools(task_file)
            try:
                check(task, path)
            except Exception:
                import traceback

                traceback.print_exc()
                failures.append((number, seed))
                continue
            print("PASS", number, seed, flush=True)

    assert not failures, failures


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", nargs="+", type=int, default=[25, 48])
    parser.add_argument("--task", nargs="+", type=int)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--cache", type=Path, required=True)
    args = parser.parse_args()
    sys.argv = sys.argv[:1]
    os.environ["ROBOLAB_COMBO_PROGRESS"] = "0"
    from isaacsim import SimulationApp

    kit = Path(sys.prefix) / "lib/python3.11/site-packages/isaaclab/apps/isaaclab.python.headless.kit"
    app = SimulationApp(
        dict(
            headless=True,
            create_new_stage=False,
            multi_gpu=False,
            extra_args=[
                "--portable-root",
                str(args.cache.resolve()),
                "--/plugins/carb.tasking.plugin/threadCount=6",
            ],
        ),
        experience=str(kit),
    )
    import torch

    torch.set_num_threads(2)
    if args.device == "cuda":
        import warp as wp

        print("Kit Warp", wp.__version__, wp.get_devices(), flush=True)
        probe = wp.ones(4, dtype=wp.float32, device="cuda:0")
        assert (probe.numpy() == 1).all()
    with torch.device(args.device):
        run()
    app.close()
