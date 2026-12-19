"""Check both official skill catalogs with Isaac Python in headless mode."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


class Extra:
    """Use the composed USD prim directly without launching a physics rollout."""

    def __init__(self, prim):
        self.prims = [prim]


def check_placement(world, term, path):
    """Exercise the real seed geometry with a controlled pose and hand withdrawal."""
    from robolab.tasks.benchmark_geometry import PAD_OFFSETS

    obj = term.params["object"]
    surface = term.params.get("surface")
    if "shelf" in world.env.scene.extras:
        surface = "shelf"
    bounds, center = world.get_bbox(surface or term.params["container"])
    points = world.get_support_points(obj)
    shift = center - (points.amin(1) + points.amax(1)) / 2
    z = bounds[..., 2]
    shift[:, 2] = (z.amax(1) if surface else z.amin(1)) + .001 - points[..., 2].amin(1)
    get_pose = world.get_pose

    def placed(name, **kwargs):
        pos, quat = get_pose(name, **kwargs)
        return (pos + shift, quat) if name == obj else (pos, quat)

    pads = world.env.scene.articulations["robot"].data.body_pos_w
    with patch.object(world, "get_pose", placed):
        pads[:, :2] = world.get_bbox(obj)[1][:, None] - pads.new_tensor(PAD_OFFSETS)
        for _ in range(9):
            world.env.episode_length_buf += 1
            assert not term.func(world, **term.params).any(), f"Scored while held: {path}"
        pads.fill_(100.)
        for step in range(9):
            world.env.episode_length_buf += 1
            assert term.func(world, **term.params).item() == (step == 8), (path, step)


def check_stage(path, targets, navigation, task=None, row=None, group=None):
    import torch
    from pxr import Usd, UsdGeom
    from robolab.core.world.world_state import WorldState
    from robolab.tasks.single_skill_tasks.common import navigated_to

    stage = Usd.Stage.Open(str(path))
    desktop = stage.GetPrimAtPath(
        "/root/furnished_living_and_dining/dining_table/E_body_2/E_desktop_3/P_3c86834cf32b1c9f"
    )
    if desktop:
        assert desktop.GetAttribute("physics:collisionEnabled").Get(), path
        assert desktop.GetAttribute("physics:approximation").Get() == "boundingCube", path
    origins = torch.zeros(1, 3)
    scene = SimpleNamespace(env_origins=origins, rigid_objects={}, extras={})
    world = WorldState(SimpleNamespace(scene=scene, device="cpu", num_envs=1, step_dt=1/15,
                                      episode_length_buf=torch.zeros(1, dtype=torch.long)))
    for name, target in targets.items():
        prim = stage.GetPrimAtPath(target)
        assert prim, (path, target)
        scene.extras[name] = Extra(prim)
        matrix = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
        expected = torch.tensor(tuple(matrix.ExtractTranslation()))
        pos, quat = world.get_pose(name)
        torch.testing.assert_close(pos[0], expected)
        torch.testing.assert_close(world.get_pose(name, env_id=0)[0], expected)
        torch.testing.assert_close(quat.norm(dim=1), torch.ones(1))
    if task is not None:
        from robolab.tasks.benchmark_geometry import FINGERS
        from robolab.tasks.single_skill_tasks.joint_opening import (
            closed_reference, joint_closed, joint_geometry,
        )
        # No robot is spawned in this USD-only check. Keep both hands away.
        scene.articulations = {"robot": SimpleNamespace(
            body_names=[link for pair in FINGERS for link in pair],
            data=SimpleNamespace(body_pos_w=torch.full((1, 4, 3), 100.),
                                 body_quat_w=torch.tensor([1., 0., 0., 0.]).repeat(1, 4, 1)))}
        refs = {}
        world.cfg = SimpleNamespace(joint_opening_references=refs)
        for name, base in getattr(task, "joint_opening_references", {}).items():
            joint = stage.GetPrimAtPath(base["joint_path"])
            ref = refs[name] = closed_reference(stage, joint, targets[name], "joint_base", base["closed_side"])
            state = row["joint_states"][base["joint_path"]]
            assert abs(ref["travel"] - state["travel"]) < 1e-5, path
            opening = joint_geometry(world, name, ref).opening.item()
            assert abs(opening - state["opening"]) < .001, (path, opening, state["opening"])
            if group.startswith("open_"):
                assert joint_closed(world, name, ref).all(), path
            else:
                assert not joint_closed(world, name, ref).any(), path
        if navigation:
            scene.extras["robot"] = Extra(stage.GetPrimAtPath("/root/lift2_mount_bbox"))
        term = task.terminations().success
        for _ in range(9):
            world.env.episode_length_buf += 1
            assert not term.func(world, **term.params).any(), f"Already solved at reset: {path}"
        assert term.func(world, **term.params, env_id=0) is False, path
        if not navigation and not refs:
            check_placement(world, term, path)
    if navigation:
        # Measure the same XY location at different heights. The far case
        # must fail even for a target authored with a 90-degree roll.
        corners, center = world.get_bbox("target")
        radius = (corners - center[:, None]).abs().amax().item()
        get_pose = world.get_pose

        def pose(name, env_id=None):
            if name != "robot":
                return get_pose(name, env_id=env_id)
            return (robot if env_id is None else robot[0]), None

        with patch.object(world, "get_pose", pose), patch.object(
                world, "get_velocity", return_value=torch.zeros(1, 6)):
            for z in (-2., 0., 2.):
                for dy, expected in ((0.5, True), (2 * radius + 1., False)):
                    robot = center + center.new_tensor([0., dy, z])
                    for _ in range(9):
                        world.env.episode_length_buf += 1
                        navigated_to(world, "target")
                    assert navigated_to(world, "target").item() == expected, (path, dy, z)
                    assert navigated_to(world, "target", env_id=0) == expected, (path, dy, z)


def check_catalogs():
    from robolab.benchmark import load_seed_manifest, resolve_seed_scene
    from robolab.core.task.task_utils import load_task_from_file, clear_task_cache
    from robolab.core.world import world_state
    from isaaclab.assets import AssetBaseCfg

    os.environ.pop("ROBOLAB_TASK_SCENE_USD", None)
    with patch.object(world_state, "XFORM_PRIM_TYPES", (Extra,)):
        for catalog in ("single_skill_tasks", "combo_tasks"):
            config = yaml.safe_load((ROOT / f"configs/benchmark/{catalog}.yaml").read_text())
            for entry in config["tasks"]:
                clear_task_cache()
                path = ROOT / entry["task_file"]
                task = load_task_from_file(str(path))
                scene = task.scene()
                targets = {}
                for name in set(task.object_prim_paths) | {"joint_base"}:
                    cfg = getattr(scene, name, None)
                    if type(cfg) is AssetBaseCfg:
                        targets[name] = cfg.prim_path.replace("{ENV_REGEX_NS}/scene", "/root", 1)
                if "_nav2_" in path.stem:
                    from isaaclab.assets import RigidObjectCfg
                    if entry["task_id"] in {"task_02", "task_14", "task_19"}:
                        assert isinstance(scene.target, RigidObjectCfg)
                    targets.update(task.object_prim_paths)
                single = catalog == "single_skill_tasks"
                if single:
                    assert task.episode_length_s == 300, path
                    targets.update(task.object_prim_paths)
                    for ref in getattr(task, "joint_opening_references", {}).values():
                        targets["joint_base"] = ref["fixed_path"]
                assert targets, path
                manifest = ROOT / entry["seed_file"]
                data = load_seed_manifest(manifest)
                seeds = data["seeds"]
                for row in seeds:
                    check_stage(resolve_seed_scene(manifest, row["seed_id"]), targets, "_nav2_" in path.stem,
                                task if single else None, row, data.get("task_group"))
                print(entry["task_id"], len(seeds), sorted(targets), flush=True)


if __name__ == "__main__":
    from isaaclab.app import AppLauncher

    launcher = AppLauncher(headless=True)
    try:
        check_catalogs()
        print("CATALOG_CHECK_OK", flush=True)
    except BaseException:
        import traceback
        traceback.print_exc()
        raise
    finally:
        launcher.app.close()
