"""Check combo configs and callbacks; optionally step a combo env.

Run with the Isaac Python environment, its lib directory on LD_LIBRARY_PATH:
  python scripts/validation/check_combo_tasks_isaac.py --headless --all-seeds
  python scripts/validation/check_combo_tasks_isaac.py --headless --enable_cameras --live 32
"""

import argparse
import json
import os
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def check_recorder_switch():
    """Legacy diagnostics default on; opting out still records subtasks."""
    import torch
    from types import SimpleNamespace
    from unittest.mock import patch
    from robolab.core.events import subtask_recorder as recorder

    env = SimpleNamespace(num_envs=1, scene=SimpleNamespace(device="cpu"),
                          cfg=SimpleNamespace(subtasks=[], contact_object_list=[]),
                          episode_length_buf=torch.zeros(1, dtype=torch.long))
    with patch.object(recorder.RecorderTerm, "__init__", lambda self, cfg, env: setattr(self, "_env", env)):
        default = recorder.SubtaskCompletionRecorderTerm(None, env)
        assert default._event_tracker is not None
        env.cfg.subtask_event_tracking = False
        disabled = recorder.SubtaskCompletionRecorderTerm(None, env)
        assert disabled._event_tracker is None
        assert len(disabled.subtask_state_machines) == 1
        disabled.record_post_step()


def check_predicates(task):
    """Exercise real task callbacks with USD geometry and controlled poses.

This is a predicate integration test, not a robot policy or physics rollout.
"""
    import torch
    from types import SimpleNamespace
    from pxr import Gf, Usd, UsdGeom
    from robolab.tasks.combo_skill_tasks import common, evaluation as ev
    from robolab.tasks.single_skill_tasks.joint_opening import DOOR_OPEN_MIN_DEG, DRAWER_OPEN_MIN_FRACTION

    success = task.terminations().success.func
    module = success.__globals__
    stages, refs = module["STAGES"], module["REFERENCES"]
    env = SimpleNamespace(num_envs=2, device="cpu", step_dt=1/15, episode_length_buf=torch.zeros(2, dtype=torch.long))
    stage = Usd.Stage.Open(module["SCENE_PATH"])
    bbox = UsdGeom.BBoxCache(0, ["default", "render", "proxy"])

    class World:
        def __init__(self):
            self.env, self.states, self.poses, self.local = env, {}, {}, {}
            for name, path in task.object_prim_paths.items():
                pos, q = common._pose(stage, path)
                self.poses[name] = (pos.repeat(2, 1), q.repeat(2, 1))
                box = bbox.ComputeWorldBound(stage.GetPrimAtPath(path))
                lower, upper = box.GetRange().GetMin(), box.GetRange().GetMax()
                points = torch.tensor([tuple(box.GetMatrix().Transform(Gf.Vec3d(x, y, z)))
                                       for x in (lower[0], upper[0])
                                       for y in (lower[1], upper[1])
                                       for z in (lower[2], upper[2])], dtype=torch.float64)
                self.local[name] = ev.rotate(ev.conjugate(q), points - pos)
            self.poses["robot"] = (torch.full((2, 3), 100., dtype=torch.float64),
                                     torch.tensor([1., 0, 0, 0], dtype=torch.float64).repeat(2, 1))

        def get_velocity(self, name):
            return torch.zeros(2, 6)

        def get_pose(self, name):
            return self.poses[name]

        def get_support_points(self, name):
            return self.get_bbox(name)[0]

        def get_bbox(self, name):
            pos, q = self.poses[name]
            corners = ev.rotate(q.unsqueeze(1), self.local[name].unsqueeze(0).expand(2, -1, -1)) + pos.unsqueeze(1)
            return corners, corners.mean(1)

        def get_body(self, name):
            assert name == "robot"
            return robot

        def get_or_init_predicate_state(self, key, factory):
            if key not in self.states:
                self.states[key] = factory()
            return self.states[key]

    world = World()
    from robolab.tasks.benchmark_geometry import FINGERS, PAD_OFFSETS, clear_of_grippers
    env.scene = SimpleNamespace(env_origins=torch.zeros(2, 3, dtype=torch.float64))
    robot = SimpleNamespace(
        body_names=[link for pair in FINGERS for link in pair],
        data=SimpleNamespace(body_pos_w=torch.full((2, 4, 3), 100., dtype=torch.float64),
                             body_quat_w=world.poses["robot"][1][:, None].repeat(1, 4, 1)))
    original_world = common.get_world
    common.get_world = lambda _: world

    def arrive(visit):
        spec = stages[visit]
        if spec.get("anchor") == "initial":
            center = torch.tensor(refs["navigation_anchors"][spec["object"]]["corners"], dtype=torch.float64).mean(0)
        else:
            center = world.get_bbox(spec["object"])[1]
        world.poses["robot"][0][:] = center
        world.poses["robot"][0][:, 2] = 0
    try:
        assert not success(env).any()
        if module["TASK_KEY"].startswith("Task_32_"):
            assert ev.joint_open(world, "target_drawer", refs["target_drawer"]).all()
            assert not ev.joint_closed(world, "target_drawer", refs["target_drawer"]).any()
        assert sum(x["weight"] for x in stages.values()) == 100
        assert all(x["kind"] in {"open", "close", "navigate", "place"} for x in stages.values())
        initial = world.states["combo::" + module["TASK_KEY"]]
        assert not initial["done"].any(), "initial pose awarded milestone credit"
        for name, spec in stages.items():
            obj = spec["object"]
            pos, q = world.poses[obj]
            if spec["kind"] == "navigate":
                arrive(name)
            elif spec["kind"] in ("open", "close"):
                # Withdraw both hands before testing the stable joint endpoint.
                robot.data.body_pos_w[:] = 100
                if spec.get("outside") and obj == "source_drawer":
                    world.poses[spec["outside"]][0][:, 0] += 1
                ref = refs[obj]
                base_pos, base_q = world.poses[spec["fixed"]]
                previous_pos = pos.clone()
                if ref["revolute"]:
                    opening = DOOR_OPEN_MIN_DEG + 5. if spec["kind"] == "open" else 0.
                    half = torch.deg2rad(torch.tensor(opening, dtype=torch.float64)) / 2
                    delta = torch.cat((half.cos().reshape(1), torch.tensor(ref["opening_axis"]) * half.sin())).repeat(2, 1)
                    local_q = ev.multiply(delta, q.new_tensor(ref["closed_quaternion"]).expand_as(q))
                    q[:] = ev.multiply(base_q, local_q)
                else:
                    distance = ref["travel"] * DRAWER_OPEN_MIN_FRACTION + .01 if spec["kind"] == "open" else 0.
                    local_pos = pos.new_tensor(ref["closed_position"]) + pos.new_tensor(ref["opening_axis"]) * distance
                    pos[:] = base_pos + ev.rotate(base_q, local_pos.expand_as(pos))
                    # A settled object travels with its receiving drawer.
                    if spec["kind"] == "close":
                        for placed in stages.values():
                            if placed.get("target") == obj:
                                world.poses[placed["object"]][0][:] += pos - previous_pos
            else:
                target = "shelf" if spec["mode"] == "shelf" else spec["target"]
                target_corners, target_center = world.get_bbox(target)
                target_q = world.get_pose(target)[1]
                q[:] = target_q
                pos[:] += target_center - world.get_bbox(obj)[1]
                corners = world.get_bbox(obj)[0]
                if spec["mode"] in ev.CAVITIES:
                    x0, x1, y0, y1, z0, z1, _ = ev.CAVITIES[spec["mode"]]
                    offset = pos.new_tensor([(x0+x1)/2, (y0+y1)/2, 0.])
                    aim = world.get_pose(target)[0] + ev.rotate(target_q, offset)
                    pos[:, :2] += (aim - target_center)[:, :2]
                    bottom = target_corners[:, :, 2].amin(1) + z0
                elif spec["mode"] in ("trashcan", "bin"):
                    bottom = target_corners[:, :, 2].amin(1) + .005
                else:
                    bottom = target_corners[:, :, 2].amax(1) + .002
                pos[:, 2] += bottom - corners[:, :, 2].amin(1)
                assert ev.placed(world, spec).all(), name
                if spec["mode"] in ev.CAVITIES or spec["mode"] in ("trashcan", "shelf"):
                    saved = pos.clone()
                    pos[:, 0] += .6
                    assert not ev.placed(world, spec).any()
                    pos[:] = saved
                    if spec["mode"] == "shelf":
                        pos[:, 2] -= .142
                        assert not ev.placed(world, spec).any(), "wrong compartment"
                        pos[:] = saved
                # Deliberately keep the object between the pads during placement.
                center = world.get_bbox(obj)[1]
                robot.data.body_pos_w[:, :2] = center[:, None] - center.new_tensor(PAD_OFFSETS)
                assert not clear_of_grippers(world, obj).any()
                for _ in range(9):
                    env.episode_length_buf += 1
                    assert not success(env).any(), "placement while clamped"
            if spec["kind"] == "place":
                world.poses["robot"][0][:] = 100
                robot.data.body_pos_w[:] = 100
            env.episode_length_buf += 1
            success(env)
            condition = task.subtasks[0].conditions[name][0][0]
            assert condition(env=env, env_id=0), f"{module['TASK_KEY']}: positive stage failed: {name}"
        assert initial["done"].all() and not success(env).any(), "milestones must precede stable success"
        for _ in range(8):
            env.episode_length_buf += 1
            success(env)
        assert success(env).tolist() == [True, True]
        assert success(env, env_id=0) is True
        # Removing any final object must immediately invalidate that environment.
        for spec in stages.values():
            if spec.get("final"):
                pos, q = world.poses[spec["object"]]
                saved, saved_q = pos.clone(), q.clone()
                if spec["kind"] == "close" and refs[spec["object"]]["revolute"]:
                    q[0] = ev.multiply(q.new_tensor([.707106781, 0, 0, .707106781]), q[0])
                elif spec["kind"] == "close":
                    ref = refs[spec["object"]]
                    base_q = world.poses[spec["fixed"]][1][0]
                    pos[0] += ev.rotate(base_q, pos.new_tensor(ref["opening_axis"]) * .12)
                else:
                    pos[0, 0] += 2
                assert success(env).tolist() == [False, True]
                pos[:] = saved
                q[:] = saved_q
        # Even when no earlier actions were observed, final states suffice.
        robot.data.body_pos_w[:] = 100
        world.poses["robot"][0][:] = 100
        for state in world.states.values():
            state["__reset__"]([0])
        env.episode_length_buf[0] = 0
        for _ in range(9):
            env.episode_length_buf += 1
            result = success(env)
        assert result.all(), module["TASK_KEY"]
        assert all(condition[0][0](env=env, env_id=0)
                   for condition in task.subtasks[0].conditions.values())
    finally:
        common.get_world = original_world


def main():
    from isaaclab.app import AppLauncher

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all-seeds", action="store_true")
    parser.add_argument("--task", type=int, action="append", help="Restrict load checks to task IDs")
    parser.add_argument("--live", type=int)
    parser.add_argument("--progress-check", action="store_true",
                        help="Verify live progress with legacy subtask recording disabled")
    parser.add_argument("--report", required=True, help="New report under /data-training/lyt/outputs/<experiment>/")
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    from robolab.benchmark.storage import output_path, storage_environment, prepare_storage
    args.report = str(output_path(args.report))
    if Path(args.report).exists():
        raise FileExistsError(args.report)
    report_root = Path(args.report).parent
    report_root.mkdir(parents=True, exist_ok=True)
    os.environ.update(prepare_storage(storage_environment(report_root)))
    launcher = AppLauncher(args)
    backend = None
    report = {"loads": [], "live": None}
    status = 0
    try:
        from robolab.core.task.task_utils import load_task_from_file, clear_task_cache
        from robolab.core.task.task import verify_task_valid

        check_recorder_switch()
        report["recorder_switch"] = "passed"
        for path in sorted((ROOT / "robolab/tasks/combo_skill_tasks").glob("task_*.py")):
            if args.task and int(path.name.split("_")[1]) not in args.task:
                continue
            if args.live is not None and not path.name.startswith(f"task_{args.live}_"):
                continue
            os.environ.pop("ROBOLAB_TASK_SCENE_USD", None)
            clear_task_cache()
            task = load_task_from_file(str(path))
            valid, reason = verify_task_valid(task)
            assert valid, reason
            check_predicates(task)
            scene = Path(task.scene().scene.spawn.usd_path)
            seeds = []
            if args.all_seeds:
                import yaml
                from robolab.benchmark import load_seed_manifest, resolve_seed_scene
                catalog = yaml.safe_load((ROOT / "configs/benchmark/combo_tasks.yaml").read_text())
                entry = next(item for item in catalog["tasks"] if Path(item["task_file"]).stem == path.stem)
                manifest = ROOT / entry["seed_file"]
                seeds = [resolve_seed_scene(manifest, row["seed_id"]) for row in load_seed_manifest(manifest)["seeds"]]
            checked_seed_poses = []
            for seed in seeds:
                os.environ["ROBOLAB_TASK_SCENE_USD"] = str(seed)
                clear_task_cache()
                seeded = load_task_from_file(str(path))
                assert seeded.scene().scene.spawn.usd_path == str(seed)
                if seed.stem in {"seed_0001", "seed_0009"}:
                    check_predicates(seeded)
                    checked_seed_poses.append(seed.stem)
            row = {"task": path.stem, "seeds": len(seeds),
                   "stage_groups": list(task.subtasks[0].conditions), "valid": valid,
                   "controlled_pose_predicates": "passed", "seed_pose_checks": checked_seed_poses}
            report["loads"].append(row)
            print("COMBO_LOAD_OK", json.dumps(row), flush=True)

            if args.live is not None:
                import torch
                import robolab.constants as constants
                from robolab.core.runtime import IsaacLift2Runtime, configure_lift2_runtime
                from robolab.registrations.full_scene import register_full_scene_envs

                os.environ.pop("ROBOLAB_TASK_SCENE_USD", None)
                clear_task_cache()
                constants.ENABLE_SUBTASK_PROGRESS_CHECKING = not args.progress_check
                if args.progress_check:
                    from robolab.tasks.combo_skill_tasks.progress_recording import configure_progress, flush_progress
                    progress_dir = Path(args.report).parent / 'live_progress'
                    configure_progress(progress_dir, trial=1, round=1, phase='execution')
                cfg = register_full_scene_envs(str(path), action_mode="joint_position", evaluation_mode="full")[path.stem]
                configure_lift2_runtime(cfg, device=args.device, evaluation_mode="full")
                backend = IsaacLift2Runtime(enable_render=False, camera_warmup_steps=0)
                backend.reset(seed=0)
                success = task.terminations().success.func
                for _ in range(5):
                    result = success(backend.env)
                    assert result.dtype == torch.bool and result.shape == (1,)
                    assert not result.any(), "Untouched initial scene must not succeed"
                    backend.env.step(backend._action.clone())
                if args.progress_check:
                    flush_progress(phase='validation_boundary')
                    progress = json.loads((progress_dir / 'subtask_progress.json').read_text())
                    assert progress['environments'][0]['step'] == int(backend.env.episode_length_buf[0])
                    assert progress['environments'][0]['total'] == len(success.__globals__['SCORED_STAGES'])
                    assert not progress['environments'][0]['task_success']
                    report['live_progress'] = {'legacy_recorder_enabled': False,
                                              'snapshot': str(progress_dir / 'subtask_progress.json'),
                                              'last_step': progress['environments'][0]['step']}
                backend.reset(seed=1)
                assert not success(backend.env).any()
                report["live"] = {"task": path.stem, "steps": 5, "resets": 2, "initial_success": False}
                print("COMBO_LIVE_OK", flush=True)
    except BaseException:
        status = 1
        report["error"] = traceback.format_exc()
        traceback.print_exc()
    finally:
        report["status"] = "passed" if status == 0 else "failed"
        destination = Path(args.report)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, indent=2) + "\n")
        if backend is not None:
            backend.close()
        # SimulationApp.close can terminate Python, so print/persist failures first.
        print("COMBO_CHECK_STATUS", status, flush=True)
        launcher.app.close()
    return status


if __name__ == "__main__":
    raise SystemExit(main())
