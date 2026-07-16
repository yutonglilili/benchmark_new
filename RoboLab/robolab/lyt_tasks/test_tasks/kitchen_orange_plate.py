# my_tasks/tasks/my_task.py

import os
from dataclasses import dataclass

import isaaclab.envs.mdp as mdp
from isaaclab.managers import TerminationTermCfg as DoneTerm
from isaaclab.utils import configclass

from robolab.core.scenes.utils import import_scene
from robolab.core.task.conditionals import object_in_container, pick_and_place
from robolab.core.task.task import Task

SCENE_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "assets", "lyt_scenes", "scenes")


@configclass
class KitchenOrangePlateTerminations:
    time_out = DoneTerm(func=mdp.time_out, time_out=True)
    success = DoneTerm(
        func=object_in_container,
        params={
            "object": "orange1",
            "container": "plate_small",
            "gripper_name": "gripper",
            "tolerance": 0.05,
            "require_contact_with": True,
            "require_gripper_detached": True,
        },
    )


@dataclass
class KitchenOrangePlateTask(Task):
    contact_object_list = ["orange1", "plate_small", "model_cupboard"]
    scene = import_scene(os.path.join(SCENE_DIR, "kitchen_orange_plate.usda"), contact_object_list)
    terminations = KitchenOrangePlateTerminations
    instruction = {
        "default": "Pick up the orange and place it in the plate",
        "vague": "Put the fruit in the plate",
        "specific": "Grasp the orange and place it inside the plate on the table",
    }
    episode_length_s: int = 30
    attributes = ["pick_place", "semantics"]
    subtasks = [
        pick_and_place(object=["orange1"], container="plate_small", logical="all", score=1.0)
    ]