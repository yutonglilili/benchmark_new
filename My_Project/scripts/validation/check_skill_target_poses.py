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


def check_stage(path, targets, navigation):
    import torch
    from pxr import Usd, UsdGeom
    from robolab.core.world.world_state import WorldState
    from robolab.tasks.single_skill_tasks.common import navigated_to

    stage = Usd.Stage.Open(str(path))
    origins = torch.zeros(1, 3)
    scene = SimpleNamespace(env_origins=origins, rigid_objects={}, extras={})
    world = WorldState(SimpleNamespace(scene=scene, device="cpu", num_envs=1))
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

        with patch.object(world, "get_pose", pose):
            for z in (-2., 0., 2.):
                for dy, expected in ((0.5, True), (2 * radius + 1., False)):
                    robot = center + center.new_tensor([0., dy, z])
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
                assert targets, path
                manifest = ROOT / entry["seed_file"]
                seeds = load_seed_manifest(manifest)["seeds"]
                for row in seeds:
                    check_stage(resolve_seed_scene(manifest, row["seed_id"]), targets, "_nav2_" in path.stem)
                print(entry["task_id"], len(seeds), sorted(targets), flush=True)


if __name__ == "__main__":
    from isaaclab.app import AppLauncher

    launcher = AppLauncher(headless=True)
    try:
        check_catalogs()
    finally:
        launcher.app.close()
