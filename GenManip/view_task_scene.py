"""
Interactive Isaac Sim viewer for a GenManip task config.

This script builds the task scene and optionally attaches a room/background
environment, but it never executes motion planning or grasp generation.
"""

import argparse
import copy
import json
import os
import random
import sys
import traceback

# Early imports to avoid Isaac Sim path conflicts.
import pydantic  # noqa: F401
import torch  # noqa: F401
import numpy as np  # noqa: F401
from isaacsim import SimulationApp  # type: ignore[import-untyped]


current_dir = os.path.abspath(os.path.dirname(__file__))
sys.path.append(current_dir)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "-cfg",
        "--config",
        type=str,
        default="configs/tasks/minimal.yml",
        help="Path to the task YAML/JSON config file",
    )
    parser.add_argument(
        "-l",
        "--local",
        default=False,
        action="store_true",
        help="Run in local mode with Isaac Sim GUI",
    )
    parser.add_argument(
        "--task-index",
        type=int,
        default=0,
        help="Index in demonstration_configs to preview",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Optional random seed for deterministic scene/layout selection",
    )
    parser.add_argument(
        "--enable-room",
        default=False,
        action="store_true",
        help="Force-load a full room background environment for inspection",
    )
    parser.add_argument(
        "--scene-index",
        type=int,
        default=None,
        help="Optional room scene index from saved/assets/miscs/scene_list.json",
    )
    parser.add_argument(
        "--skip-domain-randomization",
        default=False,
        action="store_true",
        help="Build objects into the scene but skip layout/domain randomization",
    )
    parser.add_argument(
        "--genmanip-verbose",
        default=False,
        action="store_true",
        help="Enable verbose GenManip logging",
    )
    args = parser.parse_args()
    if args.genmanip_verbose:
        os.environ["GENMANIP_VERBOSE"] = "1"
    return args


args = parse_args()

simulation_app = SimulationApp({"headless": not args.local})
simulation_app._carb_settings.set("/physics/cooking/ujitsoCollisionCooking", False)

from genmanip.utils.isaacsim_compat import install_legacy_isaacsim_shims

install_legacy_isaacsim_shims()

from genmanip.core.scene.scene import Scene
from genmanip.core.scene.scene_config import SceneConfig
from genmanip.demogen.workflow.utils import corse_process_task_data, refine_task_data
from genmanip.utils.loader.domain_randomization import (
    build_up_scene,
    domain_randomization,
    load_scene_as_background,
    reset_scene,
)
from genmanip.utils.loader.scene import (
    clear_scene,
    preload_objects,
    setup_robot_joint_positions,
    update_meta_infos,
)
from genmanip.utils.standalone.file_utils import load_default_config, load_task_config
from genmanip.utils.standalone.utils import parse_demogen_config, setup_logger
from genmanip.utils.standalone.version_utils import process_archived_config


def _force_room_environment(scene_config: SceneConfig) -> None:
    env = scene_config.domain_randomization.random_environment
    env.has_wall = False
    env.robot_base_position = False
    env.robot_eepose = False
    env.table_texture = False
    env.table_type = False
    env.wall_texture = False
    env.hdr = True
    env.room_randomization = True


def _initialize_scene(scene_config: SceneConfig, default_config: dict) -> Scene:
    scene = Scene(scene_config=scene_config)
    scene.initialize(
        default_config=default_config,
        physics_dt=1 / 30,
        rendering_dt=1 / 30,
        only_depth_rep_for_camera=True,
    )
    preload_objects(scene, default_config, scene_config, without_planning=True)
    setup_robot_joint_positions(scene.robot_list[0], scene_config.robots[0])
    scene.post_initialize()
    return scene


def _attach_room_background(
    scene: Scene,
    scene_config: SceneConfig,
    default_config: dict,
    scene_index: int | None,
) -> None:
    if not scene_config.domain_randomization.random_environment.room_randomization:
        return

    scene_list_path = os.path.join(default_config["ASSETS_DIR"], "miscs/scene_list.json")
    with open(scene_list_path, "r", encoding="utf-8") as f:
        scene_list = json.load(f)

    if len(scene_list) == 0:
        raise ValueError(f"No room scenes found in {scene_list_path}")

    if scene_index is None:
        scene_info = random.choice(scene_list)
    else:
        if scene_index < 0 or scene_index >= len(scene_list):
            raise IndexError(
                f"scene-index {scene_index} is out of range [0, {len(scene_list) - 1}]"
            )
        scene_info = scene_list[scene_index]

    load_scene_as_background(
        scene_info,
        default_config["ASSETS_DIR"],
        scene.uuid,
        scene_config.table_uid,
    )


def _build_view_scene(
    scene: Scene,
    scene_config: SceneConfig,
    default_config: dict,
    logger,
    skip_domain_randomization: bool,
) -> None:
    reset_scene(scene)

    task_data = corse_process_task_data(scene_config)
    logger.info("Build up scene and activate/deactivate objects")
    build_up_scene(scene, scene_config, default_config, task_data)

    task_data = refine_task_data(task_data, scene_config)
    scene.build_metrics_manager(
        task_data["goal"],
        skip_steps=10,
        succ_cnts=50,
    )

    if not skip_domain_randomization:
        logger.info("Start domain randomization")
        result = domain_randomization(
            scene,
            default_config,
            scene_config,
            task_data,
            logger,
        )
        if result == -1:
            raise RuntimeError("Domain randomization failed while building preview scene")
        logger.info("Domain randomization finished")
    else:
        logger.info("Skip domain randomization by flag")

    update_meta_infos(scene)


def main() -> None:
    if args.seed is not None:
        random.seed(args.seed)
        np.random.seed(args.seed)

    logger = setup_logger()

    default_config = load_default_config(
        current_dir,
        "__None__.json",
        "local" if args.local else "default",
    )
    raw_config = load_task_config(args.config)
    demogen_config_list = parse_demogen_config(raw_config)

    if args.task_index < 0 or args.task_index >= len(demogen_config_list):
        raise IndexError(
            f"task-index {args.task_index} is out of range [0, {len(demogen_config_list) - 1}]"
        )

    demogen_config = copy.deepcopy(demogen_config_list[args.task_index])
    process_archived_config(demogen_config)
    scene_config = SceneConfig(**demogen_config)

    if args.enable_room:
        _force_room_environment(scene_config)

    logger.info("Preview task: %s", scene_config.task_name)
    logger.info("USD: %s", scene_config.usd_name)
    logger.info(
        "Environment flags: has_wall=%s hdr=%s room_randomization=%s",
        scene_config.domain_randomization.random_environment.has_wall,
        scene_config.domain_randomization.random_environment.hdr,
        scene_config.domain_randomization.random_environment.room_randomization,
    )

    scene = _initialize_scene(scene_config, default_config)
    scene_ready = False

    try:
        try:
            _build_view_scene(
                scene,
                scene_config,
                default_config,
                logger,
                skip_domain_randomization=args.skip_domain_randomization,
            )
            _attach_room_background(
                scene,
                scene_config,
                default_config,
                args.scene_index,
            )
            scene_ready = True
        except Exception as exc:
            logger.error("Scene preview build failed: %s", exc)
            logger.error(traceback.format_exc())
            logger.warning(
                "Keeping Isaac Sim open with the current partial scene for inspection."
            )
            if args.enable_room:
                try:
                    _attach_room_background(
                        scene,
                        scene_config,
                        default_config,
                        args.scene_index,
                    )
                except Exception as room_exc:
                    logger.error("Room attachment also failed: %s", room_exc)
                    logger.error(traceback.format_exc())

        for _ in range(10):
            scene.world.step(render=True)

        if scene_ready:
            logger.info("Scene is ready. Close the Isaac Sim window to exit.")
        else:
            logger.info(
                "Scene is only partially ready due to setup errors. Close the Isaac Sim window to exit."
            )

        while simulation_app.is_running():
            scene.world.step(render=True)
    finally:
        try:
            clear_scene(scene, scene_config, current_dir)
        finally:
            simulation_app.close()


if __name__ == "__main__":
    main()
